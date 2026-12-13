"""Scheduled current-forecast ingestion from ECMWF Open Data.

TIGGE is intentionally never queried here: it is a delayed historical source.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import shutil
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from sqlalchemy import select, text

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import ForecastImportJob, ForecastRun
from app.services.object_store import ObjectStore
from app.services.hourly_weather.normalizer import normalize_hourly
from app.services.hourly_weather.open_meteo import HourlyWeatherProviderError, OpenMeteoClient
from pipelines.weather.contracts import weather_contract
from pipelines.weather.import_forecast import ForecastImportPipeline
from pipelines.weather.open_data import OpenDataError, download_run


UTC = timezone.utc
SCHEDULER_ADVISORY_LOCK_ID = 6367308939751409394


class OperationalForecastError(RuntimeError):
    pass


@contextmanager
def _scheduler_lease(session_factory=SessionLocal):
    """Hold one PostgreSQL session-level lease for a complete scheduler cycle.

    Kubernetes/Compose restarts can briefly overlap processes.  The stable
    advisory-lock key prevents duplicate provider downloads across replicas;
    the database releases the lock automatically if the process dies.
    """
    with session_factory() as session:
        acquired = bool(
            session.execute(
                text("SELECT pg_try_advisory_lock(:lock_id)"),
                {"lock_id": SCHEDULER_ADVISORY_LOCK_ID},
            ).scalar()
        )
        try:
            yield acquired
        finally:
            if acquired:
                session.execute(
                    text("SELECT pg_advisory_unlock(:lock_id)"),
                    {"lock_id": SCHEDULER_ADVISORY_LOCK_ID},
                )


def scheduler_cycle() -> dict:
    with _scheduler_lease() as acquired:
        if not acquired:
            return {"status": "standby", "reason": "scheduler_lease_held"}
        forecast_result = run_one(None)
        selected = _parse_run(forecast_result["run_time"])
        hourly_result = collect_hourly_snapshots(selected)
        return {"forecast": forecast_result, "hourly": hourly_result}


def _acquisition_grid(contract: dict) -> list[tuple[float, float]]:
    north, west, south, east = (float(value) for value in contract["study_area"]["bounding_box"])
    latitude_step = float(contract["grid"]["latitude_degrees"])
    longitude_step = float(contract["grid"]["longitude_degrees"])
    latitudes = [round(south + index * latitude_step, 6) for index in range(round((north - south) / latitude_step) + 1)]
    longitudes = [round(west + index * longitude_step, 6) for index in range(round((east - west) / longitude_step) + 1)]
    return [(latitude, longitude) for latitude in latitudes for longitude in longitudes]


def _grid_key(latitude: float, longitude: float) -> str:
    def token(value: float) -> str:
        return f"{value:.2f}".replace("-", "m").replace(".", "p")

    return f"lat_{token(latitude)}_lon_{token(longitude)}"


def _parquet_bytes(records: list[dict]) -> bytes:
    import pandas as pd

    output = io.BytesIO()
    pd.DataFrame.from_records(records).to_parquet(output, index=False, compression="zstd")
    return output.getvalue()


def collect_hourly_snapshots(
    issue_time: datetime,
    *,
    settings=None,
    contract: dict | None = None,
    store=None,
    client=None,
    fetched_at: datetime | None = None,
) -> dict:
    """Persist one idempotent Open-Meteo snapshot for every acquisition cell.

    This is a separate forecast product. It is never passed through the MOS
    model and never used to create synthetic hourly values from six-hour data.
    """

    settings = settings or get_settings()
    if not settings.hourly_weather_snapshot_enabled:
        return {"status": "disabled", "issue_time": issue_time.isoformat()}
    contract = contract or weather_contract(str(settings.weather_contract_path))
    store = store or ObjectStore()
    client = client or OpenMeteoClient(settings.hourly_weather_provider_url, settings.hourly_weather_timezone)
    issue_time = issue_time.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    if issue_time.hour not in set(int(value) for value in contract["operational"]["run_hours_utc"]):
        raise OperationalForecastError("Hourly snapshot issue time must match a configured 00/12 UTC cycle.")
    collected_at = (fetched_at or datetime.now(UTC)).astimezone(UTC)
    cycle_prefix = f"{settings.hourly_weather_snapshot_prefix.rstrip('/')}/{issue_time.strftime('%Y/%m/%d/%H00Z')}"
    manifest_path = f"{cycle_prefix}/manifest.json"
    if store.exists(manifest_path):
        return {
            "status": "duplicate",
            "issue_time": issue_time.isoformat(),
            "manifest_path": manifest_path,
            "grid_count": len(_acquisition_grid(contract)),
        }

    completed: list[dict] = []
    failures: list[dict] = []
    for latitude, longitude in _acquisition_grid(contract):
        grid_id = _grid_key(latitude, longitude)
        base = f"{cycle_prefix}/{grid_id}"
        provenance_path = f"{base}/provenance.json"
        if store.exists(provenance_path):
            completed.append({"grid_id": grid_id, "status": "existing", "provenance_path": provenance_path})
            continue
        try:
            response = None
            last_error: Exception | None = None
            for attempt in range(settings.hourly_weather_max_retries + 1):
                try:
                    response = client.fetch(
                        latitude,
                        longitude,
                        settings.hourly_weather_max_hours,
                        settings.hourly_weather_timeout_seconds,
                    )
                    break
                except HourlyWeatherProviderError as error:
                    last_error = error
                    if attempt < settings.hourly_weather_max_retries:
                        time.sleep(settings.hourly_weather_retry_seconds * (2**attempt))
            if response is None:
                raise last_error or OperationalForecastError("Hourly provider returned no response.")
            points, missing = normalize_hourly(response.payload, settings.hourly_weather_timezone)
            records = [
                {
                    "issue_time": issue_time.isoformat(),
                    "fetched_at": collected_at.isoformat(),
                    "provider": "open_meteo",
                    "requested_latitude": latitude,
                    "requested_longitude": longitude,
                    "provider_latitude": response.payload.get("latitude"),
                    "provider_longitude": response.payload.get("longitude"),
                    **point.model_dump(mode="json"),
                }
                for point in points
            ]
            raw_json = json.dumps(response.payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            raw_gzip = gzip.compress(raw_json, compresslevel=9, mtime=0)
            canonical = _parquet_bytes(records)
            raw_path = f"{base}/raw.json.gz"
            canonical_path = f"{base}/canonical.parquet"
            provenance = {
                "schema_version": 1,
                "source_product": "Open-Meteo Forecast API default model selection",
                "mos_correction_applied": False,
                "issue_time": issue_time.isoformat(),
                "fetched_at": collected_at.isoformat(),
                "requested_coordinates": {"latitude": latitude, "longitude": longitude},
                "provider_coordinates": {
                    "latitude": response.payload.get("latitude"),
                    "longitude": response.payload.get("longitude"),
                },
                "timezone": response.payload.get("timezone") or settings.hourly_weather_timezone,
                "hourly_units": response.payload.get("hourly_units", {}),
                "variables": sorted((response.payload.get("hourly") or {}).keys()),
                "missing_variables": missing,
                "point_count": len(points),
                "request_url": response.request_url,
                "raw_sha256": sha256(raw_json).hexdigest(),
                "canonical_sha256": sha256(canonical).hexdigest(),
                "raw_path": raw_path,
                "canonical_path": canonical_path,
            }
            store.put_bytes(raw_path, raw_gzip, "application/gzip")
            store.put_bytes(canonical_path, canonical, "application/vnd.apache.parquet")
            store.put_bytes(
                provenance_path,
                json.dumps(provenance, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8"),
                "application/json",
            )
            completed.append({"grid_id": grid_id, "status": "created", "provenance_path": provenance_path})
        except Exception as error:
            failures.append({"grid_id": grid_id, "error_type": type(error).__name__, "error": str(error)[:300]})

    expected = len(_acquisition_grid(contract))
    result = {
        "schema_version": 1,
        "status": "complete" if len(completed) == expected and not failures else "partial",
        "issue_time": issue_time.isoformat(),
        "collected_at": collected_at.isoformat(),
        "grid_count_expected": expected,
        "grid_count_complete": len(completed),
        "failures": failures,
        "objects": completed,
        "manifest_path": manifest_path,
    }
    if result["status"] == "complete":
        manifest_bytes = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
        store.put_bytes(
            manifest_path,
            manifest_bytes,
            "application/json",
        )
        # A fixed, tiny pointer lets health/admin checks discover the newest
        # complete snapshot without listing what will become a large bucket.
        latest = {
            "schema_version": 1,
            "status": "complete",
            "issue_time": result["issue_time"],
            "collected_at": result["collected_at"],
            "grid_count_expected": result["grid_count_expected"],
            "grid_count_complete": result["grid_count_complete"],
            "manifest_path": manifest_path,
            "manifest_sha256": sha256(manifest_bytes).hexdigest(),
        }
        store.put_bytes(
            f"{settings.hourly_weather_snapshot_prefix.rstrip('/')}/latest.json",
            json.dumps(latest, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8"),
            "application/json",
        )
    return result


def _parse_run(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("--run-time must include UTC offset, for example 2026-10-23T00:00:00Z")
    return parsed.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def latest_ready_run(now: datetime, contract: dict, min_ready_minutes: int) -> datetime:
    hours = sorted(int(hour) for hour in contract["operational"]["run_hours_utc"])
    candidate_dates = [now.date(), (now - timedelta(days=1)).date()]
    candidates = [datetime(day.year, day.month, day.day, hour, tzinfo=UTC) for day in candidate_dates for hour in hours]
    ready = [run for run in candidates if now >= run + timedelta(minutes=min_ready_minutes)]
    if not ready:
        raise OperationalForecastError("No configured 00/12 UTC forecast run has passed its Open Data readiness delay.")
    return max(ready)


def _combined(paths: list[Path], destination: Path) -> bytes:
    with destination.open("wb") as merged:
        for path in paths:
            with path.open("rb") as source:
                shutil.copyfileobj(source, merged)
    content = destination.read_bytes()
    if not content:
        raise OperationalForecastError("Open Data component files combined to an empty GRIB payload.")
    return content


def run_one(run_time: datetime | None, reprocess: bool = False) -> dict[str, str]:
    settings = get_settings()
    contract = weather_contract(str(settings.weather_contract_path))
    operational = contract["operational"]
    if settings.weather_operational_source != operational["source"]:
        raise OperationalForecastError(
            f"WEATHER_OPERATIONAL_SOURCE={settings.weather_operational_source!r} does not match explicit contract "
            f"source {operational['source']!r}."
        )
    now = datetime.now(UTC)
    selected = run_time or latest_ready_run(now, contract, settings.weather_operational_min_ready_minutes)
    if selected.hour not in set(operational["run_hours_utc"]):
        raise OperationalForecastError("Operational Open Data ingestion only accepts configured 00 or 12 UTC runs.")
    if not reprocess:
        with SessionLocal() as session:
            existing = session.scalar(
                select(ForecastRun).where(
                    ForecastRun.run_time == selected,
                    ForecastRun.source == operational["source"],
                    ForecastRun.model_version == settings.weather_model_version,
                    ForecastRun.processing_version == settings.weather_processing_version,
                    ForecastRun.status == "ready",
                )
            )
            if existing:
                return {"status": "duplicate", "run_id": existing.run_id, "run_time": selected.isoformat()}
            failed = session.scalar(
                select(ForecastImportJob)
                .where(
                    ForecastImportJob.run_time == selected,
                    ForecastImportJob.source == operational["source"],
                    ForecastImportJob.model_version == settings.weather_model_version,
                    ForecastImportJob.processing_version == settings.weather_processing_version,
                    ForecastImportJob.status == "failed",
                )
                .order_by(ForecastImportJob.created_at.desc())
            )
            if failed:
                return {
                    "status": "failed_previous",
                    "job_id": failed.job_id,
                    "run_time": selected.isoformat(),
                    "error": "A previous job retained its raw objects; use --reprocess after correcting the reported contract/runtime error.",
                }
    # A deliberate reprocess must reuse persisted bytes.  It never starts a
    # second Open Data transfer merely because parsing/model execution failed.
    if reprocess:
        with SessionLocal() as session:
            reusable = session.scalar(
                select(ForecastImportJob)
                .where(
                    ForecastImportJob.run_time == selected,
                    ForecastImportJob.source == operational["source"],
                    ForecastImportJob.model_version == settings.weather_model_version,
                    ForecastImportJob.processing_version == settings.weather_processing_version,
                    ForecastImportJob.status.in_(("failed", "queued", "running")),
                )
                .order_by(ForecastImportJob.created_at.desc())
            )
            if reusable:
                run = ForecastImportPipeline().run_job(session, reusable.job_id, reclaim_running=True)
                return {
                    "status": "reprocessed",
                    "run_id": run.run_id,
                    "run_time": selected.isoformat(),
                    "object_path": reusable.object_path,
                }
    # A model promotion must not download the same Open Data run again. Reuse
    # the immutable merged GRIB from a completed prior-model job, then create a
    # new job/run identity carrying the new model version. The prior forecast
    # remains untouched for rollback and paired comparison.
    with SessionLocal() as session:
        prior = session.scalar(
            select(ForecastImportJob)
            .where(
                ForecastImportJob.run_time == selected,
                ForecastImportJob.source == operational["source"],
                ForecastImportJob.processing_version == settings.weather_processing_version,
                ForecastImportJob.status == "completed",
                ForecastImportJob.model_version != settings.weather_model_version,
            )
            .order_by(ForecastImportJob.completed_at.desc())
        )
        if prior and ObjectStore().exists(prior.object_path):
            job = ForecastImportJob(
                object_path=prior.object_path,
                filename=prior.filename,
                content_type=prior.content_type,
                source=prior.source,
                run_time=selected,
                model_version=settings.weather_model_version,
                processing_version=settings.weather_processing_version,
            )
            session.add(job)
            session.commit()
            run = ForecastImportPipeline().run_job(session, job.job_id)
            return {
                "status": "reprocessed_from_persisted_source",
                "run_id": run.run_id,
                "run_time": selected.isoformat(),
                "object_path": prior.object_path,
            }
    work = settings.local_exchange_dir / "open-data" / selected.strftime("%Y%m%dT%H00Z")
    paths = download_run(
        contract, selected, work, settings.weather_download_max_attempts, settings.weather_download_retry_seconds
    )
    merged = _combined(paths, work / "model-input.grib2")
    digest = sha256(merged).hexdigest()
    prefix = f"{operational['raw_prefix']}/{selected.strftime('%Y/%m/%d/%H00Z')}/{digest[:16]}"
    store = ObjectStore()
    components = []
    for path in paths:
        content = path.read_bytes()
        component_path = f"{prefix}/raw/{path.name}"
        component_digest = store.put_immutable_bytes(component_path, content, "application/x-grib2")
        components.append({
            "filename": path.name,
            "object_path": component_path,
            "sha256": component_digest,
            "size_bytes": len(content),
        })
    object_path = f"{prefix}/model-input.grib2"
    store.put_immutable_bytes(object_path, merged, "application/x-grib2")
    snapshot = {
        "schema_version": 1,
        "source": operational["source"],
        "issue_time": selected.isoformat(),
        "model_input": {"object_path": object_path, "sha256": digest, "size_bytes": len(merged)},
        "components": components,
        "immutability": "content_addressed_and_conflicting_rewrite_rejected",
    }
    snapshot_bytes = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
    manifest_path = f"{prefix}/manifest.json"
    store.put_immutable_bytes(manifest_path, snapshot_bytes, "application/json")
    with SessionLocal() as session:
        job = ForecastImportJob(
            object_path=object_path,
            filename="model-input.grib2",
            content_type="application/x-grib2",
            source=operational["source"],
            run_time=selected,
            model_version=settings.weather_model_version,
            processing_version=settings.weather_processing_version,
        )
        session.add(job)
        session.commit()
        run = ForecastImportPipeline().run_job(session, job.job_id)
    return {
        "status": "completed",
        "run_id": run.run_id,
        "run_time": selected.isoformat(),
        "object_path": object_path,
        "manifest_path": manifest_path,
        "source_sha256": digest,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Download, validate, correct, and persist current ECMWF Open Data IFS control runs.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--run-time", type=_parse_run)
    run.add_argument("--reprocess", action="store_true")
    backfill = commands.add_parser("backfill")
    backfill.add_argument("--start", required=True, type=_parse_run)
    backfill.add_argument("--end", required=True, type=_parse_run)
    backfill.add_argument("--reprocess", action="store_true")
    hourly = commands.add_parser("hourly-snapshot")
    hourly.add_argument("--run-time", type=_parse_run)
    commands.add_parser("scheduler")
    arguments = parser.parse_args()
    if arguments.command == "run":
        print(json.dumps(run_one(arguments.run_time, arguments.reprocess)))
        return
    if arguments.command == "backfill":
        current = arguments.start
        results = []
        while current <= arguments.end:
            if current.hour in {0, 12}:
                results.append(run_one(current, arguments.reprocess))
            current += timedelta(hours=12)
        print(json.dumps(results))
        return
    if arguments.command == "hourly-snapshot":
        contract = weather_contract(str(get_settings().weather_contract_path))
        selected = arguments.run_time or latest_ready_run(
            datetime.now(UTC), contract, get_settings().weather_operational_min_ready_minutes
        )
        print(json.dumps(collect_hourly_snapshots(selected)))
        return
    from pipelines.monitoring import worker_pulse
    with worker_pulse("weather-scheduler") as pulse:
        while True:
            pulse.update("processing", "weather_update")
            try:
                print(json.dumps(scheduler_cycle()), flush=True)
            except (OperationalForecastError, OpenDataError, Exception) as error:
                # The scheduler remains alive for a not-yet-published run; failures
                # are explicit in logs and each download has its own bounded retry.
                print(json.dumps({"status": "not_completed", "error": str(error)}), flush=True)
            pulse.update("waiting")
            time.sleep(get_settings().weather_operational_poll_seconds)


if __name__ == "__main__":
    main()

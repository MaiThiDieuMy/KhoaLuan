"""Delayed, reproducible Weather verification and retraining eligibility.

This worker is deliberately separate from forecast serving.  It labels mature
ECMWF Open Data runs with exact ERA5T intervals, persists immutable evidence,
tracks forecast skill/drift, and reports when a research experiment is allowed.
It never trains, promotes, or changes the active Weather release automatically.
"""

from __future__ import annotations

import argparse
import io
import json
import tempfile
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
import yaml
from sqlalchemy import select, text

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import ForecastRun, ForecastValue, WeatherGrid, WeatherMLOpsRun
from app.services.object_store import ObjectStore
from pipelines.weather.open_data_era5_evaluation import TARGETS, download_era5, evaluate


UTC = timezone.utc
MLOPS_ADVISORY_LOCK_ID = 6367308939751409395
RAIN_THRESHOLDS = (0.1, 1.0, 5.0, 10.0)


class WeatherMLOpsError(RuntimeError):
    pass


@dataclass(frozen=True)
class TrainingReadiness:
    status: str
    complete_issue_days: int
    complete_issue_runs: int
    represented_calendar_months: int
    recalibration_minimum_days: int
    full_retrain_minimum_days: int
    full_retrain_minimum_runs: int
    full_retrain_required_months: int
    recalibration_research_allowed: bool
    full_retrain_research_allowed: bool
    automatic_training_started: bool = False
    automatic_promotion_started: bool = False


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def _policy(path: Path) -> dict:
    policy = yaml.safe_load(path.read_text(encoding="utf-8"))
    if policy.get("automatic_training") is not False or policy.get("automatic_promotion") is not False:
        raise WeatherMLOpsError("Weather MLOps policy must keep automatic training and promotion disabled.")
    return policy


def training_readiness(issue_times: Iterable[datetime], policy: dict) -> TrainingReadiness:
    moments = sorted({_utc(value) for value in issue_times})
    days = {value.date() for value in moments}
    months = {(value.year, value.month) for value in moments}
    first = policy["training_policy"]["first_open_data_specific_full_candidate"]
    recalibration_days = int(first.get("research_recalibration_minimum_issue_days", 90))
    full_days = int(first["minimum_label_complete_issue_days"])
    full_runs = int(first["minimum_issue_runs"])
    full_months = int(first["required_calendar_months"])
    recalibration = len(days) >= recalibration_days
    full = len(days) >= full_days and len(moments) >= full_runs and len(months) >= full_months
    status = (
        "FULL_RETRAIN_RESEARCH_ELIGIBLE"
        if full
        else "RECALIBRATION_RESEARCH_ELIGIBLE"
        if recalibration
        else "COLLECTING_LABEL_COMPLETE_OPEN_DATA"
    )
    return TrainingReadiness(
        status=status,
        complete_issue_days=len(days),
        complete_issue_runs=len(moments),
        represented_calendar_months=len(months),
        recalibration_minimum_days=recalibration_days,
        full_retrain_minimum_days=full_days,
        full_retrain_minimum_runs=full_runs,
        full_retrain_required_months=full_months,
        recalibration_research_allowed=recalibration,
        full_retrain_research_allowed=full,
    )


@contextmanager
def _mlops_lease(session_factory=SessionLocal):
    with session_factory() as session:
        acquired = bool(
            session.execute(
                text("SELECT pg_try_advisory_lock(:lock_id)"),
                {"lock_id": MLOPS_ADVISORY_LOCK_ID},
            ).scalar()
        )
        try:
            yield acquired
        finally:
            if acquired:
                session.execute(
                    text("SELECT pg_advisory_unlock(:lock_id)"),
                    {"lock_id": MLOPS_ADVISORY_LOCK_ID},
                )


def _cohort_key(run: ForecastRun) -> str:
    digest = run.source_hash or "missing-source-hash"
    return f"{run.source}:{_utc(run.run_time).strftime('%Y%m%dT%H%MZ')}:{digest}"


def _label_candidates(session, now: datetime, policy: dict, settings) -> list[ForecastRun]:
    delay = int(policy["data_maturity"]["full_horizon_reference_delay_days_after_issue"])
    cutoff = _utc(now) - timedelta(days=delay)
    runs = session.scalars(
        select(ForecastRun)
        .where(
            ForecastRun.status == "ready",
            ForecastRun.source == settings.weather_operational_source,
            ForecastRun.model_version == settings.weather_model_version,
            ForecastRun.run_time <= cutoff,
        )
        .order_by(ForecastRun.run_time)
    ).all()
    existing = {
        item.cohort_key: item
        for item in session.scalars(
            select(WeatherMLOpsRun).where(WeatherMLOpsRun.task_type == "era5t_label")
        ).all()
    }
    eligible: list[ForecastRun] = []
    for run in runs:
        ledger = existing.get(_cohort_key(run))
        if ledger is None:
            eligible.append(run)
        elif ledger.status == "failed" and (ledger.next_retry_at is None or _utc(ledger.next_retry_at) <= _utc(now)):
            eligible.append(run)
    return eligible[: int(settings.weather_mlops_max_label_runs_per_cycle)]


def _forecast_frame(session, run: ForecastRun) -> pd.DataFrame:
    rows = session.execute(
        select(ForecastValue, WeatherGrid.latitude, WeatherGrid.longitude)
        .join(WeatherGrid, WeatherGrid.grid_id == ForecastValue.grid_id)
        .where(ForecastValue.run_id == run.run_id)
        .order_by(ForecastValue.lead_time_hours, ForecastValue.target, WeatherGrid.latitude, WeatherGrid.longitude)
    ).all()
    records: list[dict] = []
    for value, latitude, longitude in rows:
        flags = value.quality_flags or {}
        record = {
            "run_id": run.run_id,
            "run_time": _utc(run.run_time).isoformat(),
            "latitude": latitude,
            "longitude": longitude,
            "target": value.target,
            "lead_time_hours": value.lead_time_hours,
            "valid_time": _utc(value.valid_time).isoformat(),
            "interval_start": _utc(value.interval_start).isoformat(),
            "interval_end": _utc(value.interval_end).isoformat(),
            "raw_value": value.raw_value,
            "corrected_value": value.corrected_value,
            "quality_flags": json.dumps(flags, sort_keys=True, separators=(",", ":")),
        }
        if value.target == "tp":
            if "rain_event_decision_route" in flags:
                record["active_event_decision_route"] = flags["rain_event_decision_route"]
            for suffix in ("0_1mm", "1mm", "5mm", "10mm"):
                probability = f"rain_probability_{suffix}"
                decision = f"rain_event_{suffix}"
                if probability in flags:
                    record[f"active_event_probability_{suffix}"] = flags[probability]
                if decision in flags:
                    record[f"active_event_{suffix}"] = flags[decision]
        records.append(record)
    frame = pd.DataFrame.from_records(records)
    if frame.empty:
        raise WeatherMLOpsError(f"Forecast run {run.run_id} has no values.")
    expected = int(policy_expected_rows := 7 * 60 * frame[["latitude", "longitude"]].drop_duplicates().shape[0])
    if len(frame) != expected:
        raise WeatherMLOpsError(
            f"Forecast run {run.run_id} is incomplete: {len(frame)} rows, expected {policy_expected_rows}."
        )
    return frame


def _put_file(store: ObjectStore, prefix: str, path: Path, content_type: str) -> dict:
    content = path.read_bytes()
    digest = sha256(content).hexdigest()
    object_path = f"{prefix}/{digest[:16]}/{path.name}"
    store.put_immutable_bytes(object_path, content, content_type)
    return {"object_path": object_path, "sha256": digest, "size_bytes": len(content)}


def _event_counts(precipitation_csv: Path) -> dict[str, int]:
    frame = pd.read_csv(precipitation_csv)
    rows = frame.loc[
        (frame.get("record_type") == "event_metric")
        & (frame.get("grouping") == "overall")
        & (frame.get("method") == "raw_open_data")
    ]
    output: dict[str, int] = {}
    for threshold in RAIN_THRESHOLDS:
        selected = rows.loc[np.isclose(rows["threshold_kg_m2_per_6h"], threshold)]
        output[str(threshold)] = int(selected.iloc[0]["hits"] + selected.iloc[0]["misses"]) if len(selected) else 0
    return output


def _claim_label(session, run: ForecastRun, now: datetime, settings) -> WeatherMLOpsRun:
    key = _cohort_key(run)
    ledger = session.scalar(
        select(WeatherMLOpsRun).where(
            WeatherMLOpsRun.task_type == "era5t_label", WeatherMLOpsRun.cohort_key == key
        )
    )
    if ledger is None:
        ledger = WeatherMLOpsRun(
            task_type="era5t_label",
            cohort_key=key,
            scheduled_for=now,
            source_product="ERA5T via Copernicus CDS",
            status="running",
            attempt_count=1,
            started_at=now,
            input_manifest={
                "forecast_run_id": run.run_id,
                "issue_time": _utc(run.run_time).isoformat(),
                "forecast_source": run.source,
                "forecast_source_sha256": run.source_hash,
                "model_version": run.model_version,
            },
        )
        session.add(ledger)
    else:
        ledger.status = "running"
        ledger.attempt_count += 1
        ledger.started_at = now
        ledger.next_retry_at = None
        ledger.error_message = None
    session.commit()
    return ledger


def label_one_run(run: ForecastRun, *, now: datetime, policy: dict, settings, store: ObjectStore) -> dict:
    with SessionLocal() as session:
        ledger = _claim_label(session, run, now, settings)
        ledger_id = ledger.mlops_run_id
    try:
        with tempfile.TemporaryDirectory(prefix="weather-era5t-") as directory:
            work = Path(directory)
            with SessionLocal() as session:
                persisted = session.get(ForecastRun, run.run_id)
                if persisted is None:
                    raise WeatherMLOpsError(f"Forecast run disappeared: {run.run_id}")
                frame = _forecast_frame(session, persisted)
            forecast_csv = work / "forecast.csv"
            frame.to_csv(forecast_csv, index=False)
            contract = yaml.safe_load(Path(settings.weather_contract_path).read_text(encoding="utf-8"))
            era5_dir = work / "era5"
            reference_paths = download_era5(frame, pd.Timestamp(now), contract, era5_dir)
            output_dir = work / "evaluation"
            summary = evaluate(forecast_csv, reference_paths, output_dir, pd.Timestamp(now))
            issue_token = _utc(run.run_time).strftime("%Y/%m/%d/%H00Z")
            reference_prefix = f"{settings.weather_mlops_reference_prefix.rstrip('/')}/{issue_token}"
            evaluation_prefix = f"{settings.weather_mlops_evaluation_prefix.rstrip('/')}/{issue_token}"
            reference_objects = [_put_file(store, reference_prefix, path, "application/x-grib2") for path in reference_paths]
            evaluation_objects = {
                path.name: _put_file(store, evaluation_prefix, path, "text/csv")
                for path in sorted(output_dir.glob("*.csv"))
            }
            complete = set(summary["targets_matched"]) == set(TARGETS) and summary["unmatched_rows"] == 0
            manifest = {
                "schema_version": 1,
                "label_maturity": "COMPLETE_ERA5T" if complete else "PARTIAL_ERA5T",
                "complete_7_targets": complete,
                "issue_time": _utc(run.run_time).isoformat(),
                "forecast_run_id": run.run_id,
                "forecast_source_sha256": run.source_hash,
                "as_of": _utc(now).isoformat(),
                "evaluation": summary,
                "observed_rain_event_counts": _event_counts(
                    output_dir / "OPEN_DATA_MOS_VS_ERA5_precipitation_metrics.csv"
                ),
                "reference_objects": reference_objects,
                "evaluation_objects": evaluation_objects,
            }
            manifest_bytes = json.dumps(manifest, sort_keys=True, indent=2).encode("utf-8")
            manifest_digest = sha256(manifest_bytes).hexdigest()
            manifest_path = f"{evaluation_prefix}/{manifest_digest[:16]}/manifest.json"
            store.put_immutable_bytes(manifest_path, manifest_bytes, "application/json")
            manifest["manifest_object_path"] = manifest_path
            manifest["manifest_sha256"] = manifest_digest
        with SessionLocal() as session:
            ledger = session.get(WeatherMLOpsRun, ledger_id)
            final_status = "completed" if complete else "partial"
            ledger.status = final_status
            ledger.output_manifest = manifest
            ledger.completed_at = now
            ledger.error_message = None
            session.commit()
        return {"status": final_status, "cohort_key": _cohort_key(run), **summary}
    except Exception as error:
        with SessionLocal() as session:
            ledger = session.get(WeatherMLOpsRun, ledger_id)
            ledger.status = "failed"
            ledger.error_message = f"{type(error).__name__}: {str(error)[:1200]}"
            ledger.next_retry_at = _utc(now) + timedelta(hours=int(settings.weather_mlops_retry_hours))
            session.commit()
        return {"status": "failed", "cohort_key": _cohort_key(run), "error": f"{type(error).__name__}: {error}"}


def _completed_labels(session) -> list[WeatherMLOpsRun]:
    return list(
        session.scalars(
            select(WeatherMLOpsRun)
            .where(WeatherMLOpsRun.task_type == "era5t_label", WeatherMLOpsRun.status == "completed")
            .order_by(WeatherMLOpsRun.scheduled_for)
        ).all()
    )


def _season(month: int) -> str:
    if month in {12, 1, 2}:
        return "DJF"
    if month in {3, 4, 5}:
        return "MAM"
    if month in {6, 7, 8}:
        return "JJA"
    return "SON"


def _artifact_csv(store: ObjectStore, label: WeatherMLOpsRun, filename: str) -> pd.DataFrame:
    descriptor = label.output_manifest.get("evaluation_objects", {}).get(filename)
    if not descriptor:
        return pd.DataFrame()
    try:
        return pd.read_csv(io.BytesIO(store.get_bytes(descriptor["object_path"])))
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def _aggregate_continuous(frame: pd.DataFrame, latest: pd.Timestamp) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame()
    records: list[dict] = []
    for window_days in (30, 90, 365):
        selected = frame.loc[frame.issue_time > latest - pd.Timedelta(days=window_days)]
        for keys, part in selected.groupby(
            ["target", "method", "grouping", "group_value", "season"], dropna=False, sort=True
        ):
            valid = part.loc[(part.status == "EVALUATED") & (part.n > 0)]
            if valid.empty:
                continue
            n = int(valid.n.sum())
            records.append({
                "window_days": window_days,
                "target": keys[0],
                "method": keys[1],
                "grouping": keys[2],
                "group_value": keys[3],
                "season": keys[4],
                "issue_runs": int(valid.issue_time.nunique()),
                "n": n,
                "mae": float((valid.mae * valid.n).sum() / n),
                "rmse": float(np.sqrt((np.square(valid.rmse) * valid.n).sum() / n)),
                "bias": float((valid.bias * valid.n).sum() / n),
            })
    output = pd.DataFrame.from_records(records)
    if output.empty:
        return output
    identity = ["window_days", "target", "grouping", "group_value", "season"]
    raw = output.loc[output.method == "raw_open_data", identity + ["rmse"]].rename(columns={"rmse": "raw_rmse"})
    output = output.merge(raw, on=identity, how="left")
    output["rmse_skill_vs_raw"] = np.where(
        output.raw_rmse > 0, 1.0 - output.rmse / output.raw_rmse, np.nan
    )
    return output


def _aggregate_events(frame: pd.DataFrame, latest: pd.Timestamp, source_kind: str) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame()
    records: list[dict] = []
    for window_days in (30, 90, 365):
        selected = frame.loc[frame.issue_time > latest - pd.Timedelta(days=window_days)]
        keys = ["grouping", "group_value", "method", "threshold_kg_m2_per_6h"]
        for identity, part in selected.groupby(keys, dropna=False, sort=True):
            n = int(part.n.sum())
            hits = int(part.hits.sum()); misses = int(part.misses.sum())
            false_alarms = int(part.false_alarms.sum()); correct_negatives = int(part.correct_negatives.sum())
            denominator = hits + misses + false_alarms
            random_hits = (hits + misses) * (hits + false_alarms) / n if n else np.nan
            record = {
                "source_kind": source_kind,
                "window_days": window_days,
                "grouping": identity[0],
                "group_value": identity[1],
                "method": identity[2],
                "threshold_kg_m2_per_6h": identity[3],
                "issue_runs": int(part.issue_time.nunique()),
                "n": n,
                "hits": hits,
                "misses": misses,
                "false_alarms": false_alarms,
                "correct_negatives": correct_negatives,
                "pod": hits / (hits + misses) if hits + misses else np.nan,
                "far": false_alarms / (hits + false_alarms) if hits + false_alarms else np.nan,
                "csi": hits / denominator if denominator else np.nan,
                "ets": (
                    (hits - random_hits) / (denominator - random_hits)
                    if denominator and denominator != random_hits else np.nan
                ),
            }
            if "brier_score" in part:
                record["brier_score"] = float((part.brier_score * part.n).sum() / n) if n else np.nan
            records.append(record)
    return pd.DataFrame.from_records(records)


def _continuous_drift(frame: pd.DataFrame, latest: pd.Timestamp) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame()
    frame = frame.loc[(frame.status == "EVALUATED") & (frame.n > 0)].copy()
    if frame.empty:
        return pd.DataFrame()
    records: list[dict] = []
    current = frame.loc[frame.issue_time > latest - pd.Timedelta(days=30)]
    previous = frame.loc[
        (frame.issue_time <= latest - pd.Timedelta(days=30))
        & (frame.issue_time > latest - pd.Timedelta(days=60))
    ]
    keys = ["target", "method", "grouping", "group_value"]
    all_keys = set(map(tuple, current[keys].drop_duplicates().to_numpy())) | set(
        map(tuple, previous[keys].drop_duplicates().to_numpy())
    )
    for identity in sorted(all_keys, key=lambda value: tuple(str(item) for item in value)):
        now_part = current
        old_part = previous
        for column, value in zip(keys, identity, strict=True):
            now_part = now_part.loc[now_part[column] == value]
            old_part = old_part.loc[old_part[column] == value]
        def rmse(part: pd.DataFrame) -> float:
            return float(np.sqrt((np.square(part.rmse) * part.n).sum() / part.n.sum()))
        if now_part.empty or old_part.empty:
            records.append(dict(zip(keys, identity, strict=True)) | {
                "current_issue_runs": int(now_part.issue_time.nunique()),
                "previous_issue_runs": int(old_part.issue_time.nunique()),
                "current_rmse": np.nan,
                "previous_rmse": np.nan,
                "rmse_drift_percent": np.nan,
                "status": "NOT_EVALUATED_INSUFFICIENT_TWO_WINDOWS",
            })
            continue
        current_rmse = rmse(now_part); previous_rmse = rmse(old_part)
        records.append(dict(zip(keys, identity, strict=True)) | {
            "current_issue_runs": int(now_part.issue_time.nunique()),
            "previous_issue_runs": int(old_part.issue_time.nunique()),
            "current_rmse": current_rmse,
            "previous_rmse": previous_rmse,
            "rmse_drift_percent": (current_rmse / previous_rmse - 1.0) * 100.0 if previous_rmse else np.nan,
            "status": "DESCRIPTIVE_PAIRED_COHORT_MONITORING",
        })
    return pd.DataFrame.from_records(records)


def persist_monitoring_snapshot(*, now: datetime, store: ObjectStore, settings) -> dict:
    with SessionLocal() as session:
        labels = _completed_labels(session)
        identity = sha256("|".join(item.mlops_run_id for item in labels).encode()).hexdigest()
        key = f"monitoring:{identity[:24]}"
        existing = session.scalar(
            select(WeatherMLOpsRun).where(
                WeatherMLOpsRun.task_type == "skill_monitoring", WeatherMLOpsRun.cohort_key == key
            )
        )
        if existing:
            return existing.output_manifest
    continuous_parts: list[pd.DataFrame] = []
    amount_event_parts: list[pd.DataFrame] = []
    direct_event_parts: list[pd.DataFrame] = []
    for label in labels:
        issue = pd.Timestamp(label.output_manifest["issue_time"])
        for filename in (
            "OPEN_DATA_MOS_VS_ERA5_metrics_by_target.csv",
            "OPEN_DATA_MOS_VS_ERA5_metrics_by_lead.csv",
        ):
            part = _artifact_csv(store, label, filename)
            if not part.empty:
                part["issue_time"] = issue
                part["season"] = _season(issue.month)
                continuous_parts.append(part)
        amount = _artifact_csv(store, label, "OPEN_DATA_MOS_VS_ERA5_precipitation_metrics.csv")
        if not amount.empty:
            amount = amount.loc[amount.record_type == "event_metric"].copy()
            amount["issue_time"] = issue
            amount_event_parts.append(amount)
        direct = _artifact_csv(store, label, "OPEN_DATA_MOS_VS_ERA5_direct_event_head_metrics.csv")
        if not direct.empty:
            direct["issue_time"] = issue
            direct_event_parts.append(direct)
    continuous = pd.concat(continuous_parts, ignore_index=True) if continuous_parts else pd.DataFrame()
    latest = continuous.issue_time.max() if not continuous.empty else pd.Timestamp(now)
    outputs = {
        "continuous_skill_by_window_lead_season.csv": _aggregate_continuous(continuous, latest),
        "continuous_rmse_drift.csv": _continuous_drift(continuous, latest),
        "rain_amount_event_skill.csv": _aggregate_events(
            pd.concat(amount_event_parts, ignore_index=True) if amount_event_parts else pd.DataFrame(), latest, "amount_threshold"
        ),
        "rain_direct_head_skill.csv": _aggregate_events(
            pd.concat(direct_event_parts, ignore_index=True) if direct_event_parts else pd.DataFrame(), latest, "direct_occurrence_head"
        ),
    }
    prefix = f"{settings.weather_mlops_evaluation_prefix.rstrip('/')}/monitoring/{identity[:16]}"
    objects: dict[str, dict] = {}
    for filename, frame in outputs.items():
        body = frame.to_csv(index=False).encode("utf-8")
        object_path = f"{prefix}/{filename}"
        store.put_immutable_bytes(object_path, body, "text/csv")
        objects[filename] = {"object_path": object_path, "sha256": sha256(body).hexdigest(), "rows": len(frame)}
    manifest = {
        "schema_version": 1,
        "as_of": _utc(now).isoformat(),
        "label_complete_runs": len(labels),
        "objects": objects,
        "metrics": ["MAE", "RMSE", "Bias", "RMSE_skill", "Brier", "CSI", "ETS"],
        "grouping": ["lead_time", "season", "rolling_30_90_365_day_windows"],
        "warning": "Monitoring is descriptive until issue/event gates in weather_mlops_policy.yaml are met.",
    }
    with SessionLocal() as session:
        session.add(
            WeatherMLOpsRun(
                task_type="skill_monitoring",
                cohort_key=key,
                scheduled_for=now,
                source_product="ERA5T-labelled ECMWF Open Data",
                status="completed",
                attempt_count=1,
                input_manifest={"label_run_ids": [item.mlops_run_id for item in labels]},
                output_manifest=manifest,
                started_at=now,
                completed_at=now,
            )
        )
        session.commit()
    return manifest


def persist_eligibility_snapshot(*, now: datetime, policy: dict, store: ObjectStore, settings) -> dict:
    with SessionLocal() as session:
        labels = _completed_labels(session)
        issue_times = [datetime.fromisoformat(item.output_manifest["issue_time"]) for item in labels]
        readiness = training_readiness(issue_times, policy)
        event_counts = {
            str(threshold): sum(
                int(item.output_manifest.get("observed_rain_event_counts", {}).get(str(threshold), 0))
                for item in labels
            )
            for threshold in RAIN_THRESHOLDS
        }
        snapshot = {
            "schema_version": 1,
            "as_of": _utc(now).isoformat(),
            "readiness": asdict(readiness),
            "observed_rain_event_counts": event_counts,
            "scientific_guard": (
                "Eligibility permits a controlled experiment only; it does not prove skill, start training, "
                "or approve promotion. Rain event thresholds are meteorological evaluation thresholds."
            ),
        }
        identity = sha256(
            json.dumps({"issues": sorted(value.isoformat() for value in issue_times), "readiness": asdict(readiness)}, sort_keys=True).encode()
        ).hexdigest()
        key = f"eligibility:{identity[:24]}"
        existing = session.scalar(
            select(WeatherMLOpsRun).where(
                WeatherMLOpsRun.task_type == "training_eligibility", WeatherMLOpsRun.cohort_key == key
            )
        )
        if existing:
            return existing.output_manifest
        body = json.dumps(snapshot, sort_keys=True, indent=2).encode("utf-8")
        object_path = f"{settings.weather_mlops_evaluation_prefix.rstrip('/')}/eligibility/{identity[:16]}.json"
        store.put_immutable_bytes(object_path, body, "application/json")
        snapshot["object_path"] = object_path
        snapshot["sha256"] = sha256(body).hexdigest()
        session.add(
            WeatherMLOpsRun(
                task_type="training_eligibility",
                cohort_key=key,
                scheduled_for=now,
                source_product="ERA5T-labelled ECMWF Open Data",
                status="completed",
                attempt_count=1,
                input_manifest={"label_run_ids": [item.mlops_run_id for item in labels]},
                output_manifest=snapshot,
                started_at=now,
                completed_at=now,
            )
        )
        session.commit()
        return snapshot


def _status(now: datetime, policy: dict) -> dict:
    with SessionLocal() as session:
        labels = _completed_labels(session)
        all_jobs = session.scalars(select(WeatherMLOpsRun)).all()
    readiness = training_readiness(
        [datetime.fromisoformat(item.output_manifest["issue_time"]) for item in labels], policy
    )
    counts: dict[str, int] = {}
    for item in all_jobs:
        counts[f"{item.task_type}:{item.status}"] = counts.get(f"{item.task_type}:{item.status}", 0) + 1
    return {"as_of": _utc(now).isoformat(), "jobs": counts, "readiness": asdict(readiness)}


def cycle(now: datetime | None = None) -> dict:
    settings = get_settings()
    now = _utc(now or datetime.now(UTC))
    policy = _policy(Path(settings.weather_mlops_policy_path))
    if not settings.weather_mlops_enabled:
        return {"status": "disabled", "reason": "WEATHER_MLOPS_ENABLED=false", **_status(now, policy)}
    with _mlops_lease() as acquired:
        if not acquired:
            return {"status": "standby", "reason": "mlops_lease_held"}
        with SessionLocal() as session:
            candidates = _label_candidates(session, now, policy, settings)
        store = ObjectStore()
        labels = [label_one_run(run, now=now, policy=policy, settings=settings, store=store) for run in candidates]
        monitoring = persist_monitoring_snapshot(now=now, store=store, settings=settings)
        eligibility = persist_eligibility_snapshot(now=now, policy=policy, store=store, settings=settings)
        return {"status": "completed", "label_jobs": labels, "monitoring": monitoring, "eligibility": eligibility}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("cycle")
    commands.add_parser("status")
    commands.add_parser("scheduler")
    args = parser.parse_args()
    settings = get_settings()
    policy = _policy(Path(settings.weather_mlops_policy_path))
    if args.command == "status":
        print(json.dumps(_status(datetime.now(UTC), policy), sort_keys=True))
        return
    if args.command == "cycle":
        print(json.dumps(cycle(), sort_keys=True))
        return
    from pipelines.monitoring import worker_pulse
    with worker_pulse("weather-mlops") as pulse:
        while True:
            pulse.update("processing", "reference_update")
            try:
                print(json.dumps(cycle(), sort_keys=True), flush=True)
            except Exception as error:
                print(json.dumps({"status": "not_completed", "error": f"{type(error).__name__}: {error}"}), flush=True)
            pulse.update("waiting")
            time.sleep(settings.weather_mlops_poll_seconds)


if __name__ == "__main__":
    main()

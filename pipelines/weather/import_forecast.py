from __future__ import annotations

import argparse
import io
import json
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any

import pandas as pd
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import ForecastImportJob, ForecastRun, ForecastValue, WeatherGrid
from app.services.object_store import ObjectStore
from pipelines.weather.contracts import accumulated_targets, expected_target_units, non_negative_targets, weather_contract
from pipelines.weather.ecmwf_grib import GribAdapterError, grib_to_model_rows
from pipelines.weather.model_release import validate_weather_model_release


class ForecastInputError(ValueError):
    pass


SOURCE_PROVENANCE_COLUMNS = (
    "source_physical_constraint_applied",
    "source_physical_constraint_reason",
    "source_deaccumulated_raw_value",
    "source_processed_value",
    "source_accumulation_qc",
    "source_packing_error_bound",
    "source_cumulative_current_value",
    "source_cumulative_previous_value",
    "source_packing_error_current",
    "source_packing_error_previous",
    "source_packing_type_current",
    "source_packing_type_previous",
    "source_bits_per_value_current",
    "source_bits_per_value_previous",
)


def _nullable_json_value(value: Any) -> Any | None:
    """Convert pandas/NumPy missing scalars to JSON-safe ``None``."""

    if value is None or pd.isna(value):
        return None
    return value.item() if hasattr(value, "item") else value


def apply_source_physical_constraints(data: pd.DataFrame, targets: set[str]) -> pd.DataFrame:
    """Reject non-GRIB negative source values rather than guessing a clamp.

    GRIB adapter output has already classified a derived accumulation from the
    pair of packing errors and supplied both raw and processed values.  A
    tabular upload has no equivalent evidence, so a negative `tp`/`ssr` is an
    invalid source, not automatically "packing noise".  This prevents a
    non-GRIB path from silently bypassing the precision-aware QC.
    """

    required = {"target", "tigge_value"}
    missing = required - set(data.columns)
    if missing:
        raise ForecastInputError(f"Cannot constrain source values; missing columns: {sorted(missing)}")
    constrained = data.copy()
    constrained["tigge_value"] = pd.to_numeric(constrained["tigge_value"], errors="raise")
    if not np.isfinite(constrained["tigge_value"].to_numpy(dtype=float)).all():
        raise ForecastInputError("Source forecast values cannot be missing or non-finite.")
    mask = constrained["target"].astype(str).isin(targets) & (constrained["tigge_value"] < 0.0)
    if mask.any():
        raise ForecastInputError(
            "Non-negative accumulated source contains a negative value without a completed GRIB packing-QC result."
        )
    defaults: dict[str, object] = {
        "source_physical_constraint_applied": False,
        "source_physical_constraint_reason": None,
        "source_deaccumulated_raw_value": constrained["tigge_value"],
        "source_processed_value": constrained["tigge_value"],
        "source_accumulation_qc": "external_tabular_no_grib_packing_metadata",
        "source_packing_error_bound": None,
        "source_cumulative_current_value": None,
        "source_cumulative_previous_value": None,
        "source_packing_error_current": None,
        "source_packing_error_previous": None,
        "source_packing_type_current": None,
        "source_packing_type_previous": None,
        "source_bits_per_value_current": None,
        "source_bits_per_value_previous": None,
    }
    for column, value in defaults.items():
        if column not in constrained:
            constrained[column] = value
    return constrained


def attach_source_provenance(predictions: pd.DataFrame, source: pd.DataFrame) -> pd.DataFrame:
    """Restore parser QC columns intentionally excluded from model output.

    The trusted model returns only inference fields. Packing/interval evidence
    belongs to the source parser, so it must be joined back positionally after
    prediction instead of expecting the model artifact to copy non-features.
    """

    if len(predictions) != len(source):
        raise ForecastInputError("Prediction row count differs from the normalized source row count.")
    missing = [column for column in SOURCE_PROVENANCE_COLUMNS if column not in source.columns]
    if missing:
        raise ForecastInputError(f"Normalized source rows lack QC provenance columns: {missing}")
    result = predictions.copy()
    for column in SOURCE_PROVENANCE_COLUMNS:
        result[column] = source[column].to_numpy(copy=True)
    return result


def validate_interval_contract(data: pd.DataFrame, accumulated: set[str], interval_hours: int) -> None:
    """Reject uploads whose stored time semantics differ from the contract."""

    duration = data["interval_end"] - data["interval_start"]
    accumulated_rows = data["target"].astype(str).isin(accumulated)
    instant_rows = ~accumulated_rows
    expected_duration = pd.Timedelta(hours=interval_hours)
    if (
        (data.loc[accumulated_rows, "interval_end"] != data.loc[accumulated_rows, "valid_time"]).any()
        or (duration.loc[accumulated_rows] != expected_duration).any()
    ):
        raise ForecastInputError(
            f"Accumulated targets must end at valid_time and cover exactly {interval_hours} hours."
        )
    if (
        (data.loc[instant_rows, "interval_start"] != data.loc[instant_rows, "valid_time"]).any()
        or (data.loc[instant_rows, "interval_end"] != data.loc[instant_rows, "valid_time"]).any()
    ):
        raise ForecastInputError("Instantaneous targets must have interval_start = interval_end = valid_time.")


def apply_physical_constraints(data: pd.DataFrame, targets: set[str]) -> pd.DataFrame:
    """Constrain only contract-declared quantities and retain audit evidence."""

    required = {"target", "tigge_value", "predicted_error", "corrected_value"}
    missing = required - set(data.columns)
    if missing:
        raise ForecastInputError(f"Cannot apply physical constraints; missing columns: {sorted(missing)}")
    constrained = data.copy()
    constrained["unguarded_corrected_value"] = pd.to_numeric(constrained["corrected_value"], errors="raise")
    constrained["physical_constraint_applied"] = False
    constrained["physical_constraint_reason"] = None
    constrained["final_value_state"] = "model_output"
    mask = constrained["target"].astype(str).isin(targets) & (constrained["unguarded_corrected_value"] < 0)
    constrained.loc[mask, "corrected_value"] = 0.0
    constrained.loc[mask, "physical_constraint_applied"] = True
    constrained.loc[mask, "physical_constraint_reason"] = "non_negative_accumulation_clipped_to_zero"
    constrained.loc[mask, "final_value_state"] = "clipped_to_zero"
    constrained["applied_correction"] = (
        pd.to_numeric(constrained["corrected_value"], errors="raise")
        - pd.to_numeric(constrained["tigge_value"], errors="raise")
    )
    return constrained


def _as_utc(value: Any, label: str) -> datetime:
    parsed = pd.Timestamp(value).to_pydatetime()
    if parsed.tzinfo is None:
        raise ForecastInputError(f"{label} must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _read_tabular(content: bytes, suffix: str) -> pd.DataFrame:
    if suffix == ".csv":
        return pd.read_csv(io.BytesIO(content))
    if suffix == ".parquet":
        return pd.read_parquet(io.BytesIO(content))
    if suffix == ".json":
        payload = json.loads(content.decode("utf-8"))
        if isinstance(payload, dict):
            payload = payload.get("rows", payload.get("records"))
        if not isinstance(payload, list):
            raise ForecastInputError("JSON forecast import must be an array or an object with a rows array.")
        return pd.DataFrame(payload)
    raise ForecastInputError(f"Unsupported tabular extension {suffix}.")


class ForecastImportPipeline:
    """Separate batch process: load model once, correct a whole upload, then upsert it."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.contract = weather_contract(str(self.settings.weather_contract_path))
        # This is deliberately constructed once per pipeline process, never per chat request.
        self.corrector = validate_weather_model_release(self.settings, self.contract)
        self.accumulated = accumulated_targets(self.contract)
        self.non_negative = non_negative_targets(self.contract)
        self.units = expected_target_units(self.contract)

    def prepare_rows(
        self, content: bytes, filename: str, run_time: datetime | None, source: str | None = None
    ) -> pd.DataFrame:
        suffix = Path(filename).suffix.lower()
        if suffix in {".grib", ".grib2", ".grb", ".grb2"}:
            temp_path = self.settings.local_exchange_dir / f"grib-{sha256(content).hexdigest()}{suffix}"
            temp_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path.write_bytes(content)
            try:
                frame = grib_to_model_rows(temp_path, self.contract, source_profile=source)
            finally:
                temp_path.unlink(missing_ok=True)
        else:
            frame = _read_tabular(content, suffix)
        return self._normalise_records(frame, run_time)

    def _normalise_records(self, frame: pd.DataFrame, job_run_time: datetime | None) -> pd.DataFrame:
        if frame.empty:
            raise ForecastInputError("Forecast input has no rows.")
        required = set(self.corrector.spec["input_columns"])
        missing = sorted(required - set(frame.columns))
        if missing:
            raise ForecastInputError(f"Missing model input columns: {missing}")
        data = frame.copy()
        if "run_time" not in data.columns:
            if job_run_time is None:
                raise ForecastInputError("run_time must be supplied in the upload or when the import job is submitted.")
            data["run_time"] = job_run_time.isoformat()
        data["run_time"] = data["run_time"].map(lambda value: _as_utc(value, "run_time"))
        if "valid_time" not in data.columns:
            data["valid_time"] = data.apply(
                lambda row: row["run_time"] + timedelta(hours=int(row["lead_time_hours"])), axis=1
            )
        else:
            data["valid_time"] = data["valid_time"].map(lambda value: _as_utc(value, "valid_time"))
        for target in self.accumulated:
            if (data["target"].astype(str) == target).any() and (
                "interval_start" not in data.columns or "interval_end" not in data.columns
            ):
                raise ForecastInputError(
                    f"{target} is accumulated in the confirmed contract; interval_start and interval_end are required."
                )
        if "interval_start" not in data.columns:
            data["interval_start"] = data["valid_time"]
        else:
            data["interval_start"] = data["interval_start"].map(lambda value: _as_utc(value, "interval_start"))
        if "interval_end" not in data.columns:
            data["interval_end"] = data["valid_time"]
        else:
            data["interval_end"] = data["interval_end"].map(lambda value: _as_utc(value, "interval_end"))
        invalid_interval = data["interval_end"] < data["interval_start"]
        if invalid_interval.any():
            raise ForecastInputError("interval_end cannot be before interval_start.")
        validate_interval_contract(data, self.accumulated, int(self.contract["probe"]["accumulation_interval_hours"]))
        if "unit" not in data.columns:
            data["unit"] = data["target"].map(self.units)
        if data["unit"].isna().any():
            raise ForecastInputError("Each row needs a confirmed unit.")
        for target, expected in self.units.items():
            units = set(data.loc[data["target"].astype(str) == target, "unit"].astype(str))
            if units and units != {expected}:
                raise ForecastInputError(f"{target} units must be {expected} according to the trained data contract, got {sorted(units)}.")
        return apply_source_physical_constraints(data, self.non_negative)

    def run_job(self, session: Session, job_id: str, reclaim_running: bool = False) -> ForecastRun:
        job = session.get(ForecastImportJob, job_id)
        if job is None:
            raise ForecastInputError("Forecast import job not found.")
        if job.status == "running" and not reclaim_running:
            raise ForecastInputError("Forecast import job is already running.")
        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        job.error_message = None
        session.commit()
        try:
            content = ObjectStore().get_bytes(job.object_path)
            data = self.prepare_rows(content, job.filename, job.run_time, source=job.source)
            corrected = apply_physical_constraints(self.corrector.predict(data), self.non_negative)
            corrected = attach_source_provenance(corrected, data)
            corrected = corrected.assign(
                run_time=data["run_time"].values,
                valid_time=data["valid_time"].values,
                unit=data["unit"].astype(str).values,
                interval_start=data["interval_start"].values,
                interval_end=data["interval_end"].values,
            )
            run_times = set(data["run_time"])
            if len(run_times) != 1:
                raise ForecastInputError("An import job must contain exactly one forecast run_time.")
            run_time = next(iter(run_times))
            run = session.scalar(
                select(ForecastRun).where(
                    ForecastRun.run_time == run_time,
                    ForecastRun.source == job.source,
                    ForecastRun.model_version == job.model_version,
                    ForecastRun.processing_version == job.processing_version,
                )
            )
            if run is None:
                run = ForecastRun(
                    run_time=run_time,
                    source=job.source,
                    model_version=job.model_version,
                    processing_version=job.processing_version,
                    status="processing",
                    source_hash=sha256(content).hexdigest(),
                )
                session.add(run)
                session.flush()
            else:
                run.status = "processing"
                run.source_hash = sha256(content).hexdigest()
            grid_cache: dict[tuple[float, float], WeatherGrid] = {}
            for row in corrected.itertuples(index=False):
                coordinate = (float(row.latitude), float(row.longitude))
                grid = grid_cache.get(coordinate)
                if grid is None:
                    grid = session.scalar(
                        select(WeatherGrid).where(
                            WeatherGrid.latitude == coordinate[0], WeatherGrid.longitude == coordinate[1]
                        )
                    )
                    if grid is None:
                        grid = WeatherGrid(latitude=coordinate[0], longitude=coordinate[1], service_metadata={"source": job.source})
                        session.add(grid)
                        session.flush()
                    grid_cache[coordinate] = grid
                identity = {
                    "run_id": run.run_id,
                    "grid_id": grid.grid_id,
                    "valid_time": row.valid_time,
                    "target": str(row.target),
                    "interval_start": row.interval_start,
                    "interval_end": row.interval_end,
                }
                value = session.scalar(select(ForecastValue).filter_by(**identity))
                quality_flags = {
                    "correction_enabled": bool(row.correction_enabled),
                    "source_import_job_id": job.job_id,
                    "interval_explicit": str(row.target) in self.accumulated,
                    "predicted_correction": float(row.predicted_error),
                    "unguarded_corrected_value": float(row.unguarded_corrected_value),
                    "physical_constraint_applied": bool(row.physical_constraint_applied),
                    "physical_constraint_reason": row.physical_constraint_reason,
                    "final_value_state": str(row.final_value_state),
                    "source_physical_constraint_applied": bool(row.source_physical_constraint_applied),
                    "source_physical_constraint_reason": row.source_physical_constraint_reason,
                    "source_deaccumulated_raw_value": float(row.source_deaccumulated_raw_value),
                    "source_processed_value": float(row.source_processed_value),
                    "source_accumulation_qc": str(row.source_accumulation_qc),
                    "source_packing_error_bound": _nullable_json_value(row.source_packing_error_bound),
                    "source_cumulative_current_value": _nullable_json_value(row.source_cumulative_current_value),
                    "source_cumulative_previous_value": _nullable_json_value(row.source_cumulative_previous_value),
                    "source_packing_error_current": _nullable_json_value(row.source_packing_error_current),
                    "source_packing_error_previous": _nullable_json_value(row.source_packing_error_previous),
                    "source_packing_type_current": _nullable_json_value(row.source_packing_type_current),
                    "source_packing_type_previous": _nullable_json_value(row.source_packing_type_previous),
                    "source_bits_per_value_current": _nullable_json_value(row.source_bits_per_value_current),
                    "source_bits_per_value_previous": _nullable_json_value(row.source_bits_per_value_previous),
                }
                # V12 exposes calibrated probabilities for audit, while its
                # signed event route remains RAW.  Persist these fields without
                # allowing them to become an irrigation action signal.
                if hasattr(row, "candidate_version"):
                    quality_flags["candidate_version"] = str(row.candidate_version)
                if hasattr(row, "event_decision_route"):
                    quality_flags["rain_event_decision_route"] = str(row.event_decision_route)
                if hasattr(row, "candidate_probability"):
                    quality_flags["rain_probability_primary"] = _nullable_json_value(row.candidate_probability)
                for threshold_suffix in ("0_1mm", "1mm", "5mm", "10mm"):
                    probability_name = f"candidate_event_probability_{threshold_suffix}"
                    decision_name = f"candidate_event_{threshold_suffix}"
                    if hasattr(row, probability_name):
                        quality_flags[f"rain_probability_{threshold_suffix}"] = _nullable_json_value(
                            getattr(row, probability_name)
                        )
                    if hasattr(row, decision_name):
                        quality_flags[f"rain_event_{threshold_suffix}"] = _nullable_json_value(
                            getattr(row, decision_name)
                        )
                attributes = {
                    **identity,
                    "lead_time_hours": int(row.lead_time_hours),
                    "raw_value": float(row.tigge_value),
                    "corrected_value": float(row.corrected_value),
                    "unit": str(row.unit),
                    "quality_flags": quality_flags,
                }
                if value is None:
                    session.add(ForecastValue(**attributes))
                else:
                    for key, value_to_set in attributes.items():
                        setattr(value, key, value_to_set)
            run.status = "ready"
            run.completed_at = datetime.now(timezone.utc)
            job.status = "completed"
            job.completed_at = datetime.now(timezone.utc)
            session.commit()
            return run
        except Exception as error:
            session.rollback()
            job = session.get(ForecastImportJob, job_id)
            if job:
                job.status = "failed"
                job.error_message = str(error)[:4000]
                job.completed_at = datetime.now(timezone.utc)
                session.commit()
            raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one queued weather forecast import job.")
    parser.add_argument("--job-id", required=True)
    arguments = parser.parse_args()
    pipeline = ForecastImportPipeline()
    with SessionLocal() as session:
        run = pipeline.run_job(session, arguments.job_id)
    print(json.dumps({"run_id": run.run_id, "status": run.status, "run_time": run.run_time.isoformat()}))


if __name__ == "__main__":
    main()

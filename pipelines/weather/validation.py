"""Auditable validation outputs for a persisted Weather MOS forecast run.

This module deliberately reuses the stored operational GRIB object and the
release importer.  It does not download forecasts, retrain a model, or alter
the active release.  Its CSV outputs distinguish verified metadata/runtime
compatibility from the still-unverified statistical compatibility between
Open Data IFS and the historical TIGGE training distribution.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from datetime import timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import ForecastImportJob, ForecastRun, ForecastValue, WeatherGrid
from app.services.object_store import ObjectStore
from pipelines.weather.contracts import feature_keys, weather_contract
from pipelines.weather.import_forecast import ForecastImportPipeline


LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
NEGATIVE_HEADERS = [
    "run_id", "target", "grid_latitude", "grid_longitude", "lead_time_hours",
    "valid_time_utc", "interval_start_utc", "interval_end_utc", "raw_value",
    "predicted_correction", "unguarded_corrected_value", "final_value", "unit",
    "local_interval_start", "local_interval_end", "ssr_period", "negative_stage",
    "physical_constraint_applied", "physical_constraint_reason", "final_value_state", "cause",
]
FEATURE_HEADERS = [
    "position", "feature", "grib_short_name", "level_hpa", "source_grib_unit",
    "canonical_feature_unit", "runtime_non_null", "lead_profile", "grid_profile",
    "metadata_compatibility", "runtime_input_compatibility", "distribution_compatibility",
    "overall_status", "evidence",
]
COMPARISON_HEADERS = [
    "target", "comparison", "dataset", "reference", "n", "mae", "rmse", "rmse_skill_percent",
    "invalid_before_constraint", "invalid_after_constraint", "status", "reason",
]


def _utc(value):
    return value.astimezone(timezone.utc)


def _iso(value) -> str:
    return _utc(value).isoformat().replace("+00:00", "Z")


def _ssr_period(start, end, target: str) -> str:
    if target != "ssr":
        return "not_applicable"
    local_start = _utc(start).astimezone(LOCAL_TZ)
    local_end = _utc(end).astimezone(LOCAL_TZ)
    if local_start.hour >= 18 or local_end.hour <= 6:
        return "night"
    if local_start.hour >= 6 and local_end.hour <= 18:
        return "daylight"
    return "transition"


def _negative_stage(raw: float, unguarded: float) -> str:
    if raw < 0 and unguarded < 0:
        return "raw_input_and_mos_output"
    if raw < 0:
        return "raw_input"
    return "mos_output"


def _cause(raw: float, unguarded: float) -> str:
    if raw < 0 and unguarded < 0:
        return "negative_input_interval_and_additive_mos"
    if raw < 0:
        return "negative_input_interval_before_mos"
    if unguarded < 0:
        return "additive_mos_correction_exceeded_nonnegative_raw_value"
    return "not_negative"


def _feature_units(contract: dict, short_name: str) -> tuple[str, str]:
    expected = str(contract["operational"]["expected_units"][short_name])
    if short_name == "tp":
        return expected, "kg m**-2"
    return expected, expected


def _write_negative_rows(output: Path, run_id: str, rows) -> Counter:
    counts: Counter = Counter()
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=NEGATIVE_HEADERS)
        writer.writeheader()
        for value, grid in rows:
            flags = value.quality_flags or {}
            raw = float(value.raw_value)
            unguarded = float(flags.get("unguarded_corrected_value", value.corrected_value))
            if value.target not in {"tp", "ssr"} or (raw >= 0 and unguarded >= 0):
                continue
            counts[value.target] += 1
            writer.writerow({
                "run_id": run_id,
                "target": value.target,
                "grid_latitude": grid.latitude,
                "grid_longitude": grid.longitude,
                "lead_time_hours": value.lead_time_hours,
                "valid_time_utc": _iso(value.valid_time),
                "interval_start_utc": _iso(value.interval_start),
                "interval_end_utc": _iso(value.interval_end),
                "raw_value": raw,
                "predicted_correction": flags.get("predicted_correction"),
                "unguarded_corrected_value": unguarded,
                "final_value": value.corrected_value,
                "unit": value.unit,
                "local_interval_start": _utc(value.interval_start).astimezone(LOCAL_TZ).isoformat(),
                "local_interval_end": _utc(value.interval_end).astimezone(LOCAL_TZ).isoformat(),
                "ssr_period": _ssr_period(value.interval_start, value.interval_end, value.target),
                "negative_stage": _negative_stage(raw, unguarded),
                "physical_constraint_applied": flags.get("physical_constraint_applied", False),
                "physical_constraint_reason": flags.get("physical_constraint_reason"),
                "final_value_state": flags.get("final_value_state", "legacy_or_unknown"),
                "cause": _cause(raw, unguarded),
            })
    return counts


def _write_feature_compatibility(output: Path, contract: dict, frame) -> None:
    model_spec = json.loads((get_settings().weather_artifact_dir / "model_spec.json").read_text(encoding="utf-8"))
    keys = {feature: (short_name, level) for (short_name, level), feature in feature_keys(contract).items()}
    expected_columns = list(model_spec["feature_columns"])
    lead_config = contract["forecast"]["lead_time_hours"]
    expected_leads = set(range(int(lead_config["start"]), int(lead_config["end"]) + 1, int(lead_config["step"])))
    observed_leads = set(int(value) for value in frame["lead_time_hours"].unique())
    grid_ok = frame["latitude"].between(13.5, 14.75).all() and frame["longitude"].between(108.75, 109.25).all()
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FEATURE_HEADERS)
        writer.writeheader()
        for position, feature in enumerate(expected_columns, start=1):
            short_name, level = keys[feature]
            source_unit, canonical_unit = _feature_units(contract, short_name)
            non_null = feature in frame.columns and bool(frame[feature].notna().all())
            metadata = "PASS"
            runtime = "PASS" if non_null and observed_leads == expected_leads and grid_ok else "FAIL"
            writer.writerow({
                "position": position,
                "feature": feature,
                "grib_short_name": short_name,
                "level_hpa": "" if level is None else level,
                "source_grib_unit": source_unit,
                "canonical_feature_unit": canonical_unit,
                "runtime_non_null": non_null,
                "lead_profile": "PASS" if observed_leads == expected_leads else "FAIL",
                "grid_profile": "PASS" if grid_ok else "FAIL",
                "metadata_compatibility": metadata,
                "runtime_input_compatibility": runtime,
                "distribution_compatibility": "UNKNOWN",
                "overall_status": "UNKNOWN",
                "evidence": "Stored Open Data GRIB re-parsed by the release adapter; historical TIGGE paired distribution is not retained locally.",
            })


def _historical_metrics() -> dict[str, tuple[str, str, str, str]]:
    text = (get_settings().weather_artifact_dir / "experiment_report.md").read_text(encoding="utf-8")
    expression = re.compile(
        r"^- (?P<target>[^:]+): n=(?P<n>[\d,]+), MAE=(?P<mae>[^,]+), RMSE=(?P<rmse>[^,]+), RMSE skill=(?P<skill>[^%]+)%",
        re.MULTILINE,
    )
    return {
        match.group("target"): (match.group("n").replace(",", ""), match.group("mae"), match.group("rmse"), match.group("skill"))
        for match in expression.finditer(text)
    }


def _write_model_comparison(output: Path, rows) -> None:
    metrics = _historical_metrics()
    before = Counter()
    after = Counter()
    for value, _ in rows:
        flags = value.quality_flags or {}
        unguarded = float(flags.get("unguarded_corrected_value", value.corrected_value))
        if value.target in {"tp", "ssr"}:
            before[value.target] += unguarded < 0
            after[value.target] += float(value.corrected_value) < 0
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COMPARISON_HEADERS)
        writer.writeheader()
        for target in ("10u", "10v", "2d", "2t", "ssr", "str", "tp"):
            n, mae, rmse, skill = metrics[target]
            writer.writerow({
                "target": target, "comparison": "MOS_current_historical", "dataset": "historical chronological test",
                "reference": "ERA5", "n": n, "mae": mae, "rmse": rmse, "rmse_skill_percent": skill,
                "invalid_before_constraint": "", "invalid_after_constraint": "", "status": "REPORTED_NOT_REPRODUCED",
                "reason": "Artifact experiment report; raw paired test data are not present in this repository.",
            })
            for comparison in ("raw_operational_open_data", "constrained_operational_open_data", "candidate_model"):
                writer.writerow({
                    "target": target, "comparison": comparison, "dataset": "2026-11-02 persisted Open Data run",
                    "reference": "no aligned independent verification", "n": "", "mae": "", "rmse": "", "rmse_skill_percent": "",
                    "invalid_before_constraint": before[target] if target in before else "",
                    "invalid_after_constraint": after[target] if target in after else "",
                    "status": "NOT_EVALUATED" if comparison != "constrained_operational_open_data" else "PHYSICAL_VALIDITY_ONLY",
                    "reason": "No contemporaneous, aligned ERA5 or station reference is available locally; no candidate was trained.",
                })


def write_validation_outputs(run_id: str, output_dir: Path) -> dict[str, object]:
    """Re-parse stored input and emit CSV audit outputs without changing data."""

    output_dir.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    contract = weather_contract(str(settings.weather_contract_path))
    with SessionLocal() as session:
        run = session.get(ForecastRun, run_id)
        if run is None:
            raise ValueError(f"Forecast run does not exist: {run_id}")
        job = session.scalar(
            select(ForecastImportJob)
            .where(
                ForecastImportJob.source == run.source,
                ForecastImportJob.model_version == run.model_version,
                ForecastImportJob.processing_version == run.processing_version,
                ForecastImportJob.run_time == run.run_time,
            )
            .order_by(ForecastImportJob.completed_at.desc())
        )
        if job is None:
            raise ValueError("No persisted import job matches the forecast run.")
        values = session.execute(
            select(ForecastValue, WeatherGrid)
            .join(WeatherGrid, ForecastValue.grid_id == WeatherGrid.grid_id)
            .where(ForecastValue.run_id == run_id)
            .order_by(ForecastValue.target, ForecastValue.valid_time, WeatherGrid.latitude, WeatherGrid.longitude)
        ).all()
        content = ObjectStore().get_bytes(job.object_path)
        frame = ForecastImportPipeline().prepare_rows(content, job.filename, job.run_time, source=job.source)
        negative_counts = _write_negative_rows(output_dir / "negative_outputs.csv", run_id, values)
        _write_feature_compatibility(output_dir / "feature_compatibility.csv", contract, frame)
        _write_model_comparison(output_dir / "model_comparison.csv", values)
        return {
            "run_id": run_id,
            "source_import_job_id": job.job_id,
            "source_object_path": job.object_path,
            "stored_value_count": len(values),
            "reparsed_model_row_count": len(frame),
            "negative_rows": dict(negative_counts),
            "final_negative_count": sum(
                1 for value, _ in values if value.target in {"tp", "ssr"} and float(value.corrected_value) < 0
            ),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Write read-only MOS validation CSVs for a persisted run.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    arguments = parser.parse_args()
    print(json.dumps(write_validation_outputs(arguments.run_id, arguments.output_dir), sort_keys=True))


if __name__ == "__main__":
    main()

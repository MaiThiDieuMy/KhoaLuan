"""Read-only RAW/active-MOS/candidate-MOS shadow comparison.

The command consumes a previously parsed forecast Parquet/CSV or a local GRIB,
runs both model adapters in memory, and writes only local comparison artifacts.
It never inserts a forecast, changes a release, downloads Open Data, or treats
candidate-vs-active disagreement as forecast accuracy without a reference.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.core.config import get_settings
from artifacts.weather.inference import WeatherCorrector
from pipelines.weather.candidate_inference import CandidateWeatherCorrector
from pipelines.weather.contracts import weather_contract
from pipelines.weather.ecmwf_grib import grib_to_model_rows


IDENTITY = ["run_time_utc", "valid_time_utc", "lead_time_hours", "latitude", "longitude", "target"]


def _context_grid_contract(
    frame: pd.DataFrame,
    candidate: CandidateWeatherCorrector,
    contract: dict[str, Any],
) -> dict[str, Any]:
    """Fail closed when V14 spatial context is computed on a partial domain."""

    if candidate.occurrence_columns == candidate.columns:
        return {"required": False, "status": "NOT_REQUIRED"}
    north, west, south, east = map(float, contract["study_area"]["bounding_box"])
    latitude_step = float(contract["grid"]["latitude_degrees"])
    longitude_step = float(contract["grid"]["longitude_degrees"])
    latitudes = np.round(
        np.arange(south, north + latitude_step / 2.0, latitude_step), 6
    )
    longitudes = np.round(
        np.arange(west, east + longitude_step / 2.0, longitude_step), 6
    )
    expected = {(float(lat), float(lon)) for lat in latitudes for lon in longitudes}
    rain = frame.loc[frame["target"].astype(str).eq("tp")].copy()
    if rain.empty:
        raise ValueError("Context-aware candidate input has no precipitation rows.")
    observed = {
        (float(lat), float(lon))
        for lat, lon in zip(rain["latitude"], rain["longitude"], strict=True)
    }
    if observed != expected:
        raise ValueError(
            "Context-aware candidate requires the complete operational grid; "
            f"expected={len(expected)} observed={len(observed)}"
        )
    incomplete: list[dict[str, Any]] = []
    for (issue, lead), group in rain.groupby(
        ["run_time_utc", "lead_time_hours"], sort=False, observed=True
    ):
        coordinates = {
            (float(lat), float(lon))
            for lat, lon in zip(group["latitude"], group["longitude"], strict=True)
        }
        if coordinates != expected:
            incomplete.append({
                "run_time_utc": pd.Timestamp(issue).isoformat(),
                "lead_time_hours": int(lead),
                "coordinate_count": len(coordinates),
            })
    if incomplete:
        raise ValueError(
            "Context-aware candidate has incomplete issue/lead grids: "
            f"{incomplete[:5]}"
        )
    return {
        "required": True,
        "status": "PASS",
        "coordinate_count": len(expected),
        "issue_lead_groups": int(rain.groupby(["run_time_utc", "lead_time_hours"]).ngroups),
        "occurrence_feature_count": len(candidate.occurrence_columns),
    }


def _read_input(path: Path, contract: dict[str, Any]) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        frame = pd.read_parquet(path)
    elif suffix == ".csv":
        frame = pd.read_csv(path)
    elif suffix in {".grib", ".grib2", ".grb", ".grb2"}:
        frame = grib_to_model_rows(path, contract, source_profile="ecmwf_open_data_ifs_control")
    else:
        raise ValueError(f"Unsupported shadow input: {path}")
    frame = frame.copy()
    if "run_time_utc" not in frame and "run_time" in frame:
        frame["run_time_utc"] = frame["run_time"]
    if "valid_time_utc" not in frame and "valid_time" in frame:
        frame["valid_time_utc"] = frame["valid_time"]
    missing = sorted(set(IDENTITY + ["tigge_value"]) - set(frame.columns))
    if missing:
        raise ValueError(f"Shadow input lacks identity/value columns: {missing}")
    frame["run_time_utc"] = pd.to_datetime(frame["run_time_utc"], utc=True)
    frame["valid_time_utc"] = pd.to_datetime(frame["valid_time_utc"], utc=True)
    frame = frame.sort_values(IDENTITY, kind="stable").reset_index(drop=True)
    if frame.duplicated(IDENTITY).any():
        raise ValueError("Shadow input contains duplicate forecast identities.")
    return frame


def compare_shadow(
    frame: pd.DataFrame,
    active: Any,
    candidate: CandidateWeatherCorrector,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    active_output = active.predict(frame).reset_index(drop=True)
    candidate_output = candidate.predict(frame).reset_index(drop=True)
    if len(active_output) != len(frame) or len(candidate_output) != len(frame):
        raise ValueError("A model adapter changed the number of shadow rows.")
    optional_identity = [name for name in ("run_id", "interval_start", "interval_end", "unit") if name in frame]
    output = frame[IDENTITY + ["tigge_value", *optional_identity]].copy()
    output["active_mos_value"] = active_output["corrected_value"].to_numpy(float)
    output["candidate_mos_value"] = candidate_output["corrected_value"].to_numpy(float)
    output["active_correction"] = output["active_mos_value"] - output["tigge_value"]
    output["candidate_correction"] = output["candidate_mos_value"] - output["tigge_value"]
    output["candidate_minus_active"] = output["candidate_mos_value"] - output["active_mos_value"]
    output["candidate_version"] = candidate_output["candidate_version"].to_numpy()
    output["candidate_event_decision_route"] = candidate_output["event_decision_route"].to_numpy()
    if "candidate_version" in active_output:
        output["active_version"] = active_output["candidate_version"].to_numpy()
    if "event_decision_route" in active_output:
        output["active_event_decision_route"] = active_output["event_decision_route"].to_numpy()
    for column in active_output.columns:
        if column.startswith("candidate_event_") or column == "candidate_probability":
            output[column.replace("candidate_", "active_", 1)] = active_output[column].to_numpy()
    for column in candidate_output.columns:
        if column.startswith("candidate_event_") or column == "candidate_probability":
            output[column] = candidate_output[column].to_numpy()
    if "era5_value" in frame:
        output["reference_value"] = pd.to_numeric(frame["era5_value"], errors="coerce")

    records: list[dict[str, Any]] = []
    for target, group in output.groupby("target", observed=True):
        row: dict[str, Any] = {
            "target": target,
            "n": int(len(group)),
            "issue_runs": int(group["run_time_utc"].nunique()),
            "min_lead_hours": int(group["lead_time_hours"].min()),
            "max_lead_hours": int(group["lead_time_hours"].max()),
            "mean_abs_candidate_minus_active": float(group["candidate_minus_active"].abs().mean()),
            "candidate_minus_active_bias": float(group["candidate_minus_active"].mean()),
            "reference_status": "NOT_PROVIDED_DISAGREEMENT_ONLY",
        }
        if "reference_value" in group and group["reference_value"].notna().all():
            reference = group["reference_value"].to_numpy(float)
            raw_error = group["tigge_value"].to_numpy(float) - reference
            active_error = group["active_mos_value"].to_numpy(float) - reference
            candidate_error = group["candidate_mos_value"].to_numpy(float) - reference
            raw_rmse = float(np.sqrt(np.mean(np.square(raw_error))))
            active_rmse = float(np.sqrt(np.mean(np.square(active_error))))
            candidate_rmse = float(np.sqrt(np.mean(np.square(candidate_error))))
            row.update({
                "reference_status": "EVALUATED",
                "raw_rmse": raw_rmse,
                "active_rmse": active_rmse,
                "candidate_rmse": candidate_rmse,
                "candidate_rmse_skill_vs_raw": 1.0 - candidate_rmse / raw_rmse if raw_rmse else np.nan,
                "candidate_rmse_skill_vs_active": 1.0 - candidate_rmse / active_rmse if active_rmse else np.nan,
            })
        records.append(row)
    return output, pd.DataFrame(records)


def _evaluator_export(predictions: pd.DataFrame) -> pd.DataFrame:
    """Map a shadow result to the existing ERA5 evaluator's forecast contract."""

    result = pd.DataFrame({
        "run_id": (
            predictions["run_id"].astype(str)
            if "run_id" in predictions
            else predictions["run_time_utc"].dt.strftime("shadow-%Y%m%dT%H%MZ")
        ),
        "run_time": predictions["run_time_utc"],
        "latitude": predictions["latitude"],
        "longitude": predictions["longitude"],
        "target": predictions["target"],
        "lead_time_hours": predictions["lead_time_hours"],
        "valid_time": predictions["valid_time_utc"],
        "raw_value": predictions["tigge_value"],
        "corrected_value": predictions["candidate_mos_value"],
    })
    if "interval_start" in predictions and "interval_end" in predictions:
        result["interval_start"] = pd.to_datetime(predictions["interval_start"], utc=True)
        result["interval_end"] = pd.to_datetime(predictions["interval_end"], utc=True)
    else:
        accumulated = predictions["target"].isin({"tp", "ssr", "str"})
        result["interval_end"] = predictions["valid_time_utc"]
        result["interval_start"] = predictions["valid_time_utc"]
        result.loc[accumulated, "interval_start"] = (
            predictions.loc[accumulated, "valid_time_utc"] - pd.Timedelta(hours=6)
        )
    result["quality_flags"] = [
        json.dumps({
            "shadow_candidate": True,
            "candidate_version": version,
            "event_decision_route": route,
            "unguarded_corrected_value": float(value),
            "production_release_changed": False,
        }, separators=(",", ":"))
        for version, route, value in zip(
            predictions["candidate_version"], predictions["candidate_event_decision_route"],
            predictions["candidate_mos_value"], strict=True,
        )
    ]
    # Preserve direct occurrence heads for reference-backed event evaluation.
    # These are deliberately separate from thresholds applied to the corrected
    # amount: V14 can improve occurrence decisions without changing the amount
    # regression in the same way (and vice versa).
    event_columns = [
        column for column in predictions.columns
        if column.startswith(("active_event_", "candidate_event_"))
        or column in {"active_probability", "candidate_probability"}
    ]
    for column in event_columns:
        result[column] = predictions[column].to_numpy()
    return result


def run_shadow(input_path: Path, candidate_dir: Path, output_dir: Path, active_dir: Path) -> dict[str, Any]:
    settings = get_settings()
    contract = weather_contract(str(settings.weather_contract_path))
    frame = _read_input(input_path, contract)
    if (active_dir / "candidate_spec.json").is_file():
        active = CandidateWeatherCorrector(active_dir)
        active_adapter = "seven_target_candidate"
    else:
        active = WeatherCorrector(active_dir)
        active_adapter = "legacy_additive_mos"
    candidate = CandidateWeatherCorrector(candidate_dir)
    context_grid = _context_grid_contract(frame, candidate, contract)
    predictions, summary = compare_shadow(frame, active, candidate)
    output_dir.mkdir(parents=True, exist_ok=True)
    predictions_path = output_dir / "shadow_predictions.parquet"
    summary_path = output_dir / "shadow_summary.csv"
    evaluator_path = output_dir / "candidate_evaluator_forecasts.csv"
    predictions.to_parquet(predictions_path, index=False)
    summary.to_csv(summary_path, index=False)
    _evaluator_export(predictions).to_csv(evaluator_path, index=False)
    manifest = {
        "status": "SHADOW_COMPLETE_NO_RUNTIME_CHANGE",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "input": str(input_path),
        "candidate_artifact": str(candidate_dir),
        "active_artifact": str(active_dir),
        "active_adapter": active_adapter,
        "rows": int(len(predictions)),
        "issue_runs": int(predictions["run_time_utc"].nunique()),
        "targets": sorted(predictions["target"].unique().tolist()),
        "reference_status": sorted(summary["reference_status"].unique().tolist()),
        "rain_context_grid": context_grid,
        "outputs": {
            "predictions": str(predictions_path),
            "summary": str(summary_path),
            "era5_evaluator_forecasts": str(evaluator_path),
        },
        "production_release_changed": False,
    }
    (output_dir / "shadow_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Parsed Parquet/CSV or local Open Data GRIB.")
    parser.add_argument("--candidate-dir", type=Path, required=True)
    parser.add_argument("--active-dir", type=Path, default=Path("artifacts/weather"))
    parser.add_argument("--output-dir", type=Path, required=True)
    arguments = parser.parse_args()
    print(json.dumps(
        run_shadow(arguments.input, arguments.candidate_dir, arguments.output_dir, arguments.active_dir),
        indent=2, ensure_ascii=False,
    ))


if __name__ == "__main__":
    main()

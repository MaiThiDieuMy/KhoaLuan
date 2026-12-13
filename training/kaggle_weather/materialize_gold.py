"""Materialize validated TIGGE--ERA5 monthly Gold rows from local raw GRIB.

This is the active replacement for the removed historical experiment scripts.
It is deliberately local-only: no source is downloaded and existing Gold files
are never overwritten. A source directory is not enough to produce Gold. A
month is rejected unless every configured forecast run, valid time, predictor,
target and ERA5 six-hour reference can be proven. Individual forecast/grid
samples with non-packing-negative `tp`/`ssr` are excluded across all seven
targets and counted; they are never repaired or replaced with zero.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
import yaml

# Allow the documented ``python training/kaggle_weather/materialize_gold.py``
# invocation as well as ``python -m``.  The weather contract lives at the
# repository root, not inside this package.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pipelines.weather.contracts import accumulated_targets, feature_keys, non_negative_targets
from pipelines.weather.ecmwf_grib import GribAdapterError, _read_messages, classify_packed_accumulation

try:  # Supports both ``python materialize_gold.py`` and package imports.
    from .features import load_config, validate_frame
except ImportError:  # pragma: no cover
    from features import load_config, validate_frame


TARGETS = ("10u", "10v", "2d", "2t", "ssr", "str", "tp")
INSTANTANEOUS = {"10u", "10v", "2d", "2t"}


def load_contract(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def iter_months(start: date, end: date) -> Iterable[tuple[int, int]]:
    cursor = start.replace(day=1)
    while cursor <= end:
        yield cursor.year, cursor.month
        cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)


def month_end(year: int, month: int) -> date:
    return ((date(year, month, 28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))


def next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def expected_coordinates(contract: dict[str, Any]) -> list[tuple[float, float]]:
    north, west, south, east = [float(value) for value in contract["study_area"]["bounding_box"]]
    step = float(contract["grid"]["latitude_degrees"])
    latitudes = np.arange(north, south - step / 2, -step)
    longitudes = np.arange(west, east + step / 2, step)
    return [(round(float(lat), 6), round(float(lon), 6)) for lat in latitudes for lon in longitudes]


def _paths(root: Path, year: int, month: int) -> list[Path]:
    directory = root / f"year={year:04d}" / f"month={month:02d}"
    return sorted(
        path
        for path in directory.glob("*.grib*")
        if path.is_file() and not path.name.endswith((".part", ".idx"))
    )


def _message_key(message: dict[str, Any]) -> tuple[datetime, str, int | None, int, int]:
    level = message["level"]
    return (message["run_time"], str(message["short_name"]), None if level is None else int(level), int(message["start_lead"]), int(message["end_lead"]))


def _coordinate_values(message: dict[str, Any], coordinates: list[tuple[float, float]]) -> np.ndarray:
    actual = {
        (round(float(lat), 6), round(float(lon), 6)): float(value)
        for lat, lon, value in zip(message["latitude"], message["longitude"], message["value"], strict=True)
    }
    expected = set(coordinates)
    if set(actual) != expected:
        missing = len(expected - set(actual))
        extra = len(set(actual) - expected)
        raise GribAdapterError(
            f"{message['short_name']} {message['run_time'].isoformat()} lead={message['end_lead']} "
            f"does not match configured study grid; missing={missing}, extra={extra}."
        )
    return np.asarray([actual[coordinate] for coordinate in coordinates], dtype=float)


def _messages(
    paths: list[Path], allowed: set[str], coordinates: list[tuple[float, float]], *, source: str
) -> dict[tuple[datetime, str, int | None, int, int], dict[str, Any]]:
    """Read and deduplicate raw messages, rejecting conflicting chunks."""
    if not paths:
        raise FileNotFoundError(f"No {source} GRIB inputs found.")
    expected_coordinates = set(coordinates)

    def point_selector(latitudes: np.ndarray, longitudes: np.ndarray) -> np.ndarray:
        return np.fromiter(
            (
                (round(float(latitude), 6), round(float(longitude), 6)) in expected_coordinates
                for latitude, longitude in zip(latitudes, longitudes, strict=True)
            ),
            dtype=bool,
            count=len(latitudes),
        )

    inventory: dict[tuple[datetime, str, int | None, int, int], dict[str, Any]] = {}
    for path in paths:
        for message in _read_messages(path, point_selector=point_selector):
            if str(message["short_name"]) not in allowed:
                continue
            message = dict(message)
            message["value"] = _coordinate_values(message, coordinates)
            message["latitude"] = np.asarray([item[0] for item in coordinates], dtype=float)
            message["longitude"] = np.asarray([item[1] for item in coordinates], dtype=float)
            key = _message_key(message)
            existing = inventory.get(key)
            if existing is None:
                inventory[key] = message
                continue
            same = (
                existing["units"] == message["units"]
                and existing["step_type"] == message["step_type"]
                and existing["valid_time"] == message["valid_time"]
                and np.array_equal(existing["value"], message["value"])
            )
            if not same:
                raise GribAdapterError(f"Conflicting duplicate {source} GRIB messages for key={key}.")
    if not inventory:
        raise GribAdapterError(f"No required {source} messages found in {len(paths)} GRIB inputs.")
    return inventory


def _required_runs(year: int, month: int) -> list[datetime]:
    start, end = date(year, month, 1), month_end(year, month)
    return [datetime.combine(start + timedelta(days=offset), datetime.min.time(), tzinfo=timezone.utc) for offset in range((end - start).days + 1)]


def _historical_tigge(
    root: Path, year: int, month: int, contract: dict[str, Any], coordinates: list[tuple[float, float]]
) -> dict[tuple[datetime, str, int | None, int, int], dict[str, Any]]:
    keys = feature_keys(contract)
    allowed = {short_name for short_name, _ in keys}
    directory = root / f"year={year:04d}" / f"month={month:02d}"
    preferred: list[Path] = []
    for suffix in ("surface", "pressure_850hpa", "pressure_500hpa"):
        matches = sorted(directory.glob(f"tigge_{year:04d}-{month:02d}_{suffix}.grib*"))
        if len(matches) == 1:
            preferred.append(matches[0])
    # Newer local acquisitions retain weekly surface chunks alongside one
    # consolidated monthly file. Reading both is redundant; use the three
    # canonical monthly groups only when all are present.
    paths = preferred if len(preferred) == 3 else _paths(root, year, month)
    inventory = _messages(paths, allowed, coordinates, source="TIGGE")
    required_runs = set(_required_runs(year, month))
    observed_runs = {key[0] for key in inventory}
    unexpected = observed_runs - required_runs
    if unexpected:
        raise GribAdapterError(f"TIGGE raw partition {year:04d}-{month:02d} contains unexpected issue time(s): {sorted(unexpected)!r}")
    missing_runs = required_runs - observed_runs
    if missing_runs:
        raise GribAdapterError(f"TIGGE raw partition {year:04d}-{month:02d} is missing {len(missing_runs)} daily 00Z run(s).")
    for key, message in inventory.items():
        short_name, level = key[1], key[2]
        if (short_name, level) not in keys:
            continue
        expected_step = "accum" if short_name in accumulated_targets(contract) else "instant"
        if message["step_type"] != expected_step:
            raise GribAdapterError(f"TIGGE {short_name} has stepType={message['step_type']}; expected {expected_step}.")
        if message["valid_time"] != message["run_time"] + timedelta(hours=int(message["end_lead"])):
            raise GribAdapterError(f"TIGGE {short_name} has invalid valid_time / endStep metadata.")
        expected_units = contract["alignment_probe"]["unit_contract"].get(short_name, {}).get("tigge")
        if expected_units is not None and message["units"] != expected_units:
            raise GribAdapterError(
                f"TIGGE {short_name} has units={message['units']!r}; expected {expected_units!r}."
            )
    return inventory


def _era5(
    root: Path, year: int, month: int, coordinates: list[tuple[float, float]], contract: dict[str, Any]
) -> dict[tuple[datetime, str, int | None, int, int], dict[str, Any]]:
    next_year, next_value = next_month(year, month)
    paths = _paths(root, year, month) + _paths(root, next_year, next_value)
    inventory = _messages(paths, set(TARGETS), coordinates, source="ERA5")
    for message in inventory.values():
        target = str(message["short_name"])
        expected_step = "accum" if target not in INSTANTANEOUS else "instant"
        if message["step_type"] != expected_step:
            raise GribAdapterError(f"ERA5 {target} has stepType={message['step_type']}; expected {expected_step}.")
        if target not in INSTANTANEOUS and int(message["end_lead"]) - int(message["start_lead"]) != 1:
            raise GribAdapterError(f"ERA5 {target} must be a one-hour accumulation, not {message['start_lead']}-{message['end_lead']}.")
        expected_units = contract["alignment_probe"]["unit_contract"].get(target, {}).get("era5")
        if expected_units is not None and message["units"] != expected_units:
            raise GribAdapterError(
                f"ERA5 {target} has units={message['units']!r}; expected {expected_units!r}."
            )
    return inventory


def _by_valid_time(
    inventory: dict[tuple[datetime, str, int | None, int, int], dict[str, Any]]
) -> dict[tuple[datetime, str], dict[str, Any]]:
    values: dict[tuple[datetime, str], dict[str, Any]] = {}
    for message in inventory.values():
        key = (message["valid_time"], str(message["short_name"]))
        old = values.get(key)
        if old is not None and not np.array_equal(old["value"], message["value"]):
            raise GribAdapterError(f"Conflicting ERA5 records at valid_time={key[0].isoformat()} target={key[1]}.")
        values[key] = message
    return values


def _target_values(
    tigge: dict[tuple[datetime, str, int | None, int, int], dict[str, Any]],
    run: datetime,
    end_lead: int,
    contract: dict[str, Any],
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray], dict[str, dict[str, Any]]]:
    """Return features, target values and packing-aware source provenance."""
    keys = feature_keys(contract)
    accum = accumulated_targets(contract)
    non_negative = non_negative_targets(contract)
    features: dict[str, np.ndarray] = {}
    values: dict[str, np.ndarray] = {}
    provenance: dict[str, dict[str, Any]] = {}
    for (short_name, level), feature in keys.items():
        current = tigge.get((run, short_name, level, 0 if short_name in accum else 0, end_lead))
        # Some old TIGGE data is encoded 0-end; preserving startStep in the
        # lookup rejects a different interval representation instead of guessing.
        if current is None:
            candidates = [message for key, message in tigge.items() if key[0] == run and key[1] == short_name and key[2] == level and key[4] == end_lead]
            if len(candidates) != 1:
                raise GribAdapterError(f"Missing or ambiguous TIGGE {feature} at {run.isoformat()} lead={end_lead}.")
            current = candidates[0]
        result = np.asarray(current["value"], dtype=float)
        if short_name in accum:
            prior_lead = end_lead - 6
            prior = next((message for key, message in tigge.items() if key[0] == run and key[1] == short_name and key[2] == level and key[4] == prior_lead), None)
            if prior is None:
                raise GribAdapterError(f"Missing TIGGE accumulation boundary for {short_name} at lead={prior_lead}.")
            if int(current["start_lead"]) != int(prior["start_lead"]):
                raise GribAdapterError(f"TIGGE {short_name} accumulation start steps do not match at lead={end_lead}.")
            raw = result - np.asarray(prior["value"], dtype=float)
            result, classes, constrained, bound = classify_packed_accumulation(
                raw,
                target=short_name,
                non_negative=non_negative,
                current_packing_error=current.get("packing_error"),
                previous_packing_error=prior.get("packing_error"),
                current_cumulative=result,
                previous_cumulative=np.asarray(prior["value"], dtype=float),
                on_inconsistent_negative="exclude",
            )
            provenance[short_name] = {
                "raw": raw,
                "processed": result,
                "classes": classes,
                "constrained": constrained,
                "packing_error_bound": bound,
                "current_packing_error": current.get("packing_error"),
                "previous_packing_error": prior.get("packing_error"),
                "current_packing_type": current.get("packing_type"),
                "previous_packing_type": prior.get("packing_type"),
                "current_bits_per_value": current.get("bits_per_value"),
                "previous_bits_per_value": prior.get("bits_per_value"),
            }
        features[feature] = result
        if short_name in TARGETS:
            values[short_name] = result
    missing = set(TARGETS) - set(values)
    if missing:
        raise GribAdapterError(f"TIGGE feature contract has no target feature(s): {sorted(missing)}")
    return features, values, provenance


def build_partition(
    *, raw_tigge_root: Path, raw_era5_root: Path, year: int, month: int, contract: dict[str, Any], config: dict[str, Any]
) -> pd.DataFrame:
    coordinates = expected_coordinates(contract)
    tigge = _historical_tigge(raw_tigge_root, year, month, contract, coordinates)
    era5 = _by_valid_time(_era5(raw_era5_root, year, month, coordinates, contract))
    column_chunks: dict[str, list[np.ndarray]] = {}
    source_qc_counts: Counter[str] = Counter()
    excluded_forecast_grid_samples = 0
    for run in _required_runs(year, month):
        for lead in range(6, 361, 6):
            valid = run + timedelta(hours=lead)
            try:
                features, targets, source_provenance = _target_values(tigge, run, lead, contract)
            except GribAdapterError as error:
                # A partially missing predictor cannot be imputed safely. Keep
                # the rest of the month and exclude this exact run/lead across
                # all coordinates and targets. A month with no usable samples
                # still fails below.
                if str(error).startswith("Missing or ambiguous TIGGE feature_"):
                    excluded_forecast_grid_samples += len(coordinates)
                    source_qc_counts["metadata:missing_or_ambiguous_feature_excluded"] += len(coordinates)
                    continue
                raise
            sample_is_valid = np.ones(len(coordinates), dtype=bool)
            for values in features.values():
                sample_is_valid &= np.isfinite(values)
            excluded_forecast_grid_samples += int((~sample_is_valid).sum())
            for target_name, source in source_provenance.items():
                classes, counts = np.unique(source["classes"], return_counts=True)
                for qc_class, count in zip(classes, counts, strict=True):
                    source_qc_counts[f"{target_name}:{qc_class}"] += int(count)
            valid_indices = np.flatnonzero(sample_is_valid)
            if not len(valid_indices):
                continue
            for target in TARGETS:
                if target in INSTANTANEOUS:
                    reference = era5.get((valid, target))
                    if reference is None:
                        raise GribAdapterError(f"Missing ERA5 instantaneous reference target={target} valid={valid.isoformat()}.")
                    era_values = np.asarray(reference["value"], dtype=float)
                else:
                    hourly = [era5.get((valid - timedelta(hours=offset), target)) for offset in range(5, -1, -1)]
                    if any(item is None for item in hourly):
                        raise GribAdapterError(f"Missing one or more ERA5 hourly records target={target} ending={valid.isoformat()}.")
                    era_values = np.sum([np.asarray(item["value"], dtype=float) for item in hourly if item is not None], axis=0)
                    if target == "tp":
                        era_values = era_values * 1000.0
                count = len(valid_indices)
                raw_target = np.asarray(targets[target], dtype=float)[valid_indices]
                reference_target = era_values[valid_indices]
                chunk: dict[str, Any] = {
                    "run_time_utc": np.full(count, run, dtype=object),
                    "valid_time_utc": np.full(count, valid, dtype=object),
                    "lead_time_hours": np.full(count, lead),
                    "latitude": np.asarray([coordinates[index][0] for index in valid_indices], dtype=float),
                    "longitude": np.asarray([coordinates[index][1] for index in valid_indices], dtype=float),
                    "run_year": np.full(count, run.year),
                    "run_month": np.full(count, run.month),
                    "run_day": np.full(count, run.day),
                    "target": np.full(count, target, dtype=object),
                    "field_kind": np.full(count, "instantaneous" if target in INSTANTANEOUS else "accumulated_6h", dtype=object),
                    "tigge_value": raw_target,
                    "era5_value": reference_target,
                    "target_error": reference_target - raw_target,
                }
                chunk.update({name: np.asarray(value, dtype=float)[valid_indices] for name, value in features.items()})
                if target in source_provenance:
                    source = source_provenance[target]
                    chunk.update(
                        {
                            "source_deaccumulated_raw_value": np.asarray(source["raw"], dtype=float)[valid_indices],
                            "source_processed_value": np.asarray(source["processed"], dtype=float)[valid_indices],
                            "source_accumulation_qc": np.asarray(source["classes"], dtype=object)[valid_indices],
                            "source_packing_error_bound": np.full(count, source["packing_error_bound"]),
                            "source_packing_error_current": np.full(count, source["current_packing_error"]),
                            "source_packing_error_previous": np.full(count, source["previous_packing_error"]),
                            "source_packing_type_current": np.full(count, source["current_packing_type"], dtype=object),
                            "source_packing_type_previous": np.full(count, source["previous_packing_type"], dtype=object),
                            "source_bits_per_value_current": np.full(count, source["current_bits_per_value"]),
                            "source_bits_per_value_previous": np.full(count, source["previous_bits_per_value"]),
                            "source_physical_constraint_applied": np.asarray(source["constrained"], dtype=bool)[valid_indices],
                        }
                    )
                else:
                    chunk.update(
                        {
                            "source_deaccumulated_raw_value": raw_target,
                            "source_processed_value": raw_target,
                            "source_accumulation_qc": np.full(count, "instantaneous_not_applicable", dtype=object),
                            "source_packing_error_bound": np.full(count, np.nan),
                            "source_packing_error_current": np.full(count, np.nan),
                            "source_packing_error_previous": np.full(count, np.nan),
                            "source_packing_type_current": np.full(count, None, dtype=object),
                            "source_packing_type_previous": np.full(count, None, dtype=object),
                            "source_bits_per_value_current": np.full(count, np.nan),
                            "source_bits_per_value_previous": np.full(count, np.nan),
                            "source_physical_constraint_applied": np.zeros(count, dtype=bool),
                        }
                    )
                for name, values in chunk.items():
                    column_chunks.setdefault(name, []).append(np.asarray(values))
    if not column_chunks:
        raise GribAdapterError(f"No valid training samples remain for {year:04d}-{month:02d}.")
    frame = pd.DataFrame({name: np.concatenate(chunks) for name, chunks in column_chunks.items()})
    for column in ["latitude", "longitude", "tigge_value", "era5_value", "target_error", *config["dataset"]["feature_columns"]]:
        frame[column] = frame[column].astype("float32")
    frame["lead_time_hours"] = frame["lead_time_hours"].astype("int16")
    frame["run_year"] = frame["run_year"].astype("int16")
    frame["run_month"] = frame["run_month"].astype("int8")
    frame["run_day"] = frame["run_day"].astype("int8")
    validate_frame(frame, config)
    result = frame.sort_values(["run_time_utc", "lead_time_hours", "target", "latitude", "longitude"]).reset_index(drop=True)
    result.attrs["excluded_forecast_grid_samples"] = excluded_forecast_grid_samples
    result.attrs["excluded_training_rows"] = excluded_forecast_grid_samples * len(TARGETS)
    result.attrs["source_qc_counts"] = dict(sorted(source_qc_counts.items()))
    return result


def atomic_write(frame: pd.DataFrame, target: Path) -> None:
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite existing Gold partition: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".parquet.tmp")
    try:
        frame.to_parquet(temporary, index=False)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True, help="Inclusive issue-date YYYY-MM-DD.")
    parser.add_argument("--end", required=True, help="Inclusive issue-date YYYY-MM-DD.")
    parser.add_argument("--raw-tigge-root", type=Path, default=PROJECT_ROOT / "data/raw/tigge/historical")
    parser.add_argument("--raw-era5-root", type=Path, default=PROJECT_ROOT / "data/raw/era5/historical")
    parser.add_argument("--output-root", type=Path, required=True, help="New Gold root; existing partitions are never overwritten.")
    parser.add_argument("--contract", type=Path, default=PROJECT_ROOT / "configs/weather_contract.yaml")
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.yaml"))
    parser.add_argument("--dry-run", action="store_true", help="Read and validate partitions but do not write Gold files.")
    parser.add_argument("--skip-existing", action="store_true", help="Skip existing Gold partitions instead of validating them again.")
    parser.add_argument("--report-name", default="materialization_report.csv", help="Report filename below --output-root.")
    args = parser.parse_args()
    start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    if start > end:
        raise ValueError("--start must be on or before --end")
    contract, config = load_contract(args.contract), load_config(args.config)
    reports: list[dict[str, Any]] = []
    for year, month in iter_months(start, end):
        target = args.output_root / f"year={year:04d}" / f"month={month:02d}" / "training_rows.parquet"
        if args.skip_existing and target.exists():
            reports.append({"partition": f"{year:04d}-{month:02d}", "status": "SKIPPED_EXISTING", "rows": 0, "output": str(target)})
            continue
        try:
            frame = build_partition(raw_tigge_root=args.raw_tigge_root, raw_era5_root=args.raw_era5_root, year=year, month=month, contract=contract, config=config)
            if not args.dry_run:
                atomic_write(frame, target)
            reports.append(
                {
                    "partition": f"{year:04d}-{month:02d}",
                    "status": "VALIDATED" if args.dry_run else "MATERIALIZED",
                    "rows": len(frame),
                    "excluded_forecast_grid_samples": frame.attrs.get("excluded_forecast_grid_samples", 0),
                    "excluded_training_rows": frame.attrs.get("excluded_training_rows", 0),
                    "source_qc_counts_json": json.dumps(frame.attrs.get("source_qc_counts", {}), sort_keys=True),
                    "output": str(target),
                }
            )
        except (FileNotFoundError, GribAdapterError, ValueError) as error:
            reports.append({"partition": f"{year:04d}-{month:02d}", "status": "FAILED", "rows": 0, "output": "", "details": str(error)})
    args.output_root.mkdir(parents=True, exist_ok=True)
    report_path = args.output_root / args.report_name
    pd.DataFrame(reports).to_csv(report_path, index=False, encoding="utf-8")
    failed = [item for item in reports if item["status"] == "FAILED"]
    print(json.dumps({"partitions": len(reports), "failed": len(failed), "dry_run": args.dry_run, "report": str(report_path)}, ensure_ascii=False))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

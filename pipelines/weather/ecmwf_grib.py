from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

from pipelines.weather.contracts import accumulated_targets, expected_target_units, feature_keys, non_negative_targets


class GribAdapterError(ValueError):
    """Raised when a GRIB file cannot be proven compatible with the trained contract."""


def _utc_datetime(date_value: Any, time_value: Any) -> datetime:
    raw_date = str(int(date_value))
    raw_time = f"{int(time_value):04d}"
    return datetime.strptime(raw_date + raw_time, "%Y%m%d%H%M").replace(tzinfo=timezone.utc)


def _optional_codes_get(codes_get: Callable[[Any, str], Any], message: Any, key: str) -> Any | None:
    """Read optional packing/provenance metadata without inventing a value.

    GRIB editions and packing templates do not expose every optional key.  A
    missing key is deliberately represented as ``None``; it must not become a
    zero packing error.
    """

    try:
        return codes_get(message, key)
    except Exception:
        return None


def _read_messages(
    path: Path, point_selector: Callable[[np.ndarray, np.ndarray], np.ndarray] | None = None
) -> list[dict[str, Any]]:
    try:
        from eccodes import codes_get, codes_get_array, codes_grib_new_from_file, codes_release
    except ImportError as error:  # pragma: no cover
        raise GribAdapterError("ecCodes is required to import ECMWF GRIB files.") from error
    messages: list[dict[str, Any]] = []
    with path.open("rb") as handle:
        while True:
            message = codes_grib_new_from_file(handle)
            if message is None:
                break
            try:
                short_name = str(codes_get(message, "shortName"))
                level_type = str(codes_get(message, "typeOfLevel"))
                raw_level = int(codes_get(message, "level"))
                level = None if level_type in {"surface", "heightAboveGround", "entireAtmosphere"} else raw_level
                start_lead = int(float(codes_get(message, "startStep")))
                end_lead = int(float(codes_get(message, "endStep")))
                values = np.asarray(codes_get_array(message, "values"), dtype=float)
                missing_count = int(codes_get(message, "numberOfMissing"))
                if missing_count:
                    raise GribAdapterError(
                        f"GRIB {short_name} {start_lead}-{end_lead}h contains {missing_count} missing values."
                    )
                if not np.isfinite(values).all():
                    raise GribAdapterError(f"GRIB {short_name} {start_lead}-{end_lead}h contains NaN or infinity.")
                latitudes = np.asarray(codes_get_array(message, "latitudes"), dtype=float)
                longitudes = np.asarray(codes_get_array(message, "longitudes"), dtype=float)
                if len(values) != len(latitudes) or len(values) != len(longitudes):
                    raise GribAdapterError("GRIB message has inconsistent value and coordinate arrays.")
                # Open Data messages are global.  Select while the ecCodes
                # handle is open so the process never retains hundreds of
                # global value arrays just to model 18 local grid points.
                if point_selector is not None:
                    selected = point_selector(latitudes, longitudes)
                    values = values[selected]
                    latitudes = latitudes[selected]
                    longitudes = longitudes[selected]
                messages.append(
                    {
                        "short_name": short_name,
                        "level": level,
                        "level_type": level_type,
                        "raw_level": raw_level,
                        "step_type": str(codes_get(message, "stepType")),
                        "units": str(codes_get(message, "units")),
                        "run_time": _utc_datetime(codes_get(message, "dataDate"), codes_get(message, "dataTime")),
                        "valid_time": _utc_datetime(codes_get(message, "validityDate"), codes_get(message, "validityTime")),
                        "start_lead": start_lead,
                        "end_lead": end_lead,
                        "packing_type": _optional_codes_get(codes_get, message, "packingType"),
                        "bits_per_value": _optional_codes_get(codes_get, message, "bitsPerValue"),
                        "packing_error": _optional_codes_get(codes_get, message, "packingError"),
                        "forecast_reference_time": _optional_codes_get(codes_get, message, "forecastReferenceTime"),
                        "number_of_missing": missing_count,
                        "latitude": latitudes,
                        "longitude": longitudes,
                        "value": values,
                    }
                )
            except GribAdapterError:
                raise
            except Exception as error:
                raise GribAdapterError("Could not read required ECMWF GRIB metadata.") from error
            finally:
                codes_release(message)
    if not messages:
        raise GribAdapterError("GRIB file contains no messages.")
    return messages


def _accumulated_interval(
    message: dict[str, Any],
    key: tuple[str, int | None],
    inventory: dict[tuple[str, int | None, int], dict[str, Any]],
    interval_hours: int,
) -> tuple[np.ndarray, int, dict[str, Any] | None]:
    """Return one confirmed accumulation interval and its actual start lead.

    A GRIB message can itself encode the required interval (for example
    ``6-12``), or it can be cumulative from a common earlier step (for example
    ``0-6`` and ``0-12``).  Only the latter layout is differenced, and only
    after verifying the shared start step and real end-step gap.  This avoids
    treating every pair of messages as a six-hour pair merely because that is
    the current TIGGE contract.
    """

    start_lead = int(message["start_lead"])
    end_lead = int(message["end_lead"])
    encoded_hours = end_lead - start_lead
    if encoded_hours == interval_hours:
        return np.asarray(message["value"], dtype=float), start_lead, None
    if encoded_hours < interval_hours:
        raise GribAdapterError(
            f"{key[0]} encodes {start_lead}-{end_lead}h ({encoded_hours}h), shorter than the confirmed "
            f"{interval_hours}h accumulation interval."
        )

    previous_end = end_lead - interval_hours
    previous = inventory.get((key[0], key[1], previous_end))
    if previous is None:
        raise GribAdapterError(
            f"Missing cumulative message ending at {previous_end}h needed to form the actual "
            f"{interval_hours}h interval for {key[0]}."
        )
    if int(previous["start_lead"]) != start_lead:
        raise GribAdapterError(
            f"{key[0]} accumulation messages do not share a start step: "
            f"{previous['start_lead']}-{previous['end_lead']}h vs {start_lead}-{end_lead}h."
        )
    if end_lead - int(previous["end_lead"]) != interval_hours:
        raise GribAdapterError(f"{key[0]} messages do not span the confirmed {interval_hours}h interval.")
    if previous["units"] != message["units"]:
        raise GribAdapterError(f"Inconsistent units across accumulation messages for {key[0]}.")
    if not (
        np.array_equal(previous["latitude"], message["latitude"])
        and np.array_equal(previous["longitude"], message["longitude"])
    ):
        raise GribAdapterError(f"{key[0]} accumulation messages do not use the same grid coordinates.")
    return (
        np.asarray(message["value"], dtype=float) - np.asarray(previous["value"], dtype=float),
        previous_end,
        previous,
    )


def classify_packed_accumulation(
    values: np.ndarray,
    *,
    target: str,
    non_negative: set[str],
    current_packing_error: float | None,
    previous_packing_error: float | None,
    current_cumulative: np.ndarray | None = None,
    previous_cumulative: np.ndarray | None = None,
    on_inconsistent_negative: str = "raise",
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float | None]:
    """Classify a de-accumulated GRIB interval using the two packing errors.

    If ``x`` and ``y`` are independently packed cumulative fields, their
    decoded errors are bounded by ``e_x`` and ``e_y``.  Consequently the error
    of ``x-y`` is bounded by ``e_x + e_y``.  ECMWF documents that this creates
    both small negative *and* small positive false intervals when an
    accumulation-from-start field is de-accumulated.  Values inside that bound
    are therefore set to zero only for contract-declared non-negative fields;
    they remain fully auditable through the returned raw value, class and
    bound. A value below ``-bound`` is not silently repaired. Operational
    ingestion uses the default ``raise`` policy. Offline dataset construction
    may use ``exclude`` to receive NaN for only those samples, then remove the
    entire affected forecast/grid sample while retaining an explicit QC count.

    ``str`` is deliberately outside ``non_negative`` and remains signed.
    """

    raw = np.asarray(values, dtype=float)
    if not np.isfinite(raw).all():
        raise GribAdapterError(f"{target} accumulated field contains NaN or infinity.")
    if target not in non_negative:
        return raw.copy(), np.full(raw.shape, "signed_interval_valid", dtype=object), np.zeros(raw.shape, dtype=bool), None
    if current_packing_error is None or previous_packing_error is None:
        raise GribAdapterError(f"{target} lacks packingError metadata required for de-accumulation QC.")
    if not (np.isfinite(current_packing_error) and np.isfinite(previous_packing_error)):
        raise GribAdapterError(f"{target} has non-finite packingError metadata.")
    if current_packing_error < 0 or previous_packing_error < 0:
        raise GribAdapterError(f"{target} has negative packingError metadata.")

    bound = float(current_packing_error + previous_packing_error)
    classes = np.full(raw.shape, "valid_positive", dtype=object)
    robust_zero = raw == 0.0
    if current_cumulative is not None and previous_cumulative is not None:
        robust_zero &= (np.asarray(current_cumulative) == 0.0) & (np.asarray(previous_cumulative) == 0.0)
    classes[robust_zero] = "exact_robust_zero"

    if on_inconsistent_negative not in {"raise", "exclude"}:
        raise ValueError("on_inconsistent_negative must be 'raise' or 'exclude'")
    inconsistent_negative = raw < -bound
    if inconsistent_negative.any() and on_inconsistent_negative == "raise":
        minimum = float(raw[inconsistent_negative].min())
        raise GribAdapterError(
            f"{target} has de-accumulated value {minimum} below its packing-error bound -{bound}; "
            "refusing an interval/source mismatch or physically inconsistent value."
        )
    negative_packing = (raw < 0.0) & ~inconsistent_negative
    ambiguous = (raw > 0.0) & (raw <= bound)
    zero_not_robust = (raw == 0.0) & ~robust_zero
    classes[negative_packing] = "negative_consistent_with_packing"
    classes[ambiguous] = "near_zero_ambiguous_due_to_packing"
    classes[zero_not_robust] = "zero_ambiguous_due_to_packing"
    classes[inconsistent_negative] = "negative_inconsistent_with_packing_excluded"
    processed = raw.copy()
    set_to_zero = negative_packing | ambiguous | zero_not_robust
    processed[set_to_zero] = 0.0
    processed[inconsistent_negative] = np.nan
    return processed, classes, set_to_zero, bound


def constrain_source_accumulation(values: np.ndarray, target: str, targets: set[str]) -> tuple[np.ndarray, np.ndarray]:
    """Compatibility wrapper for legacy callers without GRIB packing metadata.

    New GRIB ingestion must call :func:`classify_packed_accumulation`; without
    both packing errors a negative external/tabular value cannot be claimed to
    be packing noise.  The wrapper keeps the historical public helper limited
    to non-negative source safety and is not used by the GRIB adapter.
    """

    data = np.asarray(values, dtype=float)
    if not np.isfinite(data).all():
        raise GribAdapterError(f"{target} accumulated field contains NaN or infinity.")
    applied = np.zeros(data.shape, dtype=bool)
    if target in targets:
        applied = data < 0.0
        if applied.any():
            data = data.copy()
            data[applied] = 0.0
    return data, applied


def _operational_transform(
    values: np.ndarray, short_name: str, units: str, contract: dict[str, Any], source_profile: str | None
) -> tuple[np.ndarray, str, float]:
    """Validate a configured operational feed and return canonical values.

    Manual GRIB uploads never receive a product-specific conversion.  This
    protects against silently treating arbitrary ECMWF products as TIGGE.
    """
    if source_profile is None:
        return values, units, 1.0
    operational = contract.get("operational", {})
    if source_profile != operational.get("source"):
        return values, units, 1.0
    expected = operational.get("expected_units", {}).get(short_name)
    if expected and units != expected:
        raise GribAdapterError(
            f"Operational {source_profile} field {short_name} has units '{units}', expected '{expected}'."
        )
    transform = operational.get("unit_transforms", {}).get(short_name)
    if transform is None:
        return values, units, 1.0
    if units != transform["source"]:
        raise GribAdapterError(
            f"Operational {source_profile} field {short_name} cannot be converted: "
            f"got '{units}', expected source unit '{transform['source']}'."
        )
    multiplier = float(transform["multiplier"])
    return values * multiplier, str(transform["canonical"]), multiplier


def _subset_operational_grid(messages: list[dict[str, Any]], contract: dict[str, Any], source_profile: str | None) -> None:
    """Keep only the configured grid after validating it exists in every field.

    ECMWF Open Data serves native global GRIB messages and explicitly rejects
    MARS ``area`` post-processing.  We therefore preserve those raw messages
    in MinIO and make the local crop explicit here.  This is not a spatial
    interpolation or an API-side source substitution.
    """
    if source_profile != contract.get("operational", {}).get("source"):
        return
    area = contract["study_area"]["bounding_box"]
    expected_lats = np.arange(float(area[0]), float(area[2]) - 0.00001, -float(contract["grid"]["latitude_degrees"]))
    expected_lons = np.arange(float(area[1]), float(area[3]) + 0.00001, float(contract["grid"]["longitude_degrees"]))
    expected = {(round(float(lat), 6), round(float(lon), 6)) for lat in expected_lats for lon in expected_lons}
    for message in messages:
        pairs = list(zip(np.round(message["latitude"], 6), np.round(message["longitude"], 6), strict=True))
        selected = np.fromiter((pair in expected for pair in pairs), dtype=bool, count=len(pairs))
        actual = {pair for pair, keep in zip(pairs, selected, strict=True) if keep}
        if actual != expected or int(selected.sum()) != len(expected):
            raise GribAdapterError(
                "Operational Open Data message does not contain every configured 0.25-degree study-grid point; "
                "refusing shifted, coarser, or partially cropped data."
            )
        message["latitude"] = message["latitude"][selected]
        message["longitude"] = message["longitude"][selected]
        message["value"] = message["value"][selected]


def _operational_point_selector(
    contract: dict[str, Any], source_profile: str | None
) -> Callable[[np.ndarray, np.ndarray], np.ndarray] | None:
    if source_profile != contract.get("operational", {}).get("source"):
        return None
    area = contract["study_area"]["bounding_box"]
    expected_lats = np.arange(float(area[0]), float(area[2]) - 0.00001, -float(contract["grid"]["latitude_degrees"]))
    expected_lons = np.arange(float(area[1]), float(area[3]) + 0.00001, float(contract["grid"]["longitude_degrees"]))
    expected = {(round(float(lat), 6), round(float(lon), 6)) for lat in expected_lats for lon in expected_lons}
    rounded_lats = np.round(expected_lats, 6)
    rounded_lons = np.round(expected_lons, 6)

    def select(latitudes: np.ndarray, longitudes: np.ndarray) -> np.ndarray:
        selected = np.isin(np.round(latitudes, 6), rounded_lats) & np.isin(np.round(longitudes, 6), rounded_lons)
        actual = {
            (round(float(lat), 6), round(float(lon), 6))
            for lat, lon in zip(latitudes[selected], longitudes[selected], strict=True)
        }
        if actual != expected or int(selected.sum()) != len(expected):
            raise GribAdapterError(
                "Operational Open Data message does not contain every configured 0.25-degree study-grid point; "
                "refusing shifted, coarser, or partially cropped data."
            )
        return selected

    return select


def grib_to_model_rows(path: Path, contract: dict[str, Any], source_profile: str | None = None) -> pd.DataFrame:
    """Convert a confirmed ECMWF GRIB layout into model rows.

    Accumulated fields retain their actual GRIB interval.  A directly encoded
    interval is used as-is; cumulative fields are differenced only between
    messages with a shared start step and the contract's verified gap. Missing
    messages, different step types, aliases, units, or grids stop the import
    rather than being guessed or converted.
    """

    messages = _read_messages(path, point_selector=_operational_point_selector(contract, source_profile))
    _subset_operational_grid(messages, contract, source_profile)
    run_times = {message["run_time"] for message in messages}
    if len(run_times) != 1:
        raise GribAdapterError("GRIB import requires exactly one forecast run_time per file.")
    run_time = next(iter(run_times))
    keys = feature_keys(contract)
    accumulated = accumulated_targets(contract)
    source_non_negative = non_negative_targets(contract)
    units_by_target = expected_target_units(contract)
    required = set(keys)
    interval_hours = int(contract["probe"]["accumulation_interval_hours"])

    inventory: dict[tuple[str, int | None, int], dict[str, Any]] = {}
    for message in messages:
        key = (message["short_name"], message["level"])
        if key not in required:
            continue
        operational = contract.get("operational", {})
        if source_profile == operational.get("source"):
            expected_vertical = operational.get("expected_vertical", {}).get(message["short_name"])
            if expected_vertical is None:
                raise GribAdapterError(f"Operational contract lacks vertical metadata for {message['short_name']}.")
            if (
                message["level_type"] != expected_vertical["type_of_level"]
                or int(message["raw_level"]) != int(expected_vertical["level"])
            ):
                raise GribAdapterError(
                    f"Operational {message['short_name']} has {message['level_type']} level={message['raw_level']}; "
                    f"expected {expected_vertical['type_of_level']} level={expected_vertical['level']}."
                )
        expected_step_type = "accum" if message["short_name"] in accumulated else "instant"
        if message["step_type"] != expected_step_type:
            raise GribAdapterError(
                f"{message['short_name']} has stepType={message['step_type']}; expected {expected_step_type}."
            )
        expected_valid_time = message["run_time"] + timedelta(hours=int(message["end_lead"]))
        if message["valid_time"] != expected_valid_time:
            raise GribAdapterError(
                f"{message['short_name']} validity time {message['valid_time'].isoformat()} does not equal "
                f"run_time + endStep ({expected_valid_time.isoformat()})."
            )
        transformed, canonical_unit, transform_multiplier = _operational_transform(
            np.asarray(message["value"], dtype=float), message["short_name"], message["units"], contract, source_profile
        )
        message["value"] = transformed
        message["units"] = canonical_unit
        raw_packing_error = message["packing_error"]
        message["packing_error"] = (
            None if raw_packing_error is None else float(raw_packing_error) * transform_multiplier
        )
        if message["short_name"] in units_by_target and message["units"] != units_by_target[message["short_name"]]:
            expected_unit = units_by_target[message["short_name"]]
            raise GribAdapterError(
                f"{message['short_name']} units '{message['units']}' do not match confirmed contract '{expected_unit}'."
            )
        if message["end_lead"] < 0:
            raise GribAdapterError("Negative GRIB lead time is not supported.")
        inventory_key = (message["short_name"], message["level"], message["end_lead"])
        existing = inventory.get(inventory_key)
        if existing is not None and int(existing["start_lead"]) != int(message["start_lead"]):
            raise GribAdapterError(
                f"Ambiguous GRIB accumulations for {message['short_name']} ending at {message['end_lead']}h."
            )
        inventory[inventory_key] = message

    end_steps = sorted(
        {
            lead
            for (_, _, lead), message in inventory.items()
            if message["short_name"] == "2t" and 6 <= lead <= 360
        }
    )
    if not end_steps:
        raise GribAdapterError("No 2t messages in the trained 6..360-hour horizon were found.")

    rows: list[dict[str, Any]] = []
    for end_lead in end_steps:
        fields: dict[str, np.ndarray] = {}
        interval_start_leads: dict[str, int] = {}
        source_constraint_masks: dict[str, np.ndarray] = {}
        source_qc_classes: dict[str, np.ndarray] = {}
        source_qc_bounds: dict[str, float | None] = {}
        source_raw_intervals: dict[str, np.ndarray] = {}
        source_previous_messages: dict[str, dict[str, Any] | None] = {}
        coordinates: tuple[np.ndarray, np.ndarray] | None = None
        source_messages: dict[str, dict[str, Any]] = {}
        for key, feature_name in keys.items():
            message = inventory.get((key[0], key[1], end_lead))
            if message is None:
                raise GribAdapterError(f"Missing required field {feature_name} at lead {end_lead}h.")
            values = message["value"]
            if key[0] in accumulated:
                values, interval_start_leads[key[0]], previous = _accumulated_interval(
                    message, key, inventory, interval_hours
                )
                source_raw_intervals[key[0]] = np.asarray(values, dtype=float).copy()
                source_previous_messages[key[0]] = previous
                if previous is None:
                    source_qc_classes[key[0]] = np.full(
                        values.shape, "direct_interval_no_deaccumulation", dtype=object
                    )
                    source_constraint_masks[key[0]] = np.zeros(values.shape, dtype=bool)
                    source_qc_bounds[key[0]] = None
                else:
                    values, source_qc_classes[key[0]], source_constraint_masks[key[0]], source_qc_bounds[key[0]] = (
                        classify_packed_accumulation(
                            values,
                            target=key[0],
                            non_negative=source_non_negative,
                            current_packing_error=message["packing_error"],
                            previous_packing_error=previous["packing_error"],
                            current_cumulative=message["value"],
                            previous_cumulative=previous["value"],
                        )
                    )
            current_coordinates = (message["latitude"], message["longitude"])
            if coordinates is None:
                coordinates = current_coordinates
            elif not (np.array_equal(coordinates[0], current_coordinates[0]) and np.array_equal(coordinates[1], current_coordinates[1])):
                raise GribAdapterError("Required GRIB fields do not use the same grid coordinates.")
            fields[feature_name] = values
            source_messages[key[0]] = message
        assert coordinates is not None
        valid_time = run_time + timedelta(hours=end_lead)
        for point in range(len(coordinates[0])):
            common = {
                "lead_time_hours": end_lead,
                "latitude": float(coordinates[0][point]),
                "longitude": float(coordinates[1][point]),
                "run_month": run_time.month,
                "run_day": run_time.day,
                "run_time": run_time.isoformat(),
                "valid_time": valid_time.isoformat(),
            }
            common.update({name: float(values[point]) for name, values in fields.items()})
            for target in ("10u", "10v", "2d", "2t", "ssr", "str", "tp"):
                target_message = source_messages[target]
                interval_start = (
                    valid_time
                    if target not in accumulated
                    else run_time + timedelta(hours=interval_start_leads[target])
                )
                rows.append(
                    {
                        **common,
                        "target": target,
                        "tigge_value": common[f"feature_{target}"],
                        "unit": target_message["units"],
                        "interval_start": interval_start.isoformat(),
                        "interval_end": valid_time.isoformat(),
                        "field_kind": "instantaneous" if target not in accumulated else f"accumulated_{interval_hours}h",
                        "source_deaccumulated_raw_value": (
                            float(source_raw_intervals[target][point]) if target in accumulated else float(common[f"feature_{target}"])
                        ),
                        "source_processed_value": float(common[f"feature_{target}"]),
                        "source_accumulation_qc": (
                            str(source_qc_classes[target][point]) if target in accumulated else "instantaneous_not_applicable"
                        ),
                        "source_packing_error_bound": source_qc_bounds.get(target),
                        "source_cumulative_current_value": (
                            float(target_message["value"][point]) if target in accumulated else None
                        ),
                        "source_cumulative_previous_value": (
                            float(source_previous_messages[target]["value"][point])
                            if source_previous_messages.get(target) is not None
                            else None
                        ),
                        "source_packing_error_current": target_message.get("packing_error") if target in accumulated else None,
                        "source_packing_error_previous": (
                            source_previous_messages[target].get("packing_error")
                            if source_previous_messages.get(target) is not None
                            else None
                        ),
                        "source_packing_type_current": target_message.get("packing_type") if target in accumulated else None,
                        "source_packing_type_previous": (
                            source_previous_messages[target].get("packing_type")
                            if source_previous_messages.get(target) is not None
                            else None
                        ),
                        "source_bits_per_value_current": target_message.get("bits_per_value") if target in accumulated else None,
                        "source_bits_per_value_previous": (
                            source_previous_messages[target].get("bits_per_value")
                            if source_previous_messages.get(target) is not None
                            else None
                        ),
                        "source_physical_constraint_applied": bool(
                            source_constraint_masks.get(target, np.zeros(len(coordinates[0]), dtype=bool))[point]
                        ),
                        "source_physical_constraint_reason": (
                            str(source_qc_classes[target][point])
                            if bool(source_constraint_masks.get(target, np.zeros(len(coordinates[0]), dtype=bool))[point])
                            else None
                        ),
                    }
                )
    return pd.DataFrame(rows)

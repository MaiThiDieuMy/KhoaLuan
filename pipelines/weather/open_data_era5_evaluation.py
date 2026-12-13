"""Evaluate persisted ECMWF Open Data forecasts against aligned ERA5 values.

This evaluator never downloads an Open Data forecast, fits a model, or changes
a release.  It consumes a read-only export of ``forecast_values`` and bounded
ERA5 GRIB files.  Instantaneous fields match their valid timestamp; the three
accumulated fields are sums of ERA5's preceding-hour messages over the exact
six-hour ``(interval_start, interval_end]`` stored with each forecast value.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np
import pandas as pd
import yaml
from sklearn.metrics import average_precision_score


TARGETS = ("10u", "10v", "2d", "2t", "ssr", "str", "tp")
INSTANTANEOUS = frozenset({"10u", "10v", "2d", "2t"})
ACCUMULATED = frozenset({"tp", "ssr", "str"})
NON_NEGATIVE = frozenset({"tp", "ssr"})
RAIN_THRESHOLD_KG_M2 = 0.1
RAIN_THRESHOLDS_KG_M2 = (0.1, 1.0, 5.0, 10.0)
RAIN_EVENT_SUFFIXES = {0.1: "0_1mm", 1.0: "1mm", 5.0: "5mm", 10.0: "10mm"}
BOOTSTRAP_REPLICATES = 10_000
BOOTSTRAP_SEED = 20261105
ET0_TIMEZONE_OFFSET_HOURS = 7
ET0_STANDARD_PRESSURE_KPA = 101.3
ET0_GAMMA_KPA_PER_C = 0.000665 * ET0_STANDARD_PRESSURE_KPA
ET0_WIND_10M_TO_2M = 4.87 / np.log(67.8 * 10.0 - 5.42)
ET0_FORMULA = (
    "FAO-56 daily Penman-Monteith standard-pressure sensitivity; G=0; "
    "Rn=sum(ssr+str)/1e6 MJ m-2 d-1; P=101.3 kPa; complete four 6-hour intervals only"
)
ERA5_API_NAMES = {
    "2t": "2m_temperature",
    "2d": "2m_dewpoint_temperature",
    "10u": "10m_u_component_of_wind",
    "10v": "10m_v_component_of_wind",
    "tp": "total_precipitation",
    "ssr": "surface_net_solar_radiation",
    "str": "surface_net_thermal_radiation",
}
ERA5_UNITS = {"2t": "K", "2d": "K", "10u": "m s**-1", "10v": "m s**-1", "tp": "m", "ssr": "J m**-2", "str": "J m**-2"}
ERA5_ACCUMULATION_PARAM_IDS = {"tp": 228, "ssr": 176, "str": 177}
ARCO_BUCKET = "gcp-public-data-arco-era5"
ARCO_STORE = "ar/full_37-1h-0p25deg-chunk-1.zarr-v3"
ARCO_PRODUCT = "Google ARCO ERA5 analysis-ready 0.25-degree Zarr (ERA5/ERA5T)"
ARCO_TARGET_NAMES = {
    "tp": "total_precipitation",
    "ssr": "surface_net_solar_radiation",
    "str": "surface_net_thermal_radiation",
}


def _utc(value: object) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        raise ValueError(f"Timestamp has no timezone: {value!r}")
    return timestamp.tz_convert("UTC")


def _coord(value: object) -> float:
    return round(float(value), 6)


def _read_forecasts(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    required = {
        "run_id", "run_time", "latitude", "longitude", "target", "lead_time_hours",
        "valid_time", "interval_start", "interval_end", "raw_value", "corrected_value", "quality_flags",
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Forecast export lacks columns: {sorted(missing)}")
    frame = frame.copy()
    if not set(frame["target"].unique()).issubset(TARGETS):
        raise ValueError("Forecast export includes an unsupported target.")
    for column in ("run_time", "valid_time", "interval_start", "interval_end"):
        frame[column] = frame[column].map(_utc)
    for column in ("latitude", "longitude", "raw_value", "corrected_value"):
        frame[column] = pd.to_numeric(frame[column], errors="raise")
    frame["lead_time_hours"] = pd.to_numeric(frame["lead_time_hours"], errors="raise").astype(int)
    frame["latitude"] = frame["latitude"].map(_coord)
    frame["longitude"] = frame["longitude"].map(_coord)
    if frame.duplicated(["run_id", "latitude", "longitude", "target", "valid_time", "interval_start", "interval_end"]).any():
        raise ValueError("Forecast export has duplicate forecast identities.")
    if not frame["lead_time_hours"].between(6, 360).all():
        raise ValueError("Forecast export has a lead outside the 6..360h contract.")
    if not (frame["interval_end"] >= frame["interval_start"]).all():
        raise ValueError("Forecast export contains a reversed interval.")

    def unguarded(raw: object, final: float) -> float:
        try:
            flags = json.loads(raw) if isinstance(raw, str) else (raw or {})
        except json.JSONDecodeError as error:
            raise ValueError("quality_flags is not valid JSON.") from error
        return float(flags.get("unguarded_corrected_value", final))

    frame["mos_value"] = [unguarded(raw, final) for raw, final in zip(frame["quality_flags"], frame["corrected_value"], strict=True)]
    # Some early persisted runs predate storage of the guard audit flag.  The
    # constrained comparator must therefore be recomputed from the unguarded
    # MOS value, not inferred from whichever final value that older run saved.
    frame["mos_constrained_value"] = frame["mos_value"]
    mask = frame["target"].isin(NON_NEGATIVE) & (frame["mos_constrained_value"] < 0)
    frame.loc[mask, "mos_constrained_value"] = 0.0
    return frame


def _needed_times(frame: pd.DataFrame, as_of: pd.Timestamp) -> tuple[set[pd.Timestamp], set[pd.Timestamp]]:
    eligible = frame.loc[frame["valid_time"] <= as_of]
    instantaneous = set(eligible.loc[eligible["target"].isin(INSTANTANEOUS), "valid_time"])
    accumulated: set[pd.Timestamp] = set()
    for row in eligible.loc[eligible["target"].isin(ACCUMULATED), ["interval_start", "interval_end"]].drop_duplicates().itertuples(index=False):
        hours = pd.date_range(row.interval_start + pd.Timedelta(hours=1), row.interval_end, freq="h", tz="UTC")
        if len(hours) != 6:
            raise ValueError(f"Expected a six-hour accumulated interval, got {row.interval_start}..{row.interval_end}.")
        accumulated.update(hours)
    return instantaneous, accumulated


def build_era5_requests(frame: pd.DataFrame, as_of: pd.Timestamp, contract: dict[str, Any]) -> list[dict[str, Any]]:
    """Build bounded, date/time-exact CDS requests for every currently verifiable row."""

    instantaneous, accumulated = _needed_times(frame, as_of)
    north, west, south, east = contract["study_area"]["bounding_box"]
    grid = contract["grid"]

    requests: list[dict[str, Any]] = []
    for label, times, targets in (
        ("instantaneous", instantaneous, INSTANTANEOUS),
        ("preceding_hour_accumulation", accumulated, ACCUMULATED),
    ):
        # Request per calendar month rather than per day.  This remains bounded
        # to the exact months/days/hours required by persisted valid times, but
        # avoids serialising dozens of tiny CDS jobs.
        grouped: dict[tuple[int, int], dict[str, set[int]]] = defaultdict(lambda: {"days": set(), "hours": set()})
        for value in times:
            grouped[(value.year, value.month)]["days"].add(value.day)
            grouped[(value.year, value.month)]["hours"].add(value.hour)
        for (year, month), selected in sorted(grouped.items()):
            requests.append({
                "label": label,
                "year": year,
                "month": month,
                "day": 0,
                "request": {
                    "product_type": ["reanalysis"],
                    "variable": [ERA5_API_NAMES[target] for target in sorted(targets)],
                    "year": [f"{year:04d}"], "month": [f"{month:02d}"],
                    "day": [f"{day:02d}" for day in sorted(selected["days"])],
                    "time": [f"{hour:02d}:00" for hour in sorted(selected["hours"])],
                    "data_format": "grib", "download_format": "unarchived",
                    "area": [north, west, south, east],
                    "grid": [grid["latitude_degrees"], grid["longitude_degrees"]],
                },
            })
    return requests


def era5_request_filename(item: dict[str, Any]) -> str:
    """Return a cache key bound to the complete bounded CDS request."""

    request_bytes = json.dumps(item["request"], sort_keys=True, separators=(",", ":")).encode("utf-8")
    request_digest = hashlib.sha256(request_bytes).hexdigest()[:16]
    return f"era5_open_data_{item['label']}_{item['year']:04d}{item['month']:02d}_{request_digest}.grib"


def download_era5(frame: pd.DataFrame, as_of: pd.Timestamp, contract: dict[str, Any], directory: Path) -> list[Path]:
    """Download missing ERA5 chunks only; existing nonempty files are reused."""

    try:
        import cdsapi
        from dotenv import load_dotenv
    except ImportError as error:  # pragma: no cover - environment precondition
        raise RuntimeError("cdsapi is required to download ERA5/ERA5T.") from error
    # The local, ignored `.env` is the approved credential location.  Never
    # print its values and never write them into output metadata.
    load_dotenv(Path(".env"), override=False)
    api_url = os.environ.get("CDS_API_URL", "https://cds.climate.copernicus.eu/api").strip()
    api_key = os.environ.get("CDS_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("CDS_API_KEY is required; it is not read from or written to this repository.")
    directory.mkdir(parents=True, exist_ok=True)
    client = cdsapi.Client(url=api_url, key=api_key, quiet=False)
    paths: list[Path] = []
    for item in build_era5_requests(frame, as_of, contract):
        # Different forecast cohorts can need different days/hours in the same
        # month.  A month-only filename used to reuse an incomplete earlier
        # response silently.  Bind the cache identity to the exact canonical
        # request so reuse is safe and reproducible.
        filename = era5_request_filename(item)
        path = directory / filename
        if not path.exists() or path.stat().st_size == 0:
            client.retrieve("reanalysis-era5-single-levels", item["request"], str(path))
        if not path.exists() or path.stat().st_size == 0:
            raise RuntimeError(f"CDS did not create a nonempty file: {path}")
        paths.append(path)
    return paths


def _codes_get(handle: object, key: str) -> object:
    from eccodes import codes_get
    return codes_get(handle, key)


def _valid_time(handle: object) -> pd.Timestamp:
    date = str(int(_codes_get(handle, "validityDate")))
    clock = f"{int(_codes_get(handle, 'validityTime')):04d}"
    return pd.Timestamp(datetime.strptime(date + clock, "%Y%m%d%H%M"), tz="UTC")


def _validate_accumulation_metadata(target: str, param_id: int, step_type: str, start_step: int, end_step: int, units: str) -> None:
    """Reject an ERA5 accumulated field that cannot represent one preceding hour."""

    expected_param_id = ERA5_ACCUMULATION_PARAM_IDS[target]
    if param_id != expected_param_id:
        raise ValueError(f"ERA5 {target} has paramId={param_id}, expected {expected_param_id}.")
    if step_type != "accum":
        raise ValueError(f"ERA5 {target} has stepType={step_type}, expected accum.")
    if units != ERA5_UNITS[target]:
        raise ValueError(f"ERA5 {target} has units={units}, expected {ERA5_UNITS[target]}.")
    if end_step - start_step != 1:
        raise ValueError(f"ERA5 {target} does not encode a preceding-hour accumulation ({start_step}-{end_step}h).")


def _arco_media_url(object_name: str) -> str:
    """Return the anonymous public-object URL without embedding credentials."""

    return f"https://storage.googleapis.com/download/storage/v1/b/{ARCO_BUCKET}/o/{quote(object_name, safe='')}?alt=media"


def _arco_get(object_name: str) -> bytes:
    """Read one public ARCO Zarr object, failing closed on HTTP errors."""

    try:
        import requests
    except ImportError as error:  # pragma: no cover - environment precondition
        raise RuntimeError("requests is required to read public ARCO ERA5 objects.") from error
    response = requests.get(_arco_media_url(object_name), timeout=120)
    response.raise_for_status()
    return response.content


def _arco_metadata() -> dict[str, Any]:
    payload = json.loads(_arco_get(f"{ARCO_STORE}/.zmetadata"))
    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError("ARCO .zmetadata did not contain a metadata object.")
    return metadata


def _arco_decode_chunk(metadata: dict[str, Any], array_name: str, chunk_name: str) -> np.ndarray:
    """Decode one Zarr-v2 Blosc chunk exactly; no interpolation or fill substitution."""

    try:
        import blosc
    except ImportError as error:  # pragma: no cover - environment precondition
        raise RuntimeError("blosc is required to decode public ARCO ERA5 Zarr chunks.") from error
    zarray = metadata.get(f"{array_name}/.zarray")
    if not isinstance(zarray, dict):
        raise ValueError(f"ARCO metadata lacks {array_name}/.zarray.")
    raw = blosc.decompress(_arco_get(f"{ARCO_STORE}/{array_name}/{chunk_name}"))
    dtype = np.dtype(str(zarray["dtype"]))
    expected = int(np.prod(zarray["chunks"]))
    decoded = np.frombuffer(raw, dtype=dtype)
    if decoded.size != expected:
        raise ValueError(f"ARCO {array_name}/{chunk_name} has {decoded.size} cells, expected {expected}.")
    return decoded.reshape(tuple(zarray["chunks"]), order=str(zarray.get("order", "C")))


def _validate_arco_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Validate the public product before accepting it as hourly ERA5/ERA5T reference."""

    root = metadata.get(".zattrs")
    if not isinstance(root, dict):
        raise ValueError("ARCO root attributes are absent.")
    for target, array_name in ARCO_TARGET_NAMES.items():
        attrs = metadata.get(f"{array_name}/.zattrs")
        zarray = metadata.get(f"{array_name}/.zarray")
        if not isinstance(attrs, dict) or not isinstance(zarray, dict):
            raise ValueError(f"ARCO does not expose required {target} array.")
        if attrs.get("short_name") != target or attrs.get("units") != ERA5_UNITS[target]:
            raise ValueError(f"ARCO {array_name} does not match {target} / {ERA5_UNITS[target]}.")
        if zarray.get("chunks") != [1, 721, 1440] or zarray.get("dtype") != "<f4":
            raise ValueError(f"ARCO {array_name} has an unsupported grid chunk layout.")
    time_attrs = metadata.get("time/.zattrs")
    if not isinstance(time_attrs, dict) or time_attrs.get("units") != "hours since 1900-01-01 00:00:00":
        raise ValueError("ARCO time axis is not the documented hourly ERA5 epoch.")
    if not root.get("valid_time_stop_era5t"):
        raise ValueError("ARCO metadata does not advertise an ERA5T valid-time limit.")
    return root


def _arco_time_index(metadata: dict[str, Any], timestamp: pd.Timestamp) -> int:
    """Map an exact UTC hour to its advertised ARCO time coordinate and verify it."""

    timestamp = _utc(timestamp)
    if timestamp.minute or timestamp.second or timestamp.microsecond:
        raise ValueError(f"ARCO reference requires a whole UTC hour, got {timestamp.isoformat()}.")
    epoch = pd.Timestamp("1900-01-01T00:00:00Z")
    index = int((timestamp - epoch) / pd.Timedelta(hours=1))
    zarray = metadata["time/.zarray"]
    chunk_size = int(zarray["chunks"][0])
    values = _arco_decode_chunk(metadata, "time", str(index // chunk_size)).ravel()
    if index >= int(zarray["shape"][0]) or int(values[index % chunk_size]) != index:
        raise ValueError(f"ARCO time coordinate does not contain {timestamp.isoformat()} at index {index}.")
    return index


def _arco_grid_indices(metadata: dict[str, Any], expected_coordinates: set[tuple[float, float]]) -> dict[tuple[float, float], tuple[int, int]]:
    """Require exact forecast-grid coordinates in ARCO; nearest-neighbour is prohibited."""

    latitudes = _arco_decode_chunk(metadata, "latitude", "0").ravel()
    longitudes = _arco_decode_chunk(metadata, "longitude", "0").ravel()
    lat_index = {_coord(value): index for index, value in enumerate(latitudes)}
    lon_index = {_coord(value): index for index, value in enumerate(longitudes)}
    output: dict[tuple[float, float], tuple[int, int]] = {}
    for coordinate in expected_coordinates:
        latitude, longitude = coordinate
        if latitude not in lat_index or longitude not in lon_index:
            raise ValueError(f"ARCO 0.25-degree grid lacks exact forecast coordinate {coordinate}.")
        output[coordinate] = (lat_index[latitude], lon_index[longitude])
    return output


def extract_arco_hourly_accumulations(forecast_csv: Path, as_of: pd.Timestamp, output_csv: Path, provenance_json: Path) -> dict[str, Any]:
    """Extract the needed *hour-ending* ARCO ERA5/ERA5T values into a compact CSV.

    The ARCO store is a public Zarr distribution, not GRIB.  Therefore this
    adapter records its distinct provenance and validates its time/grid axes
    instead of inventing GRIB fields such as ``paramId`` or ``stepType``.
    """

    frame = _read_forecasts(forecast_csv)
    expected_coordinates = set(zip(frame.latitude, frame.longitude, strict=True))
    needed = sorted(_needed_times(frame, as_of)[1])
    metadata = _arco_metadata()
    root = _validate_arco_metadata(metadata)
    advertised_stop = _utc(f"{root['valid_time_stop_era5t']}T23:00:00Z")
    needed = [moment for moment in needed if moment <= advertised_stop]
    grid = _arco_grid_indices(metadata, expected_coordinates)
    # Read each time-coordinate chunk once, then make a bounded number of
    # anonymous public-object reads.  The product stores one global field per
    # hour; requesting a single point still requires decoding that one chunk.
    time_chunks: dict[int, np.ndarray] = {}
    time_chunk_size = int(metadata["time/.zarray"]["chunks"][0])
    indices: dict[pd.Timestamp, int] = {}
    epoch = pd.Timestamp("1900-01-01T00:00:00Z")
    for moment in needed:
        index = int((moment - epoch) / pd.Timedelta(hours=1))
        chunk_number = index // time_chunk_size
        if chunk_number not in time_chunks:
            time_chunks[chunk_number] = _arco_decode_chunk(metadata, "time", str(chunk_number)).ravel()
        if int(time_chunks[chunk_number][index % time_chunk_size]) != index:
            raise ValueError(f"ARCO time coordinate does not contain {moment.isoformat()} at index {index}.")
        indices[moment] = index

    def extract_one(item: tuple[pd.Timestamp, str, str]) -> list[dict[str, object]]:
        moment, target, array_name = item
        array = _arco_decode_chunk(metadata, array_name, f"{indices[moment]}.0.0")
        output: list[dict[str, object]] = []
        for (latitude, longitude), (lat_index, lon_index) in grid.items():
            value = float(array[0, lat_index, lon_index])
            if not np.isfinite(value):
                raise ValueError(f"ARCO {target} has a missing value at {moment.isoformat()} / {(latitude, longitude)}.")
            output.append({
                "target": target, "valid_time": moment.isoformat(), "latitude": latitude, "longitude": longitude,
                "value": value * 1000.0 if target == "tp" else value, "unit": "kg m**-2" if target == "tp" else ERA5_UNITS[target],
                "source": "Google ARCO ERA5", "product": ARCO_PRODUCT,
                "hour_interval": f"({(moment - pd.Timedelta(hours=1)).isoformat()}, {moment.isoformat()}]",
            })
        return output

    requests = [(moment, target, array_name) for moment in needed for target, array_name in ARCO_TARGET_NAMES.items()]
    rows: list[dict[str, object]] = []
    # Eight workers is intentionally bounded: it shortens a reproducible read
    # of public chunks without creating an unbounded scrape of the archive.
    with ThreadPoolExecutor(max_workers=8) as executor:
        for part in executor.map(extract_one, requests):
            rows.extend(part)
    rows.sort(key=lambda row: (str(row["target"]), str(row["valid_time"]), float(row["latitude"]), float(row["longitude"])))
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(output_csv, index=False)
    provenance_json.write_text(json.dumps({
        "source": "Google ARCO ERA5 public GCS Zarr", "product": ARCO_PRODUCT,
        "store": f"gs://{ARCO_BUCKET}/{ARCO_STORE}", "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "arco_last_updated": root.get("last_updated"), "valid_time_start": root.get("valid_time_start"),
        "valid_time_stop": root.get("valid_time_stop"), "valid_time_stop_era5t": root.get("valid_time_stop_era5t"),
        "targets": {target: {"array": name, "unit": ERA5_UNITS[target]} for target, name in ARCO_TARGET_NAMES.items()},
        "coordinate_count": len(expected_coordinates), "hour_count": len(needed), "row_count": len(rows),
        "convention": "Each selected hourly ERA5 accumulation is treated as the hour ending at valid_time; six values are summed only by the evaluator for each stored six-hour forecast interval.",
    }, indent=2), encoding="utf-8")
    return {"reference_rows": len(rows), "hours": len(needed), "coordinates": len(expected_coordinates), "era5t_stop": advertised_stop.isoformat()}


def _parse_reference_csv(path: Path, expected_coordinates: set[tuple[float, float]]) -> dict[tuple[str, pd.Timestamp, float, float], float]:
    """Read compact, adapter-produced ARCO rows with strict source/unit/grid checks."""

    frame = pd.read_csv(path)
    required = {"target", "valid_time", "latitude", "longitude", "value", "unit", "source", "product", "hour_interval"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"External ERA5 reference lacks columns: {sorted(missing)}")
    if set(frame["source"].dropna().unique()) != {"Google ARCO ERA5"}:
        raise ValueError("External ERA5 reference has unexpected provenance.")
    output: dict[tuple[str, pd.Timestamp, float, float], float] = {}
    for row in frame.itertuples(index=False):
        target = str(row.target)
        if target not in ACCUMULATED:
            raise ValueError(f"External reference target is unsupported: {target}.")
        unit = str(row.unit)
        expected_unit = "kg m**-2" if target == "tp" else ERA5_UNITS[target]
        if unit != expected_unit:
            raise ValueError(f"External {target} unit is {unit}, expected {expected_unit}.")
        coordinate = (_coord(row.latitude), _coord(row.longitude))
        if coordinate not in expected_coordinates:
            raise ValueError(f"External reference has off-grid coordinate {coordinate}.")
        valid = _utc(row.valid_time)
        expected_interval = f"({(valid - pd.Timedelta(hours=1)).isoformat()}, {valid.isoformat()}]"
        if str(row.hour_interval) != expected_interval:
            raise ValueError(f"External {target} has a non-hour-ending interval at {valid.isoformat()}.")
        key = (target, valid, *coordinate)
        if key in output:
            raise ValueError(f"Duplicate external ERA5 reference: {key}.")
        value = float(row.value)
        if not np.isfinite(value):
            raise ValueError(f"External {target} has a missing value at {key}.")
        output[key] = value
    return output


def _parse_era5(paths: list[Path], expected_coordinates: set[tuple[float, float]]) -> dict[tuple[str, pd.Timestamp, float, float], float]:
    """Read exact ERA5 grid points, rejecting duplicate/misaligned messages."""

    try:
        from eccodes import codes_get_array, codes_grib_new_from_file, codes_release
    except ImportError as error:  # pragma: no cover
        raise RuntimeError("ecCodes is required to parse ERA5 GRIB.") from error
    values: dict[tuple[str, pd.Timestamp, float, float], float] = {}
    expected_names = set(TARGETS)
    for path in paths:
        with path.open("rb") as stream:
            while (handle := codes_grib_new_from_file(stream)) is not None:
                try:
                    target = str(_codes_get(handle, "shortName"))
                    if target not in expected_names:
                        continue
                    step_type = str(_codes_get(handle, "stepType"))
                    units = str(_codes_get(handle, "units"))
                    if target in ACCUMULATED:
                        start = int(float(_codes_get(handle, "startStep")))
                        end = int(float(_codes_get(handle, "endStep")))
                        _validate_accumulation_metadata(target, int(_codes_get(handle, "paramId")), step_type, start, end, units)
                    elif step_type != "instant":
                        raise ValueError(f"ERA5 {target} has stepType={step_type}, expected instant.")
                    elif units != ERA5_UNITS[target]:
                        raise ValueError(f"ERA5 {target} has units={units}, expected {ERA5_UNITS[target]}.")
                    valid = _valid_time(handle)
                    latitudes = np.asarray(codes_get_array(handle, "latitudes"), dtype=float)
                    longitudes = np.asarray(codes_get_array(handle, "longitudes"), dtype=float)
                    raw = np.asarray(codes_get_array(handle, "values"), dtype=float)
                    found: set[tuple[float, float]] = set()
                    for latitude, longitude, value in zip(latitudes, longitudes, raw, strict=True):
                        coordinate = (_coord(latitude), _coord(longitude))
                        if coordinate not in expected_coordinates:
                            continue
                        found.add(coordinate)
                        canonical = float(value) * 1000.0 if target == "tp" else float(value)
                        key = (target, valid, *coordinate)
                        if key in values:
                            raise ValueError(f"Duplicate ERA5 target/time/grid message: {key}")
                        values[key] = canonical
                    if found != expected_coordinates:
                        missing = sorted(expected_coordinates - found)
                        raise ValueError(f"ERA5 {target} at {valid.isoformat()} is not aligned to the forecast grid; missing {missing}.")
                finally:
                    codes_release(handle)
    return values


def _reference_value(row: pd.Series, era5: dict[tuple[str, pd.Timestamp, float, float], float]) -> float | None:
    target = str(row.target)
    coordinate = (_coord(row.latitude), _coord(row.longitude))
    if target in INSTANTANEOUS:
        return era5.get((target, row.valid_time, *coordinate))
    hours = pd.date_range(row.interval_start + pd.Timedelta(hours=1), row.interval_end, freq="h", tz="UTC")
    parts = [era5.get((target, moment, *coordinate)) for moment in hours]
    return None if any(value is None for value in parts) else float(sum(parts))


def _reference_match_status(row: pd.Series, era5: dict[tuple[str, pd.Timestamp, float, float], float]) -> tuple[float | None, str]:
    """Return the exact reason for a missing reference without manufacturing it."""

    value = _reference_value(row, era5)
    if value is not None:
        return value, "MATCHED"
    target = str(row.target)
    present_targets = {item[0] for item in era5}
    if target in ACCUMULATED and target not in present_targets:
        return None, "MISSING_ERA5_ACCUMULATION_TARGET"
    if target in ACCUMULATED:
        return None, "MISSING_ERA5_HOURLY_MESSAGE"
    return None, "MISSING_ERA5_INSTANTANEOUS_MESSAGE"


def _continuous(target: str, method: str, prediction: np.ndarray, reference: np.ndarray, grouping: str, group: str) -> dict[str, object]:
    error = prediction - reference
    return {
        "target": target, "grouping": grouping, "group_value": group, "method": method, "n": len(prediction),
        "mae": float(np.mean(np.abs(error))), "rmse": float(np.sqrt(np.mean(np.square(error)))), "bias": float(np.mean(error)),
        "invalid_count": int(np.count_nonzero(prediction < 0)) if target in NON_NEGATIVE else 0,
        "status": "EVALUATED", "reason": "",
    }


def _paired_issue_uncertainty(data: pd.DataFrame, prediction_column: str) -> dict[str, object]:
    """Issue-block bootstrap for a paired RMSE difference, not pointwise pseudo-replication.

    Forecasts across the 18 spatial points and overlapping valid times are
    correlated.  Resampling whole `run_id` blocks preserves that dependence,
    but five blocks are far too few for an inferential confidence claim.
    """

    if "run_id" not in data.columns:
        return {"paired_issue_blocks": 0, "rmse_difference_vs_raw": np.nan, "bootstrap_ci95_low": np.nan,
                "bootstrap_ci95_high": np.nan, "leave_one_issue_out_min": np.nan, "leave_one_issue_out_max": np.nan,
                "bootstrap_replicates": 0, "uncertainty_status": "NOT_EVALUATED_NO_RUN_ID"}
    blocks = list(data.groupby("run_id", sort=True))
    n_blocks = len(blocks)
    if not n_blocks:
        return {"paired_issue_blocks": 0, "rmse_difference_vs_raw": np.nan, "bootstrap_ci95_low": np.nan,
                "bootstrap_ci95_high": np.nan, "leave_one_issue_out_min": np.nan, "leave_one_issue_out_max": np.nan,
                "bootstrap_replicates": 0, "uncertainty_status": "NOT_EVALUATED_NO_ISSUE_BLOCK"}
    raw_sse = np.asarray([np.square(part.raw_value.to_numpy(dtype=float) - part.era5_value.to_numpy(dtype=float)).sum() for _, part in blocks])
    method_sse = np.asarray([np.square(part[prediction_column].to_numpy(dtype=float) - part.era5_value.to_numpy(dtype=float)).sum() for _, part in blocks])
    counts = np.asarray([len(part) for _, part in blocks], dtype=float)
    point = float(np.sqrt(raw_sse.sum() / counts.sum()) - np.sqrt(method_sse.sum() / counts.sum()))
    if n_blocks < 2:
        return {"paired_issue_blocks": n_blocks, "rmse_difference_vs_raw": point, "bootstrap_ci95_low": np.nan,
                "bootstrap_ci95_high": np.nan, "leave_one_issue_out_min": np.nan, "leave_one_issue_out_max": np.nan,
                "bootstrap_replicates": 0, "uncertainty_status": "NOT_EVALUATED_ONE_ISSUE_BLOCK"}
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = rng.integers(0, n_blocks, size=(BOOTSTRAP_REPLICATES, n_blocks))
    denominator = counts[draws].sum(axis=1)
    differences = np.sqrt(raw_sse[draws].sum(axis=1) / denominator) - np.sqrt(method_sse[draws].sum(axis=1) / denominator)
    leave_one_out = [
        float(np.sqrt(np.delete(raw_sse, index).sum() / np.delete(counts, index).sum()) - np.sqrt(np.delete(method_sse, index).sum() / np.delete(counts, index).sum()))
        for index in range(n_blocks)
    ]
    return {
        "paired_issue_blocks": n_blocks, "rmse_difference_vs_raw": point,
        "bootstrap_ci95_low": float(np.quantile(differences, 0.025)), "bootstrap_ci95_high": float(np.quantile(differences, 0.975)),
        "leave_one_issue_out_min": float(min(leave_one_out)), "leave_one_issue_out_max": float(max(leave_one_out)),
        "bootstrap_replicates": BOOTSTRAP_REPLICATES,
        "uncertainty_status": "DESCRIPTIVE_ONLY_FIVE_CORRELATED_ISSUE_BLOCKS" if n_blocks == 5 else "DESCRIPTIVE_ONLY_TOO_FEW_ISSUE_BLOCKS",
    }


def _metrics(pairs: pd.DataFrame, grouping: str, column: str | None) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for target in TARGETS:
        target_pairs = pairs.loc[(pairs.target == target) & pairs.era5_value.notna()]
        if target_pairs.empty:
            continue
        groups = [("ALL", target_pairs)] if column is None else [(str(value), data) for value, data in target_pairs.groupby(column, sort=True)]
        for group, data in groups:
            reference = data.era5_value.to_numpy(dtype=float)
            raw = _continuous(target, "raw_open_data", data.raw_value.to_numpy(dtype=float), reference, grouping, group)
            issue_blocks = int(data.run_id.nunique()) if "run_id" in data.columns else 0
            records.append({**raw, "rmse_skill_vs_raw": 0.0, "paired_issue_blocks": issue_blocks,
                            "rmse_difference_vs_raw": 0.0, "bootstrap_ci95_low": np.nan, "bootstrap_ci95_high": np.nan,
                            "leave_one_issue_out_min": np.nan, "leave_one_issue_out_max": np.nan, "bootstrap_replicates": 0,
                            "uncertainty_status": "REFERENCE_METHOD"})
            for method, column_name in (("mos", "mos_value"), ("mos_constrained", "mos_constrained_value")):
                item = _continuous(target, method, data[column_name].to_numpy(dtype=float), reference, grouping, group)
                item["rmse_skill_vs_raw"] = 1.0 - (float(item["rmse"]) / float(raw["rmse"])) if float(raw["rmse"]) else np.nan
                item.update(_paired_issue_uncertainty(data, column_name) if grouping == "target_overall" else {
                    "paired_issue_blocks": issue_blocks, "rmse_difference_vs_raw": float(raw["rmse"]) - float(item["rmse"]),
                    "bootstrap_ci95_low": np.nan, "bootstrap_ci95_high": np.nan, "leave_one_issue_out_min": np.nan,
                    "leave_one_issue_out_max": np.nan, "bootstrap_replicates": 0, "uncertainty_status": "NOT_COMPUTED_PER_LEAD",
                })
                records.append(item)
    return records


def _missing_continuous(target: str, grouping: str, group: str) -> list[dict[str, object]]:
    return [{
        "target": target, "grouping": grouping, "group_value": group, "method": method, "n": 0,
        "mae": np.nan, "rmse": np.nan, "bias": np.nan, "invalid_count": np.nan,
        "rmse_skill_vs_raw": np.nan, "status": "NOT_EVALUATED", "reason": "No aligned ERA5 value for this target/lead.",
    } for method in ("raw_open_data", "mos", "mos_constrained")]


def _rain_metrics(pairs: pd.DataFrame, grouping: str, column: str | None, threshold: float = RAIN_THRESHOLD_KG_M2) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    data = pairs.loc[(pairs.target == "tp") & pairs.era5_value.notna()]
    groups = [("ALL", data)] if column is None else [(str(value), part) for value, part in data.groupby(column, sort=True)]
    for group, part in groups:
        if part.empty:
            continue
        observed = part.era5_value.to_numpy(dtype=float) >= threshold
        for method, field in (("raw_open_data", "raw_value"), ("mos", "mos_value"), ("mos_constrained", "mos_constrained_value")):
            predicted = part[field].to_numpy(dtype=float) >= threshold
            hits = int(np.count_nonzero(predicted & observed)); misses = int(np.count_nonzero(~predicted & observed)); false_alarms = int(np.count_nonzero(predicted & ~observed)); correct_negatives = int(np.count_nonzero(~predicted & ~observed))
            n = len(part); random_hits = (hits + misses) * (hits + false_alarms) / n if n else np.nan; denominator = hits + misses + false_alarms
            records.append({"record_type": "event_metric", "grouping": grouping, "group_value": group, "method": method, "threshold_kg_m2_per_6h": threshold, "n": n, "hits": hits, "misses": misses, "false_alarms": false_alarms, "correct_negatives": correct_negatives, "pod": hits / (hits + misses) if hits + misses else np.nan, "far": false_alarms / (hits + false_alarms) if hits + false_alarms else np.nan, "csi": hits / denominator if denominator else np.nan, "ets": (hits - random_hits) / (denominator - random_hits) if denominator and denominator != random_hits else np.nan, "statistic": "", "value": np.nan, "status": "EVALUATED", "reason": "Meteorological event threshold; not a crop, irrigation, or harm threshold."})
    return records


def _event_flags(series: pd.Series, column: str) -> np.ndarray:
    """Parse an exported direct event head without treating missing as dry."""

    if series.isna().any():
        raise ValueError(f"Direct event head {column} has missing values on matched precipitation rows.")
    if pd.api.types.is_bool_dtype(series.dtype):
        return series.to_numpy(dtype=bool)
    normalised = series.astype(str).str.strip().str.lower()
    mapping = {"true": True, "false": False, "1": True, "0": False}
    unknown = sorted(set(normalised) - set(mapping))
    if unknown:
        raise ValueError(f"Direct event head {column} has invalid values: {unknown[:5]}")
    return normalised.map(mapping).to_numpy(dtype=bool)


def _direct_event_head_metrics(pairs: pd.DataFrame) -> list[dict[str, object]]:
    """Score active/candidate occurrence heads on the exact ERA5 rain cohort.

    Corrected-amount threshold metrics remain in the legacy precipitation CSV.
    This companion output evaluates the classifier decisions that the runtime
    actually exposes, preventing an amount regression from standing in for an
    occurrence classifier.
    """

    data = pairs.loc[(pairs.target == "tp") & pairs.era5_value.notna()].copy()
    if data.empty:
        return []
    records: list[dict[str, object]] = []
    for threshold in RAIN_THRESHOLDS_KG_M2:
        suffix = RAIN_EVENT_SUFFIXES[threshold]
        head_columns = {
            "active_event_head": f"active_event_{suffix}",
            "candidate_event_head": f"candidate_event_{suffix}",
        }
        available = {method: field for method, field in head_columns.items() if field in data.columns}
        if not available:
            continue
        groups: list[tuple[str, str, pd.DataFrame]] = [("overall", "ALL", data)]
        groups.extend(
            ("lead_time_hours", str(lead), part)
            for lead, part in data.groupby("lead_time_hours", sort=True)
        )
        if "run_id" in data:
            groups.extend(
                ("run_id", str(run_id), part)
                for run_id, part in data.groupby("run_id", sort=True)
            )
        for grouping, group_value, part in groups:
            observed = part.era5_value.to_numpy(dtype=float) >= threshold
            methods: dict[str, np.ndarray] = {
                "raw_open_data_amount_threshold": part.raw_value.to_numpy(dtype=float) >= threshold,
            }
            methods.update({
                method: _event_flags(part[field], field)
                for method, field in available.items()
            })
            for method, predicted in methods.items():
                probability_column = ""
                if method == "active_event_head":
                    probability_column = f"active_event_probability_{suffix}"
                elif method == "candidate_event_head":
                    probability_column = f"candidate_event_probability_{suffix}"
                if probability_column and probability_column in part:
                    probabilities = pd.to_numeric(part[probability_column], errors="raise").to_numpy(dtype=float)
                    probability_source = probability_column
                else:
                    probabilities = predicted.astype(float)
                    probability_source = "deterministic_decision"
                if not np.isfinite(probabilities).all() or np.any((probabilities < 0) | (probabilities > 1)):
                    raise ValueError(f"Invalid direct event probabilities in {probability_source}.")
                hits = int(np.count_nonzero(predicted & observed))
                misses = int(np.count_nonzero(~predicted & observed))
                false_alarms = int(np.count_nonzero(predicted & ~observed))
                correct_negatives = int(np.count_nonzero(~predicted & ~observed))
                n = len(part)
                random_hits = (hits + misses) * (hits + false_alarms) / n if n else np.nan
                denominator = hits + misses + false_alarms
                observed_float = observed.astype(float)
                brier = float(np.mean(np.square(probabilities - observed_float)))
                climatology = float(np.mean(observed_float))
                climatology_brier = float(np.mean(np.square(climatology - observed_float)))
                route_column = ""
                if method.startswith("active_"):
                    route_column = "active_event_decision_route"
                elif method.startswith("candidate_"):
                    route_column = "candidate_event_decision_route"
                routes = ""
                if route_column and route_column in part:
                    routes = "|".join(sorted(part[route_column].dropna().astype(str).unique()))
                records.append({
                    "grouping": grouping,
                    "group_value": group_value,
                    "method": method,
                    "event_decision_route": routes,
                    "threshold_kg_m2_per_6h": threshold,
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
                    "probability_source": probability_source,
                    "brier_score": brier,
                    "brier_skill_vs_climatology": (
                        1.0 - brier / climatology_brier if climatology_brier else np.nan
                    ),
                    "average_precision": (
                        float(average_precision_score(observed, probabilities))
                        if observed.any() else np.nan
                    ),
                    "mean_probability_observed_event": (
                        float(np.mean(probabilities[observed])) if observed.any() else np.nan
                    ),
                    "max_probability_observed_event": (
                        float(np.max(probabilities[observed])) if observed.any() else np.nan
                    ),
                    "mean_probability_observed_nonevent": (
                        float(np.mean(probabilities[~observed])) if (~observed).any() else np.nan
                    ),
                    "status": "EVALUATED",
                    "reason": (
                        "Direct runtime occurrence head on aligned ERA5; "
                        "meteorological threshold, not an irrigation or crop-harm threshold."
                    ),
                })
    return records


def _missing_rain(grouping: str, group: str, threshold: float) -> list[dict[str, object]]:
    return [{"record_type": "event_metric", "grouping": grouping, "group_value": group, "method": method, "threshold_kg_m2_per_6h": threshold, "n": 0, "hits": np.nan, "misses": np.nan, "false_alarms": np.nan, "correct_negatives": np.nan, "pod": np.nan, "far": np.nan, "csi": np.nan, "ets": np.nan, "statistic": "", "value": np.nan, "status": "NOT_EVALUATED", "reason": "No aligned six-hour ERA5 precipitation interval."} for method in ("raw_open_data", "mos", "mos_constrained")]


def _rain_distribution_records(pairs: pd.DataFrame) -> list[dict[str, object]]:
    """Describe rain/correction distributions, including intervals that ERA5 calls dry."""

    data = pairs.loc[(pairs.target == "tp") & pairs.era5_value.notna()].copy()
    if data.empty:
        return []
    methods = {
        "era5_reference": data.era5_value.to_numpy(dtype=float),
        "raw_open_data": data.raw_value.to_numpy(dtype=float),
        "mos": data.mos_value.to_numpy(dtype=float),
        "mos_constrained": data.mos_constrained_value.to_numpy(dtype=float),
        "mos_minus_raw_correction": (data.mos_value - data.raw_value).to_numpy(dtype=float),
    }
    strata = {
        "all_pairs": np.ones(len(data), dtype=bool),
        "era5_dry_below_0.1_mm_per_6h": data.era5_value.to_numpy(dtype=float) < RAIN_THRESHOLD_KG_M2,
        "era5_rain_at_or_above_0.1_mm_per_6h": data.era5_value.to_numpy(dtype=float) >= RAIN_THRESHOLD_KG_M2,
    }
    records: list[dict[str, object]] = []
    for group, mask in strata.items():
        for method, values in methods.items():
            chosen = values[mask]
            statistics = {
                "mean": float(np.mean(chosen)), "std": float(np.std(chosen, ddof=0)), "min": float(np.min(chosen)),
                "p01": float(np.quantile(chosen, 0.01)), "p05": float(np.quantile(chosen, 0.05)), "p25": float(np.quantile(chosen, 0.25)),
                "p50": float(np.quantile(chosen, 0.50)), "p75": float(np.quantile(chosen, 0.75)), "p90": float(np.quantile(chosen, 0.90)),
                "p95": float(np.quantile(chosen, 0.95)), "p99": float(np.quantile(chosen, 0.99)), "max": float(np.max(chosen)),
                "below_0.1_count": float(np.count_nonzero(chosen < RAIN_THRESHOLD_KG_M2)),
                "below_0.1_rate": float(np.mean(chosen < RAIN_THRESHOLD_KG_M2)),
            }
            for statistic, value in statistics.items():
                records.append({"record_type": "distribution", "grouping": "distribution", "group_value": group, "method": method,
                                "threshold_kg_m2_per_6h": RAIN_THRESHOLD_KG_M2, "n": int(len(chosen)), "hits": np.nan, "misses": np.nan,
                                "false_alarms": np.nan, "correct_negatives": np.nan, "pod": np.nan, "far": np.nan, "csi": np.nan, "ets": np.nan,
                                "statistic": statistic, "value": value, "status": "EVALUATED",
                                "reason": "Distribution diagnostic on aligned six-hour values; correction is unguarded MOS minus RAW."})
    return records


def _saturation_vapour_pressure(temperature_c: pd.Series | np.ndarray) -> pd.Series | np.ndarray:
    return 0.6108 * np.exp((17.27 * temperature_c) / (temperature_c + 237.3))


def _open_data_daily_et0(wide: pd.DataFrame) -> pd.DataFrame:
    """The P2 daily FAO-56 sensitivity calculation, local to this runnable evaluator."""

    data = wide.copy()
    data["local_day"] = (data["valid_time"] + pd.Timedelta(hours=ET0_TIMEZONE_OFFSET_HOURS)).dt.floor("D")
    data["wind10"] = np.hypot(data["10u"], data["10v"])
    keys = ["issue_time", "latitude", "longitude", "local_day"]
    counts = data.groupby(keys, observed=True).size().rename("interval_count")
    complete = counts[counts == 4].index
    daily = data.groupby(keys, observed=True).agg(
        tmean_k=("2t", "mean"), tmin_k=("2t", "min"), tmax_k=("2t", "max"), dew_k=("2d", "mean"),
        wind10_m_s=("wind10", "mean"), rn_j_m2=("ssr", "sum"), rl_j_m2=("str", "sum"), interval_count=("2t", "size"),
    ).loc[complete].reset_index()
    daily["tmean_c"] = daily.tmean_k - 273.15
    daily["tmin_c"] = daily.tmin_k - 273.15
    daily["tmax_c"] = daily.tmax_k - 273.15
    daily["dew_c"] = daily.dew_k - 273.15
    daily["u2_m_s"] = daily.wind10_m_s * ET0_WIND_10M_TO_2M
    daily["es_kpa"] = (_saturation_vapour_pressure(daily.tmin_c) + _saturation_vapour_pressure(daily.tmax_c)) / 2.0
    daily["ea_kpa"] = _saturation_vapour_pressure(daily.dew_c)
    daily["delta_kpa_per_c"] = 4098.0 * _saturation_vapour_pressure(daily.tmean_c) / np.square(daily.tmean_c + 237.3)
    daily["rn_mj_m2_day"] = (daily.rn_j_m2 + daily.rl_j_m2) / 1_000_000.0
    numerator = 0.408 * daily.delta_kpa_per_c * daily.rn_mj_m2_day + ET0_GAMMA_KPA_PER_C * (900.0 / (daily.tmean_c + 273.0)) * daily.u2_m_s * (daily.es_kpa - daily.ea_kpa)
    denominator = daily.delta_kpa_per_c + ET0_GAMMA_KPA_PER_C * (1.0 + 0.34 * daily.u2_m_s)
    daily["et0_mm_day"] = (numerator / denominator).clip(lower=0.0)
    return daily


def _open_data_et0_metrics(prediction: np.ndarray, reference: np.ndarray) -> dict[str, float | int]:
    error = prediction - reference
    return {"n": int(len(prediction)), "mae_mm_day": float(np.mean(np.abs(error))), "rmse_mm_day": float(np.sqrt(np.mean(np.square(error)))), "bias_mm_day": float(np.mean(error))}


def _open_data_et0_records(pairs: pd.DataFrame) -> list[dict[str, object]]:
    """Run the P2 standard-pressure FAO-56 sensitivity only on complete paired days."""

    data = pairs.loc[pairs.era5_value.notna()].copy()
    keys = ["run_id", "run_time", "lead_time_hours", "latitude", "longitude", "valid_time"]
    if data.empty:
        return []
    # Reference products can become available at different times.  In
    # particular, ARCO may already provide the three hourly accumulated
    # fields while the four instantaneous CDS fields are not present in this
    # evaluator run.  Those valid accumulated pairs must still contribute to
    # precipitation/radiation verification; they simply are not eligible for
    # a derived seven-variable ET0 calculation.  Never impute the missing
    # fields or discard the independently valid target metrics.
    target_counts = data.groupby(keys, observed=True).target.nunique()
    complete_keys = target_counts[target_counts == len(TARGETS)].index
    if complete_keys.empty:
        return []
    identity = pd.MultiIndex.from_frame(data[keys])
    data = data.loc[identity.isin(complete_keys)].copy()

    def daily_for(column: str) -> pd.DataFrame:
        work = data[keys + ["target", column]].rename(columns={column: "value"})
        wide = work.pivot(index=keys, columns="target", values="value").reset_index()
        if not set(TARGETS).issubset(set(wide.columns)):
            raise ValueError("Open Data ET0 pivot lacks a required target.")
        wide = wide.rename(columns={"run_time": "issue_time"})
        return _open_data_daily_et0(wide)

    raw = daily_for("raw_value")
    mos = daily_for("mos_value")
    constrained = daily_for("mos_constrained_value")
    reference = daily_for("era5_value")
    join_keys = ["issue_time", "latitude", "longitude", "local_day"]
    merged = reference[join_keys + ["et0_mm_day"]].rename(columns={"et0_mm_day": "era5_et0_mm_day"})
    for method, daily in (("raw_open_data", raw), ("mos", mos), ("mos_constrained", constrained)):
        merged = merged.merge(daily[join_keys + ["et0_mm_day"]].rename(columns={"et0_mm_day": f"{method}_et0_mm_day"}), on=join_keys, how="inner", validate="one_to_one")
    if merged.empty:
        return []
    raw_values = merged.raw_open_data_et0_mm_day.to_numpy(dtype=float)
    reference_values = merged.era5_et0_mm_day.to_numpy(dtype=float)
    output: list[dict[str, object]] = []
    for method in ("raw_open_data", "mos", "mos_constrained"):
        values = merged[f"{method}_et0_mm_day"].to_numpy(dtype=float)
        metrics = _open_data_et0_metrics(values, reference_values)
        raw_metrics = _open_data_et0_metrics(raw_values, reference_values)
        output.append({
            "target": "et0_fao56_standard_pressure_sensitivity", "grouping": "complete_local_day", "group_value": "ALL", "method": method,
            "n": metrics["n"], "mae": metrics["mae_mm_day"], "rmse": metrics["rmse_mm_day"], "bias": metrics["bias_mm_day"],
            "invalid_count": 0, "status": "EVALUATED", "reason": "Open Data paired forcing sensitivity; not farm ET0, ETc, or irrigation requirement.",
            "rmse_skill_vs_raw": 0.0 if method == "raw_open_data" else 1.0 - metrics["rmse_mm_day"] / raw_metrics["rmse_mm_day"],
            "paired_issue_blocks": int(merged.issue_time.nunique()), "rmse_difference_vs_raw": 0.0 if method == "raw_open_data" else raw_metrics["rmse_mm_day"] - metrics["rmse_mm_day"],
            "bootstrap_ci95_low": np.nan, "bootstrap_ci95_high": np.nan, "leave_one_issue_out_min": np.nan, "leave_one_issue_out_max": np.nan,
            "bootstrap_replicates": 0, "uncertainty_status": "DESCRIPTIVE_ONLY_TOO_FEW_COMPLETE_DAY_ISSUE_BLOCKS",
            "formula": ET0_FORMULA, "unit": "mm day**-1",
        })
    return output


def evaluate(forecast_csv: Path, era5_paths: list[Path], output_dir: Path, as_of: pd.Timestamp, external_reference_csv: Path | None = None) -> dict[str, object]:
    frame = _read_forecasts(forecast_csv)
    expected_coordinates = set(zip(frame.latitude, frame.longitude, strict=True))
    era5 = _parse_era5(era5_paths, expected_coordinates)
    if external_reference_csv is not None:
        external = _parse_reference_csv(external_reference_csv, expected_coordinates)
        duplicate = set(era5).intersection(external)
        if duplicate:
            raise ValueError(f"GRIB and external ERA5 reference overlap: {sorted(duplicate)[:3]}.")
        era5.update(external)
    frame = frame.copy()
    matches = frame.apply(lambda row: _reference_match_status(row, era5) if row.valid_time <= as_of else (None, "NOT_YET_VALID"), axis=1)
    frame["era5_value"] = matches.map(lambda item: item[0])
    frame["match_status"] = matches.map(lambda item: item[1])
    pairs = frame.loc[frame.valid_time <= as_of].copy()
    target_rows = _metrics(pairs, "target_overall", None)
    evaluated_targets = {row["target"] for row in target_rows}
    for target in TARGETS:
        if target not in evaluated_targets:
            target_rows.extend(_missing_continuous(target, "target_overall", "ALL"))
    lead_rows = _metrics(pairs, "lead_time_hours", "lead_time_hours")
    evaluated_target_leads = {(row["target"], row["group_value"]) for row in lead_rows}
    for target, lead in pairs[["target", "lead_time_hours"]].drop_duplicates().itertuples(index=False):
        key = (target, str(lead))
        if key not in evaluated_target_leads:
            lead_rows.extend(_missing_continuous(target, "lead_time_hours", str(lead)))
    target_rows.extend(_open_data_et0_records(pairs))
    metrics_target = pd.DataFrame(target_rows)
    metrics_lead = pd.DataFrame(lead_rows)
    rain_rows = []
    for threshold in RAIN_THRESHOLDS_KG_M2:
        rain_rows.extend(_rain_metrics(pairs, "overall", None, threshold))
        rain_rows.extend(_rain_metrics(pairs, "lead_time_hours", "lead_time_hours", threshold))
    rain_rows.extend(_rain_distribution_records(pairs))
    if not rain_rows:
        for threshold in RAIN_THRESHOLDS_KG_M2:
            rain_rows.extend(_missing_rain("overall", "ALL", threshold))
            for lead in sorted(pairs.lead_time_hours.unique()):
                rain_rows.extend(_missing_rain("lead_time_hours", str(lead), threshold))
    rain = pd.DataFrame(rain_rows)
    direct_event_heads = pd.DataFrame(_direct_event_head_metrics(pairs))
    coverage = pairs.groupby(["run_id", "run_time", "lead_time_hours", "target", "match_status"], as_index=False).size().rename(columns={"size": "n"})
    output_dir.mkdir(parents=True, exist_ok=True)
    metrics_target.to_csv(output_dir / "OPEN_DATA_MOS_VS_ERA5_metrics_by_target.csv", index=False)
    metrics_lead.to_csv(output_dir / "OPEN_DATA_MOS_VS_ERA5_metrics_by_lead.csv", index=False)
    rain.to_csv(output_dir / "OPEN_DATA_MOS_VS_ERA5_precipitation_metrics.csv", index=False)
    direct_event_heads.to_csv(
        output_dir / "OPEN_DATA_MOS_VS_ERA5_direct_event_head_metrics.csv", index=False
    )
    coverage.to_csv(output_dir / "OPEN_DATA_MOS_VS_ERA5_match_coverage.csv", index=False)
    return {"forecast_rows": len(frame), "eligible_rows": len(pairs), "matched_rows": int(pairs.era5_value.notna().sum()), "unmatched_rows": int(pairs.era5_value.isna().sum()), "runs_eligible": int(pairs.run_id.nunique()), "targets_matched": sorted(pairs.loc[pairs.era5_value.notna(), "target"].unique()), "as_of": as_of.isoformat(), "era5_grid_values": len(era5)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--forecast-csv", type=Path, required=True)
    parser.add_argument("--era5-grib", type=Path, nargs="*")
    parser.add_argument("--download-era5", action="store_true")
    parser.add_argument("--era5-dir", type=Path, default=Path("data/weather/era5/open_data_validation"))
    parser.add_argument("--arco-reference-csv", type=Path)
    parser.add_argument("--extract-arco-hourly-accumulations", action="store_true")
    parser.add_argument("--contract", type=Path, default=Path("configs/weather_contract.yaml"))
    parser.add_argument("--as-of", default=datetime.now(timezone.utc).isoformat())
    parser.add_argument("--output-dir", type=Path, default=Path("docs/weather/mos_validation"))
    args = parser.parse_args()
    as_of = _utc(args.as_of)
    frame = _read_forecasts(args.forecast_csv)
    contract = yaml.safe_load(args.contract.read_text(encoding="utf-8"))
    paths = list(args.era5_grib or [])
    if args.download_era5:
        paths = download_era5(frame, as_of, contract, args.era5_dir)
    arco_csv = args.arco_reference_csv
    if args.extract_arco_hourly_accumulations:
        if arco_csv is None:
            arco_csv = args.era5_dir / "era5_arco_hourly_accumulations.csv"
        provenance = arco_csv.with_suffix(".provenance.json")
        print(json.dumps(extract_arco_hourly_accumulations(args.forecast_csv, as_of, arco_csv, provenance), sort_keys=True))
    if not paths and arco_csv is None:
        raise ValueError("Provide --era5-grib, --arco-reference-csv, or request a bounded ERA5/ARCO download.")
    print(json.dumps(evaluate(args.forecast_csv, paths, args.output_dir, as_of, arco_csv), sort_keys=True))


if __name__ == "__main__":
    main()

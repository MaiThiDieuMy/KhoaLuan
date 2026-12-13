"""Shared schema, temporal split and leakage checks for Kaggle MOS training."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml


def load_config(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def model_columns(config: dict[str, Any]) -> list[str]:
    return [
        "lead_time_hours",
        "latitude",
        "longitude",
        "run_month",
        "run_day",
        "run_month_sin",
        "run_month_cos",
        "run_doy_sin",
        "run_doy_cos",
        "run_hour_sin",
        "run_hour_cos",
        "solar_daylight_fraction_6h",
        "solar_max_cos_zenith_6h",
        "valid_hour_sin",
        "valid_hour_cos",
        "raw_wind_speed_10m",
        "raw_wind_speed_850hpa",
        "raw_dewpoint_depression_2m",
        "raw_relative_humidity_2m",
        "raw_net_radiation_6h",
        "raw_tp_log1p",
        "raw_tcw_log1p",
        "raw_tp_ge_0_1mm",
        "raw_tp_ge_1mm",
        "raw_tp_ge_5mm",
        "raw_tp_ge_10mm",
        *config["dataset"]["feature_columns"],
    ]


RAIN_CONTEXT_COLUMNS = [
    "raw_tp_prev_6h",
    "raw_tp_next_6h",
    "raw_tp_temporal_18h_sum",
    "raw_tp_temporal_18h_max",
    "raw_tp_temporal_neighbor_count",
    "raw_tp_domain_mean",
    "raw_tp_domain_max",
    "raw_tp_domain_std",
    "raw_tp_domain_rank_pct",
    "raw_tp_domain_wet_fraction_1mm",
    "raw_tp_domain_wet_fraction_5mm",
    "raw_tp_domain_wet_fraction_10mm",
    "raw_tcw_domain_mean",
    "raw_tcw_domain_max",
    "raw_q850_domain_mean",
    "raw_q850_domain_max",
    "raw_tcc_domain_mean",
    "raw_tcc_domain_max",
    "raw_local_neighbor_count",
    "raw_tp_local_mean",
    "raw_tp_local_max",
    "raw_tp_local_std",
    "raw_tp_local_wet_fraction_0_1mm",
    "raw_tp_local_wet_fraction_1mm",
    "raw_tp_local_wet_fraction_5mm",
    "raw_tp_local_wet_fraction_10mm",
    "raw_tcw_local_mean",
    "raw_tcw_local_max",
    "raw_q850_local_mean",
    "raw_q850_local_max",
    "raw_tcc_local_mean",
    "raw_tcc_local_max",
]


def rain_occurrence_columns(config: dict[str, Any]) -> list[str]:
    """Point predictors plus issue-time-available spatial/temporal NWP context."""
    return [*model_columns(config), *RAIN_CONTEXT_COLUMNS]


def add_rain_context_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Add deterministic context from the same forecast issue, never ERA5.

    Previous/next refers to adjacent six-hour forecast intervals already known
    at issue time. Domain statistics use only the simultaneously forecast grid
    points in the study domain. Missing adjacent leads remain explicit through
    the neighbour count and are filled with the current interval, never zero.
    """
    result = frame.copy()
    raw_tp = np.maximum(result["feature_tp"].to_numpy(dtype=float), 0.0)
    result["_raw_tp_context"] = raw_tp
    result["_context_order"] = np.arange(len(result))
    temporal_keys = ["run_time_utc", "latitude", "longitude"]
    ordered = result.sort_values([*temporal_keys, "lead_time_hours"])
    grouped = ordered.groupby(temporal_keys, sort=False, observed=True)
    previous = grouped["_raw_tp_context"].shift(1)
    following = grouped["_raw_tp_context"].shift(-1)
    previous_lead = grouped["lead_time_hours"].shift(1)
    following_lead = grouped["lead_time_hours"].shift(-1)
    current_lead = ordered["lead_time_hours"].to_numpy(dtype=float)
    previous_valid = (current_lead - previous_lead.to_numpy(dtype=float)) == 6.0
    following_valid = (following_lead.to_numpy(dtype=float) - current_lead) == 6.0
    current = ordered["_raw_tp_context"].to_numpy(dtype=float)
    previous_values = np.where(previous_valid, previous.to_numpy(dtype=float), current)
    following_values = np.where(following_valid, following.to_numpy(dtype=float), current)
    ordered["raw_tp_prev_6h"] = previous_values
    ordered["raw_tp_next_6h"] = following_values
    ordered["raw_tp_temporal_18h_sum"] = (
        current
        + np.where(previous_valid, previous_values, 0.0)
        + np.where(following_valid, following_values, 0.0)
    )
    ordered["raw_tp_temporal_18h_max"] = np.maximum.reduce(
        [current, previous_values, following_values]
    )
    ordered["raw_tp_temporal_neighbor_count"] = (
        1 + previous_valid.astype(np.int8) + following_valid.astype(np.int8)
    )
    result = ordered.sort_values("_context_order").reset_index(drop=True)

    spatial_keys = ["run_time_utc", "lead_time_hours"]
    spatial = result.groupby(spatial_keys, sort=False, observed=True)
    result["raw_tp_domain_mean"] = spatial["_raw_tp_context"].transform("mean")
    result["raw_tp_domain_max"] = spatial["_raw_tp_context"].transform("max")
    result["raw_tp_domain_std"] = spatial["_raw_tp_context"].transform("std").fillna(0.0)
    result["raw_tp_domain_rank_pct"] = spatial["_raw_tp_context"].rank(pct=True)
    for threshold, suffix in ((1.0, "1"), (5.0, "5"), (10.0, "10")):
        indicator = (result["_raw_tp_context"] >= threshold).astype(float)
        result[f"raw_tp_domain_wet_fraction_{suffix}mm"] = indicator.groupby(
            [result[key] for key in spatial_keys], sort=False
        ).transform("mean")
    for source, prefix in (
        ("feature_tcw", "raw_tcw"),
        ("feature_q_850hpa", "raw_q850"),
        ("feature_tcc", "raw_tcc"),
    ):
        result[f"{prefix}_domain_mean"] = spatial[source].transform("mean")
        result[f"{prefix}_domain_max"] = spatial[source].transform("max")

    # A domain mean cannot describe a displaced convective cell.  Build a
    # compact 3x3-like neighbourhood on the native forecast grid without a
    # row-wise spatial join.  The matrix is only n_issue_lead x n_grid_cells
    # (18 cells in the current domain), so it stays bounded on the full Gold
    # cohort and gives training/runtime an identical deterministic contract.
    group_index = pd.MultiIndex.from_frame(result[spatial_keys])
    group_codes, group_levels = pd.factorize(group_index, sort=False)
    cell_index = pd.MultiIndex.from_frame(result[["latitude", "longitude"]])
    cell_codes, cell_levels = pd.factorize(cell_index, sort=True)
    coordinates = np.asarray(cell_levels.tolist(), dtype=float)
    latitudes, longitudes = coordinates[:, 0], coordinates[:, 1]

    def native_step(values: np.ndarray) -> float:
        unique = np.unique(values)
        differences = np.diff(unique)
        positive = differences[differences > 1e-9]
        return float(positive.min()) if positive.size else 0.0

    latitude_step = native_step(latitudes)
    longitude_step = native_step(longitudes)
    latitude_limit = latitude_step * 1.01 + 1e-9
    longitude_limit = longitude_step * 1.01 + 1e-9
    neighbour_mask = (
        (np.abs(latitudes[:, None] - latitudes[None, :]) <= latitude_limit)
        & (np.abs(longitudes[:, None] - longitudes[None, :]) <= longitude_limit)
    )
    # With one unique coordinate along an axis, equality on that axis is the
    # only valid neighbourhood relation (the zero limit above enforces it).
    group_count = len(group_levels)
    cell_count = len(cell_levels)

    def local_stats(
        source: str,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        matrix = np.full((group_count, cell_count), np.nan, dtype=float)
        matrix[group_codes, cell_codes] = pd.to_numeric(
            result[source], errors="coerce"
        ).to_numpy(dtype=float)
        finite = np.isfinite(matrix)
        values = np.where(finite, matrix, 0.0)
        counts = finite.astype(float) @ neighbour_mask.T.astype(float)
        sums = values @ neighbour_mask.T.astype(float)
        square_sums = (values * values) @ neighbour_mask.T.astype(float)
        means = np.divide(sums, counts, out=np.zeros_like(sums), where=counts > 0)
        variances = np.divide(
            square_sums, counts, out=np.zeros_like(square_sums), where=counts > 0
        ) - means * means
        maxima = np.full_like(means, np.nan)
        for cell in range(cell_count):
            neighbours = neighbour_mask[cell]
            subset = matrix[:, neighbours]
            with np.errstate(all="ignore"):
                maxima[:, cell] = np.nanmax(subset, axis=1)
        return matrix, counts, means, np.sqrt(np.maximum(variances, 0.0)), maxima

    tp_matrix, local_counts, tp_mean, tp_std, tp_max = local_stats("_raw_tp_context")
    result["raw_local_neighbor_count"] = local_counts[group_codes, cell_codes]
    result["raw_tp_local_mean"] = tp_mean[group_codes, cell_codes]
    result["raw_tp_local_max"] = tp_max[group_codes, cell_codes]
    result["raw_tp_local_std"] = tp_std[group_codes, cell_codes]
    for threshold, suffix in ((0.1, "0_1"), (1.0, "1"), (5.0, "5"), (10.0, "10")):
        event = (tp_matrix >= threshold) & np.isfinite(tp_matrix)
        event_counts = event.astype(float) @ neighbour_mask.T.astype(float)
        fraction = np.divide(
            event_counts,
            local_counts,
            out=np.zeros_like(event_counts),
            where=local_counts > 0,
        )
        result[f"raw_tp_local_wet_fraction_{suffix}mm"] = fraction[
            group_codes, cell_codes
        ]
    for source, prefix in (
        ("feature_tcw", "raw_tcw"),
        ("feature_q_850hpa", "raw_q850"),
        ("feature_tcc", "raw_tcc"),
    ):
        _, _, local_mean, _, local_max = local_stats(source)
        result[f"{prefix}_local_mean"] = local_mean[group_codes, cell_codes]
        result[f"{prefix}_local_max"] = local_max[group_codes, cell_codes]
    return result.drop(columns=["_raw_tp_context", "_context_order"])


def solar_interval_features(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Return daylight fraction and maximum cos(zenith) for each 6-hour interval.

    SSR is a six-hour accumulation ending at ``valid_time_utc``.  Testing only
    the sun position at the interval end would incorrectly zero intervals that
    contain sunrise or sunset, so the deterministic NOAA solar-position
    approximation is evaluated at the six hourly midpoints.  The calculation
    uses forecast-valid time and location only; it cannot leak ERA5 labels.
    """
    valid = pd.to_datetime(frame["valid_time_utc"], utc=True)
    latitude = np.deg2rad(pd.to_numeric(frame["latitude"], errors="raise").to_numpy(dtype=float))
    longitude = pd.to_numeric(frame["longitude"], errors="raise").to_numpy(dtype=float)
    daylight_count = np.zeros(len(frame), dtype=np.int8)
    maximum_cosine = np.full(len(frame), -1.0, dtype=float)
    for hours_before_valid in (5.5, 4.5, 3.5, 2.5, 1.5, 0.5):
        timestamp = valid - pd.to_timedelta(hours_before_valid, unit="h")
        day_of_year = timestamp.dt.dayofyear.to_numpy(dtype=float)
        utc_hour = (
            timestamp.dt.hour.to_numpy(dtype=float)
            + timestamp.dt.minute.to_numpy(dtype=float) / 60.0
            + timestamp.dt.second.to_numpy(dtype=float) / 3600.0
        )
        fractional_year = 2.0 * np.pi / 365.0 * (day_of_year - 1.0 + (utc_hour - 12.0) / 24.0)
        equation_of_time = 229.18 * (
            0.000075
            + 0.001868 * np.cos(fractional_year)
            - 0.032077 * np.sin(fractional_year)
            - 0.014615 * np.cos(2.0 * fractional_year)
            - 0.040849 * np.sin(2.0 * fractional_year)
        )
        declination = (
            0.006918
            - 0.399912 * np.cos(fractional_year)
            + 0.070257 * np.sin(fractional_year)
            - 0.006758 * np.cos(2.0 * fractional_year)
            + 0.000907 * np.sin(2.0 * fractional_year)
            - 0.002697 * np.cos(3.0 * fractional_year)
            + 0.001480 * np.sin(3.0 * fractional_year)
        )
        true_solar_minutes = (utc_hour * 60.0 + equation_of_time + 4.0 * longitude) % 1440.0
        hour_angle = np.deg2rad(true_solar_minutes / 4.0 - 180.0)
        cosine = (
            np.sin(latitude) * np.sin(declination)
            + np.cos(latitude) * np.cos(declination) * np.cos(hour_angle)
        )
        daylight_count += cosine > 0.0
        maximum_cosine = np.maximum(maximum_cosine, cosine)
    return daylight_count.astype(float) / 6.0, maximum_cosine


def apply_ssr_physical_guard(frame: pd.DataFrame, prediction: np.ndarray) -> np.ndarray:
    """Enforce non-negative SSR and exact zero for wholly dark intervals."""
    values = np.maximum(np.asarray(prediction, dtype=float), 0.0)
    if "solar_daylight_fraction_6h" in frame:
        daylight = pd.to_numeric(frame["solar_daylight_fraction_6h"], errors="raise").to_numpy(dtype=float)
    else:
        daylight, _ = solar_interval_features(frame)
    return np.where(daylight <= 0.0, 0.0, values)


def add_derived_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Add deterministic cyclic issue-time features used by every model.

    Month/day alone make December and January look far apart.  The paired
    sine/cosine representation preserves that calendar adjacency without
    using any information after forecast issue time.
    """
    result = frame.copy()
    issue = pd.to_datetime(result["run_time_utc"], utc=True)
    month_angle = 2.0 * np.pi * (issue.dt.month.to_numpy(dtype=float) - 1.0) / 12.0
    doy_angle = 2.0 * np.pi * (issue.dt.dayofyear.to_numpy(dtype=float) - 1.0) / 365.25
    hour_angle = 2.0 * np.pi * issue.dt.hour.to_numpy(dtype=float) / 24.0
    result["run_month_sin"] = np.sin(month_angle)
    result["run_month_cos"] = np.cos(month_angle)
    result["run_doy_sin"] = np.sin(doy_angle)
    result["run_doy_cos"] = np.cos(doy_angle)
    result["run_hour_sin"] = np.sin(hour_angle)
    result["run_hour_cos"] = np.cos(hour_angle)
    valid = pd.to_datetime(result["valid_time_utc"], utc=True)
    valid_hour_angle = 2.0 * np.pi * valid.dt.hour.to_numpy(dtype=float) / 24.0
    result["valid_hour_sin"] = np.sin(valid_hour_angle)
    result["valid_hour_cos"] = np.cos(valid_hour_angle)
    daylight, maximum_cosine = solar_interval_features(result)
    result["solar_daylight_fraction_6h"] = daylight
    result["solar_max_cos_zenith_6h"] = maximum_cosine

    # Physically interpretable NWP-only diagnostics.  These use forecast
    # predictors available at issue time, never ERA5 labels.  Explicit
    # transforms help the bounded tree search represent skewed precipitation
    # and coupled thermodynamic quantities without inventing observations.
    u10 = result["feature_10u"].to_numpy(dtype=float)
    v10 = result["feature_10v"].to_numpy(dtype=float)
    u850 = result["feature_u_850hpa"].to_numpy(dtype=float)
    v850 = result["feature_v_850hpa"].to_numpy(dtype=float)
    temperature = result["feature_2t"].to_numpy(dtype=float)
    dewpoint = np.minimum(result["feature_2d"].to_numpy(dtype=float), temperature)
    temperature_c = temperature - 273.15
    dewpoint_c = dewpoint - 273.15
    exponent = (
        17.625 * dewpoint_c / (243.04 + dewpoint_c)
        - 17.625 * temperature_c / (243.04 + temperature_c)
    )
    raw_tp = np.maximum(result["feature_tp"].to_numpy(dtype=float), 0.0)
    raw_tcw = np.maximum(result["feature_tcw"].to_numpy(dtype=float), 0.0)
    result["raw_wind_speed_10m"] = np.hypot(u10, v10)
    result["raw_wind_speed_850hpa"] = np.hypot(u850, v850)
    result["raw_dewpoint_depression_2m"] = temperature - dewpoint
    result["raw_relative_humidity_2m"] = np.clip(100.0 * np.exp(exponent), 0.0, 100.0)
    result["raw_net_radiation_6h"] = (
        result["feature_ssr"].to_numpy(dtype=float)
        + result["feature_str"].to_numpy(dtype=float)
    )
    result["raw_tp_log1p"] = np.log1p(raw_tp)
    result["raw_tcw_log1p"] = np.log1p(raw_tcw)
    for threshold, suffix in ((0.1, "0_1"), (1.0, "1"), (5.0, "5"), (10.0, "10")):
        result[f"raw_tp_ge_{suffix}mm"] = (raw_tp >= threshold).astype(np.int8)
    targets = result["target"].astype(str) if "target" in result else pd.Series([], dtype=str)
    if not targets.empty and targets.eq("tp").any():
        rain_mask = targets.eq("tp")
        rain_context = add_rain_context_features(result.loc[rain_mask])
        for column in RAIN_CONTEXT_COLUMNS:
            # Non-rain rows never enter an occurrence head. Zero keeps the
            # mixed-target frame finite without implying a rain observation.
            result[column] = 0.0
            result.loc[rain_mask, column] = rain_context[column].to_numpy(dtype=float)
    return result


def validate_frame(frame: pd.DataFrame, config: dict[str, Any]) -> None:
    required = set(config["dataset"]["required_columns"] + config["dataset"]["feature_columns"])
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"training frame missing columns: {missing}")
    if frame.empty:
        raise ValueError("training frame is empty")
    targets = set(config["dataset"]["targets"])
    unknown = sorted(set(frame["target"].astype(str)) - targets)
    if unknown:
        raise ValueError(f"unknown targets: {unknown}")
    numeric = ["lead_time_hours", "latitude", "longitude", "run_month", "run_day", "tigge_value", "era5_value", "target_error", *config["dataset"]["feature_columns"]]
    values = frame[numeric].apply(pd.to_numeric, errors="raise").to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("training frame contains NaN or infinity")
    run_time = pd.to_datetime(frame["run_time_utc"], utc=True)
    valid_time = pd.to_datetime(frame["valid_time_utc"], utc=True)
    if not (valid_time == run_time + pd.to_timedelta(frame["lead_time_hours"], unit="h")).all():
        raise ValueError("valid_time_utc must equal run_time_utc + lead_time_hours")
    reference = frame["era5_value"].to_numpy(dtype=float)
    raw = frame["tigge_value"].to_numpy(dtype=float)
    correction = frame["target_error"].to_numpy(dtype=float)
    expected = reference - raw
    # Gold rows are float32. Bound the permitted residual by float32
    # subtraction rounding at the magnitude of the two operands, rather than
    # by the (possibly near-zero) correction itself.
    rounding_bound = np.maximum(1e-3, 2 * np.finfo(np.float32).eps * (np.abs(reference) + np.abs(raw)))
    if (np.abs(correction - expected) > rounding_bound).any():
        raise ValueError("target_error must equal era5_value - tigge_value")


def assign_split(frame: pd.DataFrame, config: dict[str, Any]) -> pd.Series:
    split = config["split"]
    issue = pd.to_datetime(frame["run_time_utc"], utc=True)
    train_end = pd.Timestamp(split["train_end_exclusive"])
    validation_start = pd.Timestamp(split["validation_start_inclusive"])
    validation_end = pd.Timestamp(split["validation_end_exclusive"])
    test_start = pd.Timestamp(split["test_start_inclusive"])
    test_end = pd.Timestamp(split["test_end_exclusive"])
    labels = np.select(
        [issue < train_end, (issue >= validation_start) & (issue < validation_end), (issue >= test_start) & (issue < test_end)],
        ["train", "validation", "test"], default="purged_or_outside_window",
    )
    return pd.Series(labels, index=frame.index, dtype="string")


def validate_no_overlap(frame: pd.DataFrame, split: pd.Series, config: dict[str, Any]) -> None:
    work = frame[["run_time_utc", "valid_time_utc"]].copy()
    work["split"] = split
    work = work[work["split"].isin(["train", "validation", "test"])]
    horizon = pd.Timedelta(hours=int(config["split"]["purge_hours"]))
    for left, right in [("train", "validation"), ("validation", "test")]:
        left_issues = pd.to_datetime(work.loc[work["split"] == left, "run_time_utc"], utc=True)
        right_issues = pd.to_datetime(work.loc[work["split"] == right, "run_time_utc"], utc=True)
        if not left_issues.empty and not right_issues.empty and left_issues.max() + horizon > right_issues.min():
            raise ValueError(f"{left}/{right} issue-time embargo is shorter than {horizon}")
        left_valid = pd.to_datetime(work.loc[work["split"] == left, "valid_time_utc"], utc=True)
        right_valid = pd.to_datetime(work.loc[work["split"] == right, "valid_time_utc"], utc=True)
        if not left_valid.empty and not right_valid.empty and left_valid.max() >= right_valid.min():
            raise ValueError(f"{left}/{right} have overlapping valid times")


def rain_labels(frame: pd.DataFrame, threshold: float) -> pd.DataFrame:
    rain = frame.loc[frame["target"].astype(str).eq("tp")].copy()
    rain["rain_occurs"] = rain["era5_value"].to_numpy(dtype=float) >= threshold
    rain["rain_amount_log1p"] = np.log1p(np.clip(rain["era5_value"].to_numpy(dtype=float), 0.0, None))
    rain["raw_occurs"] = rain["tigge_value"].to_numpy(dtype=float) >= threshold
    return rain


def rain_event_suffix(threshold_mm_6h: float) -> str:
    """Stable column suffix for a fixed meteorological exceedance threshold."""
    value = f"{float(threshold_mm_6h):g}".replace("-", "m").replace(".", "_")
    return f"{value}mm"


def rain_event_probability_column(threshold_mm_6h: float) -> str:
    return f"candidate_event_probability_{rain_event_suffix(threshold_mm_6h)}"


def rain_event_column(threshold_mm_6h: float) -> str:
    return f"candidate_event_{rain_event_suffix(threshold_mm_6h)}"

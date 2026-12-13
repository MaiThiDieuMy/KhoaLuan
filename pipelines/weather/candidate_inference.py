"""Fail-closed inference adapter for seven-target Kaggle Weather MOS candidates.

This module is intentionally separate from the active ``artifacts/weather``
adapter.  Loading or evaluating a candidate never changes the configured
production release and never writes a forecast to PostgreSQL.  A candidate is
accepted here only when its package checksums, feature order, target set,
scikit-learn version and physical constraints all validate.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn


TARGETS = {"10u", "10v", "2d", "2t", "ssr", "str", "tp"}
BASE_FEATURES = [
    "feature_10u", "feature_10v", "feature_2d", "feature_2t",
    "feature_gh_500hpa", "feature_q_850hpa", "feature_sp", "feature_ssr",
    "feature_str", "feature_t_850hpa", "feature_tcc", "feature_tcw",
    "feature_tp", "feature_u_850hpa", "feature_v_850hpa",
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
RUNTIME_FILES = [
    "candidate_spec.json",
    "continuous_models.joblib",
    "continuous_calibration.json",
    "rain_occurrence_model.joblib",
    "rain_amount_model.joblib",
    "rain_probability_calibrator.joblib",
    "rain_amount_calibrator.joblib",
    "validation_event_route_selection.csv",
    "validation_rain_amount_lead_blend.csv",
]


class CandidateArtifactError(ValueError):
    """The candidate cannot be trusted or lacks the supported schema-9+ contract."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise CandidateArtifactError(f"Missing candidate file: {path}") from error
    except json.JSONDecodeError as error:
        raise CandidateArtifactError(f"Invalid candidate JSON: {path}") from error
    if not isinstance(value, dict):
        raise CandidateArtifactError(f"Candidate JSON must contain an object: {path}")
    return value


def _threshold_key(value: float) -> str:
    return f"{float(value):g}"


def _event_suffix(value: float) -> str:
    return f"{_threshold_key(value).replace('.', '_')}mm"


def _solar_interval_features(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """NOAA-style solar geometry at six hourly interval midpoints."""

    valid = pd.to_datetime(frame["valid_time_utc"], utc=True)
    latitude = np.deg2rad(pd.to_numeric(frame["latitude"], errors="raise").to_numpy(float))
    longitude = pd.to_numeric(frame["longitude"], errors="raise").to_numpy(float)
    daylight_count = np.zeros(len(frame), dtype=np.int8)
    maximum_cosine = np.full(len(frame), -1.0, dtype=float)
    for hours_before_valid in (5.5, 4.5, 3.5, 2.5, 1.5, 0.5):
        timestamp = valid - pd.to_timedelta(hours_before_valid, unit="h")
        day = timestamp.dt.dayofyear.to_numpy(float)
        hour = (
            timestamp.dt.hour.to_numpy(float)
            + timestamp.dt.minute.to_numpy(float) / 60.0
            + timestamp.dt.second.to_numpy(float) / 3600.0
        )
        gamma = 2.0 * np.pi / 365.0 * (day - 1.0 + (hour - 12.0) / 24.0)
        equation = 229.18 * (
            0.000075 + 0.001868 * np.cos(gamma) - 0.032077 * np.sin(gamma)
            - 0.014615 * np.cos(2.0 * gamma) - 0.040849 * np.sin(2.0 * gamma)
        )
        declination = (
            0.006918 - 0.399912 * np.cos(gamma) + 0.070257 * np.sin(gamma)
            - 0.006758 * np.cos(2.0 * gamma) + 0.000907 * np.sin(2.0 * gamma)
            - 0.002697 * np.cos(3.0 * gamma) + 0.001480 * np.sin(3.0 * gamma)
        )
        solar_minutes = (hour * 60.0 + equation + 4.0 * longitude) % 1440.0
        hour_angle = np.deg2rad(solar_minutes / 4.0 - 180.0)
        cosine = (
            np.sin(latitude) * np.sin(declination)
            + np.cos(latitude) * np.cos(declination) * np.cos(hour_angle)
        )
        daylight_count += cosine > 0.0
        maximum_cosine = np.maximum(maximum_cosine, cosine)
    return daylight_count.astype(float) / 6.0, maximum_cosine


def _add_rain_context_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Recreate issue-time rain context without using observations."""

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

    latitude_limit = native_step(latitudes) * 1.01 + 1e-9
    longitude_limit = native_step(longitudes) * 1.01 + 1e-9
    neighbour_mask = (
        (np.abs(latitudes[:, None] - latitudes[None, :]) <= latitude_limit)
        & (np.abs(longitudes[:, None] - longitudes[None, :]) <= longitude_limit)
    )
    group_count, cell_count = len(group_levels), len(cell_levels)
    neighbour_float = neighbour_mask.T.astype(float)

    def local_stats(source: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        matrix = np.full((group_count, cell_count), np.nan, dtype=float)
        matrix[group_codes, cell_codes] = pd.to_numeric(
            result[source], errors="coerce"
        ).to_numpy(dtype=float)
        finite = np.isfinite(matrix)
        values = np.where(finite, matrix, 0.0)
        counts = finite.astype(float) @ neighbour_float
        sums = values @ neighbour_float
        square_sums = (values * values) @ neighbour_float
        means = np.divide(sums, counts, out=np.zeros_like(sums), where=counts > 0)
        variances = np.divide(
            square_sums, counts, out=np.zeros_like(square_sums), where=counts > 0
        ) - means * means
        maxima = np.full_like(means, np.nan)
        for cell in range(cell_count):
            with np.errstate(all="ignore"):
                maxima[:, cell] = np.nanmax(matrix[:, neighbour_mask[cell]], axis=1)
        return matrix, counts, means, np.sqrt(np.maximum(variances, 0.0)), maxima

    tp_matrix, local_counts, tp_mean, tp_std, tp_max = local_stats("_raw_tp_context")
    result["raw_local_neighbor_count"] = local_counts[group_codes, cell_codes]
    result["raw_tp_local_mean"] = tp_mean[group_codes, cell_codes]
    result["raw_tp_local_max"] = tp_max[group_codes, cell_codes]
    result["raw_tp_local_std"] = tp_std[group_codes, cell_codes]
    for threshold, suffix in ((0.1, "0_1"), (1.0, "1"), (5.0, "5"), (10.0, "10")):
        event = (tp_matrix >= threshold) & np.isfinite(tp_matrix)
        event_counts = event.astype(float) @ neighbour_float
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


def add_candidate_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Build deterministic NWP/time features used by schema-9+ candidates."""

    result = frame.copy()
    if "run_time_utc" not in result and "run_time" in result:
        result["run_time_utc"] = result["run_time"]
    if "valid_time_utc" not in result and "valid_time" in result:
        result["valid_time_utc"] = result["valid_time"]
    if "run_time_utc" not in result or "valid_time_utc" not in result:
        raise CandidateArtifactError("Candidate input requires run_time[_utc] and valid_time[_utc].")
    issue = pd.to_datetime(result["run_time_utc"], utc=True)
    valid = pd.to_datetime(result["valid_time_utc"], utc=True)
    expected_valid = issue + pd.to_timedelta(result["lead_time_hours"], unit="h")
    if not (valid == expected_valid).all():
        raise CandidateArtifactError("valid_time_utc must equal run_time_utc + lead_time_hours.")
    result["run_month"] = issue.dt.month
    result["run_day"] = issue.dt.day
    month_angle = 2.0 * np.pi * (issue.dt.month.to_numpy(float) - 1.0) / 12.0
    doy_angle = 2.0 * np.pi * (issue.dt.dayofyear.to_numpy(float) - 1.0) / 365.25
    run_hour_angle = 2.0 * np.pi * issue.dt.hour.to_numpy(float) / 24.0
    valid_hour_angle = 2.0 * np.pi * valid.dt.hour.to_numpy(float) / 24.0
    result["run_month_sin"], result["run_month_cos"] = np.sin(month_angle), np.cos(month_angle)
    result["run_doy_sin"], result["run_doy_cos"] = np.sin(doy_angle), np.cos(doy_angle)
    result["run_hour_sin"], result["run_hour_cos"] = np.sin(run_hour_angle), np.cos(run_hour_angle)
    result["valid_hour_sin"], result["valid_hour_cos"] = np.sin(valid_hour_angle), np.cos(valid_hour_angle)
    result["solar_daylight_fraction_6h"], result["solar_max_cos_zenith_6h"] = _solar_interval_features(result)

    missing = sorted(set(BASE_FEATURES) - set(result.columns))
    if missing:
        raise CandidateArtifactError(f"Candidate input lacks NWP features: {missing}")
    u10, v10 = result["feature_10u"].to_numpy(float), result["feature_10v"].to_numpy(float)
    u850, v850 = result["feature_u_850hpa"].to_numpy(float), result["feature_v_850hpa"].to_numpy(float)
    temperature = result["feature_2t"].to_numpy(float)
    dewpoint = np.minimum(result["feature_2d"].to_numpy(float), temperature)
    temperature_c, dewpoint_c = temperature - 273.15, dewpoint - 273.15
    exponent = 17.625 * dewpoint_c / (243.04 + dewpoint_c) - 17.625 * temperature_c / (243.04 + temperature_c)
    raw_tp = np.maximum(result["feature_tp"].to_numpy(float), 0.0)
    raw_tcw = np.maximum(result["feature_tcw"].to_numpy(float), 0.0)
    result["raw_wind_speed_10m"] = np.hypot(u10, v10)
    result["raw_wind_speed_850hpa"] = np.hypot(u850, v850)
    result["raw_dewpoint_depression_2m"] = temperature - dewpoint
    result["raw_relative_humidity_2m"] = np.clip(100.0 * np.exp(exponent), 0.0, 100.0)
    result["raw_net_radiation_6h"] = result["feature_ssr"].to_numpy(float) + result["feature_str"].to_numpy(float)
    result["raw_tp_log1p"], result["raw_tcw_log1p"] = np.log1p(raw_tp), np.log1p(raw_tcw)
    for threshold, suffix in ((0.1, "0_1"), (1.0, "1"), (5.0, "5"), (10.0, "10")):
        result[f"raw_tp_ge_{suffix}mm"] = (raw_tp >= threshold).astype(np.int8)
    if "target" in result:
        rain_mask = result["target"].astype(str).eq("tp")
        if rain_mask.any():
            rain_context = _add_rain_context_features(result.loc[rain_mask])
            for column in RAIN_CONTEXT_COLUMNS:
                # Non-rain rows never enter an occurrence head. Keeping them
                # finite preserves the mixed seven-target inference frame.
                result[column] = 0.0
                result.loc[rain_mask, column] = rain_context[column].to_numpy(dtype=float)
    return result


def _project_probabilities(values: dict[str, np.ndarray], thresholds: list[float]) -> dict[str, np.ndarray]:
    ordered = sorted(thresholds)
    matrix = np.column_stack([np.clip(values[_threshold_key(value)], 0.0, 1.0) for value in ordered])
    matrix = np.minimum.accumulate(matrix, axis=1)
    return {_threshold_key(value): matrix[:, index] for index, value in enumerate(ordered)}


def _occurrence_probabilities(
    artifact: dict[str, Any],
    frame: pd.DataFrame,
    columns: list[str],
    thresholds: list[float],
) -> dict[str, np.ndarray]:
    """Return unconditional exceedance probabilities for an artifact family."""

    ordered = sorted(float(value) for value in thresholds)
    if artifact.get("family") == "conditional_exceedance_hgb":
        if artifact.get("feature_columns") != list(columns):
            raise CandidateArtifactError(
                "Conditional occurrence feature order differs from candidate spec."
            )
        artifact_thresholds = [
            float(value) for value in artifact.get("thresholds_mm_6h", [])
        ]
        if artifact_thresholds != ordered:
            raise CandidateArtifactError(
                "Conditional occurrence thresholds differ from candidate spec."
            )
        heads = artifact.get("heads", {})
        if set(heads) != {_threshold_key(value) for value in ordered}:
            raise CandidateArtifactError(
                "Conditional occurrence artifact lacks one or more hurdle heads."
            )
        cumulative = np.ones(len(frame), dtype=float)
        result: dict[str, np.ndarray] = {}
        for event_threshold in ordered:
            key = _threshold_key(event_threshold)
            conditional = np.asarray(
                heads[key].predict_proba(frame[columns])[:, 1], dtype=float
            )
            cumulative = cumulative * np.clip(conditional, 0.0, 1.0)
            result[key] = cumulative.copy()
        return result
    if artifact.get("family") == "shared_threshold_logistic_sgd":
        if artifact.get("feature_columns") != list(columns):
            raise CandidateArtifactError(
                "Shared occurrence feature order differs from candidate spec."
            )
        base = artifact["scaler"].transform(frame[columns].to_numpy(dtype=float))
        return {
            _threshold_key(value): np.asarray(
                artifact["model"].predict_proba(
                    np.column_stack(
                        [base, np.full((len(base), 1), np.log1p(value), dtype=float)]
                    )
                )[:, 1],
                dtype=float,
            )
            for value in ordered
        }
    if artifact.get("family") == "ordered_category_classifier":
        if artifact.get("feature_columns") != list(columns):
            raise CandidateArtifactError(
                "Ordered-category occurrence feature order differs from candidate spec."
            )
        artifact_thresholds = [
            float(value) for value in artifact.get("thresholds_mm_6h", [])
        ]
        if artifact_thresholds != ordered:
            raise CandidateArtifactError(
                "Ordered-category occurrence thresholds differ from candidate spec."
            )
        model = artifact.get("model")
        expected_classes = np.arange(len(ordered) + 1, dtype=int)
        if model is None or not np.array_equal(
            np.asarray(getattr(model, "classes_", []), dtype=int), expected_classes
        ):
            raise CandidateArtifactError(
                "Ordered-category occurrence classes differ from candidate spec."
            )
        category_probability = np.asarray(
            model.predict_proba(frame[columns]), dtype=float
        )
        if category_probability.shape != (len(frame), len(expected_classes)):
            raise CandidateArtifactError(
                "Ordered-category occurrence returned an invalid probability matrix."
            )
        category_probability = np.clip(category_probability, 0.0, 1.0)
        totals = category_probability.sum(axis=1, keepdims=True)
        category_probability = np.divide(
            category_probability,
            totals,
            out=np.full_like(category_probability, 1.0 / len(expected_classes)),
            where=totals > 0.0,
        )
        return {
            _threshold_key(value): category_probability[:, index + 1 :].sum(axis=1)
            for index, value in enumerate(ordered)
        }
    keys = {_threshold_key(value) for value in ordered}
    if set(artifact) != keys:
        raise CandidateArtifactError(
            "Rain occurrence artifact does not match declared thresholds."
        )
    return {
        key: np.asarray(
            artifact[key].predict_proba(frame[columns])[:, 1], dtype=float
        )
        for key in keys
    }


def _event_decisions(
    probabilities: dict[str, np.ndarray], thresholds: list[float], decisions: dict[str, float],
    raw: np.ndarray, route: str,
) -> dict[str, np.ndarray]:
    ordered = sorted(thresholds)
    head = np.column_stack([
        probabilities[_threshold_key(value)] >= float(decisions[_threshold_key(value)])
        for value in ordered
    ])
    head = np.maximum.accumulate(head[:, ::-1], axis=1)[:, ::-1]
    raw_matrix = np.column_stack([np.maximum(raw, 0.0) >= value for value in ordered])
    if route == "raw":
        selected = raw_matrix
    elif route == "calibrated_head":
        selected = head
    elif route == "calibrated_head_or_raw":
        selected = head | raw_matrix
    else:
        raise CandidateArtifactError(f"Unknown event_decision_route={route!r}.")
    selected = np.maximum.accumulate(selected[:, ::-1], axis=1)[:, ::-1]
    return {_threshold_key(value): selected[:, index] for index, value in enumerate(ordered)}


class CandidateWeatherCorrector:
    """Load and run a verified seven-target candidate without activating it."""

    def __init__(self, artifact_dir: str | Path, *, verify_checksums: bool = True) -> None:
        self.root = Path(artifact_dir)
        self.spec = _load_json(self.root / "candidate_spec.json")
        schema = int(self.spec.get("schema_version", 0))
        if schema < 9:
            raise CandidateArtifactError(
                f"Candidate schema {schema} is unsupported; runtime requires schema >= 9."
            )
        missing = [name for name in RUNTIME_FILES if not (self.root / name).is_file()]
        if missing:
            raise CandidateArtifactError(f"Candidate runtime files are missing: {missing}")
        if verify_checksums:
            self._verify_checksums()
        if self.spec.get("sklearn_version") != sklearn.__version__:
            raise CandidateArtifactError(
                f"Candidate requires scikit-learn {self.spec.get('sklearn_version')}; runtime has {sklearn.__version__}."
            )
        if set(self.spec.get("targets", [])) != TARGETS:
            raise CandidateArtifactError("Candidate must declare exactly the seven Weather targets.")
        self.columns = list(self.spec.get("feature_columns", []))
        if not self.columns or len(self.columns) != len(set(self.columns)):
            raise CandidateArtifactError("Candidate feature_columns are empty or duplicated.")
        self.occurrence_columns = list(
            self.spec.get("occurrence_feature_columns") or self.columns
        )
        if not self.occurrence_columns or len(self.occurrence_columns) != len(set(self.occurrence_columns)):
            raise CandidateArtifactError("Candidate occurrence_feature_columns are empty or duplicated.")
        unsupported_occurrence = sorted(
            set(self.occurrence_columns) - set([*self.columns, *RAIN_CONTEXT_COLUMNS])
        )
        if unsupported_occurrence:
            raise CandidateArtifactError(
                f"Candidate occurrence features are unsupported at runtime: {unsupported_occurrence}"
            )
        self.continuous_models = joblib.load(self.root / "continuous_models.joblib")
        if set(self.continuous_models) != TARGETS - {"tp"}:
            raise CandidateArtifactError("Continuous models do not cover exactly the six non-rain targets.")
        self.occurrence = joblib.load(self.root / "rain_occurrence_model.joblib")
        self.amount = joblib.load(self.root / "rain_amount_model.joblib")
        self.probability_calibrator = joblib.load(self.root / "rain_probability_calibrator.joblib")
        self.amount_calibrator = joblib.load(self.root / "rain_amount_calibrator.joblib")
        self.calibrations = _load_json(self.root / "continuous_calibration.json")

    def _verify_checksums(self) -> None:
        release_manifest = self.root / "release_manifest.json"
        if release_manifest.is_file():
            checksums = _load_json(release_manifest).get("files")
            if not isinstance(checksums, dict):
                raise CandidateArtifactError("release_manifest.json has no files checksum object.")
            names = RUNTIME_FILES
        else:
            checksums = _load_json(self.root / "checksums.json")
            # The Kaggle artifact checksum file covers model payloads only.  A
            # prepared runtime release adds a manifest that also signs spec and
            # route-selection files.
            names = list(checksums)
        missing_hashes = [name for name in names if not isinstance(checksums.get(name), str)]
        if missing_hashes:
            raise CandidateArtifactError(f"Candidate checksum manifest lacks: {missing_hashes}")
        mismatches = [name for name in names if not (self.root / name).is_file() or _sha256(self.root / name) != checksums[name]]
        if mismatches:
            raise CandidateArtifactError(f"Candidate checksum mismatch: {mismatches}")

    def _validated_frame(self, frame: pd.DataFrame) -> pd.DataFrame:
        if frame.empty:
            raise CandidateArtifactError("Candidate inference request is empty.")
        required = {"target", "tigge_value", "lead_time_hours", "latitude", "longitude", *BASE_FEATURES}
        missing = sorted(required - set(frame.columns))
        if missing:
            raise CandidateArtifactError(f"Candidate input is missing columns: {missing}")
        result = add_candidate_features(frame)
        result["target"] = result["target"].astype(str).str.strip()
        unknown = sorted(set(result["target"]) - TARGETS)
        if unknown:
            raise CandidateArtifactError(f"Unknown candidate targets: {unknown}")
        if not result["lead_time_hours"].between(6, 360).all():
            raise CandidateArtifactError("Candidate lead time is outside 6..360 hours.")
        missing_features = sorted(set([*self.columns, *self.occurrence_columns]) - set(result.columns))
        if missing_features:
            raise CandidateArtifactError(f"Derived candidate features are missing: {missing_features}")
        numeric = list(dict.fromkeys([
            *self.columns,
            *self.occurrence_columns,
            "tigge_value",
            "lead_time_hours",
            "latitude",
            "longitude",
        ]))
        values = result[numeric].apply(pd.to_numeric, errors="raise").to_numpy(float)
        if not np.isfinite(values).all():
            raise CandidateArtifactError("Candidate input contains NaN or infinity.")
        return result

    def predict(self, frame: pd.DataFrame) -> pd.DataFrame:
        work = self._validated_frame(frame).reset_index(drop=True)
        output = work[["target", "lead_time_hours", "latitude", "longitude", "tigge_value"]].copy()
        output["candidate_model_correction"] = 0.0
        output["corrected_value"] = output["tigge_value"].to_numpy(float)
        output["candidate_probability"] = np.nan
        thresholds = sorted(float(value) for value in self.spec["event_thresholds_mm_6h"])
        for threshold in thresholds:
            output[f"candidate_event_probability_{_event_suffix(threshold)}"] = np.nan
            output[f"candidate_event_{_event_suffix(threshold)}"] = pd.Series([None] * len(output), dtype="object")

        for target, model in self.continuous_models.items():
            mask = work["target"].eq(target)
            target_frame = work.loc[mask]
            model_correction = np.asarray(model.predict(target_frame[self.columns]), dtype=float)
            calibration = self.calibrations.get(target, {"intercept": 0.0, "slope": 1.0})
            model_correction = float(calibration["intercept"]) + float(calibration["slope"]) * model_correction
            corrected = target_frame["tigge_value"].to_numpy(float) + model_correction
            if target == "ssr":
                corrected = np.maximum(corrected, 0.0)
                night = target_frame["solar_daylight_fraction_6h"].to_numpy(float) <= 0.0
                corrected[night] = 0.0
            output.loc[mask, "candidate_model_correction"] = model_correction
            output.loc[mask, "corrected_value"] = corrected

        rain_mask = work["target"].eq("tp")
        rain = work.loc[rain_mask]
        keys = {_threshold_key(value) for value in thresholds}
        if set(self.probability_calibrator) != keys:
            raise CandidateArtifactError("Rain occurrence/calibration heads do not match declared thresholds.")
        raw_probabilities = _occurrence_probabilities(
            self.occurrence, rain, self.occurrence_columns, thresholds
        )
        probabilities = _project_probabilities(
            {
                key: np.asarray(
                    self.probability_calibrator[key].predict(raw_probabilities[key]),
                    dtype=float,
                )
                for key in keys
            },
            thresholds,
        )
        primary_key = _threshold_key(float(self.spec["threshold_mm_6h"]))
        raw_amount = np.maximum(rain["tigge_value"].to_numpy(float), 0.0)
        amount_prediction = np.asarray(self.amount.predict(rain[self.columns]), dtype=float)
        transform = str(self.spec.get("amount_target_transform", "log1p"))
        if transform == "log1p":
            conditional_raw = np.expm1(amount_prediction)
        elif transform == "identity":
            conditional_raw = amount_prediction
        else:
            raise CandidateArtifactError(f"Unknown amount target transform: {transform}")
        conditional_raw = np.maximum(conditional_raw, 0.0)
        calibration_blend = float(self.spec.get("amount_calibration_blend", 0.0))
        conditional = (
            (1.0 - calibration_blend) * conditional_raw
            + calibration_blend * np.maximum(self.amount_calibrator.predict(conditional_raw), 0.0)
        )
        route = self.spec["rain_prediction_route"]
        probability = probabilities[primary_key]
        if route["mode"] == "probability_mean":
            postprocessed = probability * conditional
        elif route["mode"] == "hard_gate":
            postprocessed = np.where(probability >= float(self.spec["decision_probability_threshold"]), conditional, 0.0)
        else:
            raise CandidateArtifactError(f"Unknown rain prediction route: {route['mode']}")
        raw_blend = float(route.get("raw_blend", 0.0))
        candidate_amount = np.maximum((1.0 - raw_blend) * postprocessed + raw_blend * raw_amount, 0.0)
        weights = self.spec["rain_amount_candidate_weight_by_lead"]
        try:
            lead_weights = np.asarray([float(weights[str(int(value))]) for value in rain["lead_time_hours"]], dtype=float)
        except KeyError as error:
            raise CandidateArtifactError(f"Rain lead blend is missing lead {error.args[0]}.") from error
        candidate_amount = np.maximum(raw_amount + lead_weights * (candidate_amount - raw_amount), 0.0)
        decisions = _event_decisions(
            probabilities, thresholds, self.spec["event_probability_thresholds"], raw_amount,
            str(self.spec["event_decision_route"]),
        )
        output.loc[rain_mask, "candidate_model_correction"] = candidate_amount - raw_amount
        output.loc[rain_mask, "corrected_value"] = candidate_amount
        output.loc[rain_mask, "candidate_probability"] = probability
        for threshold in thresholds:
            key = _threshold_key(threshold)
            suffix = _event_suffix(threshold)
            output.loc[rain_mask, f"candidate_event_probability_{suffix}"] = probabilities[key]
            output.loc[rain_mask, f"candidate_event_{suffix}"] = decisions[key]

        # Preserve the thermodynamic relationship on matching identities.  The
        # raw model correction remains separately auditable.
        identity = ["lead_time_hours", "latitude", "longitude"]
        if "run_time_utc" in work:
            output["run_time_utc"] = work["run_time_utc"].to_numpy()
            identity.insert(0, "run_time_utc")
        temperature = output.loc[output.target.eq("2t"), identity + ["corrected_value"]].rename(
            columns={"corrected_value": "candidate_2t"}
        )
        if not temperature.empty:
            dewpoint_rows = output.loc[output.target.eq("2d"), identity]
            aligned = dewpoint_rows.merge(temperature, on=identity, how="left", validate="one_to_one")
            if aligned["candidate_2t"].isna().any():
                raise CandidateArtifactError("Cannot enforce 2d <= 2t: matching candidate temperature is missing.")
            indices = output.index[output.target.eq("2d")]
            output.loc[indices, "corrected_value"] = np.minimum(
                output.loc[indices, "corrected_value"].to_numpy(float), aligned["candidate_2t"].to_numpy(float)
            )

        values = output["corrected_value"].to_numpy(float)
        if not np.isfinite(values).all():
            raise CandidateArtifactError("Candidate produced non-finite output.")
        output["predicted_error"] = output["candidate_model_correction"]
        output["applied_correction"] = values - output["tigge_value"].to_numpy(float)
        output["correction_enabled"] = True
        output["candidate_version"] = str(self.spec.get("candidate_version", "unknown"))
        output["event_decision_route"] = str(self.spec["event_decision_route"])
        return output


def verify_candidate_runtime(artifact_dir: str | Path, smoke_data: str | Path) -> dict[str, Any]:
    """Execute a real seven-target smoke inference in the pinned environment."""

    corrector = CandidateWeatherCorrector(artifact_dir)
    smoke = pd.read_parquet(smoke_data)
    output = corrector.predict(smoke)
    counts = output.groupby("target", observed=True).size().to_dict()
    if set(counts) != TARGETS:
        raise CandidateArtifactError(f"Smoke data does not exercise every target: {counts}")
    return {
        "status": "VERIFIED_CANDIDATE_NOT_REGISTERED",
        "candidate_version": corrector.spec.get("candidate_version"),
        "schema_version": corrector.spec.get("schema_version"),
        "sklearn_version": sklearn.__version__,
        "smoke_rows": int(len(output)),
        "rows_by_target": {str(key): int(value) for key, value in counts.items()},
        "event_decision_route": corrector.spec.get("event_decision_route"),
        "finite_outputs": bool(np.isfinite(output["corrected_value"].to_numpy(float)).all()),
    }

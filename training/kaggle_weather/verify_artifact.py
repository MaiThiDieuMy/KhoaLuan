"""Verify a returned candidate artifact without registering or promoting it."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

try:  # Supports both ``python verify_artifact.py`` and package imports in tests.
    from .features import add_derived_features, apply_ssr_physical_guard, load_config, model_columns, rain_event_column, rain_event_probability_column, validate_frame
except ImportError:  # pragma: no cover
    from features import add_derived_features, apply_ssr_physical_guard, load_config, model_columns, rain_event_column, rain_event_probability_column, validate_frame


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""): value.update(block)
    return value.hexdigest()


def _invert_amount(prediction: np.ndarray, transform: str) -> np.ndarray:
    values = np.asarray(prediction, dtype=float)
    if transform == "log1p":
        values = np.expm1(values)
    elif transform != "identity":
        raise ValueError(f"unknown rain amount transform in artifact: {transform}")
    return np.maximum(values, 0.0)


def _compose_amount(
    probability: np.ndarray,
    conditional: np.ndarray,
    raw: np.ndarray,
    threshold: float,
    route: dict,
) -> np.ndarray:
    mode = str(route.get("mode"))
    if mode == "hard_gate":
        postprocessed = np.where(probability >= threshold, conditional, 0.0)
    elif mode == "probability_mean":
        postprocessed = probability * conditional
    else:
        raise ValueError(f"unknown rain route in artifact: {mode}")
    raw_blend = float(route.get("raw_blend", 0.0))
    if not 0.0 <= raw_blend <= 1.0:
        raise ValueError("rain route raw_blend outside [0,1]")
    return np.maximum((1.0 - raw_blend) * postprocessed + raw_blend * raw, 0.0)


def _threshold_key(value: float) -> str:
    return f"{float(value):g}"


def _project_probabilities(probabilities: dict[str, np.ndarray], thresholds: list[float]) -> dict[str, np.ndarray]:
    ordered = sorted(float(value) for value in thresholds)
    matrix = np.column_stack([np.clip(probabilities[_threshold_key(value)], 0.0, 1.0) for value in ordered])
    matrix = np.minimum.accumulate(matrix, axis=1)
    return {_threshold_key(value): matrix[:, index] for index, value in enumerate(ordered)}


def _occurrence_probability(
    occurrence: dict, frame: pd.DataFrame, columns: list[str], threshold: float
) -> np.ndarray:
    if occurrence.get("family") == "conditional_exceedance_hgb":
        if occurrence.get("feature_columns") != columns:
            raise ValueError("conditional occurrence feature ordering differs from artifact")
        ordered = [float(value) for value in occurrence.get("thresholds_mm_6h", [])]
        requested = _threshold_key(threshold)
        cumulative = np.ones(len(frame), dtype=float)
        for value in ordered:
            key = _threshold_key(value)
            cumulative *= np.clip(
                occurrence["heads"][key].predict_proba(frame[columns])[:, 1],
                0.0,
                1.0,
            )
            if key == requested:
                return cumulative
        raise ValueError(f"conditional occurrence lacks threshold {threshold:g}")
    if occurrence.get("family") == "shared_threshold_logistic_sgd":
        if occurrence.get("feature_columns") != columns:
            raise ValueError("shared occurrence feature ordering differs from artifact")
        base = occurrence["scaler"].transform(frame[columns].to_numpy(dtype=float))
        threshold_feature = np.full((len(base), 1), np.log1p(float(threshold)))
        return occurrence["model"].predict_proba(
            np.column_stack([base, threshold_feature])
        )[:, 1]
    if occurrence.get("family") == "ordered_category_classifier":
        if occurrence.get("feature_columns") != columns:
            raise ValueError("ordered-category feature ordering differs from artifact")
        ordered = [float(value) for value in occurrence.get("thresholds_mm_6h", [])]
        try:
            threshold_index = ordered.index(float(threshold))
        except ValueError as error:
            raise ValueError(
                f"ordered-category occurrence lacks threshold {threshold:g}"
            ) from error
        expected_classes = np.arange(len(ordered) + 1, dtype=int)
        model = occurrence["model"]
        if not np.array_equal(np.asarray(model.classes_, dtype=int), expected_classes):
            raise ValueError("ordered-category classes differ from artifact")
        category_probability = np.asarray(
            model.predict_proba(frame[columns]), dtype=float
        )
        return category_probability[:, threshold_index + 1 :].sum(axis=1)
    return occurrence[_threshold_key(threshold)].predict_proba(frame[columns])[:, 1]


def _nested_decisions(probabilities: dict[str, np.ndarray], decisions: dict[str, float], thresholds: list[float]) -> dict[str, np.ndarray]:
    ordered = sorted(float(value) for value in thresholds)
    matrix = np.column_stack([
        probabilities[_threshold_key(value)] >= float(decisions[_threshold_key(value)])
        for value in ordered
    ])
    matrix = np.maximum.accumulate(matrix[:, ::-1], axis=1)[:, ::-1]
    return {_threshold_key(value): matrix[:, index] for index, value in enumerate(ordered)}


def _event_decisions_for_route(
    probabilities: dict[str, np.ndarray],
    decisions: dict[str, float],
    thresholds: list[float],
    raw_amount: np.ndarray,
    route: str,
) -> dict[str, np.ndarray]:
    ordered = sorted(float(value) for value in thresholds)
    head = _nested_decisions(probabilities, decisions, ordered)
    head_matrix = np.column_stack([head[_threshold_key(value)] for value in ordered])
    raw_values = np.maximum(np.asarray(raw_amount, dtype=float), 0.0)
    raw_matrix = np.column_stack([raw_values >= value for value in ordered])
    if route == "calibrated_head":
        matrix = head_matrix
    elif route == "raw":
        matrix = raw_matrix
    elif route == "calibrated_head_or_raw":
        matrix = head_matrix | raw_matrix
    else:
        raise ValueError(f"unknown rain event decision route in artifact: {route}")
    matrix = np.maximum.accumulate(matrix[:, ::-1], axis=1)[:, ::-1]
    return {_threshold_key(value): matrix[:, index] for index, value in enumerate(ordered)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--smoke-data", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.yaml"))
    args = parser.parse_args()
    spec_path = args.artifact_dir / "candidate_spec.json"
    if not spec_path.is_file():
        raise ValueError("candidate artifact missing: ['candidate_spec.json']")
    spec = json.loads(spec_path.read_text())
    required = ["continuous_models.joblib", "rain_occurrence_model.joblib", "rain_amount_model.joblib", "rain_probability_calibrator.joblib", "candidate_spec.json", "checksums.json", "candidate_test_predictions.parquet"]
    if int(spec.get("schema_version", 0)) >= 4:
        required.extend(["rain_amount_calibrator.joblib", "continuous_calibration.json"])
    if int(spec.get("schema_version", 0)) >= 8:
        required.append("validation_event_route_selection.csv")
    if int(spec.get("schema_version", 0)) >= 9:
        required.append("validation_rain_amount_lead_blend.csv")
    missing = [name for name in required if not (args.artifact_dir / name).is_file()]
    if missing: raise ValueError(f"candidate artifact missing: {missing}")
    checksums = json.loads((args.artifact_dir / "checksums.json").read_text())
    for name, expected in checksums.items():
        if digest(args.artifact_dir / name) != expected: raise ValueError(f"checksum mismatch: {name}")
    config = load_config(args.config); columns = model_columns(config)
    artifact_columns = spec.get("feature_columns", [])
    if int(spec.get("schema_version", 0)) >= 4 and artifact_columns != columns:
        raise ValueError("candidate feature ordering differs from training contract")
    if not set(artifact_columns) <= set(columns):
        raise ValueError("historical candidate uses unknown feature columns")
    columns = artifact_columns
    occurrence_columns = list(spec.get("occurrence_feature_columns", columns))
    if spec.get("sklearn_version") != sklearn.__version__: raise ValueError("candidate sklearn version differs from verifier runtime")
    smoke = pd.read_parquet(args.smoke_data)
    validate_frame(smoke, config)
    smoke = add_derived_features(smoke)
    missing_occurrence = sorted(set(occurrence_columns) - set(smoke.columns))
    if missing_occurrence:
        raise ValueError(f"smoke rows lack occurrence context features: {missing_occurrence}")
    required_targets = set(config["dataset"]["targets"])
    if set(spec.get("targets", [])) != required_targets:
        raise ValueError("candidate artifact does not declare exactly the seven required targets")
    if int(spec.get("schema_version", 0)) >= 5:
        coupled = spec.get("coupled_derived_validation", [])
        if {row.get("derived_field") for row in coupled} != {
            "wind_speed_10m", "relative_humidity_2m", "net_radiation_6h"
        }:
            raise ValueError("candidate artifact lacks the three coupled derived-field validation gates")
    smoke = smoke.loc[smoke.target.astype(str).isin(required_targets)].head(896)
    occurrence = joblib.load(args.artifact_dir / "rain_occurrence_model.joblib")
    amount = joblib.load(args.artifact_dir / "rain_amount_model.joblib")
    calibrator = joblib.load(args.artifact_dir / "rain_probability_calibrator.joblib")
    amount_calibrator = (
        joblib.load(args.artifact_dir / "rain_amount_calibrator.joblib")
        if int(spec.get("schema_version", 0)) >= 4
        else None
    )
    continuous_models = joblib.load(args.artifact_dir / "continuous_models.joblib")
    expected_continuous = required_targets - {"tp"}
    if set(continuous_models) != expected_continuous:
        raise ValueError("continuous candidate models do not cover the six non-rain targets")
    rain = smoke.loc[smoke.target.astype(str).eq("tp")]
    event_probabilities: dict[str, np.ndarray] = {}
    event_decisions: dict[str, np.ndarray] = {}
    if int(spec.get("schema_version", 0)) >= 7:
        event_thresholds = [float(value) for value in spec.get("event_thresholds_mm_6h", [])]
        expected_thresholds = {_threshold_key(value) for value in config["rain"]["thresholds_mm_6h"]}
        if {_threshold_key(value) for value in event_thresholds} != expected_thresholds:
            raise ValueError("candidate event thresholds differ from verification contract")
        family_occurrence = occurrence.get("family") in {
            "shared_threshold_logistic_sgd",
            "conditional_exceedance_hgb",
            "ordered_category_classifier",
        }
        if (
            (not family_occurrence and set(occurrence) != expected_thresholds)
            or set(calibrator) != expected_thresholds
        ):
            raise ValueError("candidate does not contain every threshold-specific occurrence head")
        event_probabilities = _project_probabilities(
            {
                key: np.asarray(
                    calibrator[key].predict(
                        _occurrence_probability(occurrence, rain, occurrence_columns, float(key))
                    ),
                    dtype=float,
                )
                for key in expected_thresholds
            },
            event_thresholds,
        )
        event_decisions = (
            _event_decisions_for_route(
                event_probabilities,
                spec["event_probability_thresholds"],
                event_thresholds,
                rain["tigge_value"].to_numpy(dtype=float),
                str(spec["event_decision_route"]),
            )
            if int(spec.get("schema_version", 0)) >= 8
            else _nested_decisions(
                event_probabilities, spec["event_probability_thresholds"], event_thresholds
            )
        )
        probability = event_probabilities[_threshold_key(spec["threshold_mm_6h"])]
    else:
        probability = np.asarray(calibrator.predict(occurrence.predict_proba(rain[columns])[:, 1]), dtype=float)
    amount_transform = str(spec.get("amount_target_transform", "log1p"))
    raw_conditional = _invert_amount(amount.predict(rain[columns]), amount_transform)
    if amount_calibrator is not None:
        blend = float(spec["amount_calibration_blend"])
        conditional = (1.0 - blend) * raw_conditional + blend * np.maximum(
            amount_calibrator.predict(raw_conditional), 0.0
        )
    else:
        conditional = raw_conditional
    if int(spec.get("schema_version", 0)) >= 6:
        candidate_rain = _compose_amount(
            probability,
            conditional,
            np.maximum(rain["tigge_value"].to_numpy(dtype=float), 0.0),
            float(spec["decision_probability_threshold"]),
            spec["rain_prediction_route"],
        )
        if int(spec.get("schema_version", 0)) >= 9:
            weights_by_lead = spec.get("rain_amount_candidate_weight_by_lead", {})
            lead_values = rain["lead_time_hours"].to_numpy(dtype=int)
            missing_leads = sorted(
                {str(int(value)) for value in np.unique(lead_values)} - set(weights_by_lead)
            )
            if missing_leads:
                raise ValueError(f"rain amount blend missing lead times: {missing_leads}")
            lead_weights = np.asarray(
                [weights_by_lead[str(int(value))] for value in lead_values], dtype=float
            )
            raw_rain = np.maximum(rain["tigge_value"].to_numpy(dtype=float), 0.0)
            candidate_rain = np.maximum(
                raw_rain + lead_weights * (candidate_rain - raw_rain), 0.0
            )
    else:
        candidate_rain = np.where(
            probability >= float(spec["decision_probability_threshold"]), conditional, 0.0
        )
    if not np.isfinite(probability).all() or not ((probability >= 0).all() and (probability <= 1).all()): raise ValueError("candidate probability outside [0,1]")
    if event_probabilities:
        matrix = np.column_stack(
            [event_probabilities[_threshold_key(value)] for value in sorted(event_thresholds)]
        )
        if not np.isfinite(matrix).all() or not np.all(matrix[:, :-1] >= matrix[:, 1:]):
            raise ValueError("candidate threshold probabilities are non-finite or non-monotonic")
        decision_matrix = np.column_stack(
            [event_decisions[_threshold_key(value)] for value in sorted(event_thresholds)]
        )
        if not np.all(decision_matrix[:, :-1] >= decision_matrix[:, 1:]):
            raise ValueError("candidate threshold event decisions are not nested")
    if not np.isfinite(conditional).all() or (conditional < 0).any(): raise ValueError("candidate amount violates non-negative physical constraint")
    if not np.isfinite(candidate_rain).all() or (candidate_rain < 0).any(): raise ValueError("composed rain amount violates non-negative physical constraint")
    outputs = {}
    calibrations = spec.get("continuous_calibration", {})
    for target, model in continuous_models.items():
        target_smoke = smoke.loc[smoke.target.astype(str).eq(target)]
        values = model.predict(target_smoke[columns])
        calibration = calibrations.get(target, {"intercept": 0.0, "slope": 1.0})
        corrected = target_smoke["tigge_value"].to_numpy(dtype=float) + float(calibration["intercept"]) + float(calibration["slope"]) * values
        if target == "ssr":
            corrected = apply_ssr_physical_guard(target_smoke, corrected)
            night = target_smoke["solar_daylight_fraction_6h"].to_numpy(dtype=float) <= 0.0
            if not np.all(corrected[night] == 0.0):
                raise ValueError("SSR candidate violates astronomical full-night zero constraint")
        if not np.isfinite(corrected).all(): raise ValueError(f"{target} continuous model produces non-finite output")
        outputs[target] = int(len(values))
    predictions = pd.read_parquet(args.artifact_dir / "candidate_test_predictions.parquet")
    if set(predictions["target"].astype(str)) != required_targets:
        raise ValueError("candidate test predictions do not cover exactly seven targets")
    if not np.isfinite(predictions[["tigge_value", "era5_value", "candidate_amount", "candidate_predicted_correction"]].to_numpy(float)).all():
        raise ValueError("candidate test predictions contain non-finite values")
    if int(spec.get("schema_version", 0)) >= 7:
        rain_predictions = predictions.loc[predictions.target.astype(str).eq("tp")]
        probability_columns = [rain_event_probability_column(value) for value in sorted(event_thresholds)]
        event_columns = [rain_event_column(value) for value in sorted(event_thresholds)]
        missing_event_columns = [
            name for name in [*probability_columns, *event_columns] if name not in rain_predictions
        ]
        if missing_event_columns:
            raise ValueError(f"candidate predictions missing event columns: {missing_event_columns}")
        probability_matrix = rain_predictions[probability_columns].to_numpy(dtype=float)
        event_matrix = rain_predictions[event_columns].to_numpy(dtype=bool)
        if (
            not np.isfinite(probability_matrix).all()
            or (probability_matrix < 0.0).any()
            or (probability_matrix > 1.0).any()
            or not np.all(probability_matrix[:, :-1] >= probability_matrix[:, 1:])
        ):
            raise ValueError("saved threshold probabilities violate [0,1] or monotonicity")
        if not np.all(event_matrix[:, :-1] >= event_matrix[:, 1:]):
            raise ValueError("saved threshold event decisions are not nested")
    if (predictions.loc[predictions.target.astype(str).isin(["tp", "ssr"]), "candidate_amount"] < 0).any():
        raise ValueError("candidate violates non-negative tp/ssr constraint")
    if int(spec.get("schema_version", 0)) >= 4:
        ssr = predictions.loc[predictions.target.astype(str).eq("ssr")]
        night = ssr["solar_daylight_fraction_6h"].to_numpy(dtype=float) <= 0.0
        if not np.all(ssr.loc[night, "candidate_amount"].to_numpy(dtype=float) == 0.0):
            raise ValueError("candidate test predictions violate astronomical full-night SSR zero constraint")
    keys = ["run_time_utc", "valid_time_utc", "lead_time_hours", "latitude", "longitude"]
    temperatures = predictions.loc[predictions.target.astype(str).eq("2t"), [*keys, "candidate_amount"]].rename(columns={"candidate_amount": "candidate_2t"})
    dew = predictions.loc[predictions.target.astype(str).eq("2d"), [*keys, "candidate_amount"]].merge(temperatures, on=keys, how="left", validate="one_to_one")
    if dew["candidate_2t"].isna().any() or (dew["candidate_amount"] > dew["candidate_2t"]).any():
        raise ValueError("candidate violates dew-point <= air-temperature constraint")
    print(json.dumps({"status": "VERIFIED_CANDIDATE_NOT_REGISTERED", "smoke_rows": len(smoke), "continuous_smoke_rows": outputs, "prediction_rows": len(predictions), "probability_min": float(probability.min()), "probability_max": float(probability.max()), "conditional_amount_max": float(conditional.max()), "composed_amount_max": float(candidate_rain.max())}))


if __name__ == "__main__": main()

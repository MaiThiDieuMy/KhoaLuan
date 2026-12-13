from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from training.kaggle_weather.evaluate import contingency
from training.kaggle_weather.features import add_derived_features, add_rain_context_features, apply_ssr_physical_guard, assign_split, load_config, model_columns, rain_event_column, rain_event_probability_column, rain_labels, solar_interval_features, validate_frame, validate_no_overlap
from training.kaggle_weather import evaluate, materialize_gold, package_for_kaggle, prepare_data, train, verify_artifact


ROOT = Path(__file__).parents[1]
CONFIG = load_config(ROOT / "training" / "kaggle_weather" / "config.yaml")


def _frame(issue: str, lead: int = 6, target: str = "tp") -> pd.DataFrame:
    row = {
        "run_time_utc": pd.Timestamp(issue), "valid_time_utc": pd.Timestamp(issue) + pd.Timedelta(hours=lead),
        "lead_time_hours": lead, "latitude": 13.75, "longitude": 108.75,
        "run_year": pd.Timestamp(issue).year, "run_month": pd.Timestamp(issue).month, "run_day": pd.Timestamp(issue).day,
        "target": target, "field_kind": "accumulated_6h" if target in {"tp", "ssr", "str"} else "instantaneous", "tigge_value": 0.0, "era5_value": 0.2, "target_error": 0.2,
    }
    row.update({name: 1.0 for name in CONFIG["dataset"]["feature_columns"]})
    return pd.DataFrame([row])


def test_training_schema_and_temporal_split_are_valid() -> None:
    train = _frame("2023-12-01T00:00:00Z")
    validation = _frame("2024-02-01T00:00:00Z")
    test = _frame("2025-02-01T00:00:00Z")
    frame = pd.concat([train, validation, test], ignore_index=True)
    validate_frame(frame, CONFIG)
    split = assign_split(frame, CONFIG)
    assert split.tolist() == ["train", "validation", "test"]
    validate_no_overlap(frame, split, CONFIG)
    labels = rain_labels(frame, 0.1)
    assert labels["rain_occurs"].all()


def test_temporal_overlap_is_rejected() -> None:
    frame = pd.concat([_frame("2024-01-02T00:00:00Z", 360), _frame("2024-01-16T00:00:00Z")], ignore_index=True)
    split = pd.Series(["train", "validation"], dtype="string")
    with pytest.raises(ValueError, match="embargo|overlapping"):
        validate_no_overlap(frame, split, CONFIG)


def test_cyclic_features_and_training_profiles_are_explicit() -> None:
    frame = add_derived_features(_frame("2023-12-01T00:00:00Z"))
    assert {
        "run_month_sin", "run_month_cos", "run_doy_sin", "run_doy_cos",
        "run_hour_sin", "run_hour_cos", "valid_hour_sin", "valid_hour_cos",
        "raw_wind_speed_10m", "raw_relative_humidity_2m", "raw_tp_log1p",
        "raw_tp_ge_10mm",
    } <= set(frame)
    assert np.isfinite(frame[model_columns(CONFIG)].to_numpy(dtype=float)).all()
    assert set(model_columns(CONFIG)) <= set(frame)
    assert CONFIG["training_profiles"] == {
        "smoke": {"max_rows_per_target_split": 10000},
        "pilot": {"max_rows_per_target_split": 250000},
        "full": {"max_rows_per_target_split": 0},
    }
    assert {candidate["learning_rate"] for candidate in CONFIG["models"]["continuous_candidates"].values()} == {0.03, 0.05, 0.08}


def test_ssr_guard_uses_the_whole_six_hour_solar_interval() -> None:
    night = _frame("2024-03-01T12:00:00Z", lead=6, target="ssr")
    day = _frame("2024-03-01T00:00:00Z", lead=6, target="ssr")
    frame = pd.concat([night, day], ignore_index=True)
    daylight, _ = solar_interval_features(frame)
    assert daylight[0] == 0.0
    assert daylight[1] > 0.0
    guarded = apply_ssr_physical_guard(frame, np.array([50000.0, 50000.0]))
    assert guarded.tolist() == [0.0, 50000.0]


def test_target_loader_caps_every_target_not_only_rain(tmp_path: Path) -> None:
    rows = []
    for target in ("2t", "tp"):
        for number in range(20):
            row = _frame("2023-06-01T00:00:00Z", target=target)
            row.loc[0, "latitude"] += number * 0.001
            rows.append(row)
    path = tmp_path / "year=2023" / "month=06" / "training_rows.parquet"
    path.parent.mkdir(parents=True)
    pd.concat(rows, ignore_index=True).to_parquet(path, index=False)
    for target in ("2t", "tp"):
        capped = train.load_target_split(tmp_path, target, "train", CONFIG, maximum=5, seed=7)
        assert len(capped) == 5
        assert capped["target"].eq(target).all()


def test_contingency_metrics_do_not_hide_false_alarms() -> None:
    result = contingency(np.array([True, False, False]), np.array([True, True, False]))
    assert result["hits"] == 1
    assert result["false_alarms"] == 1
    assert result["far"] == pytest.approx(0.5)
    assert result["frequency_bias"] == pytest.approx(2.0)


def test_rain_threshold_and_amount_routes_penalize_almost_always_wet_solution() -> None:
    probability = np.array([0.95, 0.9, 0.8, 0.6, 0.55, 0.5])
    observed = np.array([True, True, False, False, False, False])
    selected, table = train.choose_threshold(
        probability,
        observed,
        [0.4, 0.7],
        CONFIG["rain"]["threshold_selection_weights"],
    )
    assert selected == pytest.approx(0.7)
    assert set(["ets", "frequency_bias", "selection_score"]) <= set(table)

    conditional = np.array([10.0, 4.0])
    raw = np.array([8.0, 2.0])
    expected = train.compose_rain_amount(
        np.array([0.8, 0.25]),
        conditional,
        raw,
        0.5,
        {"mode": "probability_mean", "raw_blend": 0.0},
    )
    assert expected.tolist() == pytest.approx([8.0, 1.0])
    assert train.invert_rain_amount_prediction(
        np.log1p(np.array([1.0, 5.0])), "log1p"
    ).tolist() == pytest.approx([1.0, 5.0])


def test_multithreshold_rain_probabilities_and_decisions_are_nested() -> None:
    thresholds = [0.1, 1.0, 5.0, 10.0]
    probabilities = {
        "0.1": np.array([0.4, 0.9]),
        "1": np.array([0.7, 0.8]),
        "5": np.array([0.3, 0.85]),
        "10": np.array([0.5, 0.2]),
    }
    projected = train.project_exceedance_probabilities(probabilities, thresholds)
    matrix = np.column_stack([projected[train.threshold_key(value)] for value in thresholds])
    assert np.all(matrix[:, :-1] >= matrix[:, 1:])
    decisions = train.nested_event_decisions(
        projected,
        {"0.1": 0.8, "1": 0.75, "5": 0.25, "10": 0.25},
        thresholds,
    )
    decision_matrix = np.column_stack([decisions[train.threshold_key(value)] for value in thresholds])
    assert np.all(decision_matrix[:, :-1] >= decision_matrix[:, 1:])

    raw = np.array([12.0, 0.0])
    rescued = train.event_decisions_for_route(
        projected,
        {"0.1": 0.8, "1": 0.75, "5": 0.25, "10": 0.25},
        thresholds,
        raw,
        "calibrated_head_or_raw",
    )
    rescued_matrix = np.column_stack(
        [rescued[train.threshold_key(value)] for value in thresholds]
    )
    assert np.all(rescued_matrix[:, :-1] >= rescued_matrix[:, 1:])
    assert rescued_matrix[0].all()


def test_rain_event_route_selection_has_raw_no_regression_floor() -> None:
    thresholds = [0.1, 1.0, 5.0, 10.0]
    observed_amount = np.array([0.0, 0.2, 2.0, 6.0, 12.0])
    raw_amount = observed_amount.copy()
    probabilities = {
        key: np.zeros(len(observed_amount), dtype=float)
        for key in map(train.threshold_key, thresholds)
    }
    route, table = train.select_event_decision_route(
        probabilities,
        {key: 0.5 for key in probabilities},
        thresholds,
        raw_amount,
        observed_amount,
        ["raw", "calibrated_head_or_raw"],
        CONFIG["rain"]["threshold_selection_weights"],
    )
    assert route == "raw"
    assert table.loc[table["selected"], "passes_raw_no_regression"].all()


def test_shared_threshold_occurrence_is_monotonic_after_projection() -> None:
    frame = pd.concat([_frame("2023-06-01T00:00:00Z", target="tp") for _ in range(24)], ignore_index=True)
    frame["latitude"] = np.linspace(13.5, 14.5, len(frame))
    frame["era5_value"] = np.tile([0.0, 0.2, 2.0, 12.0], 6)
    frame = train.add_derived_features(frame)
    columns = train.model_columns(CONFIG)
    thresholds = [0.1, 1.0, 5.0, 10.0]
    candidate = {
        "family": "shared_threshold_logistic_sgd",
        "alpha": 0.001,
        "learning_rate": "optimal",
        "epochs": 2,
        "batch_size": 8,
        "sample_weight_scheme": "positive_threshold_weighted",
    }
    artifact = train.fit_shared_threshold_occurrence(
        frame, columns, thresholds, candidate, CONFIG, 42
    )
    probabilities = train.project_exceedance_probabilities(
        {
            train.threshold_key(value): train.shared_threshold_probability(
                artifact, frame, columns, value
            )
            for value in thresholds
        },
        thresholds,
    )
    matrix = np.column_stack([probabilities[train.threshold_key(value)] for value in thresholds])
    assert np.isfinite(matrix).all()
    assert ((matrix >= 0.0) & (matrix <= 1.0)).all()
    assert np.all(matrix[:, :-1] >= matrix[:, 1:])


def test_conditional_exceedance_hurdle_focuses_heavy_heads_on_rainy_cases() -> None:
    frame = pd.concat(
        [_frame("2023-06-01T00:00:00Z", target="tp") for _ in range(80)],
        ignore_index=True,
    )
    frame["latitude"] = np.linspace(13.5, 14.5, len(frame))
    frame["era5_value"] = np.tile(
        [0.0, 0.0, 0.2, 0.5, 1.5, 3.0, 6.0, 12.0], 10
    )
    frame = train.add_derived_features(frame)
    columns = train.rain_occurrence_columns(CONFIG)
    candidate = {
        "family": "conditional_exceedance_hgb",
        "learning_rate": 0.1,
        "max_iter": 20,
        "max_leaf_nodes": 7,
        "min_samples_leaf": 2,
        "l2_regularization": 1.0,
        "early_stopping": False,
        "sample_weight_scheme": "uniform",
    }
    thresholds = [0.1, 1.0, 5.0, 10.0]
    artifact = train.fit_conditional_exceedance_occurrence(
        frame, columns, thresholds, candidate, CONFIG, 42
    )
    probabilities = train.conditional_exceedance_probabilities(
        artifact, frame, columns
    )
    matrix = np.column_stack(
        [probabilities[train.threshold_key(value)] for value in thresholds]
    )
    assert artifact["family"] == "conditional_exceedance_hgb"
    assert artifact["parent_threshold_by_threshold"] == {
        "0.1": None, "1": "0.1", "5": "1", "10": "5"
    }
    assert np.isfinite(matrix).all()
    assert ((matrix >= 0.0) & (matrix <= 1.0)).all()
    assert np.all(matrix[:, :-1] >= matrix[:, 1:])


def test_ordered_category_distribution_shares_bins_and_is_exactly_nested() -> None:
    frame = pd.concat(
        [_frame("2023-06-01T00:00:00Z", target="tp") for _ in range(50)],
        ignore_index=True,
    )
    frame["latitude"] = np.linspace(13.5, 14.5, len(frame))
    frame["era5_value"] = np.tile([0.0, 0.2, 2.0, 6.0, 12.0], 10)
    frame = train.add_derived_features(frame)
    columns = train.rain_occurrence_columns(CONFIG)
    thresholds = [0.1, 1.0, 5.0, 10.0]
    assert train.rain_category_labels(
        np.array([0.0, 0.1, 0.99, 1.0, 5.0, 10.0]), thresholds
    ).tolist() == [0, 1, 1, 2, 3, 4]
    artifact = train.fit_ordered_category_occurrence(
        frame,
        columns,
        thresholds,
        {
            "family": "ordered_category_hist_gradient_boosting",
            "learning_rate": 0.1,
            "max_iter": 20,
            "max_leaf_nodes": 7,
            "min_samples_leaf": 2,
            "l2_regularization": 1.0,
            "early_stopping": False,
            "sample_weight_scheme": "uniform",
        },
        42,
    )
    probabilities = train.ordered_category_probabilities(
        artifact, frame, columns
    )
    matrix = np.column_stack(
        [probabilities[train.threshold_key(value)] for value in thresholds]
    )
    assert artifact["family"] == "ordered_category_classifier"
    assert np.isfinite(matrix).all()
    assert ((matrix >= 0.0) & (matrix <= 1.0)).all()
    assert np.all(matrix[:, :-1] >= matrix[:, 1:])


def test_effective_number_weights_are_finite_and_emphasize_rare_bins() -> None:
    labels = np.array([0] * 100 + [1] * 20 + [2] * 10 + [3] * 5 + [4] * 2)
    weights = train.effective_number_class_weights(labels, beta=0.99)
    assert np.isfinite(weights).all()
    assert weights.mean() == pytest.approx(1.0)
    assert weights[labels == 4].mean() > weights[labels == 0].mean()


def test_focal_two_pass_weights_focus_on_hard_occurrence_examples() -> None:
    labels = np.array([False, False, True, True])
    # Correct/easy dry, wrong/hard dry, wrong/hard wet, correct/easy wet.
    probabilities = np.array([0.01, 0.90, 0.10, 0.99])
    candidate = {
        "focal_gamma": 2.0,
        "focal_positive_alpha": 0.75,
        "focal_min_weight": 0.01,
        "focal_base_scheme": "uniform",
    }
    weights = train.focal_occurrence_sample_weight(
        labels, probabilities, 5.0, CONFIG, candidate
    )
    assert np.isfinite(weights).all()
    assert weights.mean() == pytest.approx(1.0)
    assert weights[1] > weights[0]
    assert weights[2] > weights[3]


def test_focal_two_pass_occurrence_head_is_a_runtime_compatible_hgb() -> None:
    frame = pd.concat(
        [_frame("2023-06-01T00:00:00Z", target="tp") for _ in range(40)],
        ignore_index=True,
    )
    frame["latitude"] = np.linspace(13.5, 14.5, len(frame))
    frame["era5_value"] = np.tile([0.0, 0.2, 2.0, 6.0, 12.0], 8)
    frame = train.rain_labels(train.add_derived_features(frame), 5.0)
    candidate = {
        "learning_rate": 0.1,
        "max_iter": 20,
        "max_leaf_nodes": 7,
        "min_samples_leaf": 2,
        "l2_regularization": 1.0,
        "early_stopping": False,
        "sample_weight_scheme": "focal_two_pass",
        "focal_gamma": 2.0,
        "focal_positive_alpha": 0.75,
        "focal_min_weight": 0.02,
        "focal_base_scheme": "positive_threshold_weighted",
    }
    model, scheme = train.fit_occurrence_head(
        frame,
        train.rain_occurrence_columns(CONFIG),
        5.0,
        candidate,
        CONFIG,
        42,
    )
    probability = model.predict_proba(
        frame[train.rain_occurrence_columns(CONFIG)]
    )[:, 1]
    assert scheme == "focal_two_pass"
    assert np.isfinite(probability).all()
    assert ((probability >= 0.0) & (probability <= 1.0)).all()


def test_lightgbm_continuous_challenger_fits_same_runtime_contract() -> None:
    frame = pd.concat(
        [_frame("2023-06-01T00:00:00Z", target="2t") for _ in range(40)],
        ignore_index=True,
    )
    frame["latitude"] = np.linspace(13.5, 14.5, len(frame))
    frame["target_error"] = np.sin(np.linspace(0.0, 4.0, len(frame)))
    frame = train.add_derived_features(frame)
    candidate = {
        "family": "light_gradient_boosting",
        "objective": "regression_l2",
        "learning_rate": 0.1,
        "n_estimators": 15,
        "num_leaves": 7,
        "min_child_samples": 2,
    }
    columns = train.model_columns(CONFIG)
    model, family = train.fit_continuous_model(frame, columns, candidate, 42)
    prediction = model.predict(frame[columns])
    assert family == "light_gradient_boosting"
    assert np.isfinite(prediction).all()


def test_lightgbm_focal_occurrence_challenger_returns_probabilities() -> None:
    frame = pd.concat(
        [_frame("2023-06-01T00:00:00Z", target="tp") for _ in range(40)],
        ignore_index=True,
    )
    frame["latitude"] = np.linspace(13.5, 14.5, len(frame))
    frame["era5_value"] = np.tile([0.0, 0.2, 2.0, 6.0, 12.0], 8)
    frame = train.rain_labels(train.add_derived_features(frame), 5.0)
    candidate = {
        "family": "light_gradient_boosting",
        "objective": "binary",
        "learning_rate": 0.1,
        "n_estimators": 15,
        "num_leaves": 7,
        "min_child_samples": 2,
        "sample_weight_scheme": "focal_two_pass",
        "focal_gamma": 2.0,
        "focal_positive_alpha": 0.75,
        "focal_min_weight": 0.02,
        "focal_base_scheme": "positive_threshold_weighted",
    }
    columns = train.rain_occurrence_columns(CONFIG)
    model, scheme = train.fit_occurrence_head(
        frame, columns, 5.0, candidate, CONFIG, 42
    )
    probability = model.predict_proba(frame[columns])[:, 1]
    assert scheme == "focal_two_pass"
    assert np.isfinite(probability).all()
    assert ((probability >= 0.0) & (probability <= 1.0)).all()


@pytest.mark.parametrize("objective", ["gamma", "tweedie"])
def test_lightgbm_distributional_positive_rain_amount(objective: str) -> None:
    frame = pd.concat(
        [_frame("2023-06-01T00:00:00Z", target="tp") for _ in range(40)],
        ignore_index=True,
    )
    frame["latitude"] = np.linspace(13.5, 14.5, len(frame))
    frame["era5_value"] = np.tile([0.2, 0.5, 2.0, 6.0, 12.0], 8)
    frame = train.add_derived_features(frame)
    candidate = {
        "family": "light_gradient_boosting",
        "objective": objective,
        "learning_rate": 0.1,
        "n_estimators": 15,
        "num_leaves": 7,
        "min_child_samples": 2,
        "sample_weight_scheme": "fixed_threshold_tail",
        "target_transform": "identity",
    }
    if objective == "tweedie":
        candidate["tweedie_variance_power"] = 1.5
    columns = train.model_columns(CONFIG)
    model, scheme, transform, family = train.fit_amount_model(
        frame, columns, candidate, CONFIG, 42
    )
    prediction = train.invert_rain_amount_prediction(
        model.predict(frame[columns]), transform
    )
    assert scheme == "fixed_threshold_tail"
    assert family == "light_gradient_boosting"
    assert np.isfinite(prediction).all()
    assert (prediction >= 0.0).all()


def test_rain_context_never_crosses_issue_and_keeps_missing_lead_explicit() -> None:
    frame = pd.DataFrame(
        {
            "run_time_utc": pd.to_datetime(
                ["2023-01-01T00:00:00Z"] * 3 + ["2023-01-02T00:00:00Z"]
            ),
            "lead_time_hours": [6, 12, 18, 6],
            "latitude": [14.0] * 4,
            "longitude": [109.0] * 4,
            "feature_tp": [1.0, 5.0, 2.0, 99.0],
            "feature_tcw": [1.0] * 4,
            "feature_q_850hpa": [1.0] * 4,
            "feature_tcc": [1.0] * 4,
        }
    )
    result = add_rain_context_features(frame)
    first_issue = result.iloc[:3]
    assert first_issue["raw_tp_prev_6h"].tolist() == [1.0, 1.0, 5.0]
    assert first_issue["raw_tp_next_6h"].tolist() == [5.0, 2.0, 2.0]
    assert first_issue["raw_tp_temporal_neighbor_count"].tolist() == [2, 3, 2]
    assert result.iloc[3]["raw_tp_prev_6h"] == 99.0
    assert result.iloc[3]["raw_tp_temporal_neighbor_count"] == 1


def test_rain_amount_lead_blend_reverts_only_regressing_lead() -> None:
    frame = pd.DataFrame(
        {
            "lead_time_hours": [6, 6, 12, 12],
            "tigge_value": [0.0, 4.0, 0.0, 4.0],
            "era5_value": [1.0, 3.0, 1.0, 3.0],
        }
    )
    candidate = np.array([1.0, 3.0, 4.0, 0.0])
    weights, table = train.select_rain_amount_lead_blends(
        frame, candidate, [0.0, 0.5, 1.0]
    )
    assert weights == {"6": 1.0, "12": 0.0}
    applied = train.apply_rain_amount_lead_blends(frame, candidate, weights)
    assert applied.tolist() == pytest.approx([1.0, 3.0, 0.0, 4.0])
    assert table.loc[table["selected"], "passes_raw_no_regression"].all()


def test_rain_evaluation_uses_threshold_head_instead_of_continuous_amount(tmp_path: Path) -> None:
    frame = pd.concat([_frame("2025-02-01T00:00:00Z") for _ in range(2)], ignore_index=True)
    frame["era5_value"] = [0.0, 12.0]
    frame["tigge_value"] = [0.0, 0.0]
    frame["candidate_amount"] = [0.0, 0.0]
    frame["candidate_probability"] = [0.1, 0.9]
    for threshold in CONFIG["rain"]["thresholds_mm_6h"]:
        frame[rain_event_probability_column(threshold)] = [0.1, 0.9]
        frame[rain_event_column(threshold)] = [False, True]
    metrics = evaluate.evaluate_rain(
        frame, CONFIG["rain"]["thresholds_mm_6h"], tmp_path
    )
    candidate = metrics.loc[metrics["method"].eq("candidate")]
    assert candidate["event_source"].eq("calibrated_threshold_head").all()
    assert candidate["csi"].eq(1.0).all()


def test_coupled_calibration_guard_can_keep_only_supported_component() -> None:
    keys = {
        "run_time_utc": pd.Timestamp("2024-12-01T00:00:00Z"),
        "valid_time_utc": pd.Timestamp("2024-12-01T06:00:00Z"),
        "lead_time_hours": 6,
        "latitude": 13.75,
        "longitude": 109.0,
    }
    values = {
        "10u": (3.0, 4.0, 4.0),
        "10v": (4.0, 5.0, 5.0),
        "2t": (300.0, 300.0, 300.0),
        "2d": (290.0, 288.0, 290.0),
        "ssr": (100.0, 110.0, 110.0),
        "str": (-40.0, -35.0, -35.0),
    }
    check_rows = []
    parts = []
    selection_rows = []
    calibrations = {}
    for target, (observed_value, identity_value, selected_value) in values.items():
        check_rows.append(
            {
                **keys,
                "target": target,
                "era5_value": observed_value,
                "identity_value": identity_value,
                "selected_value": selected_value,
            }
        )
        parts.append(
            pd.DataFrame(
                [{
                    **keys,
                    "target": target,
                    "tigge_value": identity_value,
                    "era5_value": observed_value,
                    "candidate_model_correction": 0.0,
                    "candidate_amount": selected_value,
                    "candidate_predicted_correction": selected_value - identity_value,
                    "solar_daylight_fraction_6h": 1.0,
                }]
            )
        )
        selected = target == "2d"
        calibrations[target] = {
            "method": "linear_correction_calibration" if selected else "identity",
            "intercept": 2.0 if selected else 0.0,
            "slope": 1.0,
            "selection": "accepted" if selected else "rejected_keep_identity",
        }
        selection_rows.append(
            {
                "target": target,
                "validation_rmse": abs(selected_value - observed_value),
                "validation_mae": abs(selected_value - observed_value),
                "validation_bias": selected_value - observed_value,
                "calibration_method": calibrations[target]["method"],
                "calibration_selection": calibrations[target]["selection"],
                "calibration_intercept": calibrations[target]["intercept"],
                "calibration_slope": calibrations[target]["slope"],
            }
        )
    diagnostics = train.coupled_calibration_guard(
        pd.DataFrame(check_rows), calibrations, parts, selection_rows
    )
    humidity = next(row for row in diagnostics if row["derived_field"] == "relative_humidity_2m")
    assert humidity["selected_calibrations"] == ["2d"]
    assert humidity["selected_rmse"] < humidity["identity_rmse"]
    assert calibrations["2d"]["method"] == "linear_correction_calibration"


def test_candidate_gate_compares_existing_mos_for_all_seven_targets(tmp_path: Path) -> None:
    rows = []
    observed = [0.0, 0.2, 2.0, 6.0, 12.0]
    for target_index, target in enumerate(CONFIG["dataset"]["targets"]):
        for index, value in enumerate(observed):
            issue = pd.Timestamp("2025-02-01T00:00:00Z") + pd.Timedelta(days=index)
            if index == 0:
                issue += pd.Timedelta(hours=12)
            rows.append(
                {
                    "run_time_utc": issue,
                    "valid_time_utc": issue + pd.Timedelta(hours=6),
                    "lead_time_hours": 6,
                    "latitude": 13.75,
                    "longitude": 108.75,
                    "target": target,
                    "tigge_value": value + (0.5 if target == "2d" else 1.0),
                    "era5_value": value,
                    "candidate_amount": value,
                    "candidate_probability": 1.0 if value >= 0.1 else 0.0,
                    # An unchanged branch must satisfy the no-regression gate;
                    # equality to the existing MOS is not a release failure.
                    "existing_mos_value": value,
                }
            )
    frame = pd.DataFrame(rows)
    output = tmp_path / "evaluation"
    output.mkdir()
    rain = evaluate.evaluate_rain(frame, [0.1, 1.0, 5.0, 10.0], output)
    continuous_metrics = evaluate.evaluate_continuous(frame, output)
    comparison = evaluate.evaluate_all_targets(frame, output)
    derived = evaluate.evaluate_derived_fields(frame, output)
    acceptance = evaluate.candidate_acceptance(comparison, rain, continuous_metrics, output, derived)

    assert set(comparison["target"]) == set(CONFIG["dataset"]["targets"])
    assert set(comparison["method"]) == {"raw", "candidate", "existing_mos"}
    assert acceptance["status"] == "PASS"
    assert all(row["status"] == "PASS" for row in acceptance["targets"])
    assert {row["derived_field"] for row in acceptance["derived_fields"]} == {
        "wind_speed_10m", "relative_humidity_2m", "net_radiation_6h"
    }
    assert all(row["status"] == "PASS" for row in acceptance["derived_fields"])
    assert json.loads((output / "candidate_acceptance.json").read_text())["status"] == "PASS"


def test_existing_mos_event_head_is_compared_instead_of_amount_threshold() -> None:
    frame = pd.DataFrame(
        {
            "existing_mos_value": [2.0],
            "existing_mos_candidate_event_1mm": [False],
            "existing_mos_event_decision_route": ["calibrated_head"],
        }
    )

    predicted, source = evaluate.event_prediction(
        frame,
        "existing_mos",
        frame["existing_mos_value"].to_numpy(float),
        1.0,
    )

    assert predicted.tolist() == [False]
    assert source == "existing_calibrated_head"


def test_existing_candidate_artifact_is_loaded_with_direct_event_heads(tmp_path: Path) -> None:
    path = tmp_path / "existing_candidate.parquet"
    pd.DataFrame(
        {
            "target": ["tp"],
            "run_time_utc": [pd.Timestamp("2025-02-01T00:00:00Z")],
            "lead_time_hours": [6],
            "latitude": [13.75],
            "longitude": [108.75],
            "era5_value": [0.0],
            "candidate_amount": [2.0],
            "candidate_event_decision_route": ["calibrated_head"],
            "candidate_event_1mm": [False],
        }
    ).to_parquet(path, index=False)

    loaded = evaluate.load_existing_predictions(path)

    assert loaded["existing_mos_value"].tolist() == [2.0]
    assert loaded["existing_mos_event_decision_route"].tolist() == ["calibrated_head"]
    assert loaded["existing_mos_candidate_event_1mm"].tolist() == [False]


def test_continuous_calibration_is_fit_and_checked_on_disjoint_blocks() -> None:
    validation = pd.concat(
        [
            _frame("2024-03-01T00:00:00Z", target="2d"),
            _frame("2024-09-15T00:00:00Z", target="2d"),
            _frame("2024-11-15T00:00:00Z", target="2d"),
        ],
        ignore_index=True,
    )
    selection, calibration_fit, calibration_check = train.continuous_validation_blocks(
        validation, CONFIG, strict=True
    )
    assert pd.to_datetime(selection["run_time_utc"], utc=True).max() < pd.Timestamp("2024-09-01T00:00:00Z")
    assert pd.to_datetime(calibration_fit["run_time_utc"], utc=True).min() >= pd.Timestamp("2024-09-01T00:00:00Z")
    assert pd.to_datetime(calibration_fit["run_time_utc"], utc=True).max() < pd.Timestamp("2024-11-01T00:00:00Z")
    assert pd.to_datetime(calibration_check["run_time_utc"], utc=True).min() >= pd.Timestamp("2024-11-01T00:00:00Z")


def test_missing_gold_inventory_does_not_mistake_raw_files_for_valid_gold(tmp_path: Path) -> None:
    tigge, era5 = tmp_path / "tigge", tmp_path / "era5"
    for root, count in ((tigge, 3), (era5, 2)):
        directory = root / "year=2024" / "month=01"
        directory.mkdir(parents=True)
        for index in range(count):
            (directory / f"source_{index}.grib").write_bytes(b"GRIB")
    ready = prepare_data.raw_partition_status([(2024, 1)], set(), tigge, era5)
    assert ready[0]["status"] == "READY_FOR_MATERIALIZATION"
    assert ready[0]["raw_tigge_files"] == 3
    # One TIGGE input is not silently called a complete forecast month.
    (tigge / "year=2024" / "month=01" / "source_1.grib").unlink()
    (tigge / "year=2024" / "month=01" / "source_2.grib").unlink()
    audit = prepare_data.raw_partition_status([(2024, 1)], set(), tigge, era5)
    assert audit[0]["status"] == "SOURCE_AUDIT_REQUIRED"


def test_gold_materializer_refuses_to_overwrite_partition(tmp_path: Path) -> None:
    target = tmp_path / "year=2024" / "month=01" / "training_rows.parquet"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"existing-gold")
    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        materialize_gold.atomic_write(pd.DataFrame({"value": [1.0]}), target)


def test_gold_materializer_counts_missing_feature_samples_without_imputation(monkeypatch: pytest.MonkeyPatch) -> None:
    coordinates = [(13.75, 108.75)]
    monkeypatch.setattr(materialize_gold, "expected_coordinates", lambda contract: coordinates)
    monkeypatch.setattr(materialize_gold, "_historical_tigge", lambda *args, **kwargs: {})
    monkeypatch.setattr(materialize_gold, "_era5", lambda *args, **kwargs: {})
    monkeypatch.setattr(materialize_gold, "_by_valid_time", lambda values: {})
    monkeypatch.setattr(materialize_gold, "_required_runs", lambda year, month: [pd.Timestamp("2025-03-30T00:00:00Z").to_pydatetime()])
    monkeypatch.setattr(
        materialize_gold,
        "_target_values",
        lambda *args, **kwargs: (_ for _ in ()).throw(materialize_gold.GribAdapterError("Missing or ambiguous TIGGE feature_t_850hpa at run lead=6.")),
    )
    with pytest.raises(materialize_gold.GribAdapterError, match="No valid training samples"):
        materialize_gold.build_partition(
            raw_tigge_root=Path("unused"),
            raw_era5_root=Path("unused"),
            year=2025,
            month=3,
            contract={},
            config=CONFIG,
        )


def test_code_kaggle_archive_has_integrity_manifest_and_no_labels(tmp_path: Path) -> None:
    archive = tmp_path / "weather_candidate_code.zip"
    result = package_for_kaggle.package_code(archive, ROOT / "training" / "kaggle_weather")
    assert archive.is_file()
    assert result["archive_kind"] == "weather_mos_candidate_code"
    assert result["schema_version"] == 2
    assert result["candidate_version"] == "v18"
    assert result["version_change"]["base_version"] == "v14"
    assert result["version_change"]["changes"]
    import zipfile

    with zipfile.ZipFile(archive) as zip_file:
        names = set(zip_file.namelist())
        assert {"train.py", "materialize_gold.py", "package_manifest.json", "config.yaml"} <= names
        assert not any(name.endswith("training_rows.parquet") for name in names)
        package_manifest = json.loads(zip_file.read("package_manifest.json"))
        assert package_manifest["candidate_version"] == "v18"
        assert package_manifest["version_change"]["base_version"] == "v14"
        for change in package_manifest["version_change"]["changes"]:
            assert package_for_kaggle.VERSION_CHANGE_REQUIRED_FIELDS <= set(change)
        notebook = json.loads(zip_file.read("weather_mos_training.ipynb"))
        cell_ids = [cell.get("id") for cell in notebook["cells"]]
        assert notebook["nbformat"] == 4
        assert notebook["nbformat_minor"] >= 5
        assert all(cell_ids)
        assert len(cell_ids) == len(set(cell_ids))
    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        package_for_kaggle.package_code(archive, ROOT / "training" / "kaggle_weather")


def test_version_change_contract_is_required_for_packaging() -> None:
    with pytest.raises(ValueError, match="must declare version_change"):
        package_for_kaggle.validate_version_change({"candidate_version": "v18"})
    incomplete = {
        "candidate_version": "v18",
        "version_change": {
            "base_version": "v14",
            "objective": "test",
            "changes": [{"component": "rain"}],
        },
    }
    with pytest.raises(ValueError, match="missing"):
        package_for_kaggle.validate_version_change(incomplete)


def test_gold_archive_allows_only_explicit_source_gaps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gold_file = tmp_path / "gold" / "year=2018" / "month=01" / "training_rows.parquet"
    gold_file.parent.mkdir(parents=True)
    gold_file.write_bytes(b"validated-gold-placeholder")
    manifest = {
        "files": [{"relative_path": "year=2018/month=01/training_rows.parquet"}],
        "coverage_complete": False,
        "missing_monthly_partitions": ["2018-12"],
    }
    monkeypatch.setattr(package_for_kaggle, "inventory", lambda *args, **kwargs: (manifest.copy(), pd.DataFrame(), []))
    monkeypatch.setattr(package_for_kaggle, "source_files", lambda root: [gold_file])
    archive = tmp_path / "gold.zip"
    result = package_for_kaggle.package_gold(
        archive,
        tmp_path / "gold",
        ROOT / "training" / "kaggle_weather" / "config.yaml",
        allowed_missing_months={"2018-12"},
    )
    assert result["coverage_status"] == "USABLE_WITH_KNOWN_SOURCE_GAPS"
    assert archive.is_file()

    manifest["missing_monthly_partitions"] = ["2018-12", "2020-01"]
    with pytest.raises(RuntimeError, match="unexpected gaps"):
        package_for_kaggle.package_gold(
            tmp_path / "bad.zip",
            tmp_path / "gold",
            ROOT / "training" / "kaggle_weather" / "config.yaml",
            allowed_missing_months={"2018-12"},
        )


def test_pilot_then_full_training_keeps_test_closed_until_selection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "gold"
    dates = [
        "2023-06-01T00:00:00Z",
        "2024-03-01T00:00:00Z",
        "2024-08-01T00:00:00Z",
        "2024-10-01T00:00:00Z",
        "2024-11-01T00:00:00Z",
        "2024-12-01T00:00:00Z",
        "2025-06-01T00:00:00Z",
    ]
    for date in dates:
        rows = []
        for target in CONFIG["dataset"]["targets"]:
            for number, reference in enumerate([0.0, 0.2, 1.0, 5.0, 10.0, 12.0]):
                row = _frame(date, target=target)
                row.loc[0, "latitude"] = 13.75 + number * 0.01
                row.loc[0, "tigge_value"] = 0.05 * number
                row.loc[0, "era5_value"] = reference
                row.loc[0, "target_error"] = reference - 0.05 * number
                rows.append(row)
        path = root / f"year={pd.Timestamp(date).year}" / f"month={pd.Timestamp(date).month:02d}" / "training_rows.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.concat(rows, ignore_index=True).to_parquet(path, index=False)

    pilot = tmp_path / "pilot"
    monkeypatch.setattr("sys.argv", ["train.py", "--data-root", str(root), "--output-dir", str(pilot), "--profile", "pilot", "--max-rows-per-split", "0"])
    train.main()
    assert (pilot / "training_selection.json").is_file()
    assert (pilot / "pilot_validation_selection.png").is_file()
    assert not (pilot / "candidate_test_predictions.parquet").exists()
    # Exercise the complete ordered-category serialization, calibration,
    # evaluation and verifier path even when this tiny synthetic pilot happens
    # to rank a different strategy first.
    forced_selection = json.loads(
        (pilot / "training_selection.json").read_text(encoding="utf-8")
    )
    forced_selection["occurrence_strategy"] = "ordered_hgb_uniform"
    (pilot / "training_selection.json").write_text(
        json.dumps(forced_selection, indent=2) + "\n", encoding="utf-8"
    )
    artifact = tmp_path / "artifact"
    monkeypatch.setattr("sys.argv", ["train.py", "--data-root", str(root), "--output-dir", str(artifact), "--profile", "full", "--selection-file", str(pilot / "training_selection.json"), "--max-rows-per-split", "0"])
    train.main()
    assert (artifact / "rain_occurrence_model.joblib").is_file()
    assert (artifact / "full_validation_diagnostics.png").is_file()
    spec = json.loads((artifact / "candidate_spec.json").read_text())
    assert spec["schema_version"] == 11
    assert spec["candidate_version"] == "v18"
    assert spec["event_decision_route"] == "calibrated_head"
    assert spec["occurrence_model_family"] == "ordered_category_classifier"
    assert len(spec["occurrence_feature_columns"]) > len(spec["feature_columns"])
    assert (artifact / "validation_event_route_selection.csv").is_file()
    assert (artifact / "validation_rain_amount_lead_blend.csv").is_file()
    assert set(spec["rain_amount_candidate_weight_by_lead"]) == {"6"}
    assert set(spec["event_probability_thresholds"]) == {"0.1", "1", "5", "10"}
    rain_predictions = pd.read_parquet(
        artifact / "candidate_test_predictions.parquet",
        filters=[("target", "==", "tp")],
    )
    for threshold in CONFIG["rain"]["thresholds_mm_6h"]:
        assert rain_event_probability_column(threshold) in rain_predictions
        assert rain_event_column(threshold) in rain_predictions
    monkeypatch.setattr("sys.argv", ["evaluate.py", "--predictions", str(artifact / "candidate_test_predictions.parquet"), "--output-dir", str(artifact / "evaluation")])
    evaluate.main()
    for name in (
        "all_target_rmse_skill.png",
        "derived_field_rmse_skill.png",
        "paired_bootstrap_rmse_skill.png",
        "rmse_skill_by_lead_all_targets.png",
        "rmse_skill_by_month_heatmap.png",
        "rain_reliability.png",
        "rain_csi_by_threshold.png",
        "rain_event_csi_by_lead.png",
    ):
        assert (artifact / "evaluation" / name).is_file()
    for name in (
        "rain_event_by_lead.csv",
        "rain_event_by_month.csv",
        "rain_event_bootstrap_by_issue.csv",
    ):
        assert (artifact / "evaluation" / name).is_file()
    pd.read_parquet(root / "year=2023" / "month=06" / "training_rows.parquet").to_parquet(artifact / "smoke.parquet", index=False)
    monkeypatch.setattr("sys.argv", ["verify_artifact.py", "--artifact-dir", str(artifact), "--smoke-data", str(artifact / "smoke.parquet")])
    verify_artifact.main()
    from pipelines.weather.candidate_inference import CandidateWeatherCorrector

    runtime = CandidateWeatherCorrector(artifact)
    runtime_output = runtime.predict(pd.read_parquet(artifact / "smoke.parquet"))
    assert len(runtime_output) == 42
    assert runtime_output["candidate_version"].eq("v18").all()
    rain_runtime = runtime_output.loc[runtime_output.target.eq("tp")]
    assert rain_runtime["candidate_event_probability_5mm"].notna().all()

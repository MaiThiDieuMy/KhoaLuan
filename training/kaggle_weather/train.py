"""Stage and train a leakage-controlled seven-target Weather MOS candidate.

Profiles are intentional gates:

* smoke: wiring check on a small deterministic sample;
* pilot: compare bounded hyperparameter candidates without touching test;
* full: fit only pilot-selected candidates on every training row and evaluate
  once on the protected test period.

No profile registers or promotes a Weather release.
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import itertools
import json
import platform
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import GammaRegressor, SGDClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score, mean_absolute_error, mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

try:
    import lightgbm
    from lightgbm import LGBMClassifier, LGBMRegressor
except ImportError:  # pragma: no cover - exercised by the explicit fail-closed guard
    lightgbm = None
    LGBMClassifier = None
    LGBMRegressor = None

try:  # Supports both ``python train.py`` and package imports in tests.
    from .features import (
        add_derived_features,
        apply_ssr_physical_guard,
        assign_split,
        load_config,
        model_columns,
        rain_occurrence_columns,
        rain_event_column,
        rain_event_probability_column,
        rain_labels,
        validate_frame,
        validate_no_overlap,
    )
except ImportError:  # pragma: no cover
    from features import (
        add_derived_features,
        apply_ssr_physical_guard,
        assign_split,
        load_config,
        model_columns,
        rain_occurrence_columns,
        rain_event_column,
        rain_event_probability_column,
        rain_labels,
        validate_frame,
        validate_no_overlap,
    )


def deterministic_cap(frame: pd.DataFrame, maximum: int, seed: int) -> pd.DataFrame:
    """Return a reproducible, approximately uniform sample over all issue keys."""
    if maximum <= 0 or len(frame) <= maximum:
        return frame.reset_index(drop=True)
    keys = frame[["run_time_utc", "valid_time_utc", "lead_time_hours", "latitude", "longitude"]]
    score = pd.util.hash_pandas_object(keys, index=False).to_numpy(dtype=np.uint64)
    score ^= np.uint64(seed)
    chosen = np.argpartition(score, maximum - 1)[:maximum]
    return frame.iloc[np.sort(chosen)].reset_index(drop=True)


def load_target_splits(
    root: Path,
    target: str,
    split_names: tuple[str, ...],
    config: dict[str, Any],
    maximum: int = 0,
    seed: int = 0,
) -> dict[str, pd.DataFrame]:
    """Read each monthly file once for one target and return requested splits."""
    pieces: dict[str, list[pd.DataFrame]] = {name: [] for name in split_names}
    for path in sorted(root.glob("year=*/month=*/training_rows.parquet")):
        frame = pd.read_parquet(path, filters=[("target", "==", target)])
        if frame.empty:
            continue
        validate_frame(frame, config)
        labels = assign_split(frame, config)
        for name in split_names:
            selected = frame.loc[labels.eq(name)]
            if not selected.empty:
                pieces[name].append(selected)
    result: dict[str, pd.DataFrame] = {}
    for offset, name in enumerate(split_names):
        if not pieces[name]:
            raise ValueError(f"No {target}/{name} rows after temporal split")
        # Derive context before deterministic sampling so adjacent lead/grid
        # information is not destroyed by the pilot cap.
        derived = add_derived_features(pd.concat(pieces[name], ignore_index=True))
        result[name] = deterministic_cap(derived, maximum, seed + offset)
    return result


def load_target_split(
    root: Path,
    target: str,
    split_name: str,
    config: dict[str, Any],
    maximum: int = 0,
    seed: int = 0,
) -> pd.DataFrame:
    """Compatibility helper for one split; training uses one scan per target."""
    return load_target_splits(root, target, (split_name,), config, maximum, seed)[split_name]


def assert_split_isolation(frames: dict[str, pd.DataFrame], config: dict[str, Any]) -> None:
    parts = []
    for name, frame in frames.items():
        part = frame[["run_time_utc", "valid_time_utc"]].copy()
        part["_split"] = name
        parts.append(part)
    combined = pd.concat(parts, ignore_index=True)
    validate_no_overlap(combined, combined["_split"], config)


def choose_threshold(
    probability: np.ndarray,
    observed: np.ndarray,
    candidates: list[float],
    weights: dict[str, float],
) -> tuple[float, pd.DataFrame]:
    rows = []
    for threshold in candidates:
        predicted = probability >= threshold
        hits = int(np.sum(observed & predicted))
        misses = int(np.sum(observed & ~predicted))
        false = int(np.sum(~observed & predicted))
        correct_negatives = int(np.sum(~observed & ~predicted))
        total = hits + misses + false + correct_negatives
        pod = hits / (hits + misses) if hits + misses else np.nan
        far = false / (hits + false) if hits + false else np.nan
        csi = hits / (hits + misses + false) if hits + misses + false else np.nan
        random_hits = ((hits + misses) * (hits + false) / total) if total else np.nan
        ets_denominator = hits + misses + false - random_hits
        ets = (hits - random_hits) / ets_denominator if ets_denominator else np.nan
        frequency_bias = (hits + false) / (hits + misses) if hits + misses else np.nan
        bias_penalty = abs(np.log(max(frequency_bias, 1e-12))) if np.isfinite(frequency_bias) else np.nan
        selection_score = (
            float(weights["csi"]) * csi
            + float(weights["ets"]) * ets
            - float(weights["frequency_bias_penalty"]) * bias_penalty
        )
        rows.append(
            {
                "probability_threshold": threshold,
                "hits": hits,
                "misses": misses,
                "false_alarms": false,
                "correct_negatives": correct_negatives,
                "pod": pod,
                "far": far,
                "csi": csi,
                "ets": ets,
                "frequency_bias": frequency_bias,
                "selection_score": selection_score,
            }
        )
    table = pd.DataFrame(rows)
    finite = table.loc[table["selection_score"].notna()]
    if finite.empty:
        raise ValueError("Rain threshold validation has no observed or predicted events")
    selected = finite.sort_values(
        ["selection_score", "csi", "probability_threshold"],
        ascending=[False, False, True],
    ).iloc[0]
    return float(selected.probability_threshold), table


def threshold_key(threshold_mm_6h: float) -> str:
    """JSON/joblib key that remains stable across Python and YAML parsers."""
    return f"{float(threshold_mm_6h):g}"


def occurrence_selection_scores(
    probability: np.ndarray,
    observed: np.ndarray,
    weights: dict[str, float],
) -> dict[str, float]:
    """Threshold-free selection using calibration and rare-event ranking.

    Brier skill is measured against climatology. Average precision is used
    instead of accuracy because the 5/10-mm exceedances are imbalanced.
    """
    probability = np.clip(np.asarray(probability, dtype=float), 0.0, 1.0)
    observed = np.asarray(observed, dtype=bool)
    if observed.size == 0 or np.unique(observed).size < 2:
        raise ValueError("Rain occurrence selection needs both event and non-event rows")
    truth = observed.astype(float)
    brier = float(np.mean((probability - truth) ** 2))
    climatology = float(truth.mean())
    reference_brier = float(np.mean((climatology - truth) ** 2))
    brier_skill = float(1.0 - brier / reference_brier)
    average_precision = float(average_precision_score(observed, probability))
    score = (
        float(weights["brier_skill"]) * brier_skill
        + float(weights["average_precision"]) * average_precision
    )
    return {
        "brier": brier,
        "climatology_brier": reference_brier,
        "brier_skill": brier_skill,
        "average_precision": average_precision,
        "selection_score": score,
    }


def project_exceedance_probabilities(
    probabilities: dict[str, np.ndarray], thresholds: list[float]
) -> dict[str, np.ndarray]:
    """Enforce P(Y>=t) non-increasing as the threshold rises."""
    ordered = sorted(float(value) for value in thresholds)
    matrix = np.column_stack(
        [np.clip(np.asarray(probabilities[threshold_key(value)], dtype=float), 0.0, 1.0) for value in ordered]
    )
    projected = np.minimum.accumulate(matrix, axis=1)
    return {threshold_key(value): projected[:, index] for index, value in enumerate(ordered)}


def nested_event_decisions(
    probabilities: dict[str, np.ndarray],
    decision_thresholds: dict[str, float],
    thresholds: list[float],
) -> dict[str, np.ndarray]:
    """Create logically nested fixed-threshold exceedance decisions."""
    ordered = sorted(float(value) for value in thresholds)
    matrix = np.column_stack(
        [
            np.asarray(probabilities[threshold_key(value)], dtype=float)
            >= float(decision_thresholds[threshold_key(value)])
            for value in ordered
        ]
    )
    nested = np.maximum.accumulate(matrix[:, ::-1], axis=1)[:, ::-1]
    return {threshold_key(value): nested[:, index] for index, value in enumerate(ordered)}


def event_decisions_for_route(
    probabilities: dict[str, np.ndarray],
    decision_thresholds: dict[str, float],
    thresholds: list[float],
    raw_amount: np.ndarray,
    route: str,
) -> dict[str, np.ndarray]:
    """Apply a validation-selected event route while preserving threshold nesting."""
    ordered = sorted(float(value) for value in thresholds)
    head = nested_event_decisions(probabilities, decision_thresholds, ordered)
    head_matrix = np.column_stack([head[threshold_key(value)] for value in ordered])
    raw_values = np.maximum(np.asarray(raw_amount, dtype=float), 0.0)
    raw_matrix = np.column_stack([raw_values >= value for value in ordered])
    if route == "calibrated_head":
        matrix = head_matrix
    elif route == "raw":
        matrix = raw_matrix
    elif route == "calibrated_head_or_raw":
        matrix = head_matrix | raw_matrix
    else:
        raise ValueError(f"unknown rain event decision route: {route}")
    matrix = np.maximum.accumulate(matrix[:, ::-1], axis=1)[:, ::-1]
    return {threshold_key(value): matrix[:, index] for index, value in enumerate(ordered)}


def select_event_decision_route(
    probabilities: dict[str, np.ndarray],
    decision_thresholds: dict[str, float],
    thresholds: list[float],
    raw_amount: np.ndarray,
    observed_amount: np.ndarray,
    route_candidates: list[str],
    weights: dict[str, float],
) -> tuple[str, pd.DataFrame]:
    """Select a route on validation with RAW as a CSI/ETS no-regression floor."""
    observed_values = np.asarray(observed_amount, dtype=float)
    rows: list[dict[str, float | str | bool]] = []
    route_scores: dict[str, list[float]] = {}
    route_passes: dict[str, bool] = {}
    raw_decisions = event_decisions_for_route(
        probabilities, decision_thresholds, thresholds, raw_amount, "raw"
    )
    raw_stats: dict[str, dict[str, float]] = {}
    for event_threshold in thresholds:
        key = threshold_key(event_threshold)
        raw_stats[key] = choose_threshold(
            raw_decisions[key].astype(float),
            observed_values >= float(event_threshold),
            [0.5],
            weights,
        )[1].iloc[0].to_dict()
    for route in route_candidates:
        decisions = event_decisions_for_route(
            probabilities, decision_thresholds, thresholds, raw_amount, route
        )
        scores: list[float] = []
        passes = True
        for event_threshold in thresholds:
            key = threshold_key(event_threshold)
            row = choose_threshold(
                decisions[key].astype(float),
                observed_values >= float(event_threshold),
                [0.5],
                weights,
            )[1].iloc[0].to_dict()
            raw_row = raw_stats[key]
            no_regression = bool(
                row["csi"] >= raw_row["csi"] and row["ets"] >= raw_row["ets"]
            )
            passes = passes and no_regression
            scores.append(float(row["selection_score"]))
            rows.append(
                {
                    "route": route,
                    "event_threshold_mm_6h": float(event_threshold),
                    **{name: row[name] for name in (
                        "hits", "misses", "false_alarms", "correct_negatives",
                        "pod", "far", "csi", "ets", "frequency_bias", "selection_score",
                    )},
                    "raw_csi": raw_row["csi"],
                    "raw_ets": raw_row["ets"],
                    "passes_raw_no_regression": no_regression,
                }
            )
        route_scores[route] = scores
        route_passes[route] = passes
    eligible = [route for route in route_candidates if route_passes[route]]
    # V13 does not hide a failed learned event head by silently selecting RAW.
    # If no learned route clears the validation floor, retain the best learned
    # route and expose route_passes_all_thresholds=false; release evaluation
    # must then block promotion.
    pool = eligible or list(route_candidates)
    selected = max(
        pool,
        key=lambda route: (float(np.mean(route_scores[route])), -route_candidates.index(route)),
    )
    table = pd.DataFrame(rows)
    table["route_passes_all_thresholds"] = table["route"].map(route_passes)
    table["selected"] = table["route"].eq(selected)
    return selected, table


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def regression_scores(reference: pd.Series, prediction: np.ndarray) -> dict[str, float]:
    observed = reference.to_numpy(dtype=float)
    error = prediction - observed
    return {
        "rmse": float(mean_squared_error(observed, prediction) ** 0.5),
        "mae": float(mean_absolute_error(observed, prediction)),
        "bias": float(np.mean(error)),
    }


def select_rain_amount_lead_blends(
    frame: pd.DataFrame,
    candidate_amount: np.ndarray,
    candidate_weights: list[float],
) -> tuple[dict[str, float], pd.DataFrame]:
    """Select validation-only candidate/RAW blends independently by lead.

    RAW (weight 0) is always available. A blend is eligible only when both
    RMSE and MAE do not regress against RAW for that lead. This protects the
    short-lead cycle bins that an aggregate rain score can hide.
    """
    candidate = np.asarray(candidate_amount, dtype=float)
    if len(candidate) != len(frame):
        raise ValueError("rain amount validation prediction length mismatch")
    weights = sorted({float(value) for value in candidate_weights})
    if not weights or weights[0] != 0.0 or any(value < 0.0 or value > 1.0 for value in weights):
        raise ValueError("rain amount lead blend candidates must include 0 and stay in [0,1]")
    selections: dict[str, float] = {}
    rows: list[dict[str, float | int | bool]] = []
    leads = frame["lead_time_hours"].to_numpy(dtype=int)
    raw_all = np.maximum(frame["tigge_value"].to_numpy(dtype=float), 0.0)
    observed_all = frame["era5_value"].to_numpy(dtype=float)
    for lead in sorted(np.unique(leads)):
        mask = leads == lead
        raw = raw_all[mask]
        observed = observed_all[mask]
        postprocessed = candidate[mask]
        raw_stats = regression_scores(pd.Series(observed), raw)
        options: list[dict[str, float | int | bool]] = []
        for weight in weights:
            blended = raw + weight * (postprocessed - raw)
            stats = regression_scores(pd.Series(observed), blended)
            eligible = bool(
                stats["rmse"] <= raw_stats["rmse"] and stats["mae"] <= raw_stats["mae"]
            )
            rmse_ratio = stats["rmse"] / raw_stats["rmse"] if raw_stats["rmse"] else 1.0
            mae_ratio = stats["mae"] / raw_stats["mae"] if raw_stats["mae"] else 1.0
            options.append(
                {
                    "lead_time_hours": int(lead),
                    "n": int(mask.sum()),
                    "candidate_weight": weight,
                    "rmse": stats["rmse"],
                    "mae": stats["mae"],
                    "bias": stats["bias"],
                    "raw_rmse": raw_stats["rmse"],
                    "raw_mae": raw_stats["mae"],
                    "rmse_ratio": rmse_ratio,
                    "mae_ratio": mae_ratio,
                    "selection_objective": 0.5 * rmse_ratio + 0.5 * mae_ratio,
                    "passes_raw_no_regression": eligible,
                }
            )
        feasible = [row for row in options if bool(row["passes_raw_no_regression"])]
        selected = min(
            feasible,
            key=lambda row: (float(row["selection_objective"]), float(row["candidate_weight"])),
        )
        selections[str(int(lead))] = float(selected["candidate_weight"])
        for row in options:
            row["selected"] = bool(row is selected)
            rows.append(row)
    return selections, pd.DataFrame(rows)


def apply_rain_amount_lead_blends(
    frame: pd.DataFrame,
    candidate_amount: np.ndarray,
    candidate_weights_by_lead: dict[str, float],
) -> np.ndarray:
    candidate = np.asarray(candidate_amount, dtype=float)
    raw = np.maximum(frame["tigge_value"].to_numpy(dtype=float), 0.0)
    leads = frame["lead_time_hours"].to_numpy(dtype=int)
    missing = sorted({str(int(value)) for value in np.unique(leads)} - set(candidate_weights_by_lead))
    if missing:
        raise ValueError(f"rain amount lead blend missing lead times: {missing}")
    weights = np.asarray([candidate_weights_by_lead[str(int(value))] for value in leads], dtype=float)
    if not np.isfinite(weights).all() or (weights < 0.0).any() or (weights > 1.0).any():
        raise ValueError("rain amount lead blend weights outside [0,1]")
    return np.maximum(raw + weights * (candidate - raw), 0.0)


def event_csi(observed_amount: np.ndarray, predicted_amount: np.ndarray, threshold: float) -> float:
    observed = np.asarray(observed_amount, dtype=float) >= threshold
    predicted = np.asarray(predicted_amount, dtype=float) >= threshold
    hits = int(np.sum(observed & predicted))
    misses = int(np.sum(observed & ~predicted))
    false_alarms = int(np.sum(~observed & predicted))
    denominator = hits + misses + false_alarms
    return hits / denominator if denominator else float("nan")


def plot_pilot_selection(metrics: pd.DataFrame, output: Path) -> None:
    """Visual audit of every bounded candidate considered during pilot."""
    figure, axes = plt.subplots(1, 3, figsize=(17, 5))
    continuous_rows = metrics.loc[metrics["task"].eq("continuous_selection_block")]
    targets = sorted(continuous_rows["target"].astype(str).unique())
    candidates = sorted(continuous_rows["candidate"].astype(str).unique())
    x = np.arange(len(targets)); width = 0.8 / max(len(candidates), 1)
    for index, candidate in enumerate(candidates):
        values = continuous_rows.loc[continuous_rows["candidate"].eq(candidate)].set_index("target").reindex(targets)
        axes[0].bar(x + (index - (len(candidates) - 1) / 2) * width, values["rmse"], width, label=candidate)
    axes[0].set(xticks=x, xticklabels=targets, title="Continuous candidate selection", ylabel="Validation RMSE", xlabel="Target")
    if candidates:
        axes[0].legend(fontsize=7)
    else:
        frozen = metrics.loc[
            metrics["task"].eq("frozen_continuous_champion_contract")
        ]
        axes[0].text(
            0.5,
            0.5,
            "Frozen V14 contract\n"
            + "\n".join(
                f"{row.target}: {row.candidate}" for row in frozen.itertuples()
            ),
            ha="center",
            va="center",
            transform=axes[0].transAxes,
        )
        axes[0].set_axis_off()

    occurrence = metrics.loc[metrics["task"].eq("occurrence_threshold_head")].copy()
    occurrence = occurrence.sort_values(["event_threshold_mm_6h", "candidate"])
    occurrence["label"] = occurrence.apply(
        lambda row: f"{row['candidate']}@{float(row['event_threshold_mm_6h']):g}mm", axis=1
    )
    axes[1].bar(occurrence["label"], occurrence["selection_score"], color="#457b9d")
    axes[1].set(
        title="Threshold-specific rain occurrence heads",
        ylabel="Brier-skill + average-precision score (higher is better)",
    )
    axes[1].tick_params(axis="x", rotation=75, labelsize=6)

    strategies = metrics.loc[
        metrics["task"].eq("occurrence_strategy_selection")
    ].sort_values("candidate")
    axes[2].bar(strategies["candidate"], strategies["selection_score"], color="#2a9d8f")
    axes[2].set(
        title="Occurrence family selection",
        ylabel="Weighted validation Brier skill (higher is better)",
    )
    axes[2].tick_params(axis="x", rotation=55, labelsize=7)
    figure.suptitle("Pilot validation only — protected test remains unopened")
    figure.tight_layout(); figure.savefig(output / "pilot_validation_selection.png", dpi=180); plt.close(figure)


def plot_full_validation_diagnostics(
    continuous_rows: list[dict[str, Any]],
    threshold_table: pd.DataFrame,
    amount_blend_table: pd.DataFrame,
    output: Path,
) -> None:
    """Plot only validation diagnostics; never use the test to select a model."""
    frame = pd.DataFrame(continuous_rows).sort_values("target")
    figure, axes = plt.subplots(1, 3, figsize=(17, 5))
    x = np.arange(len(frame)); width = 0.25
    axes[0].bar(x - width, frame["raw_validation_rmse"], width, label="RAW")
    axes[0].bar(x, frame["uncalibrated_validation_rmse"], width, label="candidate identity")
    axes[0].bar(x + width, frame["validation_rmse"], width, label="selected calibration")
    axes[0].set(xticks=x, xticklabels=frame["target"], title="Continuous calibration check block", ylabel="RMSE")
    axes[0].legend(fontsize=8)
    for event_threshold, values in threshold_table.groupby(
        "event_threshold_mm_6h", sort=True
    ):
        axes[1].plot(
            values["probability_threshold"],
            values["selection_score"],
            marker="o",
            label=f"{float(event_threshold):g} mm",
        )
    axes[1].set(
        title="Rain occurrence threshold selection",
        xlabel="Probability threshold",
        ylabel="CSI/ETS/bias objective",
    )
    axes[1].legend(fontsize=7)
    for route, values in amount_blend_table.groupby("route", sort=True):
        values = values.sort_values("blend")
        axes[2].plot(
            values["blend"], values["selection_score"], marker="o", label=route
        )
    axes[2].set(
        title="Rain amount route + calibration",
        xlabel="Isotonic blend",
        ylabel="Predeclared selection score",
    )
    axes[2].legend(fontsize=7)
    figure.suptitle("Validation diagnostics — no protected-test selection")
    figure.tight_layout(); figure.savefig(output / "full_validation_diagnostics.png", dpi=180); plt.close(figure)


def require_lightgbm() -> None:
    if lightgbm is None or LGBMClassifier is None or LGBMRegressor is None:
        raise RuntimeError(
            "A LightGBM candidate was selected but lightgbm is unavailable. "
            "Install the binary wheel declared in requirements.txt; do not "
            "silently replace the candidate with HGB."
        )


def continuous_model_parameters(
    candidate: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    params = dict(candidate)
    family = str(params.pop("family", "hist_gradient_boosting"))
    if family not in {"hist_gradient_boosting", "light_gradient_boosting"}:
        raise ValueError(f"Unknown continuous model family: {family}")
    return params, family


def fit_continuous_model(
    frame: pd.DataFrame,
    columns: list[str],
    candidate: dict[str, Any],
    seed: int,
) -> tuple[object, str]:
    params, family = continuous_model_parameters(candidate)
    if family == "hist_gradient_boosting":
        model: object = HistGradientBoostingRegressor(
            **{**params, "random_state": seed}
        )
    else:
        require_lightgbm()
        model = LGBMRegressor(  # type: ignore[misc]
            **{
                "random_state": seed,
                "n_jobs": -1,
                "verbosity": -1,
                "deterministic": True,
                "force_col_wise": True,
                **params,
            }
        )
    model.fit(frame[columns], frame["target_error"])
    return model, family


def occurrence_model_parameters(
    candidate: dict[str, Any],
) -> tuple[dict[str, Any], str, str]:
    params = dict(candidate)
    family = str(params.pop("family", "hist_gradient_boosting"))
    scheme = str(params.pop("sample_weight_scheme", "uniform"))
    # These configure the bounded two-pass weighting procedure, not sklearn's
    # HistGradientBoostingClassifier itself.
    params.pop("focal_gamma", None)
    params.pop("focal_positive_alpha", None)
    params.pop("focal_min_weight", None)
    params.pop("focal_base_scheme", None)
    if scheme not in {
        "uniform",
        "dry_1_5",
        "positive_threshold_weighted",
        "focal_two_pass",
    }:
        raise ValueError(f"Unknown rain occurrence sample-weight scheme: {scheme}")
    if family not in {"hist_gradient_boosting", "light_gradient_boosting"}:
        raise ValueError(f"Unknown rain occurrence model family: {family}")
    return params, scheme, family


def build_occurrence_classifier(
    params: dict[str, Any], family: str, seed: int
) -> object:
    if family == "hist_gradient_boosting":
        return HistGradientBoostingClassifier(
            **{**params, "random_state": seed}
        )
    require_lightgbm()
    return LGBMClassifier(  # type: ignore[misc]
        **{
            "random_state": seed,
            "n_jobs": -1,
            "verbosity": -1,
            "deterministic": True,
            "force_col_wise": True,
            **params,
        }
    )


def focal_occurrence_sample_weight(
    labels: np.ndarray,
    probabilities: np.ndarray,
    event_threshold: float,
    config: dict[str, Any],
    candidate: dict[str, Any],
) -> np.ndarray:
    """Return normalized focal-inspired weights for a second HGB fit.

    HistGradientBoosting does not expose a custom focal objective. A first
    training-only classifier estimates example difficulty; the second fit uses
    ``(1 - p_t)**gamma`` to down-weight already-correct easy cases. This is a
    bounded hard-example reweighting experiment, not a claim that sklearn HGB
    implements the exact differentiable focal loss.
    """

    observed = np.asarray(labels, dtype=bool)
    probability = np.clip(np.asarray(probabilities, dtype=float), 1e-6, 1.0 - 1e-6)
    if probability.shape != observed.shape:
        raise ValueError("focal occurrence labels/probabilities shape mismatch")
    gamma = float(candidate.get("focal_gamma", 2.0))
    positive_alpha = float(candidate.get("focal_positive_alpha", 0.75))
    minimum = float(candidate.get("focal_min_weight", 0.02))
    if gamma <= 0.0:
        raise ValueError("focal_gamma must be positive")
    if not 0.0 < positive_alpha < 1.0:
        raise ValueError("focal_positive_alpha must be in (0,1)")
    if not 0.0 <= minimum <= 1.0:
        raise ValueError("focal_min_weight must be in [0,1]")
    probability_true = np.where(observed, probability, 1.0 - probability)
    alpha = np.where(observed, positive_alpha, 1.0 - positive_alpha)
    difficulty = np.maximum((1.0 - probability_true) ** gamma, minimum)
    weights = alpha * difficulty
    base_scheme = str(candidate.get("focal_base_scheme", "positive_threshold_weighted"))
    if base_scheme == "positive_threshold_weighted":
        positive_weight = float(
            config["rain"]["positive_class_weight_by_threshold"][
                threshold_key(event_threshold)
            ]
        )
        weights *= np.where(observed, positive_weight, 1.0)
    elif base_scheme != "uniform":
        raise ValueError(f"Unknown focal base weighting: {base_scheme}")
    mean = float(np.mean(weights))
    if not np.isfinite(mean) or mean <= 0.0:
        raise ValueError("focal occurrence weights are not finite and positive")
    return np.asarray(weights / mean, dtype=float)


def fit_occurrence_head(
    frame: pd.DataFrame,
    columns: list[str],
    event_threshold: float,
    candidate: dict[str, Any],
    config: dict[str, Any],
    seed: int,
) -> tuple[object, str]:
    """Fit one separate exceedance head, optionally with two-pass weighting."""

    params, scheme, family = occurrence_model_parameters(candidate)
    labels = frame["rain_occurs"].to_numpy(dtype=bool)
    if scheme != "focal_two_pass":
        model = build_occurrence_classifier(params, family, seed)
        model.fit(
            frame[columns],
            labels,
            sample_weight=occurrence_sample_weight(
                frame, scheme, event_threshold, config
            ),
        )
        return model, scheme

    base_scheme = str(candidate.get("focal_base_scheme", "positive_threshold_weighted"))
    first = build_occurrence_classifier(params, family, seed)
    first.fit(
        frame[columns],
        labels,
        sample_weight=occurrence_sample_weight(
            frame, base_scheme, event_threshold, config
        ),
    )
    first_probability = first.predict_proba(frame[columns])[:, 1]
    weights = focal_occurrence_sample_weight(
        labels, first_probability, event_threshold, config, candidate
    )
    del first, first_probability
    model = build_occurrence_classifier(params, family, seed + 104729)
    model.fit(frame[columns], labels, sample_weight=weights)
    return model, scheme


def fit_conditional_exceedance_occurrence(
    frame: pd.DataFrame,
    columns: list[str],
    thresholds: list[float],
    candidate: dict[str, Any],
    config: dict[str, Any],
    seed: int,
) -> dict[str, Any]:
    """Fit a nested precipitation hurdle without duplicating dry cases.

    The first head learns P(Y >= t0).  Every following head is trained only on
    cases satisfying the preceding observed threshold and learns
    P(Y >= ti | Y >= t{i-1}).  Multiplying the conditional probabilities gives
    unconditional, exactly nested exceedance probabilities.  This makes the
    scarce 5/10-mm events compete with rainy cases instead of millions of dry
    rows, while every inference feature remains known at forecast issue time.
    """

    params = dict(candidate)
    family = str(params.pop("family", ""))
    if family != "conditional_exceedance_hgb":
        raise ValueError(f"Unknown conditional occurrence family: {family}")
    scheme = str(params.pop("sample_weight_scheme", "uniform"))
    if scheme not in {"uniform", "positive_threshold_weighted"}:
        raise ValueError(f"Unknown conditional occurrence weighting: {scheme}")
    ordered = sorted(float(value) for value in thresholds)
    heads: dict[str, Any] = {}
    parents: dict[str, str | None] = {}
    schemes: dict[str, str] = {}
    observed = frame["era5_value"].to_numpy(dtype=float)
    for index, event_threshold in enumerate(ordered):
        key = threshold_key(event_threshold)
        parent = ordered[index - 1] if index else None
        eligible = np.ones(len(frame), dtype=bool) if parent is None else observed >= parent
        training = rain_labels(frame.loc[eligible].copy(), event_threshold)
        if training["rain_occurs"].nunique() < 2:
            raise ValueError(
                f"Conditional rain head {event_threshold:g} mm/6h lacks both labels "
                f"after conditioning on {parent if parent is not None else 'all cases'}"
            )
        model = HistGradientBoostingClassifier(
            **{**params, "random_state": seed + index}
        ).fit(
            training[columns],
            training["rain_occurs"],
            sample_weight=occurrence_sample_weight(
                training, scheme, event_threshold, config
            ),
        )
        heads[key] = model
        parents[key] = threshold_key(parent) if parent is not None else None
        schemes[key] = scheme
    return {
        "family": family,
        "heads": heads,
        "feature_columns": list(columns),
        "thresholds_mm_6h": ordered,
        "parent_threshold_by_threshold": parents,
        "sample_weight_scheme_by_threshold": schemes,
    }


def conditional_exceedance_probabilities(
    artifact: dict[str, Any],
    frame: pd.DataFrame,
    columns: list[str],
) -> dict[str, np.ndarray]:
    if artifact.get("family") != "conditional_exceedance_hgb":
        raise ValueError("Invalid conditional-exceedance occurrence artifact")
    if artifact.get("feature_columns") != list(columns):
        raise ValueError("Conditional occurrence feature order differs from training contract")
    ordered = [float(value) for value in artifact["thresholds_mm_6h"]]
    heads = artifact["heads"]
    cumulative = np.ones(len(frame), dtype=float)
    probabilities: dict[str, np.ndarray] = {}
    for event_threshold in ordered:
        key = threshold_key(event_threshold)
        conditional = np.asarray(
            heads[key].predict_proba(frame[columns])[:, 1], dtype=float
        )
        cumulative = cumulative * np.clip(conditional, 0.0, 1.0)
        probabilities[key] = cumulative.copy()
    return probabilities


def rain_category_labels(values: np.ndarray, thresholds: list[float]) -> np.ndarray:
    """Map precipitation to dry/light/moderate/heavy ordered categories."""
    ordered = np.asarray(sorted(float(value) for value in thresholds), dtype=float)
    amount = np.maximum(np.asarray(values, dtype=float), 0.0)
    if not np.isfinite(amount).all():
        raise ValueError("Rain category labels require finite precipitation")
    return np.digitize(amount, ordered, right=False).astype(np.int16)


def effective_number_class_weights(labels: np.ndarray, beta: float) -> np.ndarray:
    """Class-balanced weights using the effective-number formulation.

    This remains a bounded validation challenger, not a claim that rare-event
    reweighting is intrinsically calibrated. Uniform training stays eligible
    and proper-score validation may reject these weights.
    """
    labels = np.asarray(labels, dtype=int)
    if not 0.0 <= beta < 1.0:
        raise ValueError("effective-number beta must be in [0, 1)")
    classes, counts = np.unique(labels, return_counts=True)
    if beta == 0.0:
        weights = np.ones_like(counts, dtype=float)
    else:
        effective = (1.0 - np.power(beta, counts.astype(float))) / (1.0 - beta)
        weights = 1.0 / effective
    weights *= float(len(weights)) / float(weights.sum())
    by_class = {int(label): float(weight) for label, weight in zip(classes, weights, strict=True)}
    row_weights = np.asarray([by_class[int(label)] for label in labels], dtype=float)
    return row_weights / float(row_weights.mean())


def fit_ordered_category_occurrence(
    frame: pd.DataFrame,
    columns: list[str],
    thresholds: list[float],
    candidate: dict[str, Any],
    seed: int,
) -> dict[str, Any]:
    """Fit one categorical precipitation distribution shared by all thresholds.

    The five mutually exclusive bins (<0.1, 0.1--1, 1--5, 5--10, >=10 mm)
    share one model. Exceedance probabilities are exact sums of bin
    probabilities, so they are nested by construction and rare categories do
    not require four unrelated binary models.
    """
    params = dict(candidate)
    family = str(params.pop("family", ""))
    scheme = str(params.pop("sample_weight_scheme", "uniform"))
    beta = float(params.pop("effective_number_beta", 0.0))
    ordered = sorted(float(value) for value in thresholds)
    labels = rain_category_labels(frame["era5_value"].to_numpy(dtype=float), ordered)
    expected_classes = np.arange(len(ordered) + 1, dtype=int)
    if not np.array_equal(np.unique(labels), expected_classes):
        raise ValueError(
            "Ordered-category rain training requires at least one row in every fixed bin"
        )
    if scheme == "uniform":
        sample_weight = None
    elif scheme == "effective_number":
        sample_weight = effective_number_class_weights(labels, beta)
    else:
        raise ValueError(f"Unknown ordered-category weighting: {scheme}")

    if family == "ordered_category_hist_gradient_boosting":
        model = HistGradientBoostingClassifier(
            **{**params, "random_state": seed}
        )
    elif family == "ordered_category_light_gradient_boosting":
        require_lightgbm()
        model = LGBMClassifier(
            **{
                **params,
                "objective": "multiclass",
                "num_class": len(expected_classes),
                "random_state": seed,
                "n_jobs": -1,
                "verbosity": -1,
            }
        )
    else:
        raise ValueError(f"Unknown ordered-category occurrence family: {family}")
    model.fit(frame[columns], labels, sample_weight=sample_weight)
    return {
        "family": "ordered_category_classifier",
        "model_family": family,
        "model": model,
        "feature_columns": list(columns),
        "thresholds_mm_6h": ordered,
        "classes": expected_classes.tolist(),
        "sample_weight_scheme": scheme,
        "effective_number_beta": beta if scheme == "effective_number" else None,
    }


def ordered_category_probabilities(
    artifact: dict[str, Any], frame: pd.DataFrame, columns: list[str]
) -> dict[str, np.ndarray]:
    if artifact.get("family") != "ordered_category_classifier":
        raise ValueError("Invalid ordered-category occurrence artifact")
    if artifact.get("feature_columns") != list(columns):
        raise ValueError("Ordered-category occurrence feature order differs from training contract")
    model = artifact["model"]
    thresholds = [float(value) for value in artifact["thresholds_mm_6h"]]
    expected_classes = np.arange(len(thresholds) + 1, dtype=int)
    model_classes = np.asarray(model.classes_, dtype=int)
    if not np.array_equal(model_classes, expected_classes):
        raise ValueError("Ordered-category model classes differ from artifact contract")
    category_probability = np.asarray(model.predict_proba(frame[columns]), dtype=float)
    if category_probability.shape != (len(frame), len(expected_classes)):
        raise ValueError("Ordered-category model returned an invalid probability matrix")
    category_probability = np.clip(category_probability, 0.0, 1.0)
    totals = category_probability.sum(axis=1, keepdims=True)
    category_probability = np.divide(
        category_probability,
        totals,
        out=np.full_like(category_probability, 1.0 / len(expected_classes)),
        where=totals > 0.0,
    )
    return {
        threshold_key(threshold): category_probability[:, index + 1 :].sum(axis=1)
        for index, threshold in enumerate(thresholds)
    }


def _row_slices(length: int, batch_size: int):
    for start in range(0, length, batch_size):
        yield slice(start, min(start + batch_size, length))


def fit_shared_threshold_occurrence(
    frame: pd.DataFrame,
    columns: list[str],
    thresholds: list[float],
    candidate: dict[str, Any],
    config: dict[str, Any],
    seed: int,
) -> dict[str, Any]:
    """Fit one regularized logistic equation shared by all rain thresholds.

    The final feature is log1p(threshold_mm_6h).  Sharing all meteorological
    coefficients reduces the variance of four independent rare-event heads.
    Training is batched so the full Gold cohort is never duplicated fourfold.
    """
    params = dict(candidate)
    family = str(params.pop("family", ""))
    if family != "shared_threshold_logistic_sgd":
        raise ValueError(f"Unknown shared occurrence family: {family}")
    epochs = int(params.pop("epochs", 4))
    batch_size = int(params.pop("batch_size", 100_000))
    scheme = str(params.pop("sample_weight_scheme", "positive_threshold_weighted"))
    if epochs < 1 or batch_size < 1:
        raise ValueError("shared occurrence epochs and batch_size must be positive")
    scaler = StandardScaler()
    for part in _row_slices(len(frame), batch_size):
        scaler.partial_fit(frame.iloc[part][columns].to_numpy(dtype=float))
    model = SGDClassifier(
        loss="log_loss",
        penalty="l2",
        random_state=seed,
        average=True,
        **params,
    )
    first = True
    ordered = sorted(float(value) for value in thresholds)
    for epoch in range(epochs):
        epoch_thresholds = ordered if epoch % 2 == 0 else list(reversed(ordered))
        for event_threshold in epoch_thresholds:
            labels = frame["era5_value"].to_numpy(dtype=float) >= event_threshold
            positive_weight = float(
                config["rain"]["positive_class_weight_by_threshold"][threshold_key(event_threshold)]
            )
            for part in _row_slices(len(frame), batch_size):
                base = scaler.transform(frame.iloc[part][columns].to_numpy(dtype=float))
                threshold_feature = np.full(
                    (len(base), 1), np.log1p(event_threshold), dtype=float
                )
                features = np.column_stack([base, threshold_feature])
                weights = None
                if scheme == "positive_threshold_weighted":
                    weights = np.where(labels[part], positive_weight, 1.0)
                elif scheme != "uniform":
                    raise ValueError(f"Unknown shared occurrence weighting: {scheme}")
                kwargs = {"classes": np.array([False, True])} if first else {}
                model.partial_fit(features, labels[part], sample_weight=weights, **kwargs)
                first = False
    return {
        "family": family,
        "model": model,
        "scaler": scaler,
        "feature_columns": list(columns),
        "threshold_feature": "log1p_threshold_mm_6h",
        "sample_weight_scheme": scheme,
        "epochs": epochs,
        "batch_size": batch_size,
    }


def shared_threshold_probability(
    artifact: dict[str, Any],
    frame: pd.DataFrame,
    columns: list[str],
    threshold_mm_6h: float,
) -> np.ndarray:
    if artifact.get("family") != "shared_threshold_logistic_sgd":
        raise ValueError("Invalid shared-threshold occurrence artifact")
    if artifact.get("feature_columns") != list(columns):
        raise ValueError("Shared occurrence feature order differs from training contract")
    base = artifact["scaler"].transform(frame[columns].to_numpy(dtype=float))
    threshold_feature = np.full(
        (len(base), 1), np.log1p(float(threshold_mm_6h)), dtype=float
    )
    return artifact["model"].predict_proba(
        np.column_stack([base, threshold_feature])
    )[:, 1]


def occurrence_probability(
    artifact: dict[str, Any],
    frame: pd.DataFrame,
    columns: list[str],
    threshold_mm_6h: float,
) -> np.ndarray:
    """Predict an unconditional exceedance probability for any supported head."""
    if artifact.get("family") == "shared_threshold_logistic_sgd":
        return shared_threshold_probability(artifact, frame, columns, threshold_mm_6h)
    if artifact.get("family") == "conditional_exceedance_hgb":
        return conditional_exceedance_probabilities(artifact, frame, columns)[
            threshold_key(threshold_mm_6h)
        ]
    if artifact.get("family") == "ordered_category_classifier":
        return ordered_category_probabilities(artifact, frame, columns)[
            threshold_key(threshold_mm_6h)
        ]
    key = threshold_key(threshold_mm_6h)
    return artifact[key].predict_proba(frame[columns])[:, 1]


def occurrence_sample_weight(
    frame: pd.DataFrame,
    scheme: str,
    threshold_mm_6h: float = 0.1,
    config: dict[str, Any] | None = None,
) -> np.ndarray | None:
    if scheme == "uniform":
        return None
    event = frame["rain_occurs"].to_numpy(dtype=bool)
    if scheme == "dry_1_5":
        return np.where(event, 1.0, 1.5)
    if config is None:
        raise ValueError("Threshold-weighted occurrence training requires config")
    weights = config["rain"]["positive_class_weight_by_threshold"]
    positive_weight = float(weights[threshold_key(threshold_mm_6h)])
    return np.where(event, positive_weight, 1.0)


def amount_model_parameters(candidate: dict[str, Any]) -> tuple[dict[str, Any], str, str, str]:
    params = dict(candidate)
    family = str(params.pop("family", "hist_gradient_boosting"))
    scheme = str(params.pop("sample_weight_scheme", "uniform"))
    transform = str(params.pop("target_transform", "log1p"))
    if scheme not in {"uniform", "fixed_threshold_tail"}:
        raise ValueError(f"Unknown rain amount sample-weight scheme: {scheme}")
    if transform not in {"log1p", "identity"}:
        raise ValueError(f"Unknown rain amount target transform: {transform}")
    if family not in {
        "hist_gradient_boosting",
        "gamma_glm",
        "light_gradient_boosting",
    }:
        raise ValueError(f"Unknown rain amount model family: {family}")
    if family == "gamma_glm" and transform != "identity":
        raise ValueError("Gamma amount model requires the identity target transform")
    return params, scheme, transform, family


def fit_amount_model(
    frame: pd.DataFrame,
    columns: list[str],
    candidate: dict[str, Any],
    config: dict[str, Any],
    seed: int,
) -> tuple[object, str, str, str]:
    params, scheme, transform, family = amount_model_parameters(candidate)
    sample_weight = rain_amount_sample_weight(frame, config, scheme)
    target = rain_amount_training_target(frame, transform)
    if family == "hist_gradient_boosting":
        model: object = HistGradientBoostingRegressor(
            **{**params, "random_state": seed}
        )
        model.fit(frame[columns], target, sample_weight=sample_weight)
    elif family == "gamma_glm":
        model = Pipeline(
            [("scale", StandardScaler()), ("model", GammaRegressor(**params))]
        )
        fit_kwargs = {"model__sample_weight": sample_weight} if sample_weight is not None else {}
        model.fit(frame[columns], target, **fit_kwargs)
    else:
        require_lightgbm()
        model = LGBMRegressor(  # type: ignore[misc]
            **{
                "random_state": seed,
                "n_jobs": -1,
                "verbosity": -1,
                "deterministic": True,
                "force_col_wise": True,
                **params,
            }
        )
        model.fit(frame[columns], target, sample_weight=sample_weight)
    return model, scheme, transform, family


def rain_amount_training_target(frame: pd.DataFrame, transform: str) -> np.ndarray:
    amount = np.maximum(frame["era5_value"].to_numpy(dtype=float), 0.0)
    return np.log1p(amount) if transform == "log1p" else amount


def invert_rain_amount_prediction(prediction: np.ndarray, transform: str) -> np.ndarray:
    values = np.asarray(prediction, dtype=float)
    return np.maximum(np.expm1(values) if transform == "log1p" else values, 0.0)


def compose_rain_amount(
    probability: np.ndarray,
    conditional_amount: np.ndarray,
    raw_amount: np.ndarray,
    decision_threshold: float,
    route: dict[str, Any],
) -> np.ndarray:
    mode = str(route["mode"])
    if mode == "hard_gate":
        postprocessed = np.where(probability >= decision_threshold, conditional_amount, 0.0)
    elif mode == "probability_mean":
        postprocessed = np.asarray(probability, dtype=float) * np.asarray(conditional_amount, dtype=float)
    else:
        raise ValueError(f"Unknown rain prediction route: {mode}")
    raw_blend = float(route["raw_blend"])
    if not 0.0 <= raw_blend <= 1.0:
        raise ValueError("Rain raw blend must be within [0, 1]")
    return np.maximum(
        (1.0 - raw_blend) * postprocessed + raw_blend * np.maximum(raw_amount, 0.0),
        0.0,
    )


def rain_amount_sample_weight(frame: pd.DataFrame, config: dict[str, Any], scheme: str) -> np.ndarray | None:
    if scheme == "uniform":
        return None
    amount = frame["era5_value"].to_numpy(dtype=float)
    weights = np.ones(len(frame), dtype=float)
    # Rules are sorted high-to-low in the contract. Assigning low-to-high
    # ensures the largest applicable fixed meteorological stratum wins.
    for rule in reversed(config["rain"]["tail_sample_weights"]):
        weights[amount >= float(rule["minimum_mm_6h"])] = float(rule["weight"])
    return weights


def amount_selection_score(
    observed: np.ndarray,
    prediction: np.ndarray,
    raw_prediction: np.ndarray,
    config: dict[str, Any],
) -> dict[str, float]:
    rmse = float(np.sqrt(np.mean((np.asarray(prediction) - observed) ** 2)))
    mae = float(np.mean(np.abs(np.asarray(prediction) - observed)))
    raw_rmse = float(np.sqrt(np.mean((np.asarray(raw_prediction) - observed) ** 2)))
    raw_mae = float(np.mean(np.abs(np.asarray(raw_prediction) - observed)))
    csi_1 = event_csi(observed, prediction, 1.0)
    csi_5 = event_csi(observed, prediction, 5.0)
    csi_10 = event_csi(observed, prediction, 10.0)
    weights = config["rain"]["amount_selection_weights"]
    score = (
        float(weights["rmse_ratio"]) * (rmse / raw_rmse)
        + float(weights["mae_ratio"]) * (mae / raw_mae)
        + float(weights["csi_1mm"]) * (1.0 - csi_1)
        + float(weights["csi_5mm"]) * (1.0 - csi_5)
        + float(weights["csi_10mm"]) * (1.0 - csi_10)
    )
    return {
        "selection_score": score,
        "rmse_ratio_to_raw": rmse / raw_rmse,
        "mae_ratio_to_raw": mae / raw_mae,
        "csi_1mm": csi_1,
        "csi_5mm": csi_5,
        "csi_10mm": csi_10,
    }


def continuous_validation_blocks(
    validation: pd.DataFrame, config: dict[str, Any], *, strict: bool
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    issue = pd.to_datetime(validation["run_time_utc"], utc=True)
    selection_end = pd.Timestamp(config["split"]["continuous_selection_end_exclusive"])
    calibration_fit_end = pd.Timestamp(config["split"]["continuous_calibration_fit_end_exclusive"])
    selection = validation.loc[issue < selection_end]
    calibration_fit = validation.loc[(issue >= selection_end) & (issue < calibration_fit_end)]
    calibration_check = validation.loc[issue >= calibration_fit_end]
    blocks = (selection, calibration_fit, calibration_check)
    if strict and any(frame.empty for frame in blocks):
        raise ValueError(
            "Continuous validation requires non-empty model-selection, calibration-fit and calibration-check blocks"
        )
    if not strict and any(frame.empty for frame in blocks):
        # Tiny smoke fixtures validate wiring only and are never scientific.
        return validation, validation, validation
    return blocks


def fit_continuous_calibration(
    target: str,
    frame: pd.DataFrame,
    model_correction: np.ndarray,
    config: dict[str, Any],
) -> dict[str, float | str]:
    if target not in set(config["continuous_calibration"]["targets"]):
        return {"method": "identity", "intercept": 0.0, "slope": 1.0, "n": len(frame)}
    observed_correction = frame["target_error"].to_numpy(dtype=float)
    design = np.column_stack([np.ones(len(frame), dtype=float), np.asarray(model_correction, dtype=float)])
    intercept, slope = np.linalg.lstsq(design, observed_correction, rcond=None)[0]
    slope = float(
        np.clip(
            slope,
            float(config["continuous_calibration"]["slope_min"]),
            float(config["continuous_calibration"]["slope_max"]),
        )
    )
    # Re-estimate the intercept after clipping the slope.
    intercept = float(np.mean(observed_correction - slope * np.asarray(model_correction, dtype=float)))
    return {"method": "linear_correction_calibration", "intercept": intercept, "slope": slope, "n": len(frame)}


def select_continuous_calibration(
    target: str,
    fit_frame: pd.DataFrame,
    fit_model_correction: np.ndarray,
    check_frame: pd.DataFrame,
    check_model_correction: np.ndarray,
    config: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, float]]:
    """Fit on one block and accept only on a later, untouched validation block."""
    proposed = fit_continuous_calibration(target, fit_frame, fit_model_correction, config)
    identity = {"method": "identity", "intercept": 0.0, "slope": 1.0, "n": len(fit_frame)}
    uncalibrated, _ = apply_continuous_prediction(target, check_frame, check_model_correction, identity)
    calibrated, _ = apply_continuous_prediction(target, check_frame, check_model_correction, proposed)
    uncalibrated_stats = regression_scores(check_frame["era5_value"], uncalibrated)
    calibrated_stats = regression_scores(check_frame["era5_value"], calibrated)
    accepted = bool(
        proposed["method"] != "identity"
        and calibrated_stats["rmse"] < uncalibrated_stats["rmse"]
        and calibrated_stats["mae"] < uncalibrated_stats["mae"]
    )
    selected = dict(proposed if accepted else identity)
    selected.update(
        {
            "selection": "accepted" if accepted else "rejected_keep_identity",
            "fit_n": len(fit_frame),
            "check_n": len(check_frame),
            "proposed_method": proposed["method"],
            "proposed_intercept": float(proposed["intercept"]),
            "proposed_slope": float(proposed["slope"]),
        }
    )
    diagnostics = {
        "check_uncalibrated_rmse": uncalibrated_stats["rmse"],
        "check_uncalibrated_mae": uncalibrated_stats["mae"],
        "check_uncalibrated_bias": uncalibrated_stats["bias"],
        "check_proposed_rmse": calibrated_stats["rmse"],
        "check_proposed_mae": calibrated_stats["mae"],
        "check_proposed_bias": calibrated_stats["bias"],
    }
    return selected, diagnostics


def apply_continuous_prediction(
    target: str,
    frame: pd.DataFrame,
    model_correction: np.ndarray,
    calibration: dict[str, Any] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    calibration = calibration or {"intercept": 0.0, "slope": 1.0}
    applied_correction = float(calibration["intercept"]) + float(calibration["slope"]) * np.asarray(
        model_correction, dtype=float
    )
    value = frame["tigge_value"].to_numpy(dtype=float) + applied_correction
    if target == "ssr":
        value = apply_ssr_physical_guard(frame, value)
        applied_correction = value - frame["tigge_value"].to_numpy(dtype=float)
    return value, applied_correction


def _rh_from_kelvin(temperature: np.ndarray, dewpoint: np.ndarray) -> np.ndarray:
    temperature_c = np.asarray(temperature, dtype=float) - 273.15
    dewpoint_c = np.minimum(np.asarray(dewpoint, dtype=float), np.asarray(temperature, dtype=float)) - 273.15
    exponent = 17.625 * dewpoint_c / (243.04 + dewpoint_c) - 17.625 * temperature_c / (243.04 + temperature_c)
    return np.clip(100.0 * np.exp(exponent), 0.0, 100.0)


def coupled_calibration_guard(
    check_predictions: pd.DataFrame,
    calibrations: dict[str, dict[str, Any]],
    prediction_parts: list[pd.DataFrame],
    selection_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Select component calibrations without sacrificing a coupled quantity.

    Independent validation may accept both members of a physical pair even
    when applying both together slightly degrades wind speed, RH or net
    radiation.  Evaluate the at-most four identity/accepted combinations on
    the untouched calibration-check block and choose the best feasible one.
    This avoids the former all-or-nothing pair reversion while never using the
    protected test for calibration selection.
    """
    keys = ["run_time_utc", "valid_time_utc", "lead_time_hours", "latitude", "longitude"]
    tables = {
        column: check_predictions.pivot(index=keys, columns="target", values=column)
        for column in ("era5_value", "identity_value", "selected_value")
    }
    groups = {
        "wind_speed_10m": ("10u", "10v"),
        "relative_humidity_2m": ("2t", "2d"),
        "net_radiation_6h": ("ssr", "str"),
    }

    def derive(field: str, table: pd.DataFrame) -> np.ndarray:
        first, second = groups[field]
        if field == "wind_speed_10m":
            return np.hypot(table[first], table[second])
        if field == "relative_humidity_2m":
            return _rh_from_kelvin(table[first].to_numpy(float), table[second].to_numpy(float))
        return (table[first] + table[second]).to_numpy(float)

    diagnostics: list[dict[str, Any]] = []
    def error_ratio(value: float, baseline: float) -> float:
        if baseline == 0.0:
            return 1.0 if value == 0.0 else float("inf")
        return value / baseline

    for field, targets in groups.items():
        observed = derive(field, tables["era5_value"])
        identity_stats = regression_scores(pd.Series(observed), derive(field, tables["identity_value"]))
        component_identity = {
            target: regression_scores(
                pd.Series(tables["era5_value"][target].to_numpy(float)),
                tables["identity_value"][target].to_numpy(float),
            )
            for target in targets
        }
        choices = [
            (False, True) if calibrations[target]["method"] != "identity" else (False,)
            for target in targets
        ]
        candidates: list[dict[str, Any]] = []
        for flags in itertools.product(*choices):
            mixed = tables["identity_value"].copy()
            for target, use_selected in zip(targets, flags):
                if use_selected:
                    mixed[target] = tables["selected_value"][target]
            derived_stats = regression_scores(pd.Series(observed), derive(field, mixed))
            component_stats = {
                target: regression_scores(
                    pd.Series(tables["era5_value"][target].to_numpy(float)),
                    mixed[target].to_numpy(float),
                )
                for target in targets
            }
            feasible = bool(
                derived_stats["rmse"] <= identity_stats["rmse"]
                and derived_stats["mae"] <= identity_stats["mae"]
                and all(
                    component_stats[target]["rmse"] <= component_identity[target]["rmse"]
                    and component_stats[target]["mae"] <= component_identity[target]["mae"]
                    for target in targets
                )
            )
            objective_terms = [
                error_ratio(derived_stats["rmse"], identity_stats["rmse"]),
                error_ratio(derived_stats["mae"], identity_stats["mae"]),
            ]
            for target in targets:
                objective_terms.extend(
                    [
                        error_ratio(
                            component_stats[target]["rmse"], component_identity[target]["rmse"]
                        ),
                        error_ratio(
                            component_stats[target]["mae"], component_identity[target]["mae"]
                        ),
                    ]
                )
            candidates.append(
                {
                    "flags": flags,
                    "derived": derived_stats,
                    "components": component_stats,
                    "feasible": feasible,
                    "objective": float(np.mean(objective_terms)),
                    "changed_count": int(sum(flags)),
                }
            )
        feasible_candidates = [candidate for candidate in candidates if candidate["feasible"]]
        chosen = min(
            feasible_candidates,
            key=lambda candidate: (candidate["objective"], -candidate["changed_count"]),
        )
        selected_stats = chosen["derived"]
        selected_components = [
            target for target, enabled in zip(targets, chosen["flags"]) if enabled
        ]
        diagnostics.append(
            {
                "derived_field": field,
                "component_targets": list(targets),
                "status": "PASS_COMPONENTWISE_SELECTION",
                "selected_calibrations": selected_components,
                "evaluated_combinations": len(candidates),
                "selection_objective": chosen["objective"],
                "identity_rmse": identity_stats["rmse"],
                "selected_rmse": selected_stats["rmse"],
                "identity_mae": identity_stats["mae"],
                "selected_mae": selected_stats["mae"],
                "check_n": len(observed),
            }
        )
        for target, keep_selected in zip(targets, chosen["flags"]):
            check_target = check_predictions.loc[
                check_predictions["target"].astype(str).eq(target)
            ]
            row = next(values for values in selection_rows if values["target"] == target)
            if keep_selected:
                final_values = check_target["selected_value"].to_numpy(float)
                final_stats = regression_scores(check_target["era5_value"], final_values)
                row["validation_rmse"] = final_stats["rmse"]
                row["validation_mae"] = final_stats["mae"]
                row["validation_bias"] = final_stats["bias"]
                row["calibration_selection"] = "accepted_by_componentwise_coupled_gate"
                calibrations[target]["selection"] = row["calibration_selection"]
                continue
            previous = calibrations[target]
            rejection = (
                f"rejected_by_{field}_componentwise_validation_gate"
                if previous["method"] != "identity"
                else previous.get("selection", "identity")
            )
            calibrations[target] = {
                **previous,
                "method": "identity",
                "intercept": 0.0,
                "slope": 1.0,
                "selection": rejection,
            }
            part = next(values for values in prediction_parts if values["target"].astype(str).eq(target).all())
            candidate, correction = apply_continuous_prediction(
                target,
                part,
                part["candidate_model_correction"].to_numpy(float),
                calibrations[target],
            )
            part["candidate_amount"] = candidate
            part["candidate_predicted_correction"] = correction
            final_stats = regression_scores(
                check_target["era5_value"], check_target["identity_value"].to_numpy(float)
            )
            row["validation_rmse"] = final_stats["rmse"]
            row["validation_mae"] = final_stats["mae"]
            row["validation_bias"] = final_stats["bias"]
            row["calibration_method"] = "identity"
            row["calibration_selection"] = calibrations[target]["selection"]
            row["calibration_intercept"] = 0.0
            row["calibration_slope"] = 1.0
    return diagnostics


def rain_validation_blocks(
    validation: pd.DataFrame, config: dict[str, Any], *, strict: bool
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    issue = pd.to_datetime(validation["run_time_utc"], utc=True)
    selection_end = pd.Timestamp(config["split"]["rain_selection_end_exclusive"])
    calibration_end = pd.Timestamp(config["split"]["rain_calibration_end_exclusive"])
    threshold_end = pd.Timestamp(config["split"]["rain_threshold_end_exclusive"])
    selection = validation.loc[issue < selection_end]
    calibration = validation.loc[(issue >= selection_end) & (issue < calibration_end)]
    threshold = validation.loc[(issue >= calibration_end) & (issue < threshold_end)]
    amount_tuning = validation.loc[issue >= threshold_end]
    if strict and any(frame.empty for frame in (selection, calibration, threshold, amount_tuning)):
        raise ValueError(
            "Pilot/full rain validation requires non-empty selection, calibration, threshold and amount-tuning blocks"
        )
    if not strict and any(frame.empty for frame in (selection, calibration, threshold, amount_tuning)):
        # Tiny smoke fixtures may not span a year. Their metrics are explicitly
        # non-scientific, so reuse validation only for wiring checks.
        return validation, validation, validation, validation
    return selection, calibration, threshold, amount_tuning


def search_candidates(
    data_root: Path,
    config: dict[str, Any],
    maximum: int,
    seed: int,
    output_dir: Path,
    *,
    strict_rain_blocks: bool,
) -> dict[str, Any]:
    """Tune on train/validation only and write a portable selection contract."""
    columns = model_columns(config)
    occurrence_columns = rain_occurrence_columns(config)
    selection: dict[str, Any] = {"schema_version": 2, "continuous": {}}
    metric_rows: list[dict[str, Any]] = []
    continuous_targets = [
        target for target in config["dataset"]["targets"] if target != "tp"
    ]
    frozen_continuous = config["models"].get("frozen_continuous_selection", {})
    if frozen_continuous:
        if set(frozen_continuous) != set(continuous_targets):
            raise ValueError("Frozen continuous selection must cover exactly six targets")
        if not set(frozen_continuous.values()) <= set(
            config["models"]["continuous_candidates"]
        ):
            raise ValueError("Frozen continuous selection names an unknown candidate")
        selection["continuous"] = dict(frozen_continuous)
        metric_rows.extend(
            {
                "target": target,
                "task": "frozen_continuous_champion_contract",
                "candidate": frozen_continuous[target],
                "model_family": config["models"]["continuous_candidates"][
                    frozen_continuous[target]
                ].get("family", "hist_gradient_boosting"),
                "n": 0,
            }
            for target in continuous_targets
        )
    for index, target in enumerate(continuous_targets if not frozen_continuous else []):
        frames = load_target_splits(data_root, target, ("train", "validation"), config, maximum, seed + 10 * index)
        train, valid = frames["train"], frames["validation"]
        assert_split_isolation({"train": train, "validation": valid}, config)
        selection_valid, _, _ = continuous_validation_blocks(valid, config, strict=strict_rain_blocks)
        scores: dict[str, float] = {}
        for name, params in config["models"]["continuous_candidates"].items():
            model, model_family = fit_continuous_model(
                train, columns, params, seed
            )
            corrected, _ = apply_continuous_prediction(
                target, selection_valid, model.predict(selection_valid[columns])
            )
            stats = regression_scores(selection_valid["era5_value"], corrected)
            scores[name] = stats["rmse"]
            metric_rows.append(
                {
                    "target": target,
                    "task": "continuous_selection_block",
                    "candidate": name,
                    "model_family": model_family,
                    "n": len(selection_valid),
                    **stats,
                }
            )
            del model
        selection["continuous"][target] = min(scores, key=scores.get)
        del train, valid, frames
        gc.collect()

    rain_threshold = float(config["dataset"]["occurrence_threshold_mm_6h"])
    rain_frames = load_target_splits(data_root, "tp", ("train", "validation"), config, maximum, seed + 700)
    train_rain = rain_labels(rain_frames["train"], rain_threshold)
    valid_rain = rain_labels(rain_frames["validation"], rain_threshold)
    assert_split_isolation({"train": train_rain, "validation": valid_rain}, config)
    rain_selection, _, _, _ = rain_validation_blocks(valid_rain, config, strict=strict_rain_blocks)

    event_thresholds = [float(value) for value in config["rain"]["thresholds_mm_6h"]]
    selection["occurrence_by_threshold"] = {}
    selected_head_stats: dict[str, dict[str, float]] = {}
    for event_threshold in event_thresholds:
        event_train = rain_labels(train_rain, event_threshold)
        event_valid = rain_labels(rain_selection, event_threshold)
        occurrence_scores: dict[str, float] = {}
        for name, candidate in config["models"]["occurrence_candidates"].items():
            model, weight_scheme = fit_occurrence_head(
                event_train,
                occurrence_columns,
                event_threshold,
                candidate,
                config,
                seed,
            )
            probability = model.predict_proba(event_valid[occurrence_columns])[:, 1]
            stats = occurrence_selection_scores(
                probability,
                event_valid["rain_occurs"].to_numpy(dtype=bool),
                config["rain"]["occurrence_selection_weights"],
            )
            occurrence_scores[name] = stats["selection_score"]
            metric_rows.append(
                {
                    "target": "tp",
                    "task": "occurrence_threshold_head",
                    "event_threshold_mm_6h": event_threshold,
                    "candidate": name,
                    "model_family": candidate.get(
                        "family", "hist_gradient_boosting"
                    ),
                    "sample_weight_scheme": weight_scheme,
                    "focal_gamma": candidate.get("focal_gamma"),
                    "focal_positive_alpha": candidate.get(
                        "focal_positive_alpha"
                    ),
                    "focal_min_weight": candidate.get("focal_min_weight"),
                    "focal_base_scheme": candidate.get("focal_base_scheme"),
                    "n": len(event_valid),
                    **stats,
                }
            )
            del model
        selection["occurrence_by_threshold"][threshold_key(event_threshold)] = max(
            occurrence_scores, key=occurrence_scores.get
        )
        selected_name = selection["occurrence_by_threshold"][threshold_key(event_threshold)]
        selected_head_stats[threshold_key(event_threshold)] = next(
            {
                key: float(value)
                for key, value in row.items()
                if key in {"brier", "brier_skill", "average_precision", "selection_score"}
            }
            for row in reversed(metric_rows)
            if row.get("task") == "occurrence_threshold_head"
            and row.get("event_threshold_mm_6h") == event_threshold
            and row.get("candidate") == selected_name
        )
    strategy_threshold_weights = {
        threshold_key(float(key)): float(value)
        for key, value in config["rain"].get(
            "occurrence_strategy_threshold_weights", {}
        ).items()
    }
    if not strategy_threshold_weights:
        strategy_threshold_weights = {
            threshold_key(value): 1.0 for value in event_thresholds
        }
    missing_strategy_weights = {
        threshold_key(value) for value in event_thresholds
    } - set(strategy_threshold_weights)
    if missing_strategy_weights:
        raise ValueError(
            "Rain occurrence strategy weights lack thresholds: "
            f"{sorted(missing_strategy_weights)}"
        )

    strategy_metric = str(
        config["rain"].get("occurrence_strategy_selection_metric", "selection_score")
    )
    if strategy_metric not in {"selection_score", "brier_skill"}:
        raise ValueError(
            "occurrence_strategy_selection_metric must be selection_score or brier_skill"
        )

    def weighted_strategy_score(stats_by_threshold: dict[str, dict[str, float]]) -> float:
        denominator = sum(strategy_threshold_weights.values())
        if denominator <= 0.0:
            raise ValueError("Rain occurrence strategy weights must sum to > 0")
        return float(
            sum(
                strategy_threshold_weights[key]
                * float(stats_by_threshold[key][strategy_metric])
                for key in strategy_threshold_weights
            )
            / denominator
        )

    occurrence_strategies: dict[str, float] = {
        "separate_hgb_heads": weighted_strategy_score(selected_head_stats)
    }
    for name, candidate in config["models"].get("shared_occurrence_candidates", {}).items():
        shared = fit_shared_threshold_occurrence(
            train_rain, columns, event_thresholds, candidate, config, seed
        )
        shared_stats: dict[str, dict[str, float]] = {}
        for event_threshold in event_thresholds:
            event_valid = rain_labels(rain_selection, event_threshold)
            probability = shared_threshold_probability(
                shared, event_valid, columns, event_threshold
            )
            stats = occurrence_selection_scores(
                probability,
                event_valid["rain_occurs"].to_numpy(dtype=bool),
                config["rain"]["occurrence_selection_weights"],
            )
            shared_stats[threshold_key(event_threshold)] = stats
            metric_rows.append(
                {
                    "target": "tp",
                    "task": "shared_threshold_occurrence",
                    "event_threshold_mm_6h": event_threshold,
                    "candidate": name,
                    "sample_weight_scheme": shared["sample_weight_scheme"],
                    "n": len(event_valid),
                    **stats,
                }
            )
        occurrence_strategies[name] = weighted_strategy_score(shared_stats)
        del shared
    for name, candidate in config["models"].get(
        "conditional_occurrence_candidates", {}
    ).items():
        conditional = fit_conditional_exceedance_occurrence(
            train_rain,
            occurrence_columns,
            event_thresholds,
            candidate,
            config,
            seed,
        )
        conditional_probabilities = conditional_exceedance_probabilities(
            conditional, rain_selection, occurrence_columns
        )
        conditional_stats: dict[str, dict[str, float]] = {}
        for event_threshold in event_thresholds:
            key = threshold_key(event_threshold)
            event_valid = rain_labels(rain_selection, event_threshold)
            stats = occurrence_selection_scores(
                conditional_probabilities[key],
                event_valid["rain_occurs"].to_numpy(dtype=bool),
                config["rain"]["occurrence_selection_weights"],
            )
            conditional_stats[key] = stats
            metric_rows.append(
                {
                    "target": "tp",
                    "task": "conditional_exceedance_occurrence",
                    "event_threshold_mm_6h": event_threshold,
                    "candidate": name,
                    "sample_weight_scheme": candidate.get(
                        "sample_weight_scheme", "uniform"
                    ),
                    "n": len(event_valid),
                    "conditional_training_parent_mm_6h": conditional[
                        "parent_threshold_by_threshold"
                    ][key],
                    **stats,
                }
            )
        occurrence_strategies[name] = weighted_strategy_score(conditional_stats)
        del conditional
    for name, candidate in config["models"].get(
        "ordered_category_occurrence_candidates", {}
    ).items():
        ordered_category = fit_ordered_category_occurrence(
            train_rain,
            occurrence_columns,
            event_thresholds,
            candidate,
            seed,
        )
        ordered_probabilities = ordered_category_probabilities(
            ordered_category, rain_selection, occurrence_columns
        )
        ordered_stats: dict[str, dict[str, float]] = {}
        for event_threshold in event_thresholds:
            key = threshold_key(event_threshold)
            event_valid = rain_labels(rain_selection, event_threshold)
            stats = occurrence_selection_scores(
                ordered_probabilities[key],
                event_valid["rain_occurs"].to_numpy(dtype=bool),
                config["rain"]["occurrence_selection_weights"],
            )
            ordered_stats[key] = stats
            metric_rows.append(
                {
                    "target": "tp",
                    "task": "ordered_category_occurrence",
                    "event_threshold_mm_6h": event_threshold,
                    "candidate": name,
                    "model_family": ordered_category["model_family"],
                    "sample_weight_scheme": ordered_category[
                        "sample_weight_scheme"
                    ],
                    "effective_number_beta": ordered_category[
                        "effective_number_beta"
                    ],
                    "n": len(event_valid),
                    **stats,
                }
            )
        occurrence_strategies[name] = weighted_strategy_score(ordered_stats)
        del ordered_category
    selection["occurrence_strategy"] = max(
        occurrence_strategies, key=occurrence_strategies.get
    )
    selection["occurrence_strategy_scores"] = occurrence_strategies
    metric_rows.extend(
        {
            "target": "tp",
            "task": "occurrence_strategy_selection",
            "candidate": name,
            "strategy_selection_metric": strategy_metric,
            "selection_score": score,
            "n": len(rain_selection),
        }
        for name, score in occurrence_strategies.items()
    )
    # Compatibility alias: the deterministic amount hurdle uses the 0.1-mm head.
    selection["occurrence"] = selection["occurrence_by_threshold"][threshold_key(rain_threshold)]

    frozen_amount = config["models"].get("frozen_amount_selection")
    if frozen_amount:
        if frozen_amount not in config["models"]["amount_candidates"]:
            raise ValueError("Frozen amount selection names an unknown candidate")
        selection["amount"] = str(frozen_amount)
        metric_rows.append(
            {
                "target": "tp",
                "task": "frozen_positive_amount_champion_contract",
                "candidate": frozen_amount,
                "n": 0,
            }
        )
    else:
        positive_train = train_rain.loc[train_rain["rain_occurs"]]
        positive_valid = rain_selection.loc[rain_selection["rain_occurs"]]
        if positive_train.empty or positive_valid.empty:
            raise ValueError("Rain amount candidate selection needs positive train and validation events")
        amount_scores: dict[str, float] = {}
        observed_positive = positive_valid["era5_value"].to_numpy(dtype=float)
        raw_positive = np.maximum(positive_valid["tigge_value"].to_numpy(dtype=float), 0.0)
        for name, candidate in config["models"]["amount_candidates"].items():
            model, weight_scheme, target_transform, family = fit_amount_model(
                positive_train, columns, candidate, config, seed
            )
            amount = invert_rain_amount_prediction(
                model.predict(positive_valid[columns]), target_transform
            )
            stats = regression_scores(positive_valid["era5_value"], amount)
            selection_stats = amount_selection_score(observed_positive, amount, raw_positive, config)
            amount_scores[name] = selection_stats["selection_score"]
            metric_rows.append(
                {
                    "target": "tp",
                    "task": "positive_amount_fixed_multi_metric",
                    "candidate": name,
                    "sample_weight_scheme": weight_scheme,
                    "model_family": family,
                    "target_transform": target_transform,
                    "n": len(positive_valid),
                    **stats,
                    **selection_stats,
                }
            )
            del model
        selection["amount"] = min(amount_scores, key=amount_scores.get)
    selection["pilot_max_rows_per_target_split"] = maximum
    selection["feature_columns"] = columns
    selection["occurrence_feature_columns"] = occurrence_columns
    (output_dir / "training_selection.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    metric_frame = pd.DataFrame(metric_rows)
    metric_frame.to_csv(output_dir / "pilot_validation_metrics.csv", index=False)
    plot_pilot_selection(metric_frame, output_dir)
    return selection


def validate_selection(selection: dict[str, Any], config: dict[str, Any]) -> None:
    continuous_targets = {target for target in config["dataset"]["targets"] if target != "tp"}
    if set(selection.get("continuous", {})) != continuous_targets:
        raise ValueError("Selection does not cover exactly the six continuous targets")
    allowed_continuous = set(config["models"]["continuous_candidates"])
    if not set(selection["continuous"].values()) <= allowed_continuous:
        raise ValueError("Selection names an unknown continuous candidate")
    if selection.get("occurrence") not in config["models"]["occurrence_candidates"]:
        raise ValueError("Selection names an unknown occurrence candidate")
    allowed_strategies = {
        "separate_hgb_heads",
        *config["models"].get("shared_occurrence_candidates", {}).keys(),
        *config["models"].get("conditional_occurrence_candidates", {}).keys(),
        *config["models"].get(
            "ordered_category_occurrence_candidates", {}
        ).keys(),
    }
    if selection.get("occurrence_strategy", "separate_hgb_heads") not in allowed_strategies:
        raise ValueError("Selection names an unknown occurrence strategy")
    expected_thresholds = {
        threshold_key(value) for value in config["rain"]["thresholds_mm_6h"]
    }
    occurrence_by_threshold = selection.get("occurrence_by_threshold", {})
    if set(occurrence_by_threshold) != expected_thresholds:
        raise ValueError("Selection does not cover every fixed rain-event threshold")
    if not set(occurrence_by_threshold.values()) <= set(config["models"]["occurrence_candidates"]):
        raise ValueError("Selection names an unknown threshold-specific occurrence candidate")
    if selection.get("amount") not in config["models"]["amount_candidates"]:
        raise ValueError("Selection names an unknown amount candidate")
    if selection.get("feature_columns") != model_columns(config):
        raise ValueError("Selection feature ordering differs from current config")
    if selection.get("occurrence_feature_columns") != rain_occurrence_columns(config):
        raise ValueError("Selection occurrence feature ordering differs from current config")


def fit_selected_and_predict(
    data_root: Path,
    output_dir: Path,
    config: dict[str, Any],
    selection: dict[str, Any],
    maximum: int,
    seed: int,
    *,
    strict_rain_blocks: bool,
    profile: str,
) -> dict[str, Any]:
    columns = model_columns(config)
    occurrence_columns = rain_occurrence_columns(config)
    validate_selection(selection, config)
    continuous_models: dict[str, object] = {}
    continuous_calibrations: dict[str, dict[str, float | str]] = {}
    continuous_selection: list[dict[str, Any]] = []
    continuous_check_parts: list[pd.DataFrame] = []
    prediction_parts: list[pd.DataFrame] = []
    row_counts: dict[str, dict[str, int]] = {}

    for index, target in enumerate(t for t in config["dataset"]["targets"] if t != "tp"):
        frames = load_target_splits(data_root, target, ("train", "validation", "test"), config, maximum, seed + 10 * index)
        train, valid, test = frames["train"], frames["validation"], frames["test"]
        assert_split_isolation(frames, config)
        selected_name = selection["continuous"][target]
        params = config["models"]["continuous_candidates"][selected_name]
        model, selected_model_family = fit_continuous_model(
            train, columns, params, seed
        )
        selection_valid, calibration_fit, calibration_check = continuous_validation_blocks(
            valid, config, strict=strict_rain_blocks
        )
        calibration_fit_correction = model.predict(calibration_fit[columns])
        calibration_check_correction = model.predict(calibration_check[columns])
        calibration, calibration_diagnostics = select_continuous_calibration(
            target,
            calibration_fit,
            calibration_fit_correction,
            calibration_check,
            calibration_check_correction,
            config,
        )
        calibrated_validation, _ = apply_continuous_prediction(
            target, calibration_check, calibration_check_correction, calibration
        )
        uncalibrated_validation, _ = apply_continuous_prediction(
            target, calibration_check, calibration_check_correction
        )
        selected_stats = regression_scores(calibration_check["era5_value"], calibrated_validation)
        uncalibrated_stats = regression_scores(calibration_check["era5_value"], uncalibrated_validation)
        raw_stats = regression_scores(
            calibration_check["era5_value"], calibration_check["tigge_value"].to_numpy(float)
        )
        check_part = calibration_check[
            ["run_time_utc", "valid_time_utc", "lead_time_hours", "latitude", "longitude", "target", "era5_value"]
        ].copy()
        check_part["identity_value"] = uncalibrated_validation
        check_part["selected_value"] = calibrated_validation
        continuous_check_parts.append(check_part)
        continuous_models[target] = model
        continuous_calibrations[target] = calibration
        row_counts[target] = {"train": len(train), "validation": len(valid)}
        validation_n = len(calibration_check)
        del train, valid
        gc.collect()
        model_correction = model.predict(test[columns])
        candidate_value, correction = apply_continuous_prediction(
            target, test, model_correction, calibration
        )
        out = test[["run_time_utc", "valid_time_utc", "lead_time_hours", "latitude", "longitude", "target", "tigge_value", "era5_value"]].copy()
        out["solar_daylight_fraction_6h"] = test["solar_daylight_fraction_6h"].to_numpy(dtype=float)
        out["candidate_probability"] = np.nan
        out["candidate_conditional_amount"] = np.nan
        out["candidate_conditional_amount_raw"] = np.nan
        out["candidate_amount"] = candidate_value
        out["candidate_predicted_correction"] = correction
        out["candidate_model_correction"] = model_correction
        prediction_parts.append(out)
        row_counts[target]["test"] = len(test)
        continuous_selection.append(
            {
                "target": target,
                "selected_model": selected_name,
                "selected_model_family": selected_model_family,
                "validation_n": validation_n,
                "validation_rmse": selected_stats["rmse"],
                "validation_mae": selected_stats["mae"],
                "validation_bias": selected_stats["bias"],
                "uncalibrated_validation_rmse": uncalibrated_stats["rmse"],
                "uncalibrated_validation_mae": uncalibrated_stats["mae"],
                "uncalibrated_validation_bias": uncalibrated_stats["bias"],
                "raw_validation_rmse": raw_stats["rmse"],
                "calibration_method": calibration["method"],
                "calibration_selection": calibration["selection"],
                "calibration_intercept": calibration["intercept"],
                "calibration_slope": calibration["slope"],
                **calibration_diagnostics,
            }
        )
        del test, frames
        gc.collect()

    coupled_validation = coupled_calibration_guard(
        pd.concat(continuous_check_parts, ignore_index=True),
        continuous_calibrations,
        prediction_parts,
        continuous_selection,
    )
    del continuous_check_parts

    rain_threshold = float(config["dataset"]["occurrence_threshold_mm_6h"])
    rain_frames = load_target_splits(data_root, "tp", ("train", "validation", "test"), config, maximum, seed + 700)
    assert_split_isolation(rain_frames, config)
    train_rain = rain_labels(rain_frames["train"], rain_threshold)
    valid_rain = rain_labels(rain_frames["validation"], rain_threshold)
    selection_valid, calibration_valid, threshold_valid, amount_tuning_valid = rain_validation_blocks(
        valid_rain, config, strict=strict_rain_blocks
    )
    # Decision thresholds cover dry, transition and wet months. Probability
    # calibration remains isolated in Jul--Sep; the frozen test is never used.
    event_decision_valid = (
        pd.concat([selection_valid, threshold_valid, amount_tuning_valid], ignore_index=True)
        if strict_rain_blocks
        else threshold_valid
    )
    amount_name = selection["amount"]
    event_thresholds = [float(value) for value in config["rain"]["thresholds_mm_6h"]]
    occurrence_models: dict[str, Any] = {}
    probability_calibrators: dict[str, IsotonicRegression] = {}
    occurrence_weight_schemes: dict[str, str] = {}
    threshold_raw_probabilities: dict[str, np.ndarray] = {}
    occurrence_strategy = selection.get("occurrence_strategy", "separate_hgb_heads")
    if occurrence_strategy in config["models"].get(
        "conditional_occurrence_candidates", {}
    ):
        occurrence_models = fit_conditional_exceedance_occurrence(
            train_rain,
            occurrence_columns,
            event_thresholds,
            config["models"]["conditional_occurrence_candidates"][occurrence_strategy],
            config,
            seed,
        )
    elif occurrence_strategy in config["models"].get(
        "ordered_category_occurrence_candidates", {}
    ):
        occurrence_models = fit_ordered_category_occurrence(
            train_rain,
            occurrence_columns,
            event_thresholds,
            config["models"]["ordered_category_occurrence_candidates"][
                occurrence_strategy
            ],
            seed,
        )
    elif occurrence_strategy != "separate_hgb_heads":
        occurrence_models = fit_shared_threshold_occurrence(
            train_rain,
            columns,
            event_thresholds,
            config["models"]["shared_occurrence_candidates"][occurrence_strategy],
            config,
            seed,
        )
    for event_threshold in event_thresholds:
        key = threshold_key(event_threshold)
        event_train = rain_labels(train_rain, event_threshold)
        event_calibration = rain_labels(calibration_valid, event_threshold)
        event_threshold_frame = rain_labels(event_decision_valid, event_threshold)
        if occurrence_strategy == "separate_hgb_heads":
            occurrence_name = selection["occurrence_by_threshold"][key]
            occurrence_model, occurrence_weight_scheme = fit_occurrence_head(
                event_train,
                occurrence_columns,
                event_threshold,
                config["models"]["occurrence_candidates"][occurrence_name],
                config,
                seed,
            )
            occurrence_models[key] = occurrence_model
        elif occurrence_models.get("family") == "conditional_exceedance_hgb":
            occurrence_weight_scheme = occurrence_models[
                "sample_weight_scheme_by_threshold"
            ][key]
        else:
            occurrence_weight_scheme = str(occurrence_models["sample_weight_scheme"])
        if event_calibration["rain_occurs"].nunique() < 2:
            raise ValueError(
                f"Rain calibration block must contain both labels at {event_threshold:g} mm/6h"
            )
        calibration_probability = occurrence_probability(
            occurrence_models, event_calibration, occurrence_columns, event_threshold
        )
        probability_calibrator = IsotonicRegression(out_of_bounds="clip").fit(
            calibration_probability, event_calibration["rain_occurs"].astype(int)
        )
        threshold_raw_probabilities[key] = probability_calibrator.predict(
            occurrence_probability(
                occurrence_models, event_threshold_frame, occurrence_columns, event_threshold
            )
        )
        probability_calibrators[key] = probability_calibrator
        occurrence_weight_schemes[key] = occurrence_weight_scheme

    threshold_probabilities = project_exceedance_probabilities(
        threshold_raw_probabilities, event_thresholds
    )
    decision_thresholds: dict[str, float] = {}
    threshold_tables: list[pd.DataFrame] = []
    for event_threshold in event_thresholds:
        key = threshold_key(event_threshold)
        event_threshold_frame = rain_labels(event_decision_valid, event_threshold)
        selected_threshold, event_table = choose_threshold(
            threshold_probabilities[key],
            event_threshold_frame["rain_occurs"].to_numpy(bool),
            config["rain"]["validation_probability_thresholds"],
            config["rain"]["threshold_selection_weights"],
        )
        decision_thresholds[key] = selected_threshold
        event_table.insert(0, "event_threshold_mm_6h", event_threshold)
        threshold_tables.append(event_table)
    threshold_table = pd.concat(threshold_tables, ignore_index=True)
    event_decision_route, event_route_table = select_event_decision_route(
        threshold_probabilities,
        decision_thresholds,
        event_thresholds,
        event_decision_valid["tigge_value"].to_numpy(dtype=float),
        event_decision_valid["era5_value"].to_numpy(dtype=float),
        [str(value) for value in config["rain"]["event_decision_routes"]],
        config["rain"]["threshold_selection_weights"],
    )
    decision_threshold = decision_thresholds[threshold_key(rain_threshold)]
    calibrator = probability_calibrators[threshold_key(rain_threshold)]
    occurrence_weight_scheme = occurrence_weight_schemes[threshold_key(rain_threshold)]
    positive = train_rain.loc[train_rain["rain_occurs"]]
    if positive.empty:
        raise ValueError("No positive rain rows in training split")
    amount, amount_weight_scheme, amount_target_transform, amount_model_family = fit_amount_model(
        positive, columns, config["models"]["amount_candidates"][amount_name], config, seed
    )
    positive_calibration = calibration_valid.loc[calibration_valid["rain_occurs"]]
    if positive_calibration.empty:
        raise ValueError("Rain amount calibration needs positive events")
    raw_calibration_amount = invert_rain_amount_prediction(
        amount.predict(positive_calibration[columns]), amount_target_transform
    )
    amount_calibrator = IsotonicRegression(out_of_bounds="clip", y_min=0.0).fit(
        raw_calibration_amount,
        positive_calibration["era5_value"].to_numpy(dtype=float),
    )
    tuning_event_probabilities = project_exceedance_probabilities(
        {
            key: probability_calibrators[key].predict(
                occurrence_probability(
                    occurrence_models, amount_tuning_valid, occurrence_columns, float(key)
                )
            )
            for key in (threshold_key(value) for value in event_thresholds)
        },
        event_thresholds,
    )
    tuning_probability = tuning_event_probabilities[threshold_key(rain_threshold)]
    tuning_raw_conditional = invert_rain_amount_prediction(
        amount.predict(amount_tuning_valid[columns]), amount_target_transform
    )
    tuning_isotonic_conditional = np.maximum(
        amount_calibrator.predict(tuning_raw_conditional), 0.0
    )
    observed_tuning = amount_tuning_valid["era5_value"].to_numpy(dtype=float)
    raw_tuning = np.maximum(amount_tuning_valid["tigge_value"].to_numpy(dtype=float), 0.0)
    amount_blend_rows: list[dict[str, float | str]] = []
    for blend in config["rain"]["amount_calibration_blends"]:
        blend = float(blend)
        conditional = (1.0 - blend) * tuning_raw_conditional + blend * tuning_isotonic_conditional
        for route in config["rain"]["prediction_routes"]:
            predicted = compose_rain_amount(
                tuning_probability,
                conditional,
                raw_tuning,
                decision_threshold,
                route,
            )
            stats = regression_scores(amount_tuning_valid["era5_value"], predicted)
            selection_stats = amount_selection_score(observed_tuning, predicted, raw_tuning, config)
            amount_blend_rows.append(
                {
                    "blend": blend,
                    "route": str(route["name"]),
                    "route_mode": str(route["mode"]),
                    "raw_blend": float(route["raw_blend"]),
                    **stats,
                    **selection_stats,
                }
            )
    amount_blend_table = pd.DataFrame(amount_blend_rows)
    selected_amount_route = amount_blend_table.sort_values(
        ["selection_score", "raw_blend", "blend", "route"],
        ascending=[True, True, True, True],
    ).iloc[0]
    amount_blend = float(selected_amount_route["blend"])
    route_name = str(selected_amount_route["route"])
    prediction_route = next(
        route for route in config["rain"]["prediction_routes"] if str(route["name"]) == route_name
    )
    lead_raw_conditional = invert_rain_amount_prediction(
        amount.predict(event_decision_valid[columns]), amount_target_transform
    )
    lead_isotonic_conditional = np.maximum(
        amount_calibrator.predict(lead_raw_conditional), 0.0
    )
    lead_conditional = (
        (1.0 - amount_blend) * lead_raw_conditional
        + amount_blend * lead_isotonic_conditional
    )
    lead_validation_candidate = compose_rain_amount(
        threshold_probabilities[threshold_key(rain_threshold)],
        lead_conditional,
        np.maximum(event_decision_valid["tigge_value"].to_numpy(dtype=float), 0.0),
        decision_threshold,
        prediction_route,
    )
    rain_amount_lead_weights, rain_amount_lead_table = select_rain_amount_lead_blends(
        event_decision_valid,
        lead_validation_candidate,
        [float(value) for value in config["rain"]["amount_lead_candidate_weights"]],
    )
    row_counts["tp"] = {"train": len(train_rain), "validation": len(valid_rain)}
    del train_rain, valid_rain, selection_valid, calibration_valid, threshold_valid, amount_tuning_valid, event_decision_valid, positive
    gc.collect()

    test_rain = rain_labels(rain_frames["test"], rain_threshold)
    event_probabilities = project_exceedance_probabilities(
        {
            key: probability_calibrators[key].predict(
                occurrence_probability(
                    occurrence_models, test_rain, occurrence_columns, float(key)
                )
            )
            for key in (threshold_key(value) for value in event_thresholds)
        },
        event_thresholds,
    )
    event_decisions = event_decisions_for_route(
        event_probabilities,
        decision_thresholds,
        event_thresholds,
        test_rain["tigge_value"].to_numpy(dtype=float),
        event_decision_route,
    )
    probability = event_probabilities[threshold_key(rain_threshold)]
    raw_conditional_amount = invert_rain_amount_prediction(
        amount.predict(test_rain[columns]), amount_target_transform
    )
    isotonic_conditional_amount = np.maximum(amount_calibrator.predict(raw_conditional_amount), 0.0)
    conditional_amount = (
        (1.0 - amount_blend) * raw_conditional_amount
        + amount_blend * isotonic_conditional_amount
    )
    candidate_amount = compose_rain_amount(
        probability,
        conditional_amount,
        np.maximum(test_rain["tigge_value"].to_numpy(dtype=float), 0.0),
        decision_threshold,
        prediction_route,
    )
    candidate_amount = apply_rain_amount_lead_blends(
        test_rain, candidate_amount, rain_amount_lead_weights
    )
    predictions = test_rain[["run_time_utc", "valid_time_utc", "lead_time_hours", "latitude", "longitude", "target", "tigge_value", "era5_value"]].copy()
    predictions["solar_daylight_fraction_6h"] = test_rain["solar_daylight_fraction_6h"].to_numpy(dtype=float)
    predictions["candidate_probability"] = probability
    predictions["candidate_event_decision_route"] = event_decision_route
    for event_threshold in event_thresholds:
        key = threshold_key(event_threshold)
        predictions[rain_event_probability_column(event_threshold)] = event_probabilities[key]
        predictions[rain_event_column(event_threshold)] = event_decisions[key]
    predictions["candidate_conditional_amount"] = conditional_amount
    predictions["candidate_conditional_amount_raw"] = raw_conditional_amount
    predictions["candidate_amount"] = candidate_amount
    predictions["candidate_predicted_correction"] = candidate_amount - predictions["tigge_value"].to_numpy(float)
    predictions["candidate_model_correction"] = predictions["candidate_predicted_correction"]
    prediction_parts.append(predictions)
    row_counts["tp"]["test"] = len(test_rain)
    del rain_frames

    all_predictions = pd.concat(prediction_parts, ignore_index=True)
    keys = ["run_time_utc", "valid_time_utc", "lead_time_hours", "latitude", "longitude"]
    temperature = all_predictions.loc[all_predictions.target.eq("2t"), [*keys, "candidate_amount"]].rename(columns={"candidate_amount": "candidate_2t"})
    dew_mask = all_predictions.target.eq("2d")
    dew = all_predictions.loc[dew_mask].merge(temperature, on=keys, how="left", validate="one_to_one")
    if dew["candidate_2t"].isna().any():
        raise ValueError("Cannot apply dew-point constraint because matching 2t predictions are missing")
    all_predictions.loc[dew_mask, "candidate_amount"] = np.minimum(
        dew["candidate_amount"].to_numpy(float), dew["candidate_2t"].to_numpy(float)
    )
    all_predictions.loc[dew_mask, "candidate_predicted_correction"] = (
        all_predictions.loc[dew_mask, "candidate_amount"].to_numpy(dtype=float)
        - all_predictions.loc[dew_mask, "tigge_value"].to_numpy(dtype=float)
    )
    all_predictions.to_parquet(output_dir / "candidate_test_predictions.parquet", index=False)
    joblib.dump(continuous_models, output_dir / "continuous_models.joblib")
    joblib.dump(occurrence_models, output_dir / "rain_occurrence_model.joblib")
    joblib.dump(amount, output_dir / "rain_amount_model.joblib")
    joblib.dump(probability_calibrators, output_dir / "rain_probability_calibrator.joblib")
    joblib.dump(amount_calibrator, output_dir / "rain_amount_calibrator.joblib")
    threshold_table.to_csv(output_dir / "validation_threshold_selection.csv", index=False)
    event_route_table.to_csv(output_dir / "validation_event_route_selection.csv", index=False)
    amount_blend_table.to_csv(output_dir / "validation_amount_calibration_selection.csv", index=False)
    rain_amount_lead_table.to_csv(output_dir / "validation_rain_amount_lead_blend.csv", index=False)
    pd.DataFrame(continuous_selection).to_csv(output_dir / "continuous_validation_model_selection.csv", index=False)
    plot_full_validation_diagnostics(continuous_selection, threshold_table, amount_blend_table, output_dir)
    (output_dir / "continuous_calibration.json").write_text(
        json.dumps(continuous_calibrations, indent=2) + "\n", encoding="utf-8"
    )
    (output_dir / "training_selection.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")

    metadata = {
        "schema_version": 11,
        "candidate_version": config["candidate_version"],
        "version_change": config["version_change"],
        "candidate_type": "seven_target_mos_with_ordered_rain_distribution_and_local_context",
        "training_profile": profile,
        "scientific_metrics_permitted": profile == "full",
        "targets": config["dataset"]["targets"],
        "feature_columns": columns,
        "occurrence_feature_columns": occurrence_columns,
        "threshold_mm_6h": rain_threshold,
        "decision_probability_threshold": decision_threshold,
        "event_probability_thresholds": decision_thresholds,
        "event_thresholds_mm_6h": event_thresholds,
        "event_probability_constraint": "non_increasing_with_threshold",
        "event_decision_constraint": "nested_exceedances",
        "event_decision_route": event_decision_route,
        "occurrence_model_family": (
            str(occurrence_models.get("family"))
            if occurrence_models.get("family")
            else "separate_threshold_heads"
        ),
        "occurrence_model_family_by_threshold": (
            {
                key: str(
                    config["models"]["occurrence_candidates"][name].get(
                        "family", "hist_gradient_boosting"
                    )
                )
                for key, name in selection["occurrence_by_threshold"].items()
            }
            if occurrence_strategy == "separate_hgb_heads"
            else {}
        ),
        "occurrence_strategy": occurrence_strategy,
        "event_threshold_validation_strategy": "all_2024_validation_months_except_probability_calibration_jul_sep",
        "amount_calibration_blend": amount_blend,
        "rain_amount_candidate_weight_by_lead": rain_amount_lead_weights,
        "rain_amount_lead_guard": "validation_selected_candidate_raw_blend_with_rmse_and_mae_no_regression",
        "amount_sample_weight_scheme": amount_weight_scheme,
        "amount_target_transform": amount_target_transform,
        "amount_model_family": amount_model_family,
        "occurrence_sample_weight_scheme": occurrence_weight_scheme,
        "occurrence_sample_weight_scheme_by_threshold": occurrence_weight_schemes,
        "rain_prediction_route": prediction_route,
        "seed": seed,
        "sklearn_version": sklearn.__version__,
        "lightgbm_version": (
            str(lightgbm.__version__) if lightgbm is not None else None
        ),
        "python": platform.python_version(),
        "split": config["split"],
        "max_rows_per_target_split": maximum,
        "rows_by_target": row_counts,
        "selected_candidates": selection,
        "continuous_validation": continuous_selection,
        "continuous_calibration": continuous_calibrations,
        "coupled_derived_validation": coupled_validation,
        "rain_validation_blocks_reused_for_smoke": not strict_rain_blocks,
        "physical_constraints": {
            "ssr": "non_negative_and_astronomical_full_night_zero",
            "2d": "not_greater_than_2t",
            "tp": "two_stage_non_negative_plus_nested_threshold_events",
            "str": "signed",
            "10u": "signed",
            "10v": "signed",
        },
        "frozen_test_predictions_used": False,
    }
    (output_dir / "candidate_spec.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    checksum_paths = [*output_dir.glob("*.joblib"), output_dir / "continuous_calibration.json"]
    checksums = {path.name: sha256(path) for path in checksum_paths}
    (output_dir / "checksums.json").write_text(json.dumps(checksums, indent=2) + "\n", encoding="utf-8")
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.yaml"))
    parser.add_argument("--profile", choices=("smoke", "pilot", "full"), default="smoke")
    parser.add_argument("--selection-file", type=Path, help="Pilot training_selection.json; required by full.")
    parser.add_argument(
        "--max-rows-per-split",
        type=int,
        help="Debug override per target/split. Omit to use the selected profile; 0 means all rows.",
    )
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    config = load_config(args.config)
    seed = int(config["seed"])
    maximum = (
        int(args.max_rows_per_split)
        if args.max_rows_per_split is not None
        else int(config["training_profiles"][args.profile]["max_rows_per_target_split"])
    )

    if args.profile == "pilot":
        selection = search_candidates(
            args.data_root,
            config,
            maximum,
            seed,
            args.output_dir,
            strict_rain_blocks=True,
        )
        print(json.dumps({"status": "PILOT_SELECTION_COMPLETE_TEST_NOT_TOUCHED", "selection": selection}))
        return

    if args.profile == "full":
        if args.selection_file is None or not args.selection_file.is_file():
            raise ValueError("Full training requires --selection-file from a completed pilot run")
        selection = json.loads(args.selection_file.read_text(encoding="utf-8"))
    else:
        selection = search_candidates(
            args.data_root,
            config,
            maximum,
            seed,
            args.output_dir,
            strict_rain_blocks=False,
        )
    metadata = fit_selected_and_predict(
        args.data_root,
        args.output_dir,
        config,
        selection,
        maximum,
        seed,
        strict_rain_blocks=args.profile == "full",
        profile=args.profile,
    )
    print(json.dumps(metadata))


if __name__ == "__main__":
    main()

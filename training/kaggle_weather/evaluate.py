"""Evaluate RAW, a new candidate, and an optional existing MOS on one cohort.

The existing-model comparison is deliberately target-complete.  A candidate
must not be called an improvement merely because its precipitation branch is
better or because it beats RAW while regressing against the deployed MOS.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.metrics import average_precision_score

try:  # Supports both package execution and the flat Kaggle code archive.
    from .features import rain_event_column, rain_event_probability_column, solar_interval_features
except ImportError:  # pragma: no cover
    from features import rain_event_column, rain_event_probability_column, solar_interval_features


def contingency(observed: np.ndarray, predicted: np.ndarray) -> dict[str, float | int | str]:
    hits = int(np.sum(observed & predicted)); misses = int(np.sum(observed & ~predicted))
    false_alarms = int(np.sum(~observed & predicted)); correct_negatives = int(np.sum(~observed & ~predicted))
    total = hits + misses + false_alarms + correct_negatives
    pod = hits / (hits + misses) if hits + misses else np.nan
    far = false_alarms / (hits + false_alarms) if hits + false_alarms else np.nan
    precision = hits / (hits + false_alarms) if hits + false_alarms else np.nan
    recall = pod
    csi = hits / (hits + misses + false_alarms) if hits + misses + false_alarms else np.nan
    frequency_bias = (hits + false_alarms) / (hits + misses) if hits + misses else np.nan
    random_hits = ((hits + misses) * (hits + false_alarms) / total) if total else np.nan
    ets = (hits - random_hits) / (hits + misses + false_alarms - random_hits) if total and (hits + misses + false_alarms - random_hits) else np.nan
    return {"hits": hits, "misses": misses, "false_alarms": false_alarms, "correct_negatives": correct_negatives, "pod": pod, "far": far, "precision": precision, "recall": recall, "csi": csi, "ets": ets, "frequency_bias": frequency_bias}


def continuous(observed: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    error = predicted - observed
    return {"mae": float(np.mean(np.abs(error))), "rmse": float(np.sqrt(np.mean(error ** 2))), "bias": float(np.mean(error))}


def skill(candidate: float, comparator: float) -> float:
    """Fractional error reduction with defined behavior for a perfect comparator."""
    if comparator == 0.0:
        return 0.0 if candidate == 0.0 else float("-inf")
    return float(1.0 - candidate / comparator)


def prediction_methods(frame: pd.DataFrame) -> dict[str, pd.Series]:
    methods = {"raw": frame["tigge_value"], "candidate": frame["candidate_amount"]}
    if "existing_mos_value" in frame:
        methods["existing_mos"] = frame["existing_mos_value"]
    return methods


def event_prediction(
    frame: pd.DataFrame,
    method: str,
    amount: np.ndarray,
    threshold_mm_6h: float,
) -> tuple[np.ndarray, str]:
    column = rain_event_column(threshold_mm_6h)
    if method == "candidate" and column in frame:
        source = "calibrated_threshold_head"
        if "candidate_event_decision_route" in frame:
            routes = frame["candidate_event_decision_route"].dropna().astype(str).unique()
            if len(routes) != 1:
                raise ValueError("candidate event decision route must be constant in one artifact")
            source = str(routes[0])
        return frame[column].to_numpy(dtype=bool), source
    existing_column = f"existing_mos_{column}"
    if method == "existing_mos" and existing_column in frame:
        source = "existing_calibrated_threshold_head"
        if "existing_mos_event_decision_route" in frame:
            routes = frame["existing_mos_event_decision_route"].dropna().astype(str).unique()
            if len(routes) != 1:
                raise ValueError("existing MOS event decision route must be constant in one artifact")
            source = f"existing_{routes[0]}"
        return frame[existing_column].to_numpy(dtype=bool), source
    return np.asarray(amount, dtype=float) >= threshold_mm_6h, "deterministic_amount"


def no_regression(candidate: float, comparator: float) -> bool:
    """Accept numerical equality while rejecting a measurable error increase."""
    tolerance = max(1e-12, abs(float(comparator)) * 1e-12)
    return bool(float(candidate) <= float(comparator) + tolerance)


def reliability(observed: np.ndarray, probability: np.ndarray, bins: int = 10) -> pd.DataFrame:
    clipped = np.clip(probability, 0.0, 1.0)
    bucket = np.minimum((clipped * bins).astype(int), bins - 1)
    rows = []
    for value in range(bins):
        mask = bucket == value
        if mask.any():
            rows.append({"bin": value, "n": int(mask.sum()), "mean_probability": float(clipped[mask].mean()), "observed_frequency": float(observed[mask].mean())})
    return pd.DataFrame(rows)


def evaluate_rain(frame: pd.DataFrame, thresholds: list[float], output: Path) -> pd.DataFrame:
    frame = frame.loc[frame["target"].astype(str).eq("tp")].copy()
    observed_amount = frame["era5_value"].to_numpy(dtype=float)
    methods = {name: values.to_numpy(dtype=float) for name, values in prediction_methods(frame).items()}
    rows: list[dict] = []
    for threshold in thresholds:
        observed = observed_amount >= threshold
        for name, amount in methods.items():
            predicted, event_source = event_prediction(frame, name, amount, threshold)
            stats = contingency(observed, predicted)
            rows.append({"threshold_mm_6h": threshold, "method": name, "event_source": event_source, "n": len(frame), "observed_events": int(observed.sum()), "status": "NOT_VALIDATED" if observed.sum() == 0 else "EVALUATED", **stats})

    reliability_parts: list[pd.DataFrame] = []
    brier_by_threshold: dict[float, float] = {}
    brier_skill_by_threshold: dict[float, float] = {}
    average_precision_by_threshold: dict[float, float] = {}
    for index, threshold in enumerate(thresholds):
        probability_column = rain_event_probability_column(threshold)
        if probability_column in frame:
            probability = frame[probability_column].to_numpy(dtype=float)
        elif index == 0:
            probability = frame["candidate_probability"].to_numpy(dtype=float)
        else:
            continue
        event = observed_amount >= threshold
        brier_by_threshold[threshold] = float(
            np.mean((probability - event.astype(float)) ** 2)
        )
        climatology = float(event.mean())
        reference_brier = float(np.mean((climatology - event.astype(float)) ** 2))
        brier_skill_by_threshold[threshold] = (
            float(1.0 - brier_by_threshold[threshold] / reference_brier)
            if reference_brier > 0.0 else float("nan")
        )
        average_precision_by_threshold[threshold] = (
            float(average_precision_score(event, probability))
            if np.unique(event).size == 2 else float("nan")
        )
        part = reliability(event, probability)
        part.insert(0, "threshold_mm_6h", threshold)
        reliability_parts.append(part)
    reliability_frame = (
        pd.concat(reliability_parts, ignore_index=True)
        if reliability_parts
        else pd.DataFrame(columns=["threshold_mm_6h", "bin", "n", "mean_probability", "observed_frequency"])
    )
    reliability_frame.to_csv(output / "rain_reliability.csv", index=False)
    detail = pd.DataFrame(rows)
    detail["candidate_brier_score"] = detail["threshold_mm_6h"].map(brier_by_threshold)
    detail["candidate_brier_skill"] = detail["threshold_mm_6h"].map(brier_skill_by_threshold)
    detail["candidate_average_precision"] = detail["threshold_mm_6h"].map(average_precision_by_threshold)
    detail.to_csv(output / "rain_event_metrics.csv", index=False)
    figure, axis = plt.subplots(figsize=(5, 4))
    axis.plot([0, 1], [0, 1], "--", color="0.4", label="perfect calibration")
    for threshold, values in reliability_frame.groupby("threshold_mm_6h", sort=True):
        axis.plot(
            values["mean_probability"],
            values["observed_frequency"],
            marker="o",
            label=f"candidate >= {float(threshold):g} mm",
        )
    axis.set(xlabel="Mean predicted probability", ylabel="Observed frequency", title="Rain occurrence reliability")
    axis.legend(); figure.tight_layout(); figure.savefig(output / "rain_reliability.png", dpi=160); plt.close(figure)
    figure, axis = plt.subplots(figsize=(7, 4))
    for method, group in detail.groupby("method", sort=True):
        axis.plot(group["threshold_mm_6h"], group["csi"], marker="o", label=method)
    axis.set(xscale="symlog", xlabel="Rain threshold (mm/6 h)", ylabel="CSI", title="Rain-event CSI by threshold")
    axis.legend(); figure.tight_layout(); figure.savefig(output / "rain_csi_by_threshold.png", dpi=160); plt.close(figure)
    return detail


def evaluate_rain_strata(
    frame: pd.DataFrame,
    thresholds: list[float],
    output: Path,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Event verification by lead and month using the same fixed decisions."""
    rain = frame.loc[frame["target"].astype(str).eq("tp")].copy()
    rain["valid_month"] = pd.to_datetime(rain["valid_time_utc"], utc=True).dt.month
    rows: list[dict] = []
    for dimension in ("lead_time_hours", "valid_month"):
        for group_value, group in rain.groupby(dimension, sort=True):
            observed_amount = group["era5_value"].to_numpy(dtype=float)
            for threshold in thresholds:
                observed = observed_amount >= threshold
                for method, values in prediction_methods(group).items():
                    predicted, source = event_prediction(
                        group, method, values.to_numpy(dtype=float), threshold
                    )
                    rows.append(
                        {
                            "dimension": dimension,
                            "group": int(group_value),
                            "threshold_mm_6h": threshold,
                            "method": method,
                            "event_source": source,
                            "n": len(group),
                            "observed_events": int(observed.sum()),
                            **contingency(observed, predicted),
                        }
                    )
    detail = pd.DataFrame(rows)
    lead = detail.loc[detail["dimension"].eq("lead_time_hours")].drop(columns="dimension")
    month = detail.loc[detail["dimension"].eq("valid_month")].drop(columns="dimension")
    lead.to_csv(output / "rain_event_by_lead.csv", index=False)
    month.to_csv(output / "rain_event_by_month.csv", index=False)

    figure, axes = plt.subplots(2, 2, figsize=(14, 8), sharex=True, sharey=True)
    for axis, threshold in zip(axes.flat, thresholds):
        values = lead.loc[lead["threshold_mm_6h"].eq(threshold)]
        for method, group in values.groupby("method", sort=True):
            axis.plot(group["group"], group["csi"], label=method, linewidth=1)
        axis.set(title=f">= {threshold:g} mm/6 h", xlabel="Lead (h)", ylabel="CSI")
    axes.flat[0].legend(fontsize=8)
    figure.suptitle("Rain-event CSI by lead and fixed threshold")
    figure.tight_layout(); figure.savefig(output / "rain_event_csi_by_lead.png", dpi=160); plt.close(figure)
    return lead, month


def rain_event_bootstrap_by_issue(
    frame: pd.DataFrame,
    thresholds: list[float],
    output: Path,
    *,
    samples: int = 1000,
    seed: int = 20261105,
) -> pd.DataFrame:
    """Cluster bootstrap CSI/ETS differences without treating grid rows as iid."""
    rain = frame.loc[frame["target"].astype(str).eq("tp")].copy()
    rain["run_time_utc"] = pd.to_datetime(rain["run_time_utc"], utc=True)
    random = np.random.default_rng(seed)
    rows: list[dict] = []
    for threshold in thresholds:
        observed = rain["era5_value"].to_numpy(dtype=float) >= threshold
        methods = prediction_methods(rain)
        predictions = {
            method: event_prediction(rain, method, values.to_numpy(dtype=float), threshold)[0]
            for method, values in methods.items()
        }
        issues = rain["run_time_utc"].drop_duplicates().sort_values().to_numpy()
        issue_codes = pd.Categorical(rain["run_time_utc"], categories=issues).codes
        count_by_method: dict[str, np.ndarray] = {}
        for method, predicted in predictions.items():
            counts = np.zeros((len(issues), 4), dtype=np.int64)
            for index, mask in enumerate(
                (observed & predicted, observed & ~predicted, ~observed & predicted, ~observed & ~predicted)
            ):
                counts[:, index] = np.bincount(issue_codes, weights=mask.astype(np.int64), minlength=len(issues))
            count_by_method[method] = counts
        candidate = count_by_method["candidate"]
        for comparator in ("raw", "existing_mos"):
            if comparator not in count_by_method:
                continue
            comparison = count_by_method[comparator]
            csi_differences = np.empty(samples, dtype=float)
            ets_differences = np.empty(samples, dtype=float)
            for draw in range(samples):
                selected = random.integers(0, len(issues), size=len(issues))
                candidate_counts = candidate[selected].sum(axis=0)
                comparison_counts = comparison[selected].sum(axis=0)
                candidate_stats = contingency_from_counts(candidate_counts)
                comparison_stats = contingency_from_counts(comparison_counts)
                csi_differences[draw] = candidate_stats["csi"] - comparison_stats["csi"]
                ets_differences[draw] = candidate_stats["ets"] - comparison_stats["ets"]
            rows.append(
                {
                    "threshold_mm_6h": threshold,
                    "comparator": comparator,
                    "n": len(rain),
                    "issue_clusters": len(issues),
                    "bootstrap_samples": samples,
                    "csi_difference_p2_5": float(np.quantile(csi_differences, 0.025)),
                    "csi_difference_median": float(np.quantile(csi_differences, 0.5)),
                    "csi_difference_p97_5": float(np.quantile(csi_differences, 0.975)),
                    "ets_difference_p2_5": float(np.quantile(ets_differences, 0.025)),
                    "ets_difference_median": float(np.quantile(ets_differences, 0.5)),
                    "ets_difference_p97_5": float(np.quantile(ets_differences, 0.975)),
                }
            )
    result = pd.DataFrame(rows)
    result.to_csv(output / "rain_event_bootstrap_by_issue.csv", index=False)
    return result


def contingency_from_counts(counts: np.ndarray) -> dict[str, float]:
    hits, misses, false_alarms, correct_negatives = (int(value) for value in counts)
    total = hits + misses + false_alarms + correct_negatives
    csi_denominator = hits + misses + false_alarms
    csi = hits / csi_denominator if csi_denominator else np.nan
    random_hits = ((hits + misses) * (hits + false_alarms) / total) if total else np.nan
    ets_denominator = hits + misses + false_alarms - random_hits
    ets = (hits - random_hits) / ets_denominator if ets_denominator else np.nan
    return {"csi": csi, "ets": ets}


def evaluate_continuous(frame: pd.DataFrame, output: Path) -> pd.DataFrame:
    """Report RAW/candidate errors by target, lead, season and radiation regime."""
    frame = frame.loc[~frame["target"].astype(str).eq("tp")].copy()
    rows: list[dict] = []
    for group_name, group in [("overall", frame), *[(f"lead_{int(lead)}h", values) for lead, values in frame.groupby("lead_time_hours", sort=True)], *[(f"month_{int(month):02d}", values) for month, values in frame.groupby(pd.to_datetime(frame["valid_time_utc"], utc=True).dt.month, sort=True)]]:
        for target, values in group.groupby("target", sort=True):
            for method, prediction in prediction_methods(values).items():
                rows.append({"group": group_name, "target": target, "method": method, "n": len(values), **continuous(values["era5_value"].to_numpy(float), prediction.to_numpy(float))})
    radiation = frame.loc[frame["target"].astype(str).eq("ssr")].copy()
    if not radiation.empty:
        if "solar_daylight_fraction_6h" in radiation:
            daylight_fraction = radiation["solar_daylight_fraction_6h"].to_numpy(dtype=float)
        else:
            daylight_fraction, _ = solar_interval_features(radiation)
        regimes = {
            "astronomical_full_night": daylight_fraction <= 0.0,
            "astronomical_some_daylight": daylight_fraction > 0.0,
            "night_or_zero_reference": radiation["era5_value"].to_numpy(float) <= 1e-6,
            "daylight_reference": radiation["era5_value"].to_numpy(float) > 1e-6,
        }
        for name, mask in regimes.items():
            group = radiation.loc[mask]
            if group.empty:
                continue
            for method, prediction in prediction_methods(group).items():
                rows.append({"group": name, "target": "ssr", "method": method, "n": len(group), **continuous(group["era5_value"].to_numpy(float), prediction.to_numpy(float))})
    result = pd.DataFrame(rows)
    result.to_csv(output / "continuous_metrics.csv", index=False)
    return result


def evaluate_all_targets(frame: pd.DataFrame, output: Path) -> pd.DataFrame:
    """Write comparable overall metrics for all seven targets and all methods."""
    rows: list[dict] = []
    for target, values in frame.groupby("target", sort=True):
        observed = values["era5_value"].to_numpy(dtype=float)
        for method, prediction in prediction_methods(values).items():
            rows.append(
                {
                    "target": str(target),
                    "method": method,
                    "n": len(values),
                    **continuous(observed, prediction.to_numpy(dtype=float)),
                }
            )
    result = pd.DataFrame(rows)
    result.to_csv(output / "all_target_model_comparison.csv", index=False)
    comparators = [name for name in ("raw", "existing_mos") if name in set(result["method"])]
    figure, axes = plt.subplots(1, len(comparators), figsize=(7 * len(comparators), 4), squeeze=False)
    targets = sorted(result["target"].astype(str).unique())
    for axis, comparator in zip(axes[0], comparators):
        skills = []
        for target in targets:
            indexed = result.loc[result["target"].astype(str).eq(target)].set_index("method")
            skills.append(100.0 * skill(float(indexed.loc["candidate", "rmse"]), float(indexed.loc[comparator, "rmse"])))
        colors = ["#2a9d8f" if value >= 0 else "#e76f51" for value in skills]
        axis.bar(targets, skills, color=colors)
        axis.axhline(0.0, color="black", linewidth=0.8)
        axis.set(title=f"Candidate RMSE skill vs {comparator}", ylabel="RMSE skill (%)", xlabel="Target")
        axis.tick_params(axis="x", rotation=35)
    figure.suptitle("Seven-target holdout skill (positive is better)")
    figure.tight_layout(); figure.savefig(output / "all_target_rmse_skill.png", dpi=180); plt.close(figure)
    return result


def _relative_humidity(temperature_k: np.ndarray, dewpoint_k: np.ndarray) -> np.ndarray:
    """Magnus RH diagnostic; values are bounded to the physical 0--100% range."""
    temperature_c = np.asarray(temperature_k, dtype=float) - 273.15
    dewpoint_c = np.asarray(dewpoint_k, dtype=float) - 273.15
    exponent = 17.625 * dewpoint_c / (243.04 + dewpoint_c) - 17.625 * temperature_c / (243.04 + temperature_c)
    return np.clip(100.0 * np.exp(exponent), 0.0, 100.0)


def evaluate_derived_fields(frame: pd.DataFrame, output: Path) -> pd.DataFrame:
    """Evaluate decision-engine inputs derived jointly from multiple MOS targets."""
    keys = ["run_time_utc", "valid_time_utc", "lead_time_hours", "latitude", "longitude"]
    value_columns = ["era5_value", "tigge_value", "candidate_amount"]
    methods = {"raw": "tigge_value", "candidate": "candidate_amount"}
    if "existing_mos_value" in frame:
        value_columns.append("existing_mos_value")
        methods["existing_mos"] = "existing_mos_value"
    indexed: dict[str, pd.DataFrame] = {}
    for column in value_columns:
        table = frame.pivot(index=keys, columns="target", values=column)
        indexed[column] = table
    required = {"10u", "10v", "2t", "2d", "ssr", "str"}
    if any(not required <= set(table.columns) for table in indexed.values()):
        raise ValueError("Derived-field evaluation requires exact matched rows for 10u, 10v, 2t, 2d, ssr and str")

    observed = indexed["era5_value"]
    observed_fields = {
        "wind_speed_10m": np.hypot(observed["10u"], observed["10v"]),
        "relative_humidity_2m": _relative_humidity(observed["2t"], observed["2d"]),
        "net_radiation_6h": observed["ssr"] + observed["str"],
    }
    rows: list[dict] = []
    for method, column in methods.items():
        values = indexed[column]
        predicted_fields = {
            "wind_speed_10m": np.hypot(values["10u"], values["10v"]),
            "relative_humidity_2m": _relative_humidity(values["2t"], values["2d"]),
            "net_radiation_6h": values["ssr"] + values["str"],
        }
        for field, prediction in predicted_fields.items():
            reference = np.asarray(observed_fields[field], dtype=float)
            estimate = np.asarray(prediction, dtype=float)
            if not np.isfinite(estimate).all():
                raise ValueError(f"Non-finite derived prediction for {field}/{method}")
            rows.append({"derived_field": field, "method": method, "n": len(estimate), **continuous(reference, estimate)})
    result = pd.DataFrame(rows)
    result.to_csv(output / "derived_field_metrics.csv", index=False)
    comparators = [name for name in ("raw", "existing_mos") if name in set(result["method"])]
    figure, axes = plt.subplots(1, len(comparators), figsize=(7 * len(comparators), 4), squeeze=False)
    fields = sorted(result["derived_field"].unique())
    for axis, comparator in zip(axes[0], comparators):
        values = []
        for field in fields:
            indexed = result.loc[result["derived_field"].eq(field)].set_index("method")
            values.append(100.0 * skill(float(indexed.loc["candidate", "rmse"]), float(indexed.loc[comparator, "rmse"])))
        axis.bar(fields, values, color=["#2a9d8f" if value >= 0 else "#e76f51" for value in values])
        axis.axhline(0.0, color="black", linewidth=0.8)
        axis.set(title=f"Derived RMSE skill vs {comparator}", ylabel="RMSE skill (%)")
        axis.tick_params(axis="x", rotation=25)
    figure.tight_layout(); figure.savefig(output / "derived_field_rmse_skill.png", dpi=180); plt.close(figure)
    return result


def paired_bootstrap_by_issue(frame: pd.DataFrame, output: Path, *, samples: int = 1000, seed: int = 20261107) -> pd.DataFrame:
    """Cluster bootstrap RMSE/MAE skill, resampling forecast issue times."""
    comparators = {"raw": "tigge_value"}
    if "existing_mos_value" in frame:
        comparators["existing_mos"] = "existing_mos_value"
    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    for target, group in frame.groupby("target", sort=True):
        issue = pd.to_datetime(group["run_time_utc"], utc=True)
        candidate_error = group["candidate_amount"].to_numpy(float) - group["era5_value"].to_numpy(float)
        for comparator, column in comparators.items():
            comparator_error = group[column].to_numpy(float) - group["era5_value"].to_numpy(float)
            aggregates = pd.DataFrame(
                {
                    "issue": issue,
                    "candidate_se": candidate_error ** 2,
                    "candidate_ae": np.abs(candidate_error),
                    "comparator_se": comparator_error ** 2,
                    "comparator_ae": np.abs(comparator_error),
                }
            ).groupby("issue", sort=False).agg(["sum", "count"])
            candidate_se = aggregates[("candidate_se", "sum")].to_numpy(float)
            candidate_ae = aggregates[("candidate_ae", "sum")].to_numpy(float)
            comparator_se = aggregates[("comparator_se", "sum")].to_numpy(float)
            comparator_ae = aggregates[("comparator_ae", "sum")].to_numpy(float)
            counts = aggregates[("candidate_se", "count")].to_numpy(float)
            draw_rmse = np.empty(samples, dtype=float)
            draw_mae = np.empty(samples, dtype=float)
            for number in range(samples):
                chosen = rng.integers(0, len(aggregates), size=len(aggregates))
                n = counts[chosen].sum()
                candidate_rmse = np.sqrt(candidate_se[chosen].sum() / n)
                comparator_rmse = np.sqrt(comparator_se[chosen].sum() / n)
                draw_rmse[number] = 1.0 - candidate_rmse / comparator_rmse
                draw_mae[number] = 1.0 - (candidate_ae[chosen].sum() / n) / (comparator_ae[chosen].sum() / n)
            rows.append(
                {
                    "target": str(target),
                    "comparator": comparator,
                    "n": len(group),
                    "issue_clusters": len(aggregates),
                    "bootstrap_samples": samples,
                    "rmse_skill_p2_5": float(np.quantile(draw_rmse, 0.025)),
                    "rmse_skill_median": float(np.quantile(draw_rmse, 0.5)),
                    "rmse_skill_p97_5": float(np.quantile(draw_rmse, 0.975)),
                    "mae_skill_p2_5": float(np.quantile(draw_mae, 0.025)),
                    "mae_skill_median": float(np.quantile(draw_mae, 0.5)),
                    "mae_skill_p97_5": float(np.quantile(draw_mae, 0.975)),
                }
            )
    result = pd.DataFrame(rows)
    result.to_csv(output / "paired_bootstrap_by_issue.csv", index=False)
    comparators = list(dict.fromkeys(result["comparator"].astype(str)))
    figure, axes = plt.subplots(1, len(comparators), figsize=(7 * len(comparators), 4), squeeze=False)
    for axis, comparator in zip(axes[0], comparators):
        values = result.loc[result["comparator"].eq(comparator)].sort_values("target")
        median = 100.0 * values["rmse_skill_median"].to_numpy(float)
        lower = median - 100.0 * values["rmse_skill_p2_5"].to_numpy(float)
        upper = 100.0 * values["rmse_skill_p97_5"].to_numpy(float) - median
        axis.errorbar(values["target"], median, yerr=np.vstack([lower, upper]), fmt="o", capsize=3, color="#264653")
        axis.axhline(0.0, color="#e76f51", linewidth=1.0)
        axis.set(title=f"Issue-cluster bootstrap vs {comparator}", ylabel="RMSE skill (%)", xlabel="Target")
        axis.tick_params(axis="x", rotation=35)
    figure.tight_layout(); figure.savefig(output / "paired_bootstrap_rmse_skill.png", dpi=180); plt.close(figure)
    return result


def evaluate_stratified_regressions(frame: pd.DataFrame, output: Path) -> pd.DataFrame:
    """Inventory lead/month regressions without pretending every small bin must win."""
    rows: list[dict] = []
    groups = {
        "lead_time_hours": frame["lead_time_hours"].astype(int),
        "valid_month": pd.to_datetime(frame["valid_time_utc"], utc=True).dt.month,
    }
    for dimension, labels in groups.items():
        for group_value, group in frame.groupby(labels, sort=True):
            for target, values in group.groupby("target", sort=True):
                candidate = continuous(values["era5_value"].to_numpy(float), values["candidate_amount"].to_numpy(float))
                for comparator, column in (("raw", "tigge_value"), ("existing_mos", "existing_mos_value")):
                    if column not in values:
                        continue
                    baseline = continuous(values["era5_value"].to_numpy(float), values[column].to_numpy(float))
                    rows.append(
                        {
                            "dimension": dimension,
                            "group": int(group_value),
                            "target": str(target),
                            "comparator": comparator,
                            "n": len(values),
                            "rmse_skill": skill(candidate["rmse"], baseline["rmse"]),
                            "mae_skill": skill(candidate["mae"], baseline["mae"]),
                            "material_rmse_regression_gt_5pct": candidate["rmse"] > 1.05 * baseline["rmse"],
                            "material_mae_regression_gt_5pct": candidate["mae"] > 1.05 * baseline["mae"],
                        }
                    )
    result = pd.DataFrame(rows)
    result.to_csv(output / "stratified_regression_details.csv", index=False)
    if not result.empty:
        summary = result.groupby(["dimension", "target", "comparator"], as_index=False).agg(
            bins=("group", "count"),
            material_rmse_regression_bins=("material_rmse_regression_gt_5pct", "sum"),
            material_mae_regression_bins=("material_mae_regression_gt_5pct", "sum"),
            median_rmse_skill=("rmse_skill", "median"),
            median_mae_skill=("mae_skill", "median"),
        )
    else:
        summary = pd.DataFrame()
    summary.to_csv(output / "stratified_regression_summary.csv", index=False)
    if not result.empty:
        targets = sorted(result["target"].astype(str).unique())
        comparators = list(dict.fromkeys(result["comparator"].astype(str)))
        figure, axes = plt.subplots(4, 2, figsize=(13, 14), sharex=True)
        for axis, target in zip(axes.ravel(), targets):
            subset = result.loc[result["dimension"].eq("lead_time_hours") & result["target"].astype(str).eq(target)]
            displayed: list[np.ndarray] = []
            for comparator in comparators:
                values = subset.loc[subset["comparator"].eq(comparator)].sort_values("group")
                if not values.empty:
                    exact_skill = 100.0 * values["rmse_skill"].to_numpy(float)
                    display_skill = np.clip(exact_skill, -100.0, 100.0)
                    displayed.append(display_skill)
                    axis.plot(values["group"], display_skill, label=comparator, linewidth=1.4)
                    clipped = int(np.sum(exact_skill < -100.0) + np.sum(exact_skill > 100.0))
                    if clipped:
                        axis.text(
                            0.02,
                            0.04 + 0.08 * comparators.index(comparator),
                            f"{comparator}: {clipped} bin(s) clipped to ±100%; CSV keeps exact values",
                            transform=axis.transAxes,
                            fontsize=7,
                        )
            axis.axhline(0.0, color="black", linewidth=0.7)
            if displayed:
                combined = np.concatenate(displayed)
                lower = min(0.0, float(np.nanmin(combined)))
                upper = max(0.0, float(np.nanmax(combined)))
                margin = max(2.0, 0.08 * (upper - lower if upper > lower else 1.0))
                axis.set_ylim(max(-105.0, lower - margin), min(105.0, upper + margin))
            axis.set(title=target, ylabel="RMSE skill (%)")
        for axis in axes[-1]:
            axis.set_xlabel("Lead time (h)")
        axes.ravel()[-1].axis("off")
        handles, labels = axes.ravel()[0].get_legend_handles_labels()
        figure.legend(handles, labels, loc="lower right")
        figure.suptitle("RMSE skill by lead for all seven targets (positive is better)")
        figure.tight_layout(rect=(0, 0.03, 1, 0.97)); figure.savefig(output / "rmse_skill_by_lead_all_targets.png", dpi=180); plt.close(figure)

        comparator = "existing_mos" if "existing_mos" in comparators else "raw"
        month = result.loc[result["dimension"].eq("valid_month") & result["comparator"].eq(comparator)]
        matrix = month.pivot(index="target", columns="group", values="rmse_skill").reindex(targets)
        figure, axis = plt.subplots(figsize=(11, 5))
        image = axis.imshow(100.0 * matrix.to_numpy(float), aspect="auto", cmap="RdYlGn", vmin=-10, vmax=10)
        axis.set(yticks=np.arange(len(matrix.index)), yticklabels=matrix.index, xticks=np.arange(len(matrix.columns)), xticklabels=matrix.columns)
        axis.set(xlabel="Valid month", ylabel="Target", title=f"Monthly RMSE skill vs {comparator} (%)")
        figure.colorbar(image, ax=axis, label="RMSE skill (%)")
        figure.tight_layout(); figure.savefig(output / "rmse_skill_by_month_heatmap.png", dpi=180); plt.close(figure)
    return summary


def candidate_acceptance(
    comparison: pd.DataFrame,
    rain_metrics: pd.DataFrame,
    continuous_metrics: pd.DataFrame,
    output: Path,
    derived_metrics: pd.DataFrame | None = None,
) -> dict:
    """Apply an explicit no-regression gate; never promote a model implicitly."""
    has_existing = comparison["method"].eq("existing_mos").any()
    target_rows: list[dict] = []
    for target, values in comparison.groupby("target", sort=True):
        indexed = values.set_index("method")
        raw = indexed.loc["raw"]
        candidate = indexed.loc["candidate"]
        row = {
            "target": str(target),
            "n": int(candidate["n"]),
            "candidate_vs_raw_rmse_skill": skill(candidate["rmse"], raw["rmse"]),
            "candidate_vs_raw_mae_skill": skill(candidate["mae"], raw["mae"]),
        }
        raw_pass = bool(candidate["rmse"] < raw["rmse"] and candidate["mae"] < raw["mae"])
        if has_existing and "existing_mos" in indexed.index:
            existing = indexed.loc["existing_mos"]
            row.update(
                {
                    "candidate_vs_existing_rmse_skill": skill(candidate["rmse"], existing["rmse"]),
                    "candidate_vs_existing_mae_skill": skill(candidate["mae"], existing["mae"]),
                    "status": "PASS"
                    if raw_pass
                    and no_regression(candidate["rmse"], existing["rmse"])
                    and no_regression(candidate["mae"], existing["mae"])
                    else "FAIL",
                }
            )
        else:
            row.update(
                {
                    "candidate_vs_existing_rmse_skill": None,
                    "candidate_vs_existing_mae_skill": None,
                    "status": "NOT_EVALUATED_EXISTING_MOS_MISSING",
                }
            )
        target_rows.append(row)

    rain_rows: list[dict] = []
    for threshold, values in rain_metrics.groupby("threshold_mm_6h", sort=True):
        indexed = values.set_index("method")
        candidate = indexed.loc["candidate"]
        comparators = [indexed.loc["raw"]]
        if has_existing and "existing_mos" in indexed.index:
            comparators.append(indexed.loc["existing_mos"])
        status = (
            "NOT_EVALUATED_EXISTING_MOS_MISSING"
            if not has_existing
            else "PASS"
            if all(candidate["csi"] >= value["csi"] and candidate["ets"] >= value["ets"] for value in comparators)
            else "FAIL"
        )
        rain_rows.append(
            {
                "threshold_mm_6h": float(threshold),
                "candidate_csi": float(candidate["csi"]),
                "candidate_ets": float(candidate["ets"]),
                "status": status,
            }
        )

    radiation = continuous_metrics.loc[
        continuous_metrics["group"].eq("astronomical_full_night")
        & continuous_metrics["target"].eq("ssr")
    ].set_index("method")
    radiation_status = "NOT_EVALUATED"
    radiation_payload: dict[str, float | str | None] = {"status": radiation_status}
    if {"raw", "candidate"} <= set(radiation.index):
        candidate_rmse = float(radiation.loc["candidate", "rmse"])
        raw_rmse = float(radiation.loc["raw", "rmse"])
        existing_rmse = float(radiation.loc["existing_mos", "rmse"]) if "existing_mos" in radiation.index else None
        radiation_status = (
            "NOT_EVALUATED_EXISTING_MOS_MISSING"
            if existing_rmse is None
            else "PASS"
            if candidate_rmse <= raw_rmse and candidate_rmse <= existing_rmse
            else "FAIL"
        )
        radiation_payload = {
            "status": radiation_status,
            "raw_rmse": raw_rmse,
            "candidate_rmse": candidate_rmse,
            "existing_mos_rmse": existing_rmse,
        }

    derived_rows: list[dict] = []
    if derived_metrics is not None:
        for field, values in derived_metrics.groupby("derived_field", sort=True):
            indexed = values.set_index("method")
            raw = indexed.loc["raw"]
            candidate = indexed.loc["candidate"]
            if has_existing and "existing_mos" in indexed.index:
                existing = indexed.loc["existing_mos"]
                status = "PASS" if (
                    candidate["rmse"] < raw["rmse"]
                    and candidate["mae"] < raw["mae"]
                    and no_regression(candidate["rmse"], existing["rmse"])
                    and no_regression(candidate["mae"], existing["mae"])
                ) else "FAIL"
                existing_rmse_skill = skill(candidate["rmse"], existing["rmse"])
                existing_mae_skill = skill(candidate["mae"], existing["mae"])
            else:
                status = "NOT_EVALUATED_EXISTING_MOS_MISSING"
                existing_rmse_skill = None
                existing_mae_skill = None
            derived_rows.append(
                {
                    "derived_field": str(field),
                    "n": int(candidate["n"]),
                    "candidate_vs_raw_rmse_skill": skill(candidate["rmse"], raw["rmse"]),
                    "candidate_vs_raw_mae_skill": skill(candidate["mae"], raw["mae"]),
                    "candidate_vs_existing_rmse_skill": existing_rmse_skill,
                    "candidate_vs_existing_mae_skill": existing_mae_skill,
                    "status": status,
                }
            )

    statuses = [row["status"] for row in target_rows + rain_rows + derived_rows] + [radiation_status]
    overall = (
        "BLOCKED"
        if "FAIL" in statuses
        else "PASS"
        if statuses and all(value == "PASS" for value in statuses)
        else "NOT_EVALUATED"
    )
    result = {
        "status": overall,
        "rule": "Every target and the three multi-target derived fields must improve both RMSE and MAE over RAW and must not regress against existing MOS; fixed rain thresholds must not regress CSI/ETS; astronomical full-night SSR RMSE must not regress.",
        "targets": target_rows,
        "derived_fields": derived_rows,
        "rain_event_thresholds": rain_rows,
        "ssr_astronomical_full_night": radiation_payload,
    }
    (output / "candidate_acceptance.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def load_existing_predictions(path: Path) -> pd.DataFrame:
    if path.is_dir():
        files = sorted(path.glob("*.parquet"))
        if not files:
            raise ValueError(f"existing MOS baseline directory contains no Parquet files: {path}")
        baseline = pd.concat([pd.read_parquet(file) for file in files], ignore_index=True)
    else:
        baseline = pd.read_parquet(path)
    if "run_time_utc" not in baseline and "issue_time" in baseline:
        baseline["run_time_utc"] = pd.to_datetime(baseline["issue_time"], utc=True)
    if "existing_mos_value" not in baseline and "HGB operational" in baseline:
        baseline = baseline.rename(columns={"HGB operational": "existing_mos_value"})
    if "existing_mos_value" not in baseline and "candidate_amount" in baseline:
        baseline = baseline.rename(columns={"candidate_amount": "existing_mos_value"})
    rename_events = {
        column: (
            "existing_mos_event_decision_route"
            if column == "candidate_event_decision_route"
            else f"existing_mos_{column}"
        )
        for column in baseline.columns
        if column.startswith("candidate_event_")
        and "probability" not in column
    }
    if rename_events:
        baseline = baseline.rename(columns=rename_events)
    required = {"target", "run_time_utc", "lead_time_hours", "latitude", "longitude", "era5_value", "existing_mos_value"}
    missing = sorted(required - set(baseline.columns))
    if missing:
        raise ValueError(f"existing MOS baseline missing columns: {missing}")
    baseline["run_time_utc"] = pd.to_datetime(baseline["run_time_utc"], utc=True)
    return baseline


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--thresholds", default="0.1,1,5,10")
    parser.add_argument("--existing-mos-predictions", type=Path, help="Optional frozen prediction file used only as a post-training baseline.")
    args = parser.parse_args(); args.output_dir.mkdir(parents=True, exist_ok=True)
    frame = pd.read_parquet(args.predictions)
    required = {"era5_value", "tigge_value", "candidate_amount", "candidate_probability"}
    missing = sorted(required - set(frame.columns))
    if missing: raise ValueError(f"prediction frame missing columns: {missing}")
    if args.existing_mos_predictions:
        baseline = load_existing_predictions(args.existing_mos_predictions)
        baseline = baseline.rename(columns={"era5_value": "baseline_era5_value"})
        keys = ["run_time_utc", "lead_time_hours", "latitude", "longitude", "target"]
        optional_event_columns = [
            column for column in baseline.columns
            if column.startswith("existing_mos_candidate_event_")
            or column == "existing_mos_event_decision_route"
        ]
        frame = frame.merge(
            baseline[[*keys, "existing_mos_value", "baseline_era5_value", *optional_event_columns]],
            on=keys,
            how="left",
            validate="one_to_one",
        )
        matched = frame["existing_mos_value"].notna()
        if not matched.all():
            missing_by_target = frame.loc[~matched, "target"].astype(str).value_counts().sort_index().to_dict()
            raise ValueError(
                "existing MOS baseline must cover the exact candidate cohort for all targets; "
                f"missing rows by target: {missing_by_target}"
            )
        if matched.any() and not np.allclose(frame.loc[matched, "era5_value"], frame.loc[matched, "baseline_era5_value"], rtol=1e-5, atol=1e-4):
            raise ValueError("existing MOS baseline has a different ERA5 reference on matched keys")
        rain_rows = frame["target"].astype(str).eq("tp")
        incomplete_event_columns = [
            column for column in optional_event_columns
            if frame.loc[rain_rows, column].isna().any()
        ]
        if incomplete_event_columns:
            raise ValueError(
                "existing MOS event heads must cover every precipitation row; "
                f"incomplete columns: {incomplete_event_columns}"
            )
        frame = frame.drop(columns="baseline_era5_value")
    thresholds = [float(value) for value in args.thresholds.split(",")]
    metrics = evaluate_rain(frame, thresholds, args.output_dir)
    evaluate_rain_strata(frame, thresholds, args.output_dir)
    rain_event_bootstrap_by_issue(frame, thresholds, args.output_dir)
    continuous_metrics = evaluate_continuous(frame, args.output_dir)
    comparison = evaluate_all_targets(frame, args.output_dir)
    derived_metrics = evaluate_derived_fields(frame, args.output_dir)
    paired_bootstrap_by_issue(frame, args.output_dir)
    evaluate_stratified_regressions(frame, args.output_dir)
    acceptance = candidate_acceptance(comparison, metrics, continuous_metrics, args.output_dir, derived_metrics)
    by_lead = []
    for lead, group in frame.loc[frame["target"].astype(str).eq("tp")].groupby("lead_time_hours", sort=True):
        row = {"lead_time_hours": int(lead), "n": len(group)}
        for name, values in {"raw": group.tigge_value, "candidate": group.candidate_amount}.items():
            row.update({f"{name}_{key}": value for key, value in continuous(group.era5_value.to_numpy(float), values.to_numpy(float)).items()})
        by_lead.append(row)
    pd.DataFrame(by_lead).to_csv(args.output_dir / "rain_amount_by_lead.csv", index=False)
    print(json.dumps({"rows": len(frame), "rain_metrics_rows": len(metrics), "continuous_metrics_rows": len(continuous_metrics), "candidate_acceptance": acceptance["status"]}))


if __name__ == "__main__":
    main()

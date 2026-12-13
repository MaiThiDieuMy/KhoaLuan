"""Reproducible, leakage-safe skill evaluation for the supplied MOS test set.

The evaluator only reads the persisted historical test predictions.  It does
not refit, select, or promote a model.  In particular, output files name the
TIGGE/ERA5 experiment explicitly so they cannot be mistaken for operational
Open Data IFS skill.
"""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt


TARGETS = ("10u", "10v", "2d", "2t", "ssr", "str", "tp")
METHODS = {
    "raw_tigge": "Raw TIGGE",
    "mos": "HGB operational",
    "mos_constrained": "HGB operational + physical constraint",
}
NON_NEGATIVE_TARGETS = frozenset({"tp", "ssr"})
RAIN_THRESHOLD_KG_M2 = 0.1
SEASONS = {12: "DJF", 1: "DJF", 2: "DJF", 3: "MAM", 4: "MAM", 5: "MAM", 6: "JJA", 7: "JJA", 8: "JJA", 9: "SON", 10: "SON", 11: "SON"}


@dataclass(frozen=True)
class MetricRow:
    target: str
    grouping: str
    group_value: str
    method: str
    n: int
    mae: float
    rmse: float
    bias: float
    invalid_count: int
    invalid_rate: float


def _prediction(frame: pd.DataFrame, target: str, method: str) -> np.ndarray:
    if method == "raw_tigge":
        values = frame["Raw TIGGE"].to_numpy(dtype=float)
    else:
        values = frame["HGB operational"].to_numpy(dtype=float)
        if method == "mos_constrained" and target in NON_NEGATIVE_TARGETS:
            values = np.maximum(values, 0.0)
    return values


def _continuous_metrics(target: str, method: str, prediction: np.ndarray, reference: np.ndarray, grouping: str, group_value: str) -> MetricRow:
    finite = np.isfinite(prediction) & np.isfinite(reference)
    prediction = prediction[finite]
    reference = reference[finite]
    if not len(prediction):
        raise ValueError(f"No finite values for {target} / {method} / {grouping}={group_value}.")
    error = prediction - reference
    invalid = int(np.count_nonzero(prediction < 0)) if target in NON_NEGATIVE_TARGETS else 0
    return MetricRow(
        target=target,
        grouping=grouping,
        group_value=str(group_value),
        method=method,
        n=len(prediction),
        mae=float(np.mean(np.abs(error))),
        rmse=float(np.sqrt(np.mean(np.square(error)))),
        bias=float(np.mean(error)),
        invalid_count=invalid,
        invalid_rate=float(invalid / len(prediction)),
    )


def _metric_records(frame: pd.DataFrame, grouping: str, column: str | None = None) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for target in TARGETS:
        target_frame = frame.loc[frame["target"] == target]
        groups = [("ALL", target_frame)] if column is None else [
            (str(value), part) for value, part in target_frame.groupby(column, sort=True, observed=True)
        ]
        for group_value, part in groups:
            if part.empty:
                continue
            reference = part["era5_value"].to_numpy(dtype=float)
            raw = _continuous_metrics(target, "raw_tigge", _prediction(part, target, "raw_tigge"), reference, grouping, group_value)
            raw_rmse = raw.rmse
            for metric in (raw, *(
                _continuous_metrics(target, method, _prediction(part, target, method), reference, grouping, group_value)
                for method in ("mos", "mos_constrained")
            )):
                record = metric.__dict__.copy()
                record["rmse_skill_vs_raw"] = 0.0 if metric.method == "raw_tigge" else 1.0 - (metric.rmse / raw_rmse)
                rows.append(record)
    return rows


def _precipitation_records(frame: pd.DataFrame) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for grouping, column in (("overall", None), ("lead_time_hours", "lead_time_hours"), ("season", "season")):
        grouped = [("ALL", frame)] if column is None else [
            (str(value), part) for value, part in frame.groupby(column, sort=True, observed=True)
        ]
        for group_value, part in grouped:
            tp = part.loc[part["target"] == "tp"]
            reference = tp["era5_value"].to_numpy(dtype=float)
            observed_event = reference >= RAIN_THRESHOLD_KG_M2
            for method in METHODS:
                prediction = _prediction(tp, "tp", method)
                forecast_event = prediction >= RAIN_THRESHOLD_KG_M2
                hits = int(np.count_nonzero(forecast_event & observed_event))
                misses = int(np.count_nonzero(~forecast_event & observed_event))
                false_alarms = int(np.count_nonzero(forecast_event & ~observed_event))
                correct_negatives = int(np.count_nonzero(~forecast_event & ~observed_event))
                n = len(tp)
                random_hits = ((hits + misses) * (hits + false_alarms) / n) if n else np.nan
                denominator = hits + misses + false_alarms
                wet = observed_event
                rows.append({
                    "grouping": grouping,
                    "group_value": group_value,
                    "method": method,
                    "threshold_kg_m2_per_6h": RAIN_THRESHOLD_KG_M2,
                    "n": n,
                    "hits": hits,
                    "misses": misses,
                    "false_alarms": false_alarms,
                    "correct_negatives": correct_negatives,
                    "pod": hits / (hits + misses) if hits + misses else np.nan,
                    "far": false_alarms / (hits + false_alarms) if hits + false_alarms else np.nan,
                    "csi": hits / denominator if denominator else np.nan,
                    "frequency_bias": (hits + false_alarms) / (hits + misses) if hits + misses else np.nan,
                    "ets": (hits - random_hits) / (denominator - random_hits) if denominator and denominator != random_hits else np.nan,
                    "wet_amount_mae": float(np.mean(np.abs(prediction[wet] - reference[wet]))) if np.any(wet) else np.nan,
                    "invalid_count": int(np.count_nonzero(prediction < 0)),
                })
    return rows


def _write_csv(path: Path, records: list[dict[str, object]]) -> None:
    if not records:
        raise ValueError(f"No records to write: {path}")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def _inventory(predictions: Path, output_dir: Path, frame: pd.DataFrame) -> list[dict[str, object]]:
    manifest = json.loads((Path("artifacts/weather") / "dataset_manifest.json").read_text(encoding="utf-8"))
    declared_rows = sum(int(item["rows"]) for item in manifest["files"])
    return [
        {
            "dataset": "historical_dataset_manifest",
            "source": "TIGGE/ERA5 historical training-row manifest",
            "path": "artifacts/weather/dataset_manifest.json",
            "status": "MANIFEST_AVAILABLE_RAW_PARTITIONS_NOT_RETAINED",
            "rows": declared_rows,
            "time_range_issue": "2018-01 through 2023-12; 67 declared monthly partitions",
            "time_range_valid": "per issue time plus 6 to 360 h",
            "purpose": "provenance/inventory only; not used to refit or score P1",
        },
        {
            "dataset": "historical_split_counts",
            "source": "artifact metrics table",
            "path": "artifacts/weather/metrics/tables/data_counts.csv",
            "status": "AVAILABLE_SUMMARY_ONLY",
            "rows": "train=10,024,560; valid=2,411,640; purge=226,800; test=2,759,400",
            "time_range_issue": "model_spec chronological split: train 2018-2022, validation 2022-2023, test 2023-2024",
            "time_range_valid": "test valid time extends to 2024-01-15 because maximum lead is 360 h",
            "purpose": "split provenance; raw train/validation partitions are absent",
        },
        {
            "dataset": "active_mos_artifact",
            "source": "trusted local model release",
            "path": "artifacts/weather/weather_correction.joblib + model_spec.json + checksums.json",
            "status": "AVAILABLE",
            "rows": "",
            "time_range_issue": "",
            "time_range_valid": "",
            "purpose": "active artifact identity; P1 does not replace or train it",
        },
        {
            "dataset": "historical_test_predictions",
            "source": "TIGGE ecmf/cf forecasts paired with ERA5 reference",
            "path": str(predictions),
            "status": "AVAILABLE",
            "rows": len(frame),
            "time_range_issue": f"{frame.issue_time.min().isoformat()} to {frame.issue_time.max().isoformat()}",
            "time_range_valid": f"{frame.valid_time.min().isoformat()} to {frame.valid_time.max().isoformat()}",
            "purpose": "independent chronological historical test only",
        },
        {
            "dataset": "historical_train_validation_raw_partitions",
            "source": "TIGGE/ERA5 historical inputs named by dataset_manifest.json",
            "path": "data/canonical (not present in cleaned workspace)",
            "status": "NOT_AVAILABLE",
            "rows": "",
            "time_range_issue": "",
            "time_range_valid": "",
            "purpose": "cannot re-fit or re-score without restoring approved source data",
        },
        {
            "dataset": "operational_open_data_ifs",
            "source": "ECMWF Open Data IFS control",
            "path": "MinIO persisted operational run (see P0 report)",
            "status": "AVAILABLE_FORECAST_ONLY",
            "rows": 52920,
            "time_range_issue": "7 retained issue times: 2026-10-23T00:00:00+00:00 to 2026-11-02T00:00:00+00:00",
            "time_range_valid": "per-run lead horizon 6 to 360 h; issue-time coverage is not continuous",
            "purpose": "runtime input/output verification; no aligned ERA5/station reference retained",
        },
        {
            "dataset": "operational_open_data_era5_or_station_pairs",
            "source": "independent verification reference",
            "path": "not retained",
            "status": "NOT_AVAILABLE",
            "rows": "",
            "time_range_issue": "",
            "time_range_valid": "",
            "purpose": "required before claiming Open Data MOS skill",
        },
    ]


def _plot_skill(summary: pd.DataFrame, output: Path) -> None:
    data = summary.pivot(index="target", columns="method", values="rmse_skill_vs_raw").reindex(TARGETS)
    figure, axis = plt.subplots(figsize=(10, 5))
    data.plot(kind="bar", ax=axis)
    axis.axhline(0, color="black", linewidth=0.8)
    axis.set_ylabel("RMSE skill versus Raw TIGGE")
    axis.set_title("Historical TIGGE/ERA5 test: MOS RMSE skill (not Open Data skill)")
    axis.legend([METHODS.get(name, name) for name in data.columns], fontsize=8)
    figure.tight_layout()
    figure.savefig(output, dpi=150)
    plt.close(figure)


def _plot_tp_by_lead(by_lead: pd.DataFrame, output: Path) -> None:
    data = by_lead.loc[by_lead.target == "tp"]
    figure, axis = plt.subplots(figsize=(10, 5))
    for method, part in data.groupby("method", sort=False):
        axis.plot(part.group_value.astype(float), part.rmse, label=METHODS[method])
    axis.set_xlabel("Lead time (hours)")
    axis.set_ylabel("RMSE (kg m**-2 per 6 h)")
    axis.set_title("Historical TIGGE/ERA5 precipitation RMSE by lead")
    axis.legend(fontsize=8)
    figure.tight_layout()
    figure.savefig(output, dpi=150)
    plt.close(figure)


def _plot_seasonal(by_season: pd.DataFrame, output: Path) -> None:
    figure, axes = plt.subplots(2, 4, figsize=(14, 7), sharex=True)
    for axis, target in zip(axes.flat, TARGETS):
        data = by_season.loc[by_season.target == target]
        for method, part in data.groupby("method", sort=False):
            axis.plot(part.group_value, part.rmse_skill_vs_raw, marker="o", label=METHODS[method])
        axis.axhline(0, color="black", linewidth=0.6)
        axis.set_title(target)
    axes.flat[-1].axis("off")
    handles, labels = axes.flat[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="lower center", ncol=3, fontsize=8)
    figure.suptitle("Historical TIGGE/ERA5 RMSE skill by valid-time season", y=0.99)
    figure.tight_layout(rect=(0, 0.06, 1, 0.96))
    figure.savefig(output, dpi=150)
    plt.close(figure)


def evaluate(predictions: Path, output_dir: Path) -> dict[str, object]:
    """Calculate all P1 metrics from one immutable chronological test file."""

    output_dir.mkdir(parents=True, exist_ok=True)
    frame = pd.read_parquet(predictions)
    expected = {"target", "issue_time", "lead_time_hours", "latitude", "longitude", "era5_value", "Raw TIGGE", "HGB operational"}
    missing = expected - set(frame.columns)
    if missing:
        raise ValueError(f"Test predictions lack required columns: {sorted(missing)}")
    frame = frame.copy()
    frame["issue_time"] = pd.to_datetime(frame["issue_time"], utc=True)
    frame["valid_time"] = frame["issue_time"] + pd.to_timedelta(frame["lead_time_hours"], unit="h")
    frame["season"] = pd.Categorical(
        frame["valid_time"].dt.month.map(SEASONS),
        categories=["DJF", "MAM", "JJA", "SON"],
        ordered=True,
    )
    frame["valid_month"] = frame["valid_time"].dt.month
    if set(frame.target.unique()) != set(TARGETS):
        raise ValueError("Test file targets do not match the active release target set.")
    if frame.duplicated(["target", "issue_time", "lead_time_hours", "latitude", "longitude"]).any():
        raise ValueError("Duplicate forecast identity in supplied test predictions.")
    if not frame["lead_time_hours"].between(6, 360).all():
        raise ValueError("Supplied test set has a lead outside the release horizon.")
    if frame.issue_time.min().year < 2023 or frame.issue_time.max().year > 2023:
        raise ValueError("Expected immutable chronological 2023 historical test issue times.")

    summary = pd.DataFrame(_metric_records(frame, "overall"))
    by_lead = pd.DataFrame(_metric_records(frame, "lead_time_hours", "lead_time_hours"))
    by_season = pd.DataFrame(_metric_records(frame, "season", "season"))
    precipitation = pd.DataFrame(_precipitation_records(frame))
    _write_csv(output_dir / "P1_dataset_inventory.csv", _inventory(predictions, output_dir, frame))
    summary.to_csv(output_dir / "P1_skill_summary.csv", index=False)
    by_lead.to_csv(output_dir / "P1_skill_by_lead.csv", index=False)
    by_season.to_csv(output_dir / "P1_skill_by_season.csv", index=False)
    precipitation.to_csv(output_dir / "P1_precipitation_metrics.csv", index=False)
    _plot_skill(summary, output_dir / "P1_rmse_skill_by_target.png")
    _plot_tp_by_lead(by_lead, output_dir / "P1_tp_rmse_by_lead.png")
    _plot_seasonal(by_season, output_dir / "P1_seasonal_rmse_skill.png")
    return {
        "rows": len(frame),
        "targets": sorted(frame.target.unique()),
        "issue_start": frame.issue_time.min().isoformat(),
        "issue_end": frame.issue_time.max().isoformat(),
        "valid_start": frame.valid_time.min().isoformat(),
        "valid_end": frame.valid_time.max().isoformat(),
        "methods": list(METHODS),
        "output_dir": str(output_dir),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate raw, MOS and constrained MOS on immutable TIGGE/ERA5 test predictions.")
    parser.add_argument("--predictions", type=Path, default=Path("artifacts/weather/research/test_predictions.parquet"))
    parser.add_argument("--output-dir", type=Path, default=Path("docs/weather/mos_validation"))
    arguments = parser.parse_args()
    print(json.dumps(evaluate(arguments.predictions, arguments.output_dir), sort_keys=True))


if __name__ == "__main__":
    main()

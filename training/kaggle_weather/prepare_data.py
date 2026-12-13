"""Validate/export existing monthly Gold rows without reading frozen test predictions."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

try:  # Supports both ``python prepare_data.py`` and package imports in tests.
    from .features import assign_split, load_config, rain_labels, validate_frame, validate_no_overlap
except ImportError:  # pragma: no cover
    from features import assign_split, load_config, rain_labels, validate_frame, validate_no_overlap


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def source_files(root: Path) -> list[Path]:
    files = sorted(root.glob("year=*/month=*/training_rows.parquet"))
    if not files:
        raise FileNotFoundError(f"No monthly training_rows.parquet below {root}")
    return files


def expected_months(config: dict) -> list[tuple[int, int]]:
    start = pd.Timestamp(config["dataset"]["required_start"]).tz_localize(None)
    end = pd.Timestamp(config["dataset"]["required_end_exclusive"]).tz_localize(None)
    months = pd.date_range(start=start.to_period("M").to_timestamp(), end=(end - pd.Timedelta(days=1)).to_period("M").to_timestamp(), freq="MS")
    return [(int(value.year), int(value.month)) for value in months]


def raw_partition_status(
    months: list[tuple[int, int]],
    present_gold: set[tuple[int, int]],
    raw_tigge_root: Path | None,
    raw_era5_root: Path | None,
) -> list[dict]:
    """Describe missing Gold partitions without treating raw directories as Gold.

    A non-empty source directory is only evidence that a partition may be
    materialised.  It is deliberately not considered evidence of a valid
    TIGGE--ERA5 match: ``materialize_gold.py`` must still validate metadata,
    grid, valid time, six-hour intervals and all fifteen predictors.
    """
    plan: list[dict] = []
    for year, month in months:
        if (year, month) in present_gold:
            continue
        tigge = [] if raw_tigge_root is None else sorted((raw_tigge_root / f"year={year:04d}" / f"month={month:02d}").glob("*.grib*"))
        era5 = [] if raw_era5_root is None else sorted((raw_era5_root / f"year={year:04d}" / f"month={month:02d}").glob("*.grib*"))
        if raw_tigge_root is None or raw_era5_root is None:
            status = "RAW_SOURCE_NOT_INVENTORIED"
        elif not tigge or not era5:
            status = "SOURCE_MISSING"
        elif len(tigge) < 3:
            # A normal month has surface, 850-hPa and 500-hPa TIGGE inputs.
            # Do not call a single file complete simply because it exists.
            status = "SOURCE_AUDIT_REQUIRED"
        else:
            status = "READY_FOR_MATERIALIZATION"
        plan.append(
            {
                "partition": f"{year:04d}-{month:02d}",
                "status": status,
                "raw_tigge_files": len(tigge),
                "raw_era5_files": len(era5),
                "raw_tigge_paths": [str(path) for path in tigge],
                "raw_era5_paths": [str(path) for path in era5],
            }
        )
    return plan


def inventory(
    root: Path,
    config: dict,
    smoke_rows: int,
    raw_tigge_root: Path | None = None,
    raw_era5_root: Path | None = None,
) -> tuple[dict, pd.DataFrame, list[dict]]:
    rows: list[dict] = []
    smoke: list[pd.DataFrame] = []
    split_boundaries: list[pd.DataFrame] = []
    files = source_files(root)
    smoke_remaining = smoke_rows
    for path in files:
        row_count = 0
        target_counts: Counter[str] = Counter()
        split_counts: Counter[str] = Counter()
        run_min: pd.Timestamp | None = None
        run_max: pd.Timestamp | None = None
        for record_batch in pq.ParquetFile(path).iter_batches(batch_size=50_000):
            frame = record_batch.to_pandas()
            validate_frame(frame, config)
            split = assign_split(frame, config)
            row_count += len(frame)
            target_counts.update(frame["target"].astype(str).value_counts().to_dict())
            split_counts.update(split.value_counts().to_dict())
            batch_min = pd.to_datetime(frame["run_time_utc"], utc=True).min()
            batch_max = pd.to_datetime(frame["run_time_utc"], utc=True).max()
            run_min = batch_min if run_min is None else min(run_min, batch_min)
            run_max = batch_max if run_max is None else max(run_max, batch_max)
            split_frame = frame.assign(_split=split)
            for name, group in split_frame.groupby("_split", sort=False):
                if name == "purged_or_outside_window":
                    continue
                indices = {
                    group["run_time_utc"].idxmin(),
                    group["run_time_utc"].idxmax(),
                    group["valid_time_utc"].idxmin(),
                    group["valid_time_utc"].idxmax(),
                }
                split_boundaries.append(group.loc[sorted(indices)])
            if smoke_remaining > 0:
                selected = frame.head(min(smoke_remaining, len(frame))).copy()
                smoke.append(selected)
                smoke_remaining -= len(selected)
        rows.append({
            "relative_path": str(path.relative_to(root)).replace("\\", "/"),
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
            "rows": row_count,
            "run_min": str(run_min),
            "run_max": str(run_max),
            "targets": dict(sorted(target_counts.items())),
            "splits": dict(sorted(split_counts.items())),
        })
    boundary_frame = pd.concat(split_boundaries, ignore_index=True)
    validate_no_overlap(boundary_frame, boundary_frame["_split"], config)
    present = {(int(item["relative_path"].split("/")[0].split("=")[1]), int(item["relative_path"].split("/")[1].split("=")[1])) for item in rows}
    months = expected_months(config)
    missing = [f"{year:04d}-{month:02d}" for year, month in months if (year, month) not in present]
    missing_plan = raw_partition_status(months, present, raw_tigge_root, raw_era5_root)
    manifest = {
        "schema_version": 1,
        "source_root": str(root),
        "files": rows,
        "total_rows": int(sum(item["rows"] for item in rows)),
        "total_bytes": int(sum(item["bytes"] for item in rows)),
        "required_columns": config["dataset"]["required_columns"],
        "feature_columns": config["dataset"]["feature_columns"],
        "split": config["split"],
        "requested_coverage": {"start": config["dataset"]["required_start"], "end_exclusive": config["dataset"]["required_end_exclusive"]},
        "missing_monthly_partitions": missing,
        "coverage_complete": not missing,
        "rain_threshold_mm_6h": config["dataset"]["occurrence_threshold_mm_6h"],
        "frozen_test_predictions_used": False,
    }
    return manifest, pd.concat(smoke, ignore_index=True).head(smoke_rows), missing_plan


def materialize(root: Path, output: Path, config: dict) -> None:
    """Stream monthly rows into partitioned split files; intended for Kaggle/local export."""
    for path in source_files(root):
        frame = pd.read_parquet(path)
        validate_frame(frame, config)
        frame["split"] = assign_split(frame, config)
        for split, group in frame.groupby("split", sort=True):
            if split == "purged_or_outside_window":
                continue
            target = output / "splits" / str(split) / path.parent.parent.name / path.parent.name / path.name
            target.parent.mkdir(parents=True, exist_ok=True)
            group.drop(columns="split").to_parquet(target, index=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.yaml"))
    parser.add_argument("--raw-tigge-root", type=Path, help="Optional raw TIGGE root for a source-availability inventory; does not make a partition Gold.")
    parser.add_argument("--raw-era5-root", type=Path, help="Optional raw ERA5 root for a source-availability inventory; does not make a partition Gold.")
    parser.add_argument("--smoke-rows", type=int, default=2000)
    parser.add_argument("--materialize", action="store_true", help="Write split Parquet files; otherwise inventory and smoke sample only.")
    parser.add_argument("--require-complete", action="store_true", help="Fail unless every requested 2018-01..2026-06 monthly Gold partition exists.")
    parser.add_argument("--allow-missing-month", action="append", default=[], help="Explicit YYYY-MM source gap allowed for this run; any other missing month still fails.")
    args = parser.parse_args()
    config = load_config(args.config)
    args.output_root.mkdir(parents=True, exist_ok=True)
    manifest, smoke, missing_plan = inventory(
        args.input_root,
        config,
        args.smoke_rows,
        args.raw_tigge_root,
        args.raw_era5_root,
    )
    smoke = smoke.copy()
    threshold = float(config["dataset"]["occurrence_threshold_mm_6h"])
    rain = rain_labels(smoke, threshold)
    allowed_missing = set(args.allow_missing_month)
    unexpected_missing = sorted(set(manifest["missing_monthly_partitions"]) - allowed_missing)
    manifest["allowed_missing_monthly_partitions"] = sorted(set(manifest["missing_monthly_partitions"]) & allowed_missing)
    manifest["training_coverage_status"] = (
        "COMPLETE"
        if manifest["coverage_complete"]
        else "USABLE_WITH_KNOWN_SOURCE_GAPS"
        if allowed_missing and not unexpected_missing
        else "BLOCKED_UNEXPECTED_GAPS"
    )
    manifest["training_ready"] = manifest["training_coverage_status"] in {"COMPLETE", "USABLE_WITH_KNOWN_SOURCE_GAPS"}
    smoke.to_parquet(args.output_root / "smoke_training_rows.parquet", index=False)
    rain.to_parquet(args.output_root / "smoke_rain_rows.parquet", index=False)
    (args.output_root / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (args.output_root / "missing_partition_plan.json").write_text(
        json.dumps(
            {
                "status": (
                    "READY"
                    if manifest["coverage_complete"]
                    else "READY_WITH_KNOWN_SOURCE_GAPS"
                    if allowed_missing and not unexpected_missing
                    else "BLOCKED_MISSING_GOLD_PARTITIONS"
                ),
                "missing_monthly_partitions": manifest["missing_monthly_partitions"],
                "required_source_per_month": ["TIGGE ECMWF forecast rows", "ERA5 reference rows", "validated TIGGE--ERA5 Gold Parquet"],
                "do_not_substitute": ["ERA5 alone", "Open Data 2026 cohort", "frozen test predictions"],
                "raw_source_inventory": missing_plan,
                "raw_source_caveat": "Raw file counts are only a materialization lead; they are not successful Gold validation.",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    shutil.copy2(args.config, args.output_root / "config.yaml")
    if args.require_complete and manifest["missing_monthly_partitions"]:
        raise RuntimeError(f"Requested training coverage is incomplete: {len(manifest['missing_monthly_partitions'])} monthly Gold partitions missing. See missing_partition_plan.json.")
    if allowed_missing and unexpected_missing:
        raise RuntimeError(f"Unexpected missing Gold partitions: {unexpected_missing}. Allowed source gaps: {sorted(allowed_missing)}.")
    if args.materialize:
        materialize(args.input_root, args.output_root, config)
    print(json.dumps({"rows": manifest["total_rows"], "files": len(manifest["files"]), "coverage_complete": manifest["coverage_complete"], "training_ready": manifest["training_ready"], "coverage_status": manifest["training_coverage_status"], "missing_partitions": len(manifest["missing_monthly_partitions"]), "materialized": args.materialize}))


if __name__ == "__main__":
    main()

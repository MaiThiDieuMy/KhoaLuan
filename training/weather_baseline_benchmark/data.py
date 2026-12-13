"""Inventory, validate and export existing Gold; no acquisition or training."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .features import KEYS, NWP_COLUMNS, REQUIRED, UNITS

DEFAULT_CONFIG = Path(__file__).with_name("config.json")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def load_config(path: Path = DEFAULT_CONFIG) -> dict:
    config = json.loads(path.read_text(encoding="utf-8"))
    if set(config["targets"]) != set(UNITS):
        raise ValueError("Exactly seven required targets must be configured")
    previous = None
    for name in ("train", "validation", "test"):
        start, end = map(pd.Timestamp, config["split"][name])
        if start.tzinfo is None or end.tzinfo is None or start >= end:
            raise ValueError("Invalid UTC split bounds")
        if previous is not None and start < previous + pd.Timedelta(hours=config["split"]["purge_hours"]):
            raise ValueError("Split embargo shorter than configured purge")
        previous = end
    if config["split"]["purge_hours"] < 360:
        raise ValueError("360-hour embargo is required")
    return config


def split_labels(frame: pd.DataFrame, config: dict) -> pd.Series:
    issue = pd.to_datetime(frame.run_time_utc, utc=True)
    labels = pd.Series("excluded", index=frame.index)
    for name in ("train", "validation", "test"):
        start, end = map(pd.Timestamp, config["split"][name])
        labels.loc[issue.ge(start) & issue.lt(end)] = name
    return labels


def validate_frame(frame: pd.DataFrame, config: dict) -> None:
    missing = set(REQUIRED) - set(frame.columns)
    if missing or frame.empty:
        raise ValueError(f"Missing columns or empty input: {sorted(missing)}")
    if frame[REQUIRED].isna().any().any():
        raise ValueError("Missing values in required Gold columns")
    if set(frame.target.astype(str)) - set(config["targets"]):
        raise ValueError("Unknown target")
    numeric = ["lead_time_hours", "latitude", "longitude", "tigge_value", "era5_value", "target_error", *NWP_COLUMNS]
    if not np.isfinite(frame[numeric].to_numpy(dtype=float)).all():
        raise ValueError("Nonfinite Gold values")
    lead = frame.lead_time_hours.to_numpy(dtype=float)
    if not ((lead >= 6) & (lead <= 360) & (lead % 6 == 0)).all():
        raise ValueError("Gold requires six-hour leads 6..360")
    issue, valid = (pd.to_datetime(frame[column], utc=True) for column in ("run_time_utc", "valid_time_utc"))
    if not valid.eq(issue + pd.to_timedelta(lead, unit="h")).all():
        raise ValueError("Invalid issue/valid-time alignment")
    for target, part in frame.groupby("target", observed=True):
        expected = "accumulated_6h" if target in {"tp", "ssr", "str"} else "instantaneous"
        accepted = {expected}
        if not set(part.field_kind.astype(str)) <= accepted:
            raise ValueError(f"Unexpected field_kind for {target}: {part.field_kind.unique()}")
        if not np.allclose(part.tigge_value, part[f"feature_{target}"], rtol=2e-6, atol=1e-3):
            raise ValueError("RAW target does not match its forecast predictor")
    reference, raw = frame.era5_value.to_numpy(float), frame.tigge_value.to_numpy(float)
    tolerance = np.maximum(1e-3, 2 * np.finfo(np.float32).eps * (np.abs(reference) + np.abs(raw)))
    if (np.abs(frame.target_error.to_numpy(float) - (reference - raw)) > tolerance).any():
        raise ValueError("target_error is not ERA5 minus ECMWF")
    if frame.duplicated(KEYS).any():
        raise ValueError("Duplicate forecast identity")


def gold_files(root: Path) -> list[Path]:
    paths = sorted(root.glob("year=*/month=*/training_rows.parquet"))
    if not paths:
        raise FileNotFoundError(f"No monthly Gold below {root}")
    return paths


def inventory(root: Path, output: Path, config: dict, v14_spec: Path | None = None) -> dict:
    """Scan every retained partition, including excluded years, before fitting."""
    output.mkdir(parents=True, exist_ok=True)
    if v14_spec is None and Path(__file__).with_name("v14_reference.json").is_file():
        v14_spec = Path(__file__).with_name("v14_reference.json")
    aggregates, partitions, missing_columns = {}, [], {}
    paths = gold_files(root)
    for index, path in enumerate(paths):
        frame = pq.ParquetFile(path).read().to_pandas()
        missing_columns[str(path.relative_to(root))] = {column: int(count) for column, count in frame.isna().sum().items() if count}
        validate_frame(frame, config)
        issue = pd.to_datetime(frame.run_time_utc, utc=True)
        partition_month = path.parent.name.split("=")[1]
        partition_year = path.parent.parent.name.split("=")[1]
        if not (issue.dt.year.eq(int(partition_year)) & issue.dt.month.eq(int(partition_month))).all():
            raise ValueError("Partition does not match issue month; potential duplicate across files")
        frame = frame.assign(_split=split_labels(frame, config))
        partitions.append({"relative_path": path.relative_to(root).as_posix(), "rows": len(frame),
                           "bytes": path.stat().st_size, "sha256": sha256(path)})
        for (target, split), group in frame.groupby(["target", "_split"], observed=True):
            key = (str(target), split)
            agg = aggregates.setdefault(key, {"rows": 0, "issues": set(), "grids": set(), "leads": set(),
                                              "issue_min": None, "issue_max": None, "valid_min": None, "valid_max": None,
                                              "identity_hashes": []})
            agg["rows"] += len(group)
            agg["issues"].update(pd.to_datetime(group.run_time_utc, utc=True).unique())
            agg["grids"].update(map(tuple, group[["latitude", "longitude"]].drop_duplicates().to_numpy()))
            agg["leads"].update(group.lead_time_hours.unique())
            identity = pd.util.hash_pandas_object(group[KEYS[:-1]], index=False).sort_values().to_numpy(np.uint64)
            agg["identity_hashes"].append(hashlib.sha256(identity.tobytes()).hexdigest())
            for kind, column in (("issue", "run_time_utc"), ("valid", "valid_time_utc")):
                stamps = pd.to_datetime(group[column], utc=True)
                for suffix, fun in (("min", min), ("max", max)):
                    field = f"{kind}_{suffix}"
                    value = stamps.min() if suffix == "min" else stamps.max()
                    agg[field] = value if agg[field] is None else fun(agg[field], value)
        print(f"inventory {index + 1}/{len(paths)} {path.parent.parent.name}/{path.parent.name}", flush=True)
    # Identical target identities are required, not just equal total row counts.
    for split in ("train", "validation", "test"):
        signatures = []
        for target in config["targets"]:
            agg = aggregates.get((target, split))
            if agg is None:
                raise ValueError(f"Missing {target}/{split}")
            expected = len(agg["issues"]) * len(agg["grids"]) * 60
            if agg["leads"] != set(range(6, 361, 6)):
                raise ValueError(f"Missing lead bin for {target}/{split}")
            # Gold has some filtered-out cells; retain and disclose the holes.
            # Do not fill missing forecast/reference pairs with zero.
            signatures.append((agg["issues"], agg["grids"], agg["rows"], agg["identity_hashes"]))
        if any(signature != signatures[0] for signature in signatures[1:]):
            raise ValueError("Targets have different forecast cohorts")
    for left, right in (("train", "validation"), ("validation", "test")):
        if max(aggregates[(t, left)]["valid_max"] for t in config["targets"]) >= min(aggregates[(t, right)]["valid_min"] for t in config["targets"]):
            raise ValueError("Split valid times overlap")
    present = {p.parent.parent.name.split("=")[1] + "-" + p.parent.name.split("=")[1] for p in paths}
    requested = pd.period_range(pd.Timestamp(config["split"]["train"][0]).tz_localize(None), pd.Timestamp(config["split"]["test"][1]).tz_localize(None) - pd.Timedelta(days=1), freq="M")
    gaps = sorted({str(month) for month in requested} - present)
    if set(gaps) != set(config["known_missing_months"]):
        raise ValueError(f"Source gaps changed: {gaps}; audit before changing config")
    cohort = fingerprint({"files": partitions, "split": config["split"], "targets": config["targets"]})
    rows = []
    for (target, split), agg in sorted(aggregates.items()):
        rows.append({"target": target, "split": split, "rows": agg["rows"], "issues": len(agg["issues"]),
                     "grids": len(agg["grids"]), "lead_count": len(agg["leads"]),
                     "absent_grid_lead_pairs": len(agg["issues"]) * len(agg["grids"]) * 60 - agg["rows"],
                     **{key: str(agg[key]) for key in ("issue_min", "issue_max", "valid_min", "valid_max")},
                     "missing_required_values": 0, "unit": UNITS[target], "cohort_sha256": cohort})
    pd.DataFrame(rows).to_csv(output / "dataset_inventory.csv", index=False)
    pd.DataFrame(partitions).to_csv(output / "partition_inventory.csv", index=False)
    v14 = {"included": False, "reason": "V14 spec not supplied; no compatible predictions assumed"}
    if v14_spec:
        spec = json.loads(v14_spec.read_text(encoding="utf-8"))
        overlaps = pd.Timestamp(spec["split"]["train_end_exclusive"]) > pd.Timestamp(config["split"]["test"][0])
        v14 = {"included": False, "spec_path": str(v14_spec), "spec_sha256": sha256(v14_spec),
               "original_spec_sha256": spec.get("original_spec_sha256", sha256(v14_spec)),
               "candidate_version": spec.get("candidate_version"), "split": spec["split"],
               "reason": "V14 trained through 2023: overlaps historical test; excluded from causal algorithm comparison" if overlaps else "Cohort and feature compatibility require separate audit; not auto-included"}
    manifest = {"schema_version": 1, "created_utc": now(), "status": "NEEDS_USER_KAGGLE_RUN",
                "source": "existing historical TIGGE ecmf/cf paired with ERA5, not operational Open Data or station observations",
                "source_root": str(root.resolve()), "source_files": partitions, "total_retained_rows": sum(p["rows"] for p in partitions),
                "cohort_sha256": cohort, "split": config["split"], "test_status": config["test_status"],
                "known_missing_months": gaps, "missing_values_by_partition": missing_columns,
                "units": UNITS, "v14_assessment": v14,
                "legacy_metadata_note": "Old dataset_manifest/training_summary describe 67 partitions; current files are authoritative."}
    write_json(output / "dataset_manifest.json", manifest)
    return manifest


def read_target(root: Path, target: str, split: str, config: dict, cap: int = 0, complete_issues: bool = False) -> pd.DataFrame:
    """Read only requested split; cap after choosing whole issues for smoke."""
    start, end = map(pd.Timestamp, config["split"][split])
    pieces, selected_files = [], []
    for path in gold_files(root):
        month = pd.Timestamp(f"{path.parent.parent.name.split('=')[1]}-{path.parent.name.split('=')[1]}-01", tz="UTC")
        if month >= end or month + pd.offsets.MonthBegin(1) <= start:
            continue
        selected_files.append(path)
    chosen_issues = None
    if cap and complete_issues:
        # Read just timestamps first: smoke must not materialize all predictors.
        stamps = pd.concat([pq.ParquetFile(p).read(columns=["run_time_utc"]).to_pandas().run_time_utc for p in selected_files], ignore_index=True)
        stamps = pd.to_datetime(stamps, utc=True)
        stamps = stamps.loc[stamps.ge(start) & stamps.lt(end)].drop_duplicates().sort_values().reset_index(drop=True)
        if stamps.empty:
            raise ValueError(f"No smoke issues for {split}")
        nissues = max(1, cap // 1080)  # audited study grid: 18 cells x 60 leads
        positions = np.linspace(0, len(stamps) - 1, min(nissues, len(stamps)), dtype=int)
        chosen_issues = [stamp.to_pydatetime() for stamp in stamps.iloc[positions]]
    for path in selected_files:
        filters = [("target", "==", target)]
        if chosen_issues is not None:
            filters.append(("run_time_utc", "in", chosen_issues))
        frame = pd.read_parquet(path, filters=filters)
        frame = frame.loc[split_labels(frame, config).eq(split)].copy()
        if not frame.empty:
            pieces.append(frame)
    if not pieces:
        raise ValueError(f"No rows for {target}/{split}")
    frame = pd.concat(pieces, ignore_index=True).sort_values(KEYS).reset_index(drop=True)
    validate_frame(frame, config)
    if cap and len(frame) > cap:
        if complete_issues:
            issues = frame.run_time_utc.drop_duplicates().sort_values()
            # Each Gold issue has 1080 rows/target. Keep at least one whole issue.
            per_issue = frame.groupby("run_time_utc").size().max()
            nissues = max(1, cap // int(per_issue))
            positions = np.linspace(0, len(issues) - 1, min(nissues, len(issues)), dtype=int)
            frame = frame.loc[frame.run_time_utc.isin(issues.iloc[positions])]
        else:
            score = pd.util.hash_pandas_object(frame[KEYS], index=False).to_numpy(np.uint64) ^ np.uint64(config["seed"])
            chosen = np.argpartition(score, cap - 1)[:cap]
            frame = frame.iloc[np.sort(chosen)]
    return frame.reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--v14-spec", type=Path)
    parser.add_argument("--export", type=Path, help="Copy only benchmark years after successful audit")
    args = parser.parse_args()
    manifest = inventory(args.gold_root, args.output, load_config(args.config), args.v14_spec)
    if args.export:
        import shutil
        for item in manifest["source_files"]:
            if int(item["relative_path"][5:9]) <= 2023:
                source, destination = args.gold_root / item["relative_path"], args.export / item["relative_path"]
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
                if sha256(destination) != item["sha256"]:
                    raise ValueError("Export checksum mismatch")
    print(json.dumps({"status": manifest["status"], "rows": manifest["total_retained_rows"], "cohort": manifest["cohort_sha256"]}))


if __name__ == "__main__":
    main()

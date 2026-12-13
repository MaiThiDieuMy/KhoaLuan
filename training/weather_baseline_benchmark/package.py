"""Package executable Kaggle code; seal and verify result artifacts without unpickling."""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from .data import sha256, write_json

REQUIRED_RESULTS = ["dataset_inventory.csv", "experiment_manifest.json", "metrics_by_target.csv",
                    "metrics_by_target_and_lead.csv", "precipitation_events.csv", "predictions_test.parquet",
                    "baseline_comparison.png", "lead_time_comparison.png", "precipitation_events.png",
                    "experiment_summary.md", "locked_selection.json", "paired_uncertainty.csv", "et0_metrics.csv"]
EXCLUDED = {"checksums.json", "experiment_artifacts.zip", "experiment_artifacts.zip.sha256"}


def seal(root: Path) -> None:
    manifest = json.loads((root / "experiment_manifest.json").read_text(encoding="utf-8"))
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.name not in EXCLUDED | {"artifact_catalog.csv"})
    pd.DataFrame([{"artifact": p.relative_to(root).as_posix(), "sha256": sha256(p), "bytes": p.stat().st_size,
                   "created_utc": manifest["created_utc"], "source": manifest["source"],
                   "cohort_sha256": manifest["cohort_sha256"], "seed": manifest["seed"],
                   "profile": manifest["profile"], "methods": json.dumps(manifest["methods"]),
                   "parameters": json.dumps(manifest.get("selected_parameters", {}), sort_keys=True),
                   "rows_by_target": json.dumps(manifest.get("rows_by_target", {}), sort_keys=True),
                   "library_versions": json.dumps(manifest["environment"]["packages"], sort_keys=True)} for p in files]).to_csv(root / "artifact_catalog.csv", index=False)
    files.append(root / "artifact_catalog.csv")
    checksums = {p.relative_to(root).as_posix(): sha256(p) for p in files}
    write_json(root / "checksums.json", checksums)
    archive = root / "experiment_artifacts.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in [*files, root / "checksums.json"]:
            bundle.write(path, path.relative_to(root).as_posix())
    archive.with_suffix(".zip.sha256").write_text(sha256(archive) + "  " + archive.name + "\n", encoding="ascii")


def verify(root: Path) -> dict:
    checksums = json.loads((root / "checksums.json").read_text(encoding="utf-8"))
    resolved = root.resolve()
    for relative, expected in checksums.items():
        path = (root / relative).resolve()
        if resolved not in path.parents or not path.is_file() or sha256(path) != expected:
            raise ValueError(f"Artifact missing/unsafe/checksum mismatch: {relative}")
    files = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p.name not in EXCLUDED}
    if files != set(checksums):
        raise ValueError("Unsealed artifact files detected")
    manifest = json.loads((root / "experiment_manifest.json").read_text(encoding="utf-8"))
    selection = json.loads((root / "locked_selection.json").read_text(encoding="utf-8"))
    # Local code/version changes do not invalidate a downloaded run's provenance;
    # inspect the stored lock hash independently, without loading any model.
    from .data import fingerprint
    if fingerprint({k: v for k, v in selection.items() if k != "selection_sha256"}) != selection["selection_sha256"]:
        raise ValueError("Invalid locked selection fingerprint")
    if manifest.get("selection_sha256") != selection["selection_sha256"]:
        raise ValueError("Manifest/selection disagree")
    if manifest["profile"] == "pilot":
        if manifest["scientific_metrics_permitted"] or manifest.get("test_opened") is not False:
            raise ValueError("Pilot has invalid test claim")
        return {"status": "VERIFIED_PILOT_NEEDS_FULL", "sealed_files": len(checksums)}
    missing = set(REQUIRED_RESULTS) - set(checksums)
    if missing:
        raise ValueError(f"Required results missing: {sorted(missing)}")
    full = manifest["profile"] == "full"
    if manifest["scientific_metrics_permitted"] != full or (full and (not manifest["environment"]["kaggle"] or selection["profile"] != "pilot")):
        raise ValueError("Scientific-use claim inconsistent with execution evidence")
    if "HISTORICAL" not in manifest["test_status"] or "NOT_BLIND" not in manifest["test_status"]:
        raise ValueError("Previously seen test must be disclosed")
    from .evaluate import METHODS, continuous, events, validate_predictions
    predictions = pd.read_parquet(root / "predictions_test.parquet")
    validate_predictions(predictions, manifest)
    metrics = pd.read_csv(root / "metrics_by_target.csv")
    lead_metrics = pd.read_csv(root / "metrics_by_target_and_lead.csv")
    event_metrics = pd.read_csv(root / "precipitation_events.csv")
    if len(metrics) != 28 or metrics.duplicated(["target", "method"]).any():
        raise ValueError("Must have seven targets times four methods")
    if len(event_metrics) != 16 or event_metrics.duplicated(["method", "threshold_mm_6h"]).any():
        raise ValueError("Must have four event thresholds times four methods")
    for (target, method), group in metrics.groupby(["target", "method"]):
        part = predictions.loc[predictions.target.eq(target)]
        actual = continuous(part.era5_value, part[method])
        row = group.iloc[0]
        for metric, value in actual.items():
            if not np.isclose(row[metric], value, rtol=1e-9, atol=1e-10):
                raise ValueError(f"Metric inconsistent with predictions: {target}/{method}/{metric}")
        by_lead = lead_metrics.loc[lead_metrics.target.eq(target) & lead_metrics.method.eq(method)]
        if len(by_lead) != part.lead_time_hours.nunique() or by_lead.n.sum() != len(part):
            raise ValueError("Lead counts inconsistent")
    rain = predictions.loc[predictions.target.eq("tp")]
    for row in event_metrics.itertuples():
        actual = events(rain.era5_value, rain[row.method], row.threshold_mm_6h)
        for metric, value in actual.items():
            if not np.isclose(getattr(row, metric), value, equal_nan=True):
                raise ValueError("Precipitation metrics inconsistent")
    for target in manifest["config"]["targets"]:
        for method in METHODS[1:]:
            if f"models/{target}_{method}.joblib" not in checksums:
                raise ValueError("Fitted model export missing")
    archive = root / "experiment_artifacts.zip"
    if archive.exists():
        if archive.with_suffix(".zip.sha256").read_text().split()[0] != sha256(archive):
            raise ValueError("ZIP checksum mismatch")
        with zipfile.ZipFile(archive) as bundle:
            if bundle.testzip() is not None or set(bundle.namelist()) != {*checksums, "checksums.json"}:
                raise ValueError("ZIP members/CRC mismatch")
    result = {"status": "VERIFIED_HISTORICAL_FULL_NOT_BLIND" if full else "VERIFIED_SMOKE_NEEDS_USER_KAGGLE_RUN",
              "sealed_files": len(checksums), "prediction_rows": len(predictions), "scientific_metrics_permitted": full}
    print(json.dumps(result), flush=True)
    return result


def build(destination: Path) -> None:
    repo = Path(__file__).resolve().parents[2]
    root = Path(__file__).parent
    files = [p for p in root.iterdir() if p.is_file() and p.suffix in {".py", ".json", ".txt", ".md", ".ipynb"}]
    files += [repo / "pipelines/weather/agro_weather_evaluation.py", repo / "pipelines/weather/skill_evaluation.py"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(files):
            bundle.write(path, path.relative_to(repo).as_posix())
    destination.with_suffix(".zip.sha256").write_text(sha256(destination) + "  " + destination.name + "\n", encoding="ascii")
    print(json.dumps({"archive": str(destination), "sha256": sha256(destination), "files": len(files)}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    builder = sub.add_parser("build")
    builder.add_argument("--output", type=Path, required=True)
    verifier = sub.add_parser("verify")
    verifier.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args()
    build(args.output) if args.command == "build" else verify(args.run_dir)


if __name__ == "__main__":
    main()

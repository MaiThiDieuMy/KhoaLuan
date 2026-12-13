"""Fit RAW/mean-bias/Ridge/HGB in smoke, pilot and locked full stages."""
from __future__ import annotations

import argparse
import gc
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .data import DEFAULT_CONFIG, fingerprint, gold_files, load_config, now, read_target, sha256, write_json
from .features import KEYS, constrain, make_features

METHODS = ("RAW", "BIAS", "RIDGE", "HGB")


def code_hashes() -> dict:
    root = Path(__file__).parent
    paths = [*root.glob("*.py"), root / "config.json", root / "v14_reference.json", root / "requirements.txt"]
    shared = root.parents[1] / "pipelines" / "weather"
    paths += [shared / "agro_weather_evaluation.py", shared / "skill_evaluation.py"]
    return {str(p.relative_to(root.parents[1])).replace("\\", "/"): sha256(p) for p in sorted(paths)}


def environment() -> dict:
    return {"python": platform.python_version(), "platform": platform.platform(),
            "packages": {name: importlib.metadata.version(name) for name in
                         ("numpy", "pandas", "pyarrow", "scikit-learn", "scipy", "joblib", "matplotlib", "threadpoolctl")},
            "kaggle": on_kaggle()}


def on_kaggle() -> bool:
    return bool(os.environ.get("KAGGLE_KERNEL_RUN_TYPE")) and Path("/kaggle/input").is_dir() and Path("/kaggle/working").is_dir()


def check_pinned_environment() -> None:
    for line in Path(__file__).with_name("requirements.txt").read_text().splitlines():
        if "==" in line and not line.startswith("#"):
            name, expected = line.strip().split("==")
            if importlib.metadata.version(name) != expected:
                raise RuntimeError(f"Full requires {name}=={expected}; install benchmark requirements first")


def checked_inventory(root: Path, inventory_dir: Path, config: dict) -> dict:
    manifest = json.loads((inventory_dir / "dataset_manifest.json").read_text(encoding="utf-8"))
    if manifest["split"] != config["split"] or manifest["test_status"] != config["test_status"]:
        raise ValueError("Inventory split/status mismatch")
    actual = []
    for path in gold_files(root):
        actual.append({"relative_path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size, "sha256": sha256(path)})
    expected = [{k: item[k] for k in ("relative_path", "bytes", "sha256")} for item in manifest["source_files"]]
    if actual != expected:
        raise ValueError("Gold files changed after inventory; re-audit")
    return manifest


def fit_model(method: str, params: dict, frame: pd.DataFrame, seed: int) -> dict:
    error = frame.era5_value.to_numpy(float) - frame.tigge_value.to_numpy(float)
    if method == "BIAS":
        return {"method": method, "params": params, "global": float(error.mean()),
                "by_lead": pd.Series(error).groupby(frame.lead_time_hours.reset_index(drop=True)).mean().to_dict()}
    x = make_features(frame)
    # Normalization uses train residuals only, including for radiation targets.
    scale = float(np.std(error)) or 1.0
    estimator = make_pipeline(StandardScaler(), Ridge(alpha=params["alpha"], solver="svd")) if method == "RIDGE" else HistGradientBoostingRegressor(random_state=seed, **params)
    estimator.fit(x, error / scale)
    return {"method": method, "params": params, "model": estimator, "target_scale_train_only": scale,
            "feature_columns": list(x.columns), "training_rows": len(frame)}


def predict(model: dict, frame: pd.DataFrame, target: str) -> np.ndarray:
    if model["method"] == "BIAS":
        correction = frame.lead_time_hours.map(model["by_lead"]).fillna(model["global"]).to_numpy(float) if model["params"]["group"] == "lead" else model["global"]
    else:
        x = make_features(frame)
        if list(x.columns) != model["feature_columns"]:
            raise ValueError("Feature schema changed")
        correction = model["model"].predict(x) * model["target_scale_train_only"]
    return constrain(target, frame.tigge_value.to_numpy(float) + correction)


def rmse(reference, prediction) -> float:
    return float(np.sqrt(np.mean(np.square(np.asarray(prediction) - np.asarray(reference)))))


def candidates(config: dict, smoke: bool) -> dict:
    return {"BIAS": [{"group": group} for group in config["bias_candidates"]],
            "RIDGE": [{"alpha": alpha} for alpha in config["ridge_alphas"]],
            "HGB": [{"learning_rate": 0.1, "max_iter": 5, "max_leaf_nodes": 7,
                     "min_samples_leaf": 10, "l2_regularization": 1.0, "early_stopping": False}] if smoke else config["hgb_candidates"]}


def select(root: Path, config: dict, inventory: dict, output: Path, smoke: bool) -> dict:
    selected, rows = {}, []
    cap = config["smoke_max_rows_per_target_split" if smoke else "pilot_max_rows_per_target_split"]
    for target in config["targets"]:
        print(f"{'smoke' if smoke else 'pilot'} select {target}", flush=True)
        train = read_target(root, target, "train", config, cap, complete_issues=smoke)
        validation = read_target(root, target, "validation", config, cap, complete_issues=smoke)
        selected[target] = {}
        for method, options in candidates(config, smoke).items():
            scores = []
            for index, params in enumerate(options):
                model = fit_model(method, params, train, config["seed"])
                score = rmse(validation.era5_value, predict(model, validation, target))
                scores.append((score, index, params))
                rows.append({"target": target, "method": method, "candidate": index,
                             "parameters": json.dumps(params, sort_keys=True), "validation_rmse": score,
                             "train_n": len(train), "validation_n": len(validation)})
                del model
            selected[target][method] = min(scores, key=lambda row: (row[0], row[1]))[2]
        del train, validation
        gc.collect()
    selection = {"schema_version": 1, "created_utc": now(), "profile": "smoke" if smoke else "pilot",
                 "selected": selected, "config_sha256": fingerprint(config), "cohort_sha256": inventory["cohort_sha256"],
                 "code_sha256": code_hashes(), "environment": environment(), "seed": config["seed"],
                 "max_rows_per_target_split": cap, "selection_metric": config["selection_metric"],
                 "test_predictions_read": False, "test_metrics_used": False}
    selection["selection_sha256"] = fingerprint(selection)
    write_json(output / "locked_selection.json", selection)
    pd.DataFrame(rows).to_csv(output / "pilot_validation_metrics.csv", index=False)
    return selection


def validate_selection(selection: dict, config: dict, inventory: dict, full: bool) -> None:
    content = {k: v for k, v in selection.items() if k != "selection_sha256"}
    if fingerprint(content) != selection.get("selection_sha256"):
        raise ValueError("Selection lock was modified")
    if selection["config_sha256"] != fingerprint(config) or selection["cohort_sha256"] != inventory["cohort_sha256"] or selection["code_sha256"] != code_hashes():
        raise ValueError("Pilot code/config/cohort lock mismatch; rerun pilot before full")
    if full and (selection["profile"] != "pilot" or selection["environment"]["packages"] != environment()["packages"]):
        raise ValueError("Full needs real pilot with identical package versions")


def run(args) -> dict:
    config = load_config(args.config)
    if args.profile in {"pilot", "full"} and not on_kaggle():
        raise RuntimeError("Pilot/full training must run on Kaggle; local is smoke only")
    if args.profile in {"pilot", "full"}:
        check_pinned_environment()
    if args.output.exists() and any(args.output.iterdir()):
        raise ValueError("Use an empty output directory to preserve prior runs")
    inventory = checked_inventory(args.gold_root, args.inventory, config)
    args.output.mkdir(parents=True, exist_ok=True)
    for name in ("dataset_inventory.csv", "partition_inventory.csv", "dataset_manifest.json"):
        shutil.copy2(args.inventory / name, args.output / name)
    write_json(args.output / "config.json", config)
    manifest = {"schema_version": 1, "created_utc": now(), "profile": args.profile,
                "status": "RUNNING", "scientific_metrics_permitted": False,
                "source": inventory["source"], "cohort_sha256": inventory["cohort_sha256"],
                "source_files": inventory["source_files"], "split": config["split"], "test_status": config["test_status"],
                "config": config, "code_sha256": code_hashes(), "environment": environment(),
                "seed": config["seed"], "threads": args.threads, "methods": list(METHODS),
                "units": inventory["units"], "v14_assessment": inventory["v14_assessment"],
                "probability_branch": "NOT_IMPLEMENTED: deterministic amount regression; no Brier/calibration claims",
                "constraints": "All corrected methods: tp/ssr >=0; RAW unchanged; no coupled cross-variable constraint",
                "promotion": "NONE; no runtime registration, DB write or active-artifact overwrite"}
    write_json(args.output / "experiment_manifest.json", manifest)
    selection = json.loads(args.selection.read_text(encoding="utf-8")) if args.profile == "full" else select(args.gold_root, config, inventory, args.output, args.profile == "smoke")
    validate_selection(selection, config, inventory, args.profile == "full")
    write_json(args.output / "locked_selection.json", selection)
    if args.profile == "full":
        source_metrics = args.selection.with_name("pilot_validation_metrics.csv")
        shutil.copy2(source_metrics, args.output / source_metrics.name)
    manifest["selection_sha256"] = selection["selection_sha256"]
    manifest["selected_parameters"] = selection["selected"]
    if args.profile == "pilot":
        manifest.update(status="PILOT_LOCKED_NEEDS_FULL", completed_utc=now(), test_opened=False)
        write_json(args.output / "experiment_manifest.json", manifest)
        from .package import seal
        seal(args.output)
        return manifest
    cap = config["smoke_max_rows_per_target_split"] if args.profile == "smoke" else 0
    prediction_parts, counts = [], {}
    model_dir = args.output / "models"
    model_dir.mkdir()
    # Fit all seven targets before opening the historical evaluation split.
    for target in config["targets"]:
        train = read_target(args.gold_root, target, "train", config, cap, complete_issues=bool(cap))
        counts[target] = {"train": len(train)}
        print(f"fit {target} n={len(train)}", flush=True)
        for method in METHODS[1:]:
            model = fit_model(method, selection["selected"][target][method], train, config["seed"])
            joblib.dump(model, model_dir / f"{target}_{method}.joblib", compress=3)
            del model
        del train
        gc.collect()
    manifest["test_opened_utc"] = now()
    write_json(args.output / "experiment_manifest.json", manifest)
    for target in config["targets"]:
        test = read_target(args.gold_root, target, "test", config, cap, complete_issues=bool(cap))
        counts[target]["test"] = len(test)
        predictions = test[[*KEYS, "valid_time_utc", "tigge_value", "era5_value"]].copy()
        predictions["RAW"] = test.tigge_value.to_numpy(float)
        for method in METHODS[1:]:
            # Only the models generated in this run are loaded here.
            model = joblib.load(model_dir / f"{target}_{method}.joblib")
            predictions[method] = predict(model, test, target)
        prediction_parts.append(predictions)
        del test, model
    predictions = pd.concat(prediction_parts, ignore_index=True)
    predictions.to_parquet(args.output / "predictions_test.parquet", index=False)
    manifest.update(status="KAGGLE_FULL_COMPLETED_HISTORICAL_NOT_BLIND" if args.profile == "full" else "SMOKE_PASSED_NEEDS_USER_KAGGLE_RUN",
                    scientific_metrics_permitted=args.profile == "full", rows_by_target=counts,
                    evaluation_cohort_sha256=hashlib.sha256(pd.util.hash_pandas_object(predictions[KEYS], index=False).to_numpy(np.uint64).tobytes()).hexdigest(),
                    completed_utc=now())
    write_json(args.output / "experiment_manifest.json", manifest)
    from .evaluate import evaluate
    from .package import seal, verify
    evaluate(args.output)
    seal(args.output)
    verify(args.output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("smoke", "pilot", "full"), required=True)
    parser.add_argument("--gold-root", type=Path, required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--selection", type=Path)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    if args.threads < 1 or (args.profile == "full" and args.selection is None):
        parser.error("Positive threads and --selection for full are required")
    os.environ.setdefault("LOKY_MAX_CPU_COUNT", str(args.threads))
    with threadpool_limits(limits=args.threads):
        result = run(args)
    print(json.dumps({"status": result["status"], "profile": result["profile"]}))


if __name__ == "__main__":
    main()

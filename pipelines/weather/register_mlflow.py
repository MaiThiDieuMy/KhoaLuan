"""Register the supplied, already-trained weather correction model in MLflow.

This command logs only files that actually exist in artifacts/weather. It does
not train, refit, or manufacture an experiment history.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from app.core.config import get_settings
from pipelines.weather.contracts import weather_contract
from pipelines.weather.model_release import validate_weather_model_release


DEFAULT_REGISTERED_MODEL = "agro-weather-weather-correction"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def register_model_version(mlflow, *, run_id: str, artifact_root: Path, model_version: str,
                           registered_model_name: str, spec: dict, checksums_hash: str) -> dict[str, object]:
    """Create or reuse one MLflow Model Registry version for this release.

    A tag-based identity makes the command safe to resume after a network
    interruption; it never creates another version for the same run/release.
    """
    from mlflow.tracking import MlflowClient

    client = MlflowClient()
    try:
        client.get_registered_model(registered_model_name)
    except Exception:
        client.create_registered_model(registered_model_name, description="Agro weather correction releases")
    versions = client.search_model_versions(f"name='{registered_model_name}'")
    for existing in versions:
        tags = dict(getattr(existing, "tags", {}) or {})
        if tags.get("release_version") == model_version and tags.get("checksum_manifest_sha256") == checksums_hash:
            return {"name": registered_model_name, "version": str(existing.version), "reused": True}
    created = client.create_model_version(
        name=registered_model_name,
        source=f"runs:/{run_id}/weather/weather_correction.joblib",
        run_id=run_id,
        tags={
            "release_version": model_version,
            "checksum_manifest_sha256": checksums_hash,
            "sklearn_version": str(spec.get("sklearn_version", "")),
            "targets": ",".join(spec.get("targets", [])),
            "lead_hours": f"{spec.get('min_lead_hours')}..{spec.get('max_lead_hours')}",
            "training_split": json.dumps(spec.get("split", {}), ensure_ascii=False),
            "promotion_policy": "manual_operator_only",
        },
    )
    return {"name": registered_model_name, "version": str(created.version), "reused": False}


def main() -> None:
    parser = argparse.ArgumentParser(description="Import the supplied trained weather model into MLflow.")
    parser.add_argument("--experiment", default="weather-correction-imported")
    parser.add_argument("--run-name", default="imported-trained-model")
    parser.add_argument("--registered-model", default=DEFAULT_REGISTERED_MODEL)
    arguments = parser.parse_args()
    import mlflow

    settings = get_settings()
    validate_weather_model_release(settings, weather_contract(str(settings.weather_contract_path)))
    root = settings.weather_artifact_dir
    required = ["weather_correction.joblib", "model_spec.json", "inference.py", "requirements-inference.txt"]
    missing = [name for name in required if not (root / name).is_file()]
    if missing:
        raise FileNotFoundError(f"Cannot import model; required artifact files are missing: {missing}")
    spec = json.loads((root / "model_spec.json").read_text(encoding="utf-8"))
    mlflow.set_experiment(arguments.experiment)
    with mlflow.start_run(run_name=arguments.run_name) as run:
        mlflow.set_tags(
            {
                "provenance": "imported_pretrained_model",
                "training_action": "not_run_here",
                "model_version": settings.weather_model_version,
                "sklearn_version": str(spec["sklearn_version"]),
                "training_split": json.dumps(spec["split"], ensure_ascii=False),
            }
        )
        mlflow.log_params({"targets": ",".join(spec["targets"]), "min_lead_hours": spec["min_lead_hours"], "max_lead_hours": spec["max_lead_hours"]})
        for name in [
            "weather_correction.joblib", "model_spec.json", "inference.py", "inference_example.json",
            "requirements-inference.txt", "environment.json", "experiment_report.md", "dataset_manifest.json", "checksums.json",
        ]:
            path = root / name
            if path.is_file():
                mlflow.log_artifact(str(path), artifact_path="weather")
        for directory in [root / "metrics" / "tables", root / "metrics" / "figures"]:
            if directory.is_dir():
                mlflow.log_artifacts(str(directory), artifact_path=f"weather/{directory.parent.name}/{directory.name}")
        checksums_hash = _sha256(root / "checksums.json") if (root / "checksums.json").is_file() else ""
        registry = register_model_version(
            mlflow,
            run_id=run.info.run_id,
            artifact_root=root,
            model_version=settings.weather_model_version,
            registered_model_name=arguments.registered_model,
            spec=spec,
            checksums_hash=checksums_hash,
        )
        print(json.dumps({"mlflow_run_id": run.info.run_id, "artifact_root": str(root), "registered_model": registry}))


if __name__ == "__main__":
    main()

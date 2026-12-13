"""Explicit weather model release operations.

The runtime intentionally consumes the verified local artifact directory. This
CLI adds an auditable MLflow registry record and an operator-controlled
promotion/rollback ledger without silently changing the running model.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import get_settings
from pipelines.weather.contracts import weather_contract
from pipelines.weather.model_release import _release_root, validate_weather_model_release
from pipelines.weather.candidate_inference import RUNTIME_FILES, verify_candidate_runtime


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def verify_release(artifact_dir: Path | None = None) -> dict[str, object]:
    settings = get_settings()
    if artifact_dir is not None:
        original = settings.weather_artifact_dir
        settings.weather_artifact_dir = artifact_dir
    try:
        corrector = validate_weather_model_release(settings, weather_contract(str(settings.weather_contract_path)))
        release = json.loads(Path(settings.weather_model_release_path).read_text(encoding="utf-8"))
        root = _release_root(settings, release)
        candidate = str(release.get("release_type", "")).startswith("seven_target_candidate_")
        spec_name = "candidate_spec.json" if candidate else "model_spec.json"
        spec = json.loads((root / spec_name).read_text(encoding="utf-8"))
        import pandas as pd

        if candidate:
            example = root / "smoke_training_rows.parquet"
            if not example.is_file():
                raise FileNotFoundError(f"Missing inference fixture: {example}")
            prediction = corrector.predict(pd.read_parquet(example))
        else:
            example = root / "inference_example.json"
            if not example.is_file():
                raise FileNotFoundError(f"Missing inference fixture: {example}")
            fixture = json.loads(example.read_text(encoding="utf-8"))
            rows = fixture.get("rows") if isinstance(fixture, dict) else fixture
            if not isinstance(rows, list) or not rows:
                raise ValueError("inference_example.json must contain a non-empty rows array")
            prediction = corrector.predict(pd.DataFrame(rows))
        if prediction.empty or not prediction["corrected_value"].map(float).map(math.isfinite).all():
            raise ValueError("inference fixture produced no finite corrected values")
        return {
            "status": "verified",
            "release_version": settings.weather_model_version,
            "sklearn_version": spec["sklearn_version"],
            "targets": spec["targets"],
            "example": str(example),
            "smoke_rows": int(len(prediction)),
            "release_type": release.get("release_type", "legacy_additive_mos"),
            "activation_mode": release.get("activation_mode", "full"),
        }
    finally:
        if artifact_dir is not None:
            settings.weather_artifact_dir = original


def prepare_release(artifact_dir: Path, staging_root: Path) -> dict[str, object]:
    result = verify_release(artifact_dir)
    version = str(result["release_version"])
    destination = staging_root / version
    staging_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=staging_root) as temporary:
        staged = Path(temporary) / version
        shutil.copytree(artifact_dir, staged)
        manifest = {
            "release_version": version,
            "prepared_at": datetime.now(timezone.utc).isoformat(),
            "files": {path.name: _digest(path) for path in staged.iterdir() if path.is_file()},
        }
        (staged / "release_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        if destination.exists():
            backup = staging_root / f"{version}.previous-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
            os.replace(destination, backup)
        os.replace(staged, destination)
    return {**result, "staged_path": str(destination), "checksum_manifest": str(destination / "release_manifest.json")}


def _candidate_identity(artifact_dir: Path) -> tuple[str, str]:
    spec = json.loads((artifact_dir / "candidate_spec.json").read_text(encoding="utf-8"))
    version = str(spec.get("candidate_version") or "").strip()
    if not version:
        raise ValueError("candidate_spec.json must declare candidate_version.")
    digest = hashlib.sha256()
    for name in sorted(RUNTIME_FILES):
        path = artifact_dir / name
        if not path.is_file():
            raise FileNotFoundError(f"Candidate runtime file is missing: {path}")
        digest.update(name.encode("utf-8"))
        digest.update(_digest(path).encode("ascii"))
    adapter = Path(__file__).with_name("candidate_inference.py")
    digest.update(b"candidate_inference.py")
    digest.update(_digest(adapter).encode("ascii"))
    return f"weather-mos-{version}-{digest.hexdigest()[:12]}", digest.hexdigest()


def prepare_candidate_release(artifact_dir: Path, staging_root: Path) -> dict[str, object]:
    """Create an immutable, non-active runtime package for a verified candidate.

    This is deliberately not a promotion operation.  It signs the full runtime
    contract (including spec and route-selection files), records the current
    production release for rollback planning, and is idempotent for the exact
    same candidate bytes.
    """

    smoke = artifact_dir / "smoke_training_rows.parquet"
    verification = verify_candidate_runtime(artifact_dir, smoke)
    release_id, aggregate_digest = _candidate_identity(artifact_dir)
    destination = staging_root / release_id
    if destination.exists():
        manifest = json.loads((destination / "release_manifest.json").read_text(encoding="utf-8"))
        if manifest.get("aggregate_sha256") != aggregate_digest:
            raise RuntimeError(
                f"Prepared candidate destination already exists with different bytes: {destination}"
            )
        # Re-verify signed files rather than silently trusting an old directory.
        verify_candidate_runtime(destination, destination / "smoke_training_rows.parquet")
        return {
            **verification,
            "release_id": release_id,
            "prepared_path": str(destination),
            "release_manifest": str(destination / "release_manifest.json"),
            "reused": True,
        }

    staging_root.mkdir(parents=True, exist_ok=True)
    active_release_path = Path("configs/weather_model_release.json")
    active_release = json.loads(active_release_path.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(dir=staging_root) as temporary:
        staged = Path(temporary) / release_id
        staged.mkdir()
        for name in RUNTIME_FILES:
            shutil.copy2(artifact_dir / name, staged / name)
        shutil.copy2(smoke, staged / smoke.name)
        shutil.copy2(Path(__file__).with_name("candidate_inference.py"), staged / "candidate_inference.py")
        signed_names = [*RUNTIME_FILES, smoke.name, "candidate_inference.py"]
        manifest = {
            "schema_version": 1,
            "release_id": release_id,
            "candidate_version": verification["candidate_version"],
            "candidate_schema_version": verification["schema_version"],
            "artifact_type": "seven_target_weather_mos_candidate",
            "activation_status": "CANDIDATE_NOT_PROMOTED",
            "prepared_at": datetime.now(timezone.utc).isoformat(),
            "aggregate_sha256": aggregate_digest,
            "files": {name: _digest(staged / name) for name in signed_names},
            "runtime": {
                "python_package": "pipelines.weather.candidate_inference",
                "sklearn_version": verification["sklearn_version"],
                "targets": sorted(verification["rows_by_target"]),
                "event_decision_route": verification["event_decision_route"],
            },
            "production_unchanged": {
                "release_manifest": str(active_release_path),
                "model_version": active_release.get("model_version"),
            },
            "rollback": {
                "strategy": "keep_current_production_artifact_and_config_unchanged_until_explicit_promotion",
                "current_model_version": active_release.get("model_version"),
                "automatic_runtime_switch_performed": False,
            },
        }
        (staged / "release_manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(staged, destination)
    verify_candidate_runtime(destination, destination / smoke.name)
    return {
        **verification,
        "release_id": release_id,
        "prepared_path": str(destination),
        "release_manifest": str(destination / "release_manifest.json"),
        "reused": False,
    }


def _read_state(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"active": None, "previous": None, "history": []}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_state(path: Path, state: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(state, handle, indent=2, ensure_ascii=False)
        temporary = Path(handle.name)
    os.replace(temporary, path)


def promote(state_path: Path, release_version: str, registered_model: str | None = None,
            registered_version: str | None = None) -> dict[str, object]:
    state = _read_state(state_path)
    active = state.get("active")
    record = {
        "release_version": release_version,
        "registered_model": registered_model,
        "registered_version": registered_version,
        "promoted_at": datetime.now(timezone.utc).isoformat(),
    }
    state["previous"] = active
    state["active"] = record
    state.setdefault("history", []).append(record)
    _write_state(state_path, state)
    return state


def rollback(state_path: Path) -> dict[str, object]:
    state = _read_state(state_path)
    if not state.get("previous"):
        raise RuntimeError("No previous release is recorded; rollback is unavailable.")
    current = state.get("active")
    state["active"], state["previous"] = state["previous"], current
    state["rolled_back_at"] = datetime.now(timezone.utc).isoformat()
    _write_state(state_path, state)
    return state


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify and operator-promote weather model releases.")
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--artifact-dir", type=Path)
    prepare = sub.add_parser("prepare")
    prepare.add_argument("--artifact-dir", type=Path, required=True)
    prepare.add_argument("--staging-root", type=Path, default=Path(".runtime/model-releases"))
    prepare_candidate = sub.add_parser("prepare-candidate")
    prepare_candidate.add_argument("--artifact-dir", type=Path, required=True)
    prepare_candidate.add_argument(
        "--staging-root", type=Path, default=Path("data/weather/candidate_artifacts/runtime_releases")
    )
    promote_parser = sub.add_parser("promote")
    promote_parser.add_argument("--state-path", type=Path, default=Path(".runtime/model-release-state.json"))
    promote_parser.add_argument("--release-version", required=True)
    promote_parser.add_argument("--registered-model")
    promote_parser.add_argument("--registered-version")
    rollback_parser = sub.add_parser("rollback")
    rollback_parser.add_argument("--state-path", type=Path, default=Path(".runtime/model-release-state.json"))
    status = sub.add_parser("status")
    status.add_argument("--state-path", type=Path, default=Path(".runtime/model-release-state.json"))
    args = parser.parse_args()
    if args.command == "verify":
        output = verify_release(args.artifact_dir)
    elif args.command == "prepare":
        output = prepare_release(args.artifact_dir, args.staging_root)
    elif args.command == "prepare-candidate":
        output = prepare_candidate_release(args.artifact_dir, args.staging_root)
    elif args.command == "promote":
        output = promote(args.state_path, args.release_version, args.registered_model, args.registered_version)
    elif args.command == "rollback":
        output = rollback(args.state_path)
    else:
        output = _read_state(args.state_path)
    print(json.dumps(output, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()

"""Validate the local, trusted weather-model release before a worker loads it.

The model itself remains a local artifact: no model is downloaded, trained, or
silently substituted by this module.  A future release must supply its model
file, spec and checksum manifest and explicitly advance the configured version.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

from artifacts.weather.inference import WeatherCorrector
from pipelines.weather.contracts import expected_target_units, feature_keys


class WeatherModelReleaseError(ValueError):
    """A local model artifact is incomplete or incompatible with the contract."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise WeatherModelReleaseError(f"Missing {label}: {path}") from error
    except json.JSONDecodeError as error:
        raise WeatherModelReleaseError(f"Invalid JSON in {label}: {path}") from error
    if not isinstance(value, dict):
        raise WeatherModelReleaseError(f"{label} must be a JSON object: {path}")
    return value


def _load_signed_candidate_adapter(path: Path, digest: str) -> Any:
    """Load the adapter signed with this release, not a mutable global copy.

    Different verified releases may require different runtime schemas. The
    release manifest remains the trust boundary: tampering with the packaged
    adapter still fails before Python executes it.
    """

    module_name = f"_agro_weather_candidate_{digest[:16]}"
    cached = sys.modules.get(module_name)
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise WeatherModelReleaseError("Unable to load the signed candidate adapter module.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    for name in ("CandidateWeatherCorrector", "BASE_FEATURES", "TARGETS"):
        if not hasattr(module, name):
            raise WeatherModelReleaseError(f"Signed candidate adapter lacks required symbol {name}.")
    return module


def _release_root(settings: Any, release: dict[str, Any]) -> Path:
    artifact_path = release.get("artifact_path")
    if artifact_path:
        path = Path(str(artifact_path))
        if not path.is_absolute():
            # configs/weather_model_release.json is rooted one level below the
            # repository both locally and in the worker image (/app/configs).
            path = Path(settings.weather_model_release_path).resolve().parent.parent / path
        return path
    return Path(settings.weather_artifact_dir)


def validate_weather_model_release(settings: Any, contract: dict[str, Any]) -> Any:
    """Return a corrector only after release, checksum and feature checks pass."""
    release = _read_json(Path(settings.weather_model_release_path), "weather model release manifest")
    root = _release_root(settings, release)
    release_version = str(release.get("model_version") or "")
    if not release_version:
        raise WeatherModelReleaseError("weather model release manifest must declare model_version.")
    if release_version != settings.weather_model_version:
        raise WeatherModelReleaseError(
            "WEATHER_MODEL_VERSION does not match configs/weather_model_release.json "
            f"({settings.weather_model_version!r} != {release_version!r})."
        )
    required = release.get("required_files")
    if not isinstance(required, list) or not all(isinstance(name, str) and name for name in required):
        raise WeatherModelReleaseError("weather model release manifest requires a non-empty required_files list.")
    missing = [name for name in required if not (root / name).is_file()]
    if missing:
        raise WeatherModelReleaseError(f"Model release {release_version} is missing required files: {missing}")

    release_type = str(release.get("release_type") or "legacy_additive_mos")
    if release_type.startswith("seven_target_candidate_"):
        packaged_adapter = root / "candidate_inference.py"
        manifest = _read_json(root / "release_manifest.json", "candidate release manifest")
        signed_adapter = (manifest.get("files") or {}).get("candidate_inference.py")
        if not packaged_adapter.is_file() or not isinstance(signed_adapter, str):
            raise WeatherModelReleaseError("Candidate release does not contain a signed candidate adapter.")
        if _sha256(packaged_adapter) != signed_adapter:
            raise WeatherModelReleaseError(
                "Candidate adapter differs from its signed release manifest."
            )
        if manifest.get("release_id") != release_version:
            raise WeatherModelReleaseError("Candidate release manifest ID differs from WEATHER_MODEL_VERSION.")
        adapter = _load_signed_candidate_adapter(packaged_adapter, signed_adapter)
        candidate_class = adapter.CandidateWeatherCorrector
        base_features = list(adapter.BASE_FEATURES)
        candidate_targets = set(adapter.TARGETS)
        corrector = candidate_class(root)
        candidate_version = str(corrector.spec.get("candidate_version") or "")
        declared_version = release_type.removeprefix("seven_target_candidate_")
        if candidate_version != declared_version:
            raise WeatherModelReleaseError(
                "Candidate release_type/version mismatch: "
                f"release_type={release_type!r}, candidate_version={candidate_version!r}."
            )
        # Signed candidate specs store their derived feature contract rather than
        # the legacy importer's input_columns field. Add a runtime-only
        # compatibility view; do not alter the immutable artifact bytes.
        corrector.spec["input_columns"] = [
            "lead_time_hours", "latitude", "longitude", *base_features,
            "target", "tigge_value",
        ]
        expected_targets = set(expected_target_units(contract))
        if expected_targets != candidate_targets or set(corrector.spec.get("targets", [])) != expected_targets:
            raise WeatherModelReleaseError(
                "Candidate targets differ from the configured weather contract: "
                f"contract={sorted(expected_targets)}, candidate={sorted(corrector.spec.get('targets', []))}"
            )
        lead = contract["forecast"]["lead_time_hours"]
        if lead["start"] != 6 or lead["end"] != 360:
            raise WeatherModelReleaseError(
                "The candidate supports the signed 6..360-hour contract only; "
                f"configured={lead['start']}..{lead['end']}"
            )
        decision_policy = release.get("decision_policy")
        if not isinstance(decision_policy, dict):
            raise WeatherModelReleaseError(
                "Candidate release requires an explicit decision_policy."
            )
        if decision_policy.get("automatic_irrigation_deferral") is not False:
            raise WeatherModelReleaseError(
                "Limited candidate activation must explicitly disable automatic irrigation deferral."
            )
        if decision_policy.get("rain_probabilities_are_advisory_only") is not True:
            raise WeatherModelReleaseError(
                "Limited candidate activation must keep rain probabilities advisory-only."
            )
        event_route = str(corrector.spec.get("event_decision_route") or "")
        if decision_policy.get("rain_event_route") != event_route:
            raise WeatherModelReleaseError(
                "Candidate decision policy must name the signed event route: "
                f"policy={decision_policy.get('rain_event_route')!r}, artifact={event_route!r}."
            )
        return corrector
    if release_type != "legacy_additive_mos":
        raise WeatherModelReleaseError(f"Unsupported weather release_type={release_type!r}.")

    checksums = _read_json(root / "checksums.json", "model checksum manifest")
    unhashed = [name for name in required if name != "checksums.json" and not isinstance(checksums.get(name), str)]
    if unhashed:
        raise WeatherModelReleaseError(f"Model checksum manifest has no digest for required files: {unhashed}")
    mismatches = [
        name for name in required
        if name != "checksums.json" and _sha256(root / name) != checksums[name]
    ]
    if mismatches:
        raise WeatherModelReleaseError(
            "Model release checksum mismatch for " + ", ".join(mismatches) + ". "
            "Do not load this artifact; regenerate checksums after validating the release."
        )

    corrector = WeatherCorrector(root)
    spec = corrector.spec
    expected_features = set(feature_keys(contract).values())
    actual_features = set(spec.get("feature_columns", []))
    if actual_features != expected_features:
        raise WeatherModelReleaseError(
            "Model feature contract differs from the configured weather contract: "
            f"missing={sorted(expected_features - actual_features)}, extra={sorted(actual_features - expected_features)}"
        )
    expected_targets = set(expected_target_units(contract))
    actual_targets = set(spec.get("targets", []))
    if actual_targets != expected_targets:
        raise WeatherModelReleaseError(
            "Model targets differ from the configured weather contract: "
            f"missing={sorted(expected_targets - actual_targets)}, extra={sorted(actual_targets - expected_targets)}"
        )
    lead = contract["forecast"]["lead_time_hours"]
    if spec.get("min_lead_hours") != lead["start"] or spec.get("max_lead_hours") != lead["end"]:
        raise WeatherModelReleaseError(
            "Model lead-time range differs from the weather contract: "
            f"model={spec.get('min_lead_hours')}..{spec.get('max_lead_hours')}, "
            f"contract={lead['start']}..{lead['end']}"
        )
    return corrector

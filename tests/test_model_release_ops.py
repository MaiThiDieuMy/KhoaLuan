from __future__ import annotations

import json
import sys
import types
from types import SimpleNamespace
from pathlib import Path

import pytest

from pipelines.weather.release import promote, rollback
from pipelines.weather.register_mlflow import register_model_version
from pipelines.weather.contracts import weather_contract
from pipelines.weather.model_release import WeatherModelReleaseError, validate_weather_model_release


def test_release_promotion_and_rollback_preserve_previous(tmp_path) -> None:
    state_path = tmp_path / "release-state.json"
    first = promote(state_path, "weather-correction-a", "agro-weather-weather-correction", "1")
    assert first["active"]["release_version"] == "weather-correction-a"
    second = promote(state_path, "weather-correction-b", "agro-weather-weather-correction", "2")
    assert second["previous"]["release_version"] == "weather-correction-a"
    restored = rollback(state_path)
    assert restored["active"]["release_version"] == "weather-correction-a"
    assert json.loads(state_path.read_text(encoding="utf-8"))["previous"]["release_version"] == "weather-correction-b"


def test_rollback_without_previous_is_explicit(tmp_path) -> None:
    with pytest.raises(RuntimeError, match="previous release"):
        rollback(tmp_path / "missing.json")


def test_mlflow_registration_reuses_same_release_and_checksum(monkeypatch, tmp_path) -> None:
    class Version:
        version = "7"
        tags = {"release_version": "r1", "checksum_manifest_sha256": "abc"}

    class Client:
        def get_registered_model(self, name):
            return object()

        def search_model_versions(self, query):
            return [Version()]

        def create_model_version(self, **kwargs):
            raise AssertionError("duplicate registry version")

    tracking = types.ModuleType("mlflow.tracking")
    tracking.MlflowClient = Client
    monkeypatch.setitem(sys.modules, "mlflow.tracking", tracking)
    result = register_model_version(
        object(), run_id="run", artifact_root=tmp_path, model_version="r1",
        registered_model_name="model", spec={"targets": [], "sklearn_version": "1.6.1"}, checksums_hash="abc",
    )
    assert result == {"name": "model", "version": "7", "reused": True}


def test_release_gate_rejects_bad_checksum_before_inference(tmp_path) -> None:
    root = Path(__file__).resolve().parents[1]
    artifact_dir = tmp_path / "weather"
    import shutil
    shutil.copytree(root / "artifacts/weather", artifact_dir)
    (artifact_dir / "inference.py").write_text("tampered", encoding="utf-8")
    release_path = tmp_path / "weather_model_release.json"
    release_path.write_text(json.dumps({
        "model_version": "weather-correction-2026-10-17",
        "release_type": "legacy_additive_mos",
        "required_files": [
            "weather_correction.joblib", "model_spec.json", "inference.py",
            "requirements-inference.txt", "checksums.json",
        ],
    }), encoding="utf-8")
    settings = types.SimpleNamespace(
        weather_artifact_dir=artifact_dir,
        weather_model_release_path=release_path,
        weather_model_version="weather-correction-2026-10-17",
    )
    with pytest.raises(WeatherModelReleaseError, match="checksum mismatch"):
        validate_weather_model_release(settings, weather_contract(str(root / "configs/weather_contract.yaml")))


def test_active_candidate_loads_its_own_signed_adapter() -> None:
    root = Path(__file__).resolve().parents[1]
    import sklearn
    candidate_spec = json.loads((
        root / "data/weather/candidate_artifacts/runtime_releases/weather-mos-v14-c9269f2b7d46/candidate_spec.json"
    ).read_text(encoding="utf-8"))
    if sklearn.__version__ != candidate_spec["sklearn_version"]:
        pytest.skip("active release integration runs in the pinned worker image")
    settings = SimpleNamespace(
        weather_artifact_dir=root / "artifacts/weather",
        weather_model_release_path=root / "configs/weather_model_release.json",
        weather_model_version="weather-mos-v14-c9269f2b7d46",
    )
    corrector = validate_weather_model_release(
        settings, weather_contract(str(root / "configs/weather_contract.yaml"))
    )
    assert type(corrector).__module__.startswith("_agro_weather_candidate_")
    assert corrector.spec["candidate_version"] == "v14"


def test_candidate_release_rejects_tampered_packaged_adapter(tmp_path) -> None:
    root = Path(__file__).resolve().parents[1]
    import shutil
    artifact = tmp_path / "v14"
    shutil.copytree(
        root / "data/weather/candidate_artifacts/runtime_releases/weather-mos-v14-c9269f2b7d46",
        artifact,
    )
    with (artifact / "candidate_inference.py").open("a", encoding="utf-8") as stream:
        stream.write("\n# tampered\n")
    release = json.loads((root / "configs/weather_model_release.json").read_text(encoding="utf-8"))
    release["artifact_path"] = str(artifact)
    release_path = tmp_path / "release.json"
    release_path.write_text(json.dumps(release), encoding="utf-8")
    settings = SimpleNamespace(
        weather_artifact_dir=root / "artifacts/weather",
        weather_model_release_path=release_path,
        weather_model_version=release["model_version"],
    )
    with pytest.raises(WeatherModelReleaseError, match="signed release manifest"):
        validate_weather_model_release(
            settings, weather_contract(str(root / "configs/weather_contract.yaml"))
        )

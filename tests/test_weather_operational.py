from __future__ import annotations

import gzip
import io
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd

from pipelines.weather import operational
from pipelines.weather.operational import SCHEDULER_ADVISORY_LOCK_ID, _scheduler_lease, collect_hourly_snapshots
from app.services.hourly_weather.open_meteo import HOURLY_VARIABLES, OpenMeteoResponse


class MemoryStore:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str | None]] = {}

    def exists(self, path: str) -> bool:
        return path in self.objects

    def put_bytes(self, path: str, content: bytes, content_type: str | None = None) -> None:
        self.objects[path] = (content, content_type)


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[float, float, int]] = []

    def fetch(self, latitude: float, longitude: float, hours: int, timeout_seconds: float) -> OpenMeteoResponse:
        self.calls.append((latitude, longitude, hours))
        hourly = {"time": ["2026-11-08T07:00"]}
        for variable in HOURLY_VARIABLES:
            hourly[variable] = [1]
        payload = {
            "latitude": latitude,
            "longitude": longitude,
            "timezone": "Asia/Ho_Chi_Minh",
            "hourly_units": {variable: "test-unit" for variable in HOURLY_VARIABLES},
            "hourly": hourly,
        }
        return OpenMeteoResponse(payload=payload, request_url=f"https://provider.test/?lat={latitude}&lon={longitude}")


class _ScalarResult:
    def __init__(self, value: bool) -> None:
        self.value = value

    def scalar(self) -> bool:
        return self.value


class _LeaseSession:
    def __init__(self, acquired: bool) -> None:
        self.acquired = acquired
        self.calls: list[tuple[str, int]] = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def execute(self, statement, parameters):
        self.calls.append((str(statement), parameters["lock_id"]))
        return _ScalarResult(self.acquired)


def test_scheduler_lease_is_stable_and_released() -> None:
    session = _LeaseSession(acquired=True)
    with _scheduler_lease(lambda: session) as acquired:
        assert acquired is True
    assert session.calls == [
        ("SELECT pg_try_advisory_lock(:lock_id)", SCHEDULER_ADVISORY_LOCK_ID),
        ("SELECT pg_advisory_unlock(:lock_id)", SCHEDULER_ADVISORY_LOCK_ID),
    ]


def test_scheduler_lease_does_not_unlock_another_owner() -> None:
    session = _LeaseSession(acquired=False)
    with _scheduler_lease(lambda: session) as acquired:
        assert acquired is False
    assert session.calls == [("SELECT pg_try_advisory_lock(:lock_id)", SCHEDULER_ADVISORY_LOCK_ID)]


def _settings() -> SimpleNamespace:
    return SimpleNamespace(
        hourly_weather_snapshot_enabled=True,
        hourly_weather_snapshot_prefix="weather/hourly/open-meteo",
        hourly_weather_provider_url="https://provider.test/",
        hourly_weather_timezone="Asia/Ho_Chi_Minh",
        hourly_weather_max_hours=168,
        hourly_weather_timeout_seconds=2,
        hourly_weather_max_retries=0,
        hourly_weather_retry_seconds=0,
    )


def _contract() -> dict:
    return {
        "study_area": {"bounding_box": [13.5, 108.75, 13.5, 109.0]},
        "grid": {"latitude_degrees": 0.25, "longitude_degrees": 0.25},
        "operational": {"run_hours_utc": [0, 12]},
    }


def test_hourly_snapshot_is_complete_reproducible_and_idempotent() -> None:
    store = MemoryStore()
    client = FakeClient()
    issue = datetime(2026, 11, 8, 0, tzinfo=timezone.utc)
    result = collect_hourly_snapshots(
        issue,
        settings=_settings(),
        contract=_contract(),
        store=store,
        client=client,
        fetched_at=datetime(2026, 11, 8, 1, tzinfo=timezone.utc),
    )
    assert result["status"] == "complete"
    assert result["grid_count_expected"] == result["grid_count_complete"] == 2
    assert len(client.calls) == 2
    manifest_path = "weather/hourly/open-meteo/2026/11/08/0000Z/manifest.json"
    assert manifest_path in store.objects
    latest = json.loads(store.objects["weather/hourly/open-meteo/latest.json"][0])
    assert latest["status"] == "complete"
    assert latest["manifest_path"] == manifest_path
    assert latest["grid_count_complete"] == 2
    assert latest["manifest_sha256"]

    first = "weather/hourly/open-meteo/2026/11/08/0000Z/lat_13p50_lon_108p75"
    raw = json.loads(gzip.decompress(store.objects[f"{first}/raw.json.gz"][0]))
    provenance = json.loads(store.objects[f"{first}/provenance.json"][0])
    canonical = pd.read_parquet(io.BytesIO(store.objects[f"{first}/canonical.parquet"][0]))
    assert raw["hourly"]["time"] == ["2026-11-08T07:00"]
    assert provenance["mos_correction_applied"] is False
    assert provenance["point_count"] == 1
    assert provenance["raw_sha256"]
    assert provenance["canonical_sha256"]
    assert canonical.loc[0, "issue_time"] == "2026-11-08T00:00:00+00:00"
    assert canonical.loc[0, "provider"] == "open_meteo"

    duplicate = collect_hourly_snapshots(
        issue,
        settings=_settings(),
        contract=_contract(),
        store=store,
        client=client,
    )
    assert duplicate["status"] == "duplicate"
    assert len(client.calls) == 2


def test_model_change_reuses_completed_grib_without_download(monkeypatch) -> None:
    selected = datetime(2026, 11, 9, 0, tzinfo=timezone.utc)
    settings = SimpleNamespace(
        weather_contract_path="unused.yaml",
        weather_operational_source="ecmwf_open_data_ifs_control",
        weather_operational_min_ready_minutes=0,
        weather_model_version="weather-mos-v12-test",
        weather_processing_version="forecast-import-v1",
    )
    contract = {
        "operational": {
            "source": "ecmwf_open_data_ifs_control",
            "run_hours_utc": [0, 12],
        }
    }
    prior = SimpleNamespace(
        object_path="weather/open-data/retained/model-input.grib2",
        filename="model-input.grib2",
        content_type="application/x-grib2",
        source="ecmwf_open_data_ifs_control",
        model_version="old-model",
    )

    class Session:
        def __init__(self, responses):
            self.responses = list(responses)
            self.added = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def scalar(self, _statement):
            return self.responses.pop(0)

        def add(self, value):
            value.job_id = "new-job"
            self.added.append(value)

        def commit(self):
            return None

    sessions = iter([Session([None, None]), Session([prior])])

    class Store:
        def exists(self, path):
            return path == prior.object_path

    class Pipeline:
        def run_job(self, _session, job_id):
            assert job_id == "new-job"
            return SimpleNamespace(run_id="v12-run")

    monkeypatch.setattr(operational, "get_settings", lambda: settings)
    monkeypatch.setattr(operational, "weather_contract", lambda _path: contract)
    monkeypatch.setattr(operational, "SessionLocal", lambda: next(sessions))
    monkeypatch.setattr(operational, "ObjectStore", Store)
    monkeypatch.setattr(operational, "ForecastImportPipeline", Pipeline)
    monkeypatch.setattr(
        operational, "download_run",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("must not download")),
    )

    result = operational.run_one(selected)

    assert result == {
        "status": "reprocessed_from_persisted_source",
        "run_id": "v12-run",
        "run_time": "2026-11-09T00:00:00+00:00",
        "object_path": prior.object_path,
    }

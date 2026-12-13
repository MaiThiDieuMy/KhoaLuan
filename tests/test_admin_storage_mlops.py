from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.routes import admin
from app.core.database import Base
from app.models import AdminOperation, Document, ForecastImportJob


def _session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_object_storage_summary_uses_db_references_without_listing_bucket(monkeypatch) -> None:
    session = _session()
    session.add_all([
        ForecastImportJob(
            object_path="weather/open-data/2026-10-25/input.parquet",
            filename="input.parquet",
            source="ecmwf_open_data_ifs_control",
            model_version="weather-correction-test",
            processing_version="forecast-import-v1",
        ),
        Document(
            title="Tài liệu thử",
            object_path="knowledge/source/document.pdf",
            clean_text_path="knowledge/clean/document.txt",
            ingest_text_path="knowledge/clean/document.txt",
            status="ready",
        ),
    ])
    session.commit()

    calls: list[str] = []

    class FakeClient:
        def head_bucket(self, *, Bucket: str) -> None:
            calls.append(Bucket)

        def list_objects_v2(self, **_kwargs):  # pragma: no cover - must never be called
            raise AssertionError("dashboard must not list the complete bucket")

    class FakeStore:
        bucket = "agro-data"
        client = FakeClient()

    monkeypatch.setattr(admin, "ObjectStore", lambda: FakeStore())
    settings = SimpleNamespace(s3_bucket="agro-data", minio_console_public_url="http://localhost:9001")
    result = admin._object_storage_summary(session, settings)

    assert result["status"] == "reachable"
    assert result["bucket"] == "agro-data"
    assert calls == ["agro-data"]
    assert result["inventory_scope"] == "postgres_references_plus_hourly_latest_pointer"
    counts = {item["kind"]: item["count"] for item in result["references"]}
    assert counts == {
        "Forecast thô / model input": 1,
        "Tài liệu gốc": 1,
        "Văn bản đã làm sạch": 1,
        "Văn bản dùng để chunk": 1,
    }


def test_object_storage_summary_reads_only_fixed_hourly_pointer(monkeypatch) -> None:
    session = _session()
    calls: list[str] = []

    class FakeClient:
        def head_bucket(self, *, Bucket: str) -> None:
            calls.append(Bucket)

    class FakeStore:
        bucket = "agro-data"
        client = FakeClient()

        def exists(self, path: str) -> bool:
            calls.append(path)
            return path == "weather/hourly/open-meteo/latest.json"

        def get_bytes(self, path: str) -> bytes:
            calls.append(path)
            return b'{"grid_count_complete":18,"manifest_path":"weather/hourly/open-meteo/2026/11/08/0000Z/manifest.json"}'

    monkeypatch.setattr(admin, "ObjectStore", lambda: FakeStore())
    settings = SimpleNamespace(
        s3_bucket="agro-data",
        minio_console_public_url="http://localhost:9001",
        hourly_weather_snapshot_prefix="weather/hourly/open-meteo",
    )
    result = admin._object_storage_summary(session, settings)
    hourly = next(item for item in result["references"] if item["kind"] == "Hourly forecast snapshots")

    assert hourly["count"] == 18
    assert hourly["latest_path"].endswith("/manifest.json")
    assert calls == [
        "agro-data",
        "weather/hourly/open-meteo/latest.json",
        "weather/hourly/open-meteo/latest.json",
    ]


def test_mlops_summary_keeps_tracking_and_runtime_artifact_separate(monkeypatch) -> None:
    session = _session()
    session.add(AdminOperation(operation_type="model_verify", status="completed"))
    session.commit()

    monkeypatch.setattr(admin, "_probe_service", lambda *_args, **_kwargs: {
        "id": "mlflow", "status": "reachable", "detail": "MLflow health endpoint responded", "checked_at": "checked",
    })
    settings = SimpleNamespace(mlflow_internal_url="http://mlflow:5000", mlflow_public_url="http://localhost:5000")
    model = {
        "configured_release": "weather-correction-test",
        "manifest_version": "weather-correction-test",
        "status": "configured",
        "runtime_source": "local_artifact_in_pipeline_image",
        "registry": "operator_command",
    }

    result = admin._mlops_summary(session, settings, model)

    assert result["status"] == "reachable"
    assert result["runtime_source"] == "local_artifact_in_pipeline_image"
    assert result["registry_mode"] == "operator_command"
    assert result["last_release_operation"]["operation_type"] == "model_verify"


def test_dashboard_snapshot_includes_storage_and_mlops_without_claiming_inventory_scan(monkeypatch) -> None:
    session = _session()
    settings = SimpleNamespace(
        metrics_enabled=False,
        grafana_public_url="http://localhost:3000",
        prometheus_public_url="http://localhost:9090",
        grafana_loki_explore_url="http://localhost:3000/explore",
        alertmanager_public_url="http://localhost:9093",
        minio_console_public_url="http://localhost:9001",
        mlflow_public_url="http://localhost:5000",
    )
    monkeypatch.setattr(admin, "get_settings", lambda: settings)
    monkeypatch.setattr(admin, "_weather_summary", lambda _session: (None, None, []))
    monkeypatch.setattr(admin, "_database_rag_summary", lambda _session: ({}, {}, {"status": "not_checked"}))
    monkeypatch.setattr(admin, "_dashboard_services", lambda _session, _settings: [])
    monkeypatch.setattr(admin, "_object_storage_summary", lambda _session, _settings: {
        "status": "reachable", "bucket": "agro-data", "references": [], "inventory_scope": "postgres_references_only",
    })
    monkeypatch.setattr(admin, "_model_state", lambda: {"runtime_source": "local_artifact_in_pipeline_image"})
    monkeypatch.setattr(admin, "_mlops_summary", lambda _session, _settings, _model: {"status": "reachable"})

    result = admin._dashboard_snapshot(session, "1h")

    assert result["storage"]["inventory_scope"] == "postgres_references_only"
    assert result["mlops"]["status"] == "reachable"
    assert result["links"]["minio"] == "http://localhost:9001"
    assert result["links"]["mlflow"] == "http://localhost:5000"

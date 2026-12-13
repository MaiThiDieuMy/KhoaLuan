from __future__ import annotations

import json
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def test_prometheus_and_alertmanager_are_internal_only() -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    assert compose["services"]["backend"]["ports"] == ["127.0.0.1:8000:8000"]
    # The hardened image runs as the unprivileged nginx user and therefore
    # listens on the non-privileged container port 8080.
    assert compose["services"]["frontend"]["ports"] == ["127.0.0.1:8080:8080"]
    assert "ports" not in compose["services"]["redis"]
    assert compose["services"]["minio"]["ports"] == ["127.0.0.1:9001:9001"]
    assert compose["services"]["mlflow"]["ports"] == ["127.0.0.1:5000:5000"]
    assert compose["services"]["prometheus"]["ports"] == ["127.0.0.1:9090:9090"]
    assert compose["services"]["alertmanager"]["ports"] == ["127.0.0.1:9093:9093"]
    assert compose["services"]["loki"]["ports"] == ["127.0.0.1:3100:3100"]
    assert compose["services"]["promtail"]["read_only"] is True
    assert "/var/run/docker.sock:/var/run/docker.sock:ro" in compose["services"]["promtail"]["volumes"]
    assert "/var/run/docker.sock" not in str(compose["services"]["backend"])
    nginx_main = (ROOT / "infra/nginx-main.conf").read_text(encoding="utf-8")
    assert "pid /tmp/nginx.pid;" in nginx_main
    prometheus = yaml.safe_load((ROOT / "infra/monitoring/prometheus.yml").read_text(encoding="utf-8"))
    assert prometheus["scrape_configs"][0]["static_configs"][0]["targets"] == ["backend:8000"]
    loki = yaml.safe_load((ROOT / "infra/monitoring/loki.yml").read_text(encoding="utf-8"))
    assert loki["limits_config"]["retention_period"] == "168h"
    promtail = yaml.safe_load((ROOT / "infra/monitoring/promtail.yml").read_text(encoding="utf-8"))
    assert promtail["clients"][0]["url"] == "http://loki:3100/loki/api/v1/push"


def test_dashboards_have_no_data_copy() -> None:
    for path in (ROOT / "infra/monitoring/grafana/dashboards").glob("*.json"):
        dashboard = json.loads(path.read_text(encoding="utf-8"))
        assert dashboard["panels"]
        assert dashboard["title"].startswith("Agro Weather")
    datasources = yaml.safe_load((ROOT / "infra/monitoring/grafana/provisioning/datasources/loki.yml").read_text(encoding="utf-8"))
    assert datasources["datasources"][0]["uid"] == "agro-loki"


def test_alert_rules_cover_failure_and_recovery_inputs_without_external_sink() -> None:
    alerts = yaml.safe_load((ROOT / "infra/monitoring/alerts.yml").read_text(encoding="utf-8"))
    names = {rule["alert"] for rule in alerts["groups"][0]["rules"]}
    assert {"BackendMetricsDown", "ApiServerErrors", "ForecastStale", "WeatherImportStuck", "RagConsistencyFailed"} <= names
    alertmanager = yaml.safe_load((ROOT / "infra/monitoring/alertmanager.yml").read_text(encoding="utf-8"))
    assert alertmanager["route"]["receiver"] == "local-only"
    assert alertmanager["receivers"] == [{"name": "local-only"}]


def test_production_manifest_separates_migration_api_and_scheduler() -> None:
    documents = list(yaml.safe_load_all((ROOT / "infra/k8s/production.yaml").read_text(encoding="utf-8")))
    workloads = {(item["kind"], item["metadata"]["name"]): item for item in documents if item}
    assert ("Job", "backend-migration") in workloads
    assert workloads[("Deployment", "backend")]["spec"]["replicas"] == 2
    scheduler = workloads[("Deployment", "weather-scheduler")]
    assert scheduler["spec"]["replicas"] == 1
    assert scheduler["spec"]["strategy"]["type"] == "Recreate"
    container = scheduler["spec"]["template"]["spec"]["containers"][0]
    assert container["command"][-1] == "scheduler"
    mlops = workloads[("Deployment", "weather-mlops")]
    assert mlops["spec"]["replicas"] == 1
    assert mlops["spec"]["strategy"]["type"] == "Recreate"
    mlops_container = mlops["spec"]["template"]["spec"]["containers"][0]
    assert mlops_container["command"][-2:] == ["pipelines.weather.mlops", "scheduler"]
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    frontend = workloads[("Deployment", "frontend")]
    frontend_container = frontend["spec"]["template"]["spec"]["containers"][0]
    assert {mount["mountPath"] for mount in frontend_container["volumeMounts"]} >= {"/tmp", "/var/cache/nginx"}

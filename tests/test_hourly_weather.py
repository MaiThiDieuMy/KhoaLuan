from __future__ import annotations

from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
import pytest
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.main import app
from app.schemas.chat import ChatRequest, WeatherEvidence
from app.schemas.weather import WeatherContextResponse
from app.services.chat.service import ChatService
from app.services.llm.gemini import RequestUnderstanding
from app.services.hourly_weather.insights import hourly_insights
from app.services.hourly_weather.normalizer import normalize_hourly
from app.services.hourly_weather.open_meteo import HOURLY_VARIABLES, HourlyWeatherRateLimited, HourlyWeatherTransientError, OpenMeteoClient
from app.services.hourly_weather.service import HourlyWeatherService
from app.services.hourly_weather.snapshot import HourlySnapshotStore, HourlySnapshotUnavailable


def test_hourly_request_allows_provider_sixteen_day_cap_without_inventing_points():
    import pytest
    from app.schemas.hourly_weather import HourlyWeatherQuery
    request=HourlyWeatherQuery(latitude=14,longitude=109,hours=384)
    assert request.hours==384
    with pytest.raises(ValueError):HourlyWeatherQuery(latitude=14,longitude=109,hours=385)
    reference=datetime(2026,12,9,7,51,tzinfo=timezone.utc)
    end=datetime(2026,12,24,17,tzinfo=timezone.utc)
    assert ChatService._hourly_hours_for_window(end,reference,168) is None
    assert 360<ChatService._hourly_hours_for_window(end,reference,384)<=384


def _payload(**overrides):
    hourly = {
        "time": ["2026-11-03T00:00", "2026-11-03T01:00", "2026-11-03T02:00"],
        "temperature_2m": [25.0, 26.0, 27.0],
        "relative_humidity_2m": [91, 85, 78],
        "precipitation": [0.0, 1.2, 2.3],
        "precipitation_probability": [20, 70, 80],
        "rain": [0.0, 0.9, 1.8],
        "showers": [0.0, 0.3, 0.5],
        "wind_speed_10m": [1.0, 2.0, 3.0],
        "wind_gusts_10m": [2.0, 4.0, 5.0],
        "shortwave_radiation": [0.0, 20.0, 50.0],
        "et0_fao_evapotranspiration": [0.0, 0.1, 0.2],
        "vapour_pressure_deficit": [0.2, 0.4, 0.7],
        "cloud_cover": [90, 70, 20],
        "weather_code": [3, 61, 63],
    }
    hourly.update(overrides.pop("hourly", {}))
    return {"latitude": 13.77, "longitude": 109.22, "timezone": "Asia/Ho_Chi_Minh", "hourly": hourly, **overrides}


def _settings(**overrides):
    values = {
        "hourly_weather_provider_url": "https://api.open-meteo.com/v1/forecast",
        "hourly_weather_timezone": "Asia/Ho_Chi_Minh",
        "hourly_weather_default_hours": 72,
        "hourly_weather_max_hours": 168,
        "hourly_weather_enabled": True,
        "hourly_weather_rate_limit_per_minute": 60,
        "hourly_weather_timeout_seconds": 1,
        "hourly_weather_max_retries": 1,
        "hourly_weather_retry_seconds": 0,
        "hourly_weather_cache_ttl_seconds": 30,
        "hourly_weather_cache_max_entries": 8,
        "hourly_weather_rainy_hour_min_mm": 0.1,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _client(payload, calls: list[str] | None = None) -> OpenMeteoClient:
    def transport(url: str, timeout: float) -> bytes:
        if calls is not None:
            calls.append(url)
        import json
        return json.dumps(payload).encode("utf-8")
    return OpenMeteoClient("https://api.open-meteo.com/v1/forecast", "Asia/Ho_Chi_Minh", transport)


def test_normalizer_uses_utc_and_preceding_hour_intervals() -> None:
    points, missing = normalize_hourly(_payload(), "Asia/Ho_Chi_Minh")
    assert missing == []
    assert points[0].valid_time == datetime(2026, 11, 2, 17, tzinfo=timezone.utc)
    assert points[0].precipitation_interval_start == datetime(2026, 11, 2, 16, tzinfo=timezone.utc)
    assert points[0].precipitation_interval_end == points[0].valid_time
    assert points[0].et0_interval_start == points[0].radiation_interval_start


def test_normalizer_keeps_missing_and_unequal_arrays_unavailable() -> None:
    payload = _payload(hourly={"temperature_2m": [25.0], "rain": None})
    points, missing = normalize_hourly(payload, "Asia/Ho_Chi_Minh")
    assert "rain" in missing
    assert points[1].temperature_c is None
    assert points[1].rain_mm is None
    assert points[1].precipitation_mm == 1.2


@pytest.mark.parametrize(("source", "field", "invalid"), [
    ("temperature_2m", "temperature_c", float("inf")),
    ("temperature_2m", "temperature_c", float("nan")),
    ("relative_humidity_2m", "relative_humidity_percent", 150),
    ("relative_humidity_2m", "relative_humidity_percent", -1),
    ("precipitation", "precipitation_mm", -1),
    ("precipitation_probability", "precipitation_probability_percent", 101),
    ("rain", "rain_mm", -1),
    ("showers", "showers_mm", -1),
    ("wind_speed_10m", "wind_speed_m_s", -3),
    ("wind_gusts_10m", "wind_gust_m_s", float("inf")),
    ("shortwave_radiation", "shortwave_radiation_w_m2", -1),
    ("cloud_cover", "cloud_cover_percent", 101),
    ("et0_fao_evapotranspiration", "et0_mm", float("nan")),
    ("vapour_pressure_deficit", "vapour_pressure_deficit_kpa", float("inf")),
])
def test_hourly_invalid_values_are_missing_not_weather_facts(source, field, invalid):
    """Definition checks, not agronomic thresholds or forecast-accuracy labels."""
    points, missing = normalize_hourly(_payload(hourly={source: [invalid]}), "Asia/Ho_Chi_Minh")
    assert getattr(points[0], field) is None
    assert source in missing
    assert points[0].valid_time == datetime(2026, 11, 2, 17, tzinfo=timezone.utc)
    assert all(value is None or not isinstance(value, float) or math.isfinite(value)
               for point in points for value in point.model_dump().values())


def test_hourly_value_loss_marks_partial_and_never_creates_zero_rain():
    payload = _payload(hourly={"temperature_2m": [25.0], "precipitation": [0.0, -1.0, None]})
    HourlyWeatherService.clear_cache()
    response = HourlyWeatherService(_settings(), client=_client(payload)).get_forecast(14, 109, 3)
    assert response.status == "partial"
    assert {"temperature_2m", "precipitation"} <= set(response.missing_variables)
    assert [p.precipitation_mm for p in response.points] == [0, None, None]
    assert response.points[0].relative_humidity_percent == 91
    assert response.points[0].wind_speed_m_s == 1


def test_hourly_cached_point_has_the_same_value_checks_as_provider_input():
    points, _ = normalize_hourly(_payload(), "Asia/Ho_Chi_Minh")
    raw = points[0].model_dump()
    raw.update(temperature_c=float("inf"), precipitation_mm=-1, relative_humidity_percent=150)
    from app.schemas.hourly_weather import HourlyWeatherPoint
    restored = HourlyWeatherPoint.model_validate(raw)
    assert restored.temperature_c is None and restored.precipitation_mm is None
    assert restored.relative_humidity_percent is None
    assert restored.wind_speed_m_s == 1


def test_rain_insight_uses_total_precipitation_without_double_counting_rain_and_showers() -> None:
    points, _ = normalize_hourly(_payload(), "Asia/Ho_Chi_Minh")
    events = [item for item in hourly_insights(points, "Asia/Ho_Chi_Minh", 0.1) if item.kind == "rain_event"]
    assert len(events) == 1
    assert events[0].values["total_precipitation_mm"] == 3.5
    assert events[0].interval_start == points[1].precipitation_interval_start
    assert events[0].interval_end == points[2].precipitation_interval_end


def test_daily_et0_groups_the_real_preceding_hour_day_boundary() -> None:
    points, _ = normalize_hourly(_payload(), "Asia/Ho_Chi_Minh")
    totals = [item for item in hourly_insights(points, "Asia/Ho_Chi_Minh", 0.1) if item.kind == "et0_daily_total"]
    by_day = {item.values["date"]: item.values["et0_mm"] for item in totals}
    # First 00:00 row covers 23:00–00:00 of the previous local day.
    assert by_day["2026-11-02"] == 0.0
    assert by_day["2026-11-03"] == 0.3


def test_open_meteo_request_contains_required_fields_and_units() -> None:
    calls: list[str] = []
    client = _client(_payload(), calls)
    client.fetch(13.77, 109.22, 72, 1)
    query = parse_qs(urlparse(calls[0]).query)
    assert set(query["hourly"][0].split(",")) == set(HOURLY_VARIABLES)
    assert query["timezone"] == ["Asia/Ho_Chi_Minh"]
    assert query["wind_speed_unit"] == ["ms"]
    assert query["forecast_hours"] == ["72"]


def test_service_cache_avoids_repeated_provider_calls() -> None:
    HourlyWeatherService.clear_cache()
    calls: list[str] = []
    service = HourlyWeatherService(_settings(), _client(_payload(), calls))
    first = service.get_forecast(13.77, 109.22, 72)
    second = service.get_forecast(13.77, 109.22, 72)
    assert first.cache_status == "fresh"
    assert second.cache_status == "cached"
    assert len(calls) == 1


def _expiry_scenario(service_type, channel, refresh_allowed=True):
    """Fixed-clock source expiry, including a late cache handoff to another pod."""
    from datetime import timedelta
    service_type.clear_cache()
    now=[datetime(2026,12,10,9,0,tzinfo=timezone.utc)]
    calls=[]
    class Cache:
        def __init__(self):self.values={};self.allowed=True
        def get_json(self,key):return self.values.get(key)
        def set_json(self,key,payload,*args):self.values[key]=SimpleNamespace(state='fresh',payload=payload)
        def allow(self,*args):return self.allowed
    cache=Cache()
    service=service_type(_settings(),_client(_payload(),calls),distributed_cache=cache,clock=lambda:now[0])
    first=service.get_forecast(13.77,109.22,72)
    if channel in {'distributed','late_handoff'}:service_type.clear_cache()
    if channel=='late_handoff':
        now[0]+=timedelta(seconds=20)
        intermediate=service.get_forecast(13.77,109.22,72)
        assert intermediate.fetched_at==first.fetched_at
        now[0]+=timedelta(seconds=11)
    else:now[0]+=timedelta(seconds=31)
    cache.allowed=refresh_allowed
    result=service.get_forecast(13.77,109.22,72)
    return dict(provider_calls=len(calls),status=result.status,
        expires_after_clock=result.expires_at>now[0],
        fetched_at_preserved=result.fetched_at==first.fetched_at,
        numeric_points_preserved=result.points==first.points,
        selected_snapshot_error=ChatService._selected_hourly_error(
            ChatRequest(question='Ngày mai có tưới được không?',crop='ngo',latitude=13.77,longitude=109.22),result,now[0]))


def test_expired_local_and_distributed_forecasts_refresh_without_extending_source_lifetime():
    for channel in ['local','distributed','late_handoff']:
        result=_expiry_scenario(HourlyWeatherService,channel)
        assert result['provider_calls']==2 and result['status']=='available',channel
        assert result['expires_after_clock'] and not result['fetched_at_preserved'],channel
        assert result['numeric_points_preserved'] and result['selected_snapshot_error'] is None,channel


def test_expired_cache_blocked_by_provider_budget_stays_stale_not_actionable():
    result=_expiry_scenario(HourlyWeatherService,'local',False)
    assert result['provider_calls']==1 and result['status']=='stale'
    assert not result['expires_after_clock'] and result['fetched_at_preserved']
    assert result['numeric_points_preserved'] and result['selected_snapshot_error'] is not None


def test_service_retries_timeout_once_then_returns_real_payload() -> None:
    HourlyWeatherService.clear_cache()
    calls = 0

    def transport(url: str, timeout: float) -> bytes:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise HourlyWeatherTransientError("timeout")
        import json
        return json.dumps(_payload()).encode("utf-8")

    client = OpenMeteoClient("https://api.open-meteo.com/v1/forecast", "Asia/Ho_Chi_Minh", transport)
    result = HourlyWeatherService(_settings(), client).get_forecast(13.77, 109.22, 72)
    assert result.status == "available"
    assert calls == 2


def test_service_429_is_unavailable_without_retry_or_fabricated_values() -> None:
    HourlyWeatherService.clear_cache()
    calls = 0

    def transport(url: str, timeout: float) -> bytes:
        nonlocal calls
        calls += 1
        raise HourlyWeatherRateLimited("429")

    client = OpenMeteoClient("https://api.open-meteo.com/v1/forecast", "Asia/Ho_Chi_Minh", transport)
    result = HourlyWeatherService(_settings(), client).get_forecast(13.77, 109.22, 72)
    assert result.status == "unavailable"
    assert result.points == []
    assert calls == 1


def test_service_returns_stale_cache_on_refresh_5xx_failure() -> None:
    HourlyWeatherService.clear_cache()
    calls: list[str] = []
    service = HourlyWeatherService(_settings(), _client(_payload(), calls))
    service.get_forecast(13.77, 109.22, 72)
    key = next(key for key in HourlyWeatherService._cache if key[:3] == (13.77, 109.22, 72))
    HourlyWeatherService._cache[key].expires_monotonic = 0

    def unavailable(url: str, timeout: float) -> bytes:
        raise HourlyWeatherTransientError("HTTP 503")

    service.client = OpenMeteoClient("https://api.open-meteo.com/v1/forecast", "Asia/Ho_Chi_Minh", unavailable)
    result = service.get_forecast(13.77, 109.22, 72)
    assert result.status == "stale"
    assert result.cache_status == "stale"
    assert len(result.points) == 3


def test_provider_cache_rolls_with_hour_and_keeps_previous_data_only_as_stale():
    HourlyWeatherService.clear_cache()
    now = [datetime(2026, 11, 28, 4, 59, tzinfo=timezone.utc)]
    calls = []
    class Cache:
        def __init__(self): self.values = {}
        def get_json(self, key): return self.values.get(key)
        def set_json(self, key, payload, *args): self.values[key] = SimpleNamespace(state='fresh', payload=payload)
        def allow(self, *args): return True
    cache = Cache()
    def service(client):
        return HourlyWeatherService(_settings(), client, distributed_cache=cache, clock=lambda: now[0])
    first = service(_client(_payload(), calls))
    first.get_forecast(13.77, 109.22, 26)
    first.get_forecast(13.77, 109.22, 26)
    assert len(calls) == 1
    now[0] = now[0].replace(hour=5, minute=0)
    first.get_forecast(13.77, 109.22, 26)
    assert len(calls) == 2  # local cache must not reuse the prior hour's horizon
    HourlyWeatherService.clear_cache()  # simulate a restarted backend
    now[0] = now[0].replace(hour=6)
    second = service(_client(_payload(), calls))
    second.get_forecast(13.77, 109.22, 26)
    assert len(calls) == 3  # Redis must obey the same hour boundary
    now[0] = now[0].replace(hour=7)
    def unavailable(*args): raise HourlyWeatherTransientError('HTTP 503')
    second.client = OpenMeteoClient('https://api.open-meteo.com/v1/forecast', 'Asia/Ho_Chi_Minh', unavailable)
    assert second.get_forecast(13.77, 109.22, 26).status == 'stale'


def test_hourly_endpoint_returns_the_normalized_contract(monkeypatch) -> None:
    HourlyWeatherService.clear_cache()
    service = HourlyWeatherService(_settings(), _client(_payload()))
    monkeypatch.setattr("app.api.routes.weather.HourlyWeatherService", lambda: service)
    response = TestClient(app).get("/api/weather/hourly?latitude=13.77&longitude=109.22&hours=72")
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "available"
    assert body["points"][0]["precipitation_interval_end"].endswith("Z")
    assert body["points"][0]["precipitation_mm"] == 0.0


def test_chat_context_passes_only_hourly_insights_as_separate_forecast_context() -> None:
    points, _ = normalize_hourly(_payload(), "Asia/Ho_Chi_Minh")
    hourly = HourlyWeatherService(_settings(), _client(_payload())).get_forecast(13.77, 109.22, 72)
    service = object.__new__(ChatService)
    context = service._build_context(
        ChatRequest(question="Ngày mai có mưa không?", crop="xa_lach", crop_age_days=15, latitude=13.77, longitude=109.22),
        RequestUnderstanding(intent="farm_support"),
        WeatherContextResponse(status="missing", limitations=["MOS unavailable"]),
        [WeatherEvidence(kind="temperature", evidence_id="missing", label="Nhiệt độ", availability="missing")],
        [],
        hourly,
    )
    assert "HOURLY FORECAST (SEPARATE PROVIDER; NOT MOS)" in context
    assert "deterministic server calculations" in context
    assert '"insights"' in context
    assert '"points"' not in context
    assert points[0].temperature_c == 25.0


class _SnapshotObjects:
    def __init__(self, values: dict[str, bytes]) -> None:
        self.values = values

    def get_bytes(self, path: str) -> bytes:
        if path not in self.values:
            raise KeyError(path)
        return self.values[path]


def _snapshot_objects() -> _SnapshotObjects:
    prefix = "weather/hourly/open-meteo"
    base = f"{prefix}/2026/11/08/0000Z/lat_13p75_lon_109p25"
    payload = _payload()
    payload["hourly"]["time"] = ["2026-11-08T08:00", "2026-11-08T09:00", "2026-11-08T10:00"]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    provenance = {
        "fetched_at": "2026-11-08T01:00:00+00:00",
        "timezone": "Asia/Ho_Chi_Minh",
        "provider_coordinates": {"latitude": 13.75, "longitude": 109.25},
        "raw_path": f"{base}/raw.json.gz",
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
    }
    manifest = {
        "status": "complete",
        "objects": [
            {
                "grid_id": "lat_13p75_lon_109p25",
                "provenance_path": f"{base}/provenance.json",
            }
        ],
    }
    manifest_bytes = json.dumps(manifest).encode()
    latest = {
        "status": "complete",
        "collected_at": "2026-11-08T01:00:00+00:00",
        "manifest_path": f"{prefix}/2026/11/08/0000Z/manifest.json",
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
    }
    return _SnapshotObjects(
        {
            f"{prefix}/latest.json": json.dumps(latest).encode(),
            str(latest["manifest_path"]): manifest_bytes,
            f"{base}/provenance.json": json.dumps(provenance).encode(),
            f"{base}/raw.json.gz": gzip.compress(raw),
        }
    )


def _snapshot_settings(**overrides):
    values = vars(_settings()).copy()
    values.update(
        hourly_weather_snapshot_prefix="weather/hourly/open-meteo",
        hourly_weather_snapshot_serve_enabled=True,
        hourly_weather_snapshot_max_age_seconds=10**9,
        hourly_weather_snapshot_max_grid_distance_degrees=0.4,
        hourly_weather_live_fallback_enabled=False,
        hourly_weather_stale_ttl_seconds=60,
        redis_enabled=False,
        redis_required=False,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def test_service_uses_persisted_snapshot_without_calling_live_provider() -> None:
    HourlyWeatherService.clear_cache()
    calls: list[str] = []
    settings = _snapshot_settings()
    snapshot = HourlySnapshotStore(
        settings,
        _snapshot_objects(),
        clock=lambda: datetime(2026, 11, 8, 0, 30, tzinfo=timezone.utc),
    )
    service = HourlyWeatherService(settings, _client(_payload(), calls), snapshot_store=snapshot)

    result = service.get_forecast(13.77, 109.22, 2)

    assert result.status == "available"
    assert len(result.points) == 2
    assert calls == []
    assert "request người dùng không gọi trực tiếp" in result.limitations[0]


def test_snapshot_rejects_checksum_mismatch_instead_of_serving_unverified_data() -> None:
    settings = _snapshot_settings()
    objects = _snapshot_objects()
    latest_path = "weather/hourly/open-meteo/latest.json"
    latest = json.loads(objects.values[latest_path])
    latest["manifest_sha256"] = "0" * 64
    objects.values[latest_path] = json.dumps(latest).encode()

    try:
        HourlySnapshotStore(
            settings,
            objects,
            clock=lambda: datetime(2026, 11, 8, 0, 30, tzinfo=timezone.utc),
        ).get_forecast(13.77, 109.22, 2)
    except HourlySnapshotUnavailable as error:
        assert "checksum" in str(error)
    else:  # pragma: no cover - explicit fail message is clearer than pytest.raises here
        raise AssertionError("checksum mismatch must fail closed")

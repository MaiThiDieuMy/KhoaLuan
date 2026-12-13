from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.schemas.hourly_weather import HourlyWeatherContextResponse, HourlyWeatherPoint
from app.schemas.weather import ForecastValueResponse, WeatherContextResponse
from app.services.weather.resolution import build_weather_resolution


UTC = timezone.utc


def _mos_value(target: str, value: float, unit: str, start: datetime, end: datetime) -> ForecastValueResponse:
    return ForecastValueResponse(
        target=target,
        raw_value=value,
        corrected_value=value,
        unit=unit,
        valid_time=end,
        interval_start=start if target in {"tp", "ssr", "str"} else end,
        interval_end=end,
        lead_time_hours=int((end - start).total_seconds() / 3600),
        quality_flags={},
    )


def _hourly_point(end: datetime, precipitation: float = 1.0, radiation: float = 100.0) -> HourlyWeatherPoint:
    start = end - timedelta(hours=1)
    return HourlyWeatherPoint(
        valid_time=end,
        precipitation_interval_start=start,
        precipitation_interval_end=end,
        et0_interval_start=start,
        et0_interval_end=end,
        radiation_interval_start=start,
        radiation_interval_end=end,
        temperature_c=27.0 if end.hour == 6 else 25.0,
        precipitation_mm=precipitation,
        wind_speed_m_s=5.0,
        shortwave_radiation_w_m2=radiation,
        et0_mm=0.1,
    )


def _contexts(drop_hour: int | None = None) -> tuple[WeatherContextResponse, HourlyWeatherContextResponse]:
    start = datetime(2026, 11, 1, 0, tzinfo=UTC)
    end = start + timedelta(hours=6)
    values = [
        _mos_value("tp", 0.004, "m", start, end),
        _mos_value("ssr", 1_800_000.0, "J m**-2", start, end),
        _mos_value("2t", 299.15, "K", start, end),
        _mos_value("10u", 3.0, "m s**-1", start, end),
        _mos_value("10v", 4.0, "m s**-1", start, end),
    ]
    mos = WeatherContextResponse(
        status="available",
        coverage="complete",
        limitations=[],
        requested_start=start,
        requested_end=end,
        values=values,
    )
    points = [_hourly_point(start + timedelta(hours=hour)) for hour in range(1, 7) if hour != drop_hour]
    hourly = HourlyWeatherContextResponse(
        status="available",
        requested_latitude=13.77,
        requested_longitude=109.22,
        hours_requested=6,
        points=points,
    )
    return mos, hourly


def test_resolution_compares_only_one_exact_complete_six_hour_block() -> None:
    mos, hourly = _contexts()
    resolution = build_weather_resolution(mos, hourly)
    assert resolution.status == "available"
    assert [(item.primary_source, item.resolution_hours) for item in resolution.segments] == [
        ("open_meteo_hourly", 1)
    ]
    assert len(resolution.overlap_comparisons) == 1
    comparison = resolution.overlap_comparisons[0]
    assert comparison.status == "complete"
    assert comparison.available_hourly_points == 6
    assert comparison.hourly_precipitation_mm == pytest.approx(6.0)
    assert comparison.mos_precipitation_mm == pytest.approx(4.0)
    assert comparison.precipitation_delta_mm == pytest.approx(2.0)
    assert comparison.hourly_ssr_j_m2 == pytest.approx(2_160_000.0)
    assert comparison.mos_ssr_j_m2 == pytest.approx(1_800_000.0)
    assert comparison.hourly_temperature_c == pytest.approx(27.0)
    assert comparison.mos_temperature_c == pytest.approx(26.0)
    assert comparison.mos_wind_speed_m_s == pytest.approx(5.0)


def test_resolution_does_not_fill_or_apportion_a_missing_hour() -> None:
    mos, hourly = _contexts(drop_hour=3)
    resolution = build_weather_resolution(mos, hourly)
    comparison = resolution.overlap_comparisons[0]
    assert comparison.status == "incomplete"
    assert comparison.available_hourly_points == 5
    assert comparison.hourly_precipitation_mm is None
    assert comparison.precipitation_delta_mm is None
    assert comparison.hourly_ssr_j_m2 is None


def test_resolution_uses_mos_only_when_hourly_provider_is_unavailable() -> None:
    mos, hourly = _contexts()
    hourly = hourly.model_copy(update={"status": "unavailable", "points": []})
    resolution = build_weather_resolution(mos, hourly)
    assert resolution.status == "partial"
    assert len(resolution.segments) == 1
    assert resolution.segments[0].primary_source == "ecmwf_open_data_mos"
    assert resolution.segments[0].resolution_hours == 6
    assert resolution.overlap_comparisons == []


def test_resolution_switches_to_six_hour_mos_after_hourly_horizon() -> None:
    mos, hourly = _contexts()
    second_start = mos.requested_end
    assert second_start is not None
    second_end = second_start + timedelta(hours=6)
    mos = mos.model_copy(update={
        "requested_end": second_end,
        "values": [
            *mos.values,
            _mos_value("tp", 0.002, "m", second_start, second_end),
            _mos_value("ssr", 1_000_000.0, "J m**-2", second_start, second_end),
            _mos_value("2t", 300.15, "K", second_start, second_end),
        ],
    })
    resolution = build_weather_resolution(mos, hourly)
    assert [(item.primary_source, item.resolution_hours) for item in resolution.segments] == [
        ("open_meteo_hourly", 1),
        ("ecmwf_open_data_mos", 6),
    ]
    assert resolution.segments[0].end == resolution.segments[1].start
    assert resolution.segments[1].end == second_end

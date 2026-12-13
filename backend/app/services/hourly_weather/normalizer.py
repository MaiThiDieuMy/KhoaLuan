from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.schemas.hourly_weather import HourlyWeatherPoint
from app.services.hourly_weather.open_meteo import HOURLY_VARIABLES, HourlyWeatherProviderError


FIELD_MAP = {
    "temperature_2m": "temperature_c",
    "relative_humidity_2m": "relative_humidity_percent",
    "precipitation": "precipitation_mm",
    "precipitation_probability": "precipitation_probability_percent",
    "rain": "rain_mm",
    "showers": "showers_mm",
    "wind_speed_10m": "wind_speed_m_s",
    "wind_gusts_10m": "wind_gust_m_s",
    "shortwave_radiation": "shortwave_radiation_w_m2",
    "et0_fao_evapotranspiration": "et0_mm",
    "vapour_pressure_deficit": "vapour_pressure_deficit_kpa",
    "cloud_cover": "cloud_cover_percent",
    "weather_code": "weather_code",
}


def _hour_end(value: Any, timezone_name: str) -> datetime:
    if not isinstance(value, str):
        raise HourlyWeatherProviderError("Open-Meteo hourly timestamps are missing or invalid.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        try:
            parsed = parsed.replace(tzinfo=ZoneInfo(timezone_name))
        except Exception as error:
            raise HourlyWeatherProviderError("Open-Meteo returned an unsupported timezone.") from error
    return parsed.astimezone(timezone.utc)


def _number_at(values: Any, index: int) -> float | int | None:
    if not isinstance(values, list) or index >= len(values):
        return None
    value = values[index]
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def normalize_hourly(payload: dict, timezone_name: str) -> tuple[list[HourlyWeatherPoint], list[str]]:
    hourly = payload.get("hourly")
    if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list):
        raise HourlyWeatherProviderError("Open-Meteo response is missing the hourly time array.")
    times = hourly["time"]
    missing = [key for key in HOURLY_VARIABLES if not isinstance(hourly.get(key), list)]
    points: list[HourlyWeatherPoint] = []
    for index, timestamp in enumerate(times):
        end = _hour_end(timestamp, timezone_name)
        values = {target: _number_at(hourly.get(source), index) for source, target in FIELD_MAP.items()}
        # Open-Meteo documents precipitation/ET0 as preceding-hour sums and
        # radiation as a preceding-hour mean.  Retain that fact in the public
        # contract instead of pretending the timestamp is a point measurement.
        interval_start = end - timedelta(hours=1)
        points.append(
            HourlyWeatherPoint(
                valid_time=end,
                precipitation_interval_start=interval_start,
                precipitation_interval_end=end,
                et0_interval_start=interval_start,
                et0_interval_end=end,
                radiation_interval_start=interval_start,
                radiation_interval_end=end,
                **values,
            )
        )
    if not points:
        raise HourlyWeatherProviderError("Open-Meteo returned an empty hourly time array.")
    # The array can exist while individual hours are null, truncated or
    # invalid. The Point contract also checks restored cache/snapshot values.
    # Report partial coverage; a rejected rain value must not become dry.
    missing = [source for source, target in FIELD_MAP.items()
               if any(getattr(point, target) is None for point in points)]
    return points, missing

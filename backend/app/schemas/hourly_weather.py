from __future__ import annotations

from datetime import datetime
import math
from typing import Literal

from pydantic import Field, ValidationInfo, field_validator

from app.schemas.common import APIModel
from app.schemas.weather import WeatherContextResponse


class HourlyWeatherQuery(APIModel):
    """A bounded, location-only request to the external hourly provider."""

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    hours: int = Field(default=72, ge=1, le=384)


class HourlyWeatherPoint(APIModel):
    """One provider hour normalized to UTC.

    ``valid_time`` is the end boundary for accumulated/mean variables.  Its
    matching interval fields make this explicit, while instantaneous values
    use the same start and end time.  A missing value stays ``None``.
    """

    valid_time: datetime
    precipitation_interval_start: datetime
    precipitation_interval_end: datetime
    et0_interval_start: datetime
    et0_interval_end: datetime
    radiation_interval_start: datetime
    radiation_interval_end: datetime
    temperature_c: float | None = None
    relative_humidity_percent: float | None = None
    precipitation_mm: float | None = None
    precipitation_probability_percent: float | None = None
    rain_mm: float | None = None
    showers_mm: float | None = None
    wind_speed_m_s: float | None = None
    wind_gust_m_s: float | None = None
    shortwave_radiation_w_m2: float | None = None
    et0_mm: float | None = None
    vapour_pressure_deficit_kpa: float | None = None
    cloud_cover_percent: float | None = None
    weather_code: int | None = None

    @field_validator(
        "temperature_c", "relative_humidity_percent", "precipitation_mm",
        "precipitation_probability_percent", "rain_mm", "showers_mm",
        "wind_speed_m_s", "wind_gust_m_s", "shortwave_radiation_w_m2",
        "et0_mm", "vapour_pressure_deficit_kpa", "cloud_cover_percent",
        "weather_code", mode="before",
    )
    @classmethod
    def _usable_value(cls, value: object, info: ValidationInfo) -> float | int | None:
        """Missing/invalid data stays missing, including restored snapshots.

        These are numeric/variable-definition checks, not crop suitability
        thresholds. Never replace rejected precipitation with zero.
        """
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return None
        if info.field_name in {
            "relative_humidity_percent", "precipitation_probability_percent", "cloud_cover_percent"
        } and not 0 <= value <= 100:
            return None
        if info.field_name in {
            "precipitation_mm", "rain_mm", "showers_mm", "wind_speed_m_s",
            "wind_gust_m_s", "shortwave_radiation_w_m2",
        } and value < 0:
            return None
        if info.field_name == "weather_code" and (value != int(value) or not 0 <= value <= 99):
            return None
        return value


class HourlyWeatherInsight(APIModel):
    kind: Literal[
        "rain_event",
        "temperature_extrema",
        "wind_peak",
        "humidity_vpd",
        "radiation_peak",
        "et0_daily_total",
    ]
    title: str
    summary: str
    interval_start: datetime | None = None
    interval_end: datetime | None = None
    values: dict[str, float | str | None] = Field(default_factory=dict)


class HourlyWeatherContextResponse(APIModel):
    status: Literal["available", "partial", "missing", "stale", "unavailable"]
    provider: Literal["open_meteo", "synthetic_evaluation"] = "open_meteo"
    provider_url: str = "https://open-meteo.com/"
    attribution: str = "Weather data by Open-Meteo.com"
    requested_latitude: float
    requested_longitude: float
    provider_latitude: float | None = None
    provider_longitude: float | None = None
    timezone: str = "Asia/Ho_Chi_Minh"
    fetched_at: datetime | None = None
    expires_at: datetime | None = None
    hours_requested: int
    cache_status: Literal["fresh", "cached", "stale", "miss", "unavailable"] = "miss"
    points: list[HourlyWeatherPoint] = Field(default_factory=list)
    insights: list[HourlyWeatherInsight] = Field(default_factory=list)
    missing_variables: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    # Server acquisition identity; clients still submit location/window only.
    provider_payload_sha256: str | None = None
    provider_request_url: str | None = None
    snapshot_id: str | None = None
    # Internal offline evaluation provenance. Public queries still accept only
    # location/horizon and cannot submit weather contexts or synthetic fixtures.
    forecast_rain_confidence: Literal["low", "medium", "high", "unavailable"] | None = None
    evaluation_fixture_type: str | None = None

    @field_validator("fetched_at", "expires_at", mode="before")
    @classmethod
    def _timezone_required(cls, value: datetime | str | None) -> datetime | None:
        if value is None:
            return None
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("Hourly timestamps must include a timezone.")
        return parsed


class WeatherResolutionSegment(APIModel):
    start: datetime
    end: datetime
    primary_source: Literal["open_meteo_hourly", "ecmwf_open_data_mos"]
    resolution_hours: int
    allowed_use: str
    prohibited_use: str


class WeatherOverlapComparison(APIModel):
    interval_start: datetime
    interval_end: datetime
    expected_hourly_points: int
    available_hourly_points: int
    status: Literal["complete", "incomplete"]
    hourly_precipitation_mm: float | None = None
    mos_precipitation_mm: float | None = None
    precipitation_delta_mm: float | None = None
    hourly_ssr_j_m2: float | None = None
    mos_ssr_j_m2: float | None = None
    ssr_delta_j_m2: float | None = None
    hourly_temperature_c: float | None = None
    mos_temperature_c: float | None = None
    temperature_delta_c: float | None = None
    hourly_wind_speed_m_s: float | None = None
    mos_wind_speed_m_s: float | None = None
    wind_speed_delta_m_s: float | None = None
    not_comparable_targets: list[str] = Field(default_factory=list)


class WeatherResolutionContext(APIModel):
    status: Literal["available", "partial", "unavailable"]
    strategy: Literal["hourly_near_term_mos_medium_term"] = "hourly_near_term_mos_medium_term"
    hourly_until: datetime | None = None
    mos_until: datetime | None = None
    segments: list[WeatherResolutionSegment] = Field(default_factory=list)
    overlap_comparisons: list[WeatherOverlapComparison] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class WeatherOverviewResponse(APIModel):
    """Independent sources plus an explicit, non-interpolating resolution route."""

    mos: WeatherContextResponse
    hourly: HourlyWeatherContextResponse
    resolution: WeatherResolutionContext
    limitations: list[str] = Field(default_factory=list)

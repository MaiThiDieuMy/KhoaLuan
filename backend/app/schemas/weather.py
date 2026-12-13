from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import APIModel, UTCDateTimeModel


class WeatherQuery(APIModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    start: datetime
    end: datetime

    @field_validator("start", "end")
    @classmethod
    def convert_to_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("start and end must include a timezone.")
        return value.astimezone(timezone.utc)

    @field_validator("end")
    @classmethod
    def end_after_start(cls, value: datetime, info):
        start = info.data.get("start")
        if start and value < start:
            raise ValueError("end must be later than start")
        return value


class ForecastValueResponse(APIModel):
    target: str
    raw_value: float
    corrected_value: float
    unit: str
    valid_time: datetime
    interval_start: datetime
    interval_end: datetime
    lead_time_hours: int
    quality_flags: dict


class WeatherContextResponse(APIModel):
    status: Literal["available", "partial", "missing", "outside_service_area", "stale"]
    coverage: Literal["complete", "partial", "none"] = "none"
    limitations: list[str]
    requested_start: datetime | None = None
    requested_end: datetime | None = None
    requested_timezone: str | None = None
    grid_id: str | None = None
    grid_latitude: float | None = None
    grid_longitude: float | None = None
    distance_km: float | None = None
    forecast_run_id: str | None = None
    run_time: datetime | None = None
    model_version: str | None = None
    source: str | None = None
    values: list[ForecastValueResponse] = Field(default_factory=list)


class ForecastImportAccepted(APIModel):
    job_id: str
    status: str
    message: str

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, field_validator


class APIModel(BaseModel):
    model_config = {"populate_by_name": True}


class UTCDateTimeModel(APIModel):
    @field_validator("run_time", "start", "end", "valid_time", "interval_start", "interval_end", mode="before", check_fields=False)
    @classmethod
    def require_timezone(cls, value: datetime | str | None):
        if value is None:
            return value
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("Datetime values must include a timezone.")
        return parsed.astimezone(timezone.utc)

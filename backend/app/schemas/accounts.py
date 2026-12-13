from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import Field, model_validator

from app.schemas.common import APIModel


class GardenLocationInput(APIModel):
    label: str = Field(min_length=1, max_length=500)
    latitude: Annotated[float, Field(ge=-90, le=90)]
    longitude: Annotated[float, Field(ge=-180, le=180)]


class UserRegistrationRequest(APIModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=1024)
    location: GardenLocationInput | None = None


class UserLoginRequest(APIModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


class UserProfileUpdate(APIModel):
    location: GardenLocationInput | None = None
    clear_location: bool = False

    @model_validator(mode="after")
    def prevent_conflicting_location_change(self) -> "UserProfileUpdate":
        if self.location is not None and self.clear_location:
            raise ValueError("Choose a location or clear it, not both.")
        return self


class UserProfileResponse(APIModel):
    user_id: str
    full_name: str
    email: str
    location: GardenLocationInput | None = None
    created_at: datetime
    session_expires_at: datetime | None = None

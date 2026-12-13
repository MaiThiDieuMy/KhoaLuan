from __future__ import annotations

from pydantic import Field

from app.schemas.common import APIModel


class LocationCandidate(APIModel):
    """A user-selectable location; coordinates stay an implementation detail in the UI."""

    display_name: str = Field(min_length=1, max_length=500)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class LocationSearchResponse(APIModel):
    items: list[LocationCandidate]
    attribution: str = "Search © OpenStreetMap contributors"

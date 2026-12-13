from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.schemas.locations import LocationSearchResponse
from app.services.locations import LocationLookupError, LocationSearchService


router = APIRouter(prefix="/locations", tags=["locations"])


@router.get("/search", response_model=LocationSearchResponse)
def search_locations(q: Annotated[str, Query(min_length=3, max_length=200)]) -> LocationSearchResponse:
    try:
        return LocationSearchResponse(items=LocationSearchService().search(q))
    except LocationLookupError as error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from error

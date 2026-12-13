from __future__ import annotations

import json
import time
from functools import lru_cache
from threading import Lock
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.core.config import get_settings
from app.schemas.locations import LocationCandidate


class LocationLookupError(RuntimeError):
    """A safe error for an upstream location-search failure."""


class LocationSearchService:
    """User-triggered, cached, rate-limited Vietnam location lookup.

    The public Nominatim service forbids autocomplete and requires a maximum
    of one request per second. This service deliberately searches only after
    an explicit user action, caches identical terms, and serializes misses.
    """

    _request_lock = Lock()
    _next_request_at = 0.0

    def search(self, query: str) -> list[LocationCandidate]:
        settings = get_settings()
        normalized = " ".join(query.split())
        if len(normalized) < 3:
            return []
        return list(
            self._cached_search(
                normalized,
                settings.location_search_url,
                settings.location_country_codes,
                settings.location_user_agent,
                settings.location_timeout_seconds,
            )
        )

    @classmethod
    @lru_cache(maxsize=256)
    def _cached_search(
        cls,
        query: str,
        endpoint: str,
        country_codes: str,
        user_agent: str,
        timeout_seconds: int,
    ) -> tuple[LocationCandidate, ...]:
        params = {
            "format": "jsonv2",
            "limit": 5,
            "dedupe": 1,
            "addressdetails": 0,
            "accept-language": "vi,en",
            "q": query,
        }
        if country_codes:
            params["countrycodes"] = country_codes

        with cls._request_lock:
            wait_seconds = cls._next_request_at - time.monotonic()
            if wait_seconds > 0:
                time.sleep(wait_seconds)
            cls._next_request_at = time.monotonic() + 1.0
            try:
                request = Request(
                    f"{endpoint}?{urlencode(params)}",
                    headers={"Accept": "application/json", "User-Agent": user_agent},
                )
                with urlopen(request, timeout=timeout_seconds) as response:  # nosec B310: configured HTTPS endpoint
                    payload: list[dict[str, Any]] = json.loads(response.read().decode("utf-8"))
            except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
                raise LocationLookupError("Không thể tìm vị trí lúc này. Vui lòng thử lại sau.") from error

        candidates: list[LocationCandidate] = []
        for item in payload:
            try:
                display_name = str(item["display_name"]).strip()
                latitude = float(item["lat"])
                longitude = float(item["lon"])
                candidates.append(
                    LocationCandidate(
                        display_name=display_name,
                        latitude=latitude,
                        longitude=longitude,
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
        return tuple(candidates)

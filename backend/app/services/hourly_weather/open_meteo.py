from __future__ import annotations

import json
import socket
from dataclasses import dataclass
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


HOURLY_VARIABLES = (
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "precipitation_probability",
    "rain",
    "showers",
    "wind_speed_10m",
    "wind_gusts_10m",
    "shortwave_radiation",
    "et0_fao_evapotranspiration",
    "vapour_pressure_deficit",
    "cloud_cover",
    "weather_code",
)


class HourlyWeatherProviderError(RuntimeError):
    pass


class HourlyWeatherRateLimited(HourlyWeatherProviderError):
    pass


class HourlyWeatherTransientError(HourlyWeatherProviderError):
    pass


@dataclass(frozen=True)
class OpenMeteoResponse:
    payload: dict
    request_url: str


Transport = Callable[[str, float], bytes]


def _urllib_transport(url: str, timeout: float) -> bytes:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "AgroWeatherDecisionEngine/1.0"})
    try:
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 - URL is settings-controlled
            return response.read()
    except HTTPError as error:
        if error.code == 429:
            raise HourlyWeatherRateLimited("Open-Meteo rate limit reached.") from error
        if 500 <= error.code <= 599:
            raise HourlyWeatherTransientError(f"Open-Meteo returned HTTP {error.code}.") from error
        raise HourlyWeatherProviderError(f"Open-Meteo returned HTTP {error.code}.") from error
    except (TimeoutError, socket.timeout, URLError) as error:
        raise HourlyWeatherTransientError("Open-Meteo did not respond before the configured timeout.") from error


class OpenMeteoClient:
    """Small standard-library client so no credential or SDK is needed."""

    def __init__(self, endpoint: str, timezone_name: str, transport: Transport | None = None) -> None:
        self.endpoint = endpoint
        self.timezone_name = timezone_name
        self.transport = transport or _urllib_transport

    def fetch(self, latitude: float, longitude: float, hours: int, timeout_seconds: float) -> OpenMeteoResponse:
        query = urlencode(
            {
                "latitude": f"{latitude:.6f}",
                "longitude": f"{longitude:.6f}",
                "hourly": ",".join(HOURLY_VARIABLES),
                "forecast_hours": hours,
                "timezone": self.timezone_name,
                "temperature_unit": "celsius",
                "wind_speed_unit": "ms",
                "precipitation_unit": "mm",
            }
        )
        url = f"{self.endpoint}?{query}"
        try:
            body = self.transport(url, timeout_seconds)
            payload = json.loads(body.decode("utf-8"))
        except HourlyWeatherProviderError:
            raise
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as error:
            raise HourlyWeatherProviderError("Open-Meteo returned an invalid JSON response.") from error
        if not isinstance(payload, dict) or not isinstance(payload.get("hourly"), dict):
            reason = payload.get("reason") if isinstance(payload, dict) else None
            raise HourlyWeatherProviderError(f"Open-Meteo response has no hourly data{': ' + str(reason) if reason else ''}.")
        return OpenMeteoResponse(payload=payload, request_url=url)

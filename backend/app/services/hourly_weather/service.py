from __future__ import annotations

import threading
import time
import hashlib
import json
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from app.core.config import Settings, get_settings
from app.core.runtime_control import DistributedRuntimeCache, runtime_cache
from app.schemas.hourly_weather import HourlyWeatherContextResponse
from app.services.hourly_weather.insights import hourly_insights
from app.services.hourly_weather.normalizer import normalize_hourly
from app.services.hourly_weather.open_meteo import (
    HourlyWeatherProviderError,
    HourlyWeatherRateLimited,
    HourlyWeatherTransientError,
    OpenMeteoClient,
)
from app.services.hourly_weather.snapshot import HourlySnapshotStore, HourlySnapshotUnavailable


@dataclass
class _CachedHourly:
    response: HourlyWeatherContextResponse
    expires_monotonic: float


class _MinuteRateLimiter:
    def __init__(self) -> None:
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self, limit: int) -> bool:
        now = time.monotonic()
        with self._lock:
            while self._calls and self._calls[0] <= now - 60:
                self._calls.popleft()
            if len(self._calls) >= limit:
                return False
            self._calls.append(now)
            return True


class HourlyWeatherService:
    """Serve scheduled snapshots first, with distributed cache and live fallback."""

    _cache: dict[tuple[float, float, int, str], _CachedHourly] = {}
    _cache_lock = threading.Lock()
    _rate_limiter = _MinuteRateLimiter()

    def __init__(
        self,
        settings: Settings | None = None,
        client: OpenMeteoClient | None = None,
        snapshot_store: HourlySnapshotStore | None = None,
        distributed_cache: DistributedRuntimeCache | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.client = client or OpenMeteoClient(
            self.settings.hourly_weather_provider_url,
            self.settings.hourly_weather_timezone,
        )
        self.snapshot_store = snapshot_store
        self.distributed_cache = distributed_cache or (
            runtime_cache if settings is None else DistributedRuntimeCache(self.settings)
        )

    @classmethod
    def clear_cache(cls) -> None:
        with cls._cache_lock:
            cls._cache.clear()

    def get_forecast(
        self, latitude: float, longitude: float, hours: int | None = None
    ) -> HourlyWeatherContextResponse:
        requested_hours = min(
            hours or self.settings.hourly_weather_default_hours,
            self.settings.hourly_weather_max_hours,
        )
        # forecast_hours counts points from the current provider hour. The same
        # count requested after an hour rollover has a different endpoint.
        reference = self.clock().astimezone(timezone.utc)
        anchor = reference.replace(minute=0, second=0, microsecond=0)
        key = (round(latitude, 4), round(longitude, 4), requested_hours, anchor.isoformat())
        # v2 adds acquisition identity. Old cached objects cannot satisfy the
        # new source gate; use a new namespace instead of asking users to refresh
        # the same unverifiable cached response until its TTL expires.
        distributed_key = f"hourly:v2:{key[0]:.4f}:{key[1]:.4f}:{requested_hours}:{key[3]}"
        now = time.monotonic()
        with self._cache_lock:
            cached = self._cache.get(key)
        if cached and cached.expires_monotonic > now and self._data_fresh(cached.response, reference):
            return cached.response.model_copy(update={"cache_status": "cached"})

        with self._cache_lock:
            previous = self._cache.get((*key[:3], (anchor-timedelta(hours=1)).isoformat()))
        prior = cached or previous
        stale_candidate = prior.response.model_copy(
            update={"status": "stale", "cache_status": "stale"}) if prior else None
        distributed = self.distributed_cache.get_json(distributed_key)
        if distributed is not None:
            try:
                distributed_response = HourlyWeatherContextResponse.model_validate(distributed.payload)
            except ValueError:
                distributed_response = None
            if (distributed_response is not None and distributed.state == "fresh"
                    and self._data_fresh(distributed_response, reference)):
                self._remember_local(key, distributed_response)
                return distributed_response.model_copy(update={"cache_status": "cached"})
            if distributed_response is not None:
                stale_candidate = distributed_response.model_copy(
                    update={"status": "stale", "cache_status": "stale"}
                )

        # Normal production path: read the scheduler's immutable snapshot.
        # This prevents a pod cold start or Redis restart from stampeding the
        # third-party provider.
        if getattr(self.settings, "hourly_weather_snapshot_serve_enabled", False):
            try:
                snapshot_store = self.snapshot_store or HourlySnapshotStore(self.settings)
                snapshot = snapshot_store.get_forecast(latitude, longitude, requested_hours)
                if snapshot.status != "stale" or not getattr(
                    self.settings, "hourly_weather_live_fallback_enabled", True
                ):
                    self._remember(key, distributed_key, snapshot)
                    return snapshot
                stale_candidate = snapshot
            except HourlySnapshotUnavailable:
                pass

        if not self.settings.hourly_weather_enabled:
            return stale_candidate or self._unavailable(
                latitude,
                longitude,
                requested_hours,
                "Dự báo giờ bên ngoài đang được tắt bởi cấu hình.",
            )
        if not getattr(self.settings, "hourly_weather_live_fallback_enabled", True):
            return stale_candidate or self._unavailable(
                latitude,
                longitude,
                requested_hours,
                "Snapshot giờ chưa sẵn sàng và live fallback bị tắt để bảo vệ request production.",
            )

        distributed_allowed = self.distributed_cache.allow(
            "hourly-provider", self.settings.hourly_weather_rate_limit_per_minute
        )
        locally_allowed = self._rate_limiter.allow(self.settings.hourly_weather_rate_limit_per_minute)
        if distributed_allowed is False or (distributed_allowed is None and not locally_allowed):
            return stale_candidate or self._unavailable(
                latitude,
                longitude,
                requested_hours,
                "Đã đạt giới hạn gọi nhà cung cấp trong một phút; dữ liệu không được ước đoán.",
            )
        try:
            result = self._fetch_with_retry(latitude, longitude, requested_hours)
        except (HourlyWeatherProviderError, ValueError) as error:
            if stale_candidate:
                return stale_candidate.model_copy(
                    update={
                        "status": "stale",
                        "cache_status": "stale",
                        "limitations": [
                            *stale_candidate.limitations,
                            f"Không thể làm mới Open-Meteo: {error}",
                        ],
                    }
                )
            return self._unavailable(
                latitude,
                longitude,
                requested_hours,
                f"Không thể tải dự báo giờ Open-Meteo: {error}",
            )

        fetched_at = self.clock().astimezone(timezone.utc)
        expires_at = fetched_at + timedelta(seconds=self.settings.hourly_weather_cache_ttl_seconds)
        points, missing = normalize_hourly(result.payload, self.settings.hourly_weather_timezone)
        status = "available" if not missing else "partial"
        response = HourlyWeatherContextResponse(
            status=status,
            requested_latitude=latitude,
            requested_longitude=longitude,
            provider_latitude=_as_number(result.payload.get("latitude")),
            provider_longitude=_as_number(result.payload.get("longitude")),
            timezone=str(result.payload.get("timezone") or self.settings.hourly_weather_timezone),
            fetched_at=fetched_at,
            expires_at=expires_at,
            hours_requested=requested_hours,
            cache_status="fresh",
            provider_payload_sha256=hashlib.sha256(json.dumps(result.payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
            provider_request_url=result.request_url,
            snapshot_id='open-meteo:'+fetched_at.isoformat(),
            points=points,
            insights=hourly_insights(
                points,
                self.settings.hourly_weather_timezone,
                self.settings.hourly_weather_rainy_hour_min_mm,
            ),
            missing_variables=missing,
            limitations=[
                "Nguồn giờ: Open-Meteo Forecast API; dữ liệu là dự báo, không phải quan trắc tại ruộng.",
                "Tọa độ nhà cung cấp có thể là ô lưới gần vị trí yêu cầu.",
                *(
                    ["Một số biến giờ không có trong phản hồi; giá trị thiếu được giữ là unavailable."]
                    if missing
                    else []
                ),
            ],
        )
        self._remember(key, distributed_key, response)
        return response

    def _remember(
        self,
        local_key: tuple[float, float, int, str],
        distributed_key: str,
        response: HourlyWeatherContextResponse,
    ) -> None:
        self._remember_local(local_key, response)
        remaining = self._remaining_fresh_seconds(response)
        if remaining < 1 or response.status not in {"available", "partial"}:
            return
        self.distributed_cache.set_json(
            distributed_key,
            response.model_dump(mode="json"),
            int(remaining),
            getattr(self.settings, "hourly_weather_stale_ttl_seconds", 21600),
        )

    def _remember_local(
        self, key: tuple[float, float, int, str], response: HourlyWeatherContextResponse
    ) -> None:
        with self._cache_lock:
            if len(self._cache) >= self.settings.hourly_weather_cache_max_entries:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = _CachedHourly(
                response=response,
                expires_monotonic=time.monotonic() + self._remaining_fresh_seconds(response),
            )

    @staticmethod
    def _data_fresh(response: HourlyWeatherContextResponse, reference: datetime) -> bool:
        return response.status in {"available", "partial"} and (
            response.expires_at is None or response.expires_at > reference)

    def _remaining_fresh_seconds(self, response: HourlyWeatherContextResponse) -> float:
        ttl = self.settings.hourly_weather_cache_ttl_seconds
        if response.expires_at is not None:
            ttl = min(ttl, (response.expires_at - self.clock()).total_seconds())
        return max(0, ttl)

    def _fetch_with_retry(self, latitude: float, longitude: float, hours: int):
        last_error: HourlyWeatherProviderError | None = None
        for attempt in range(self.settings.hourly_weather_max_retries + 1):
            try:
                return self.client.fetch(
                    latitude,
                    longitude,
                    hours,
                    self.settings.hourly_weather_timeout_seconds,
                )
            except HourlyWeatherRateLimited:
                raise
            except HourlyWeatherTransientError as error:
                last_error = error
                if attempt < self.settings.hourly_weather_max_retries:
                    time.sleep(self.settings.hourly_weather_retry_seconds * (2**attempt))
            except HourlyWeatherProviderError:
                raise
        raise last_error or HourlyWeatherProviderError("Open-Meteo fetch failed.")

    @staticmethod
    def _unavailable(
        latitude: float, longitude: float, hours: int, limitation: str
    ) -> HourlyWeatherContextResponse:
        return HourlyWeatherContextResponse(
            status="unavailable",
            requested_latitude=latitude,
            requested_longitude=longitude,
            hours_requested=hours,
            cache_status="unavailable",
            limitations=[limitation],
        )


def _as_number(value: object) -> float | None:
    return float(value) if isinstance(value, (float, int)) and not isinstance(value, bool) else None

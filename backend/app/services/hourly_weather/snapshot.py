"""Read immutable scheduled hourly snapshots from object storage.

The operational collector owns writes.  The API only follows the small fixed
``latest.json`` pointer, verifies the referenced manifest/raw checksums and
selects the nearest acquisition cell.  No bucket listing or live provider call
is required on the user request path.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from app.core.config import Settings, get_settings
from app.schemas.hourly_weather import HourlyWeatherContextResponse
from app.services.hourly_weather.insights import hourly_insights
from app.services.hourly_weather.normalizer import normalize_hourly
from app.services.object_store import ObjectStore, ObjectStoreError


UTC = timezone.utc
GRID_PATTERN = re.compile(r"^lat_(?P<lat>m?[0-9]+p[0-9]+)_lon_(?P<lon>m?[0-9]+p[0-9]+)$")


class HourlySnapshotUnavailable(RuntimeError):
    pass


def _coordinate(token: str) -> float:
    sign = -1.0 if token.startswith("m") else 1.0
    value = token[1:] if token.startswith("m") else token
    return sign * float(value.replace("p", "."))


def _grid_coordinates(grid_id: str) -> tuple[float, float] | None:
    match = GRID_PATTERN.match(grid_id)
    if not match:
        return None
    return _coordinate(match.group("lat")), _coordinate(match.group("lon"))


def _json_object(content: bytes, label: str) -> dict[str, Any]:
    try:
        value = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HourlySnapshotUnavailable(f"Invalid {label} JSON") from error
    if not isinstance(value, dict):
        raise HourlySnapshotUnavailable(f"Invalid {label} object")
    return value


class HourlySnapshotStore:
    def __init__(
        self,
        settings: Settings | None = None,
        store: ObjectStore | Any | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.store = store or ObjectStore()
        self.clock = clock or (lambda: datetime.now(UTC))

    def get_forecast(self, latitude: float, longitude: float, hours: int) -> HourlyWeatherContextResponse:
        prefix = self.settings.hourly_weather_snapshot_prefix.rstrip("/")
        try:
            latest = _json_object(self.store.get_bytes(f"{prefix}/latest.json"), "latest pointer")
            if latest.get("status") != "complete":
                raise HourlySnapshotUnavailable("Latest hourly snapshot is incomplete")
            manifest_bytes = self.store.get_bytes(str(latest["manifest_path"]))
            expected_manifest_sha = str(latest.get("manifest_sha256") or "")
            if expected_manifest_sha and hashlib.sha256(manifest_bytes).hexdigest() != expected_manifest_sha:
                raise HourlySnapshotUnavailable("Hourly manifest checksum mismatch")
            manifest = _json_object(manifest_bytes, "manifest")
            selected = self._nearest_object(manifest, latitude, longitude)
            provenance = _json_object(
                self.store.get_bytes(str(selected["provenance_path"])),
                "provenance",
            )
            raw_compressed = self.store.get_bytes(str(provenance["raw_path"]))
            raw_json = gzip.decompress(raw_compressed)
            expected_raw_sha = str(provenance.get("raw_sha256") or "")
            if expected_raw_sha and hashlib.sha256(raw_json).hexdigest() != expected_raw_sha:
                raise HourlySnapshotUnavailable("Hourly raw snapshot checksum mismatch")
            payload = _json_object(raw_json, "raw forecast")
        except HourlySnapshotUnavailable:
            raise
        except (KeyError, TypeError, ValueError, OSError, ObjectStoreError) as error:
            raise HourlySnapshotUnavailable("Hourly snapshot cannot be read safely") from error

        points, missing = normalize_hourly(payload, self.settings.hourly_weather_timezone)
        now = self.clock().astimezone(UTC)
        # A snapshot can outlive its earliest forecast hours. Never return
        # past points merely because they occur first in the immutable file.
        points = [point for point in points if point.valid_time >= now][:hours]
        if not points:
            raise HourlySnapshotUnavailable("Hourly snapshot has no future points")
        fetched_at = self._utc(provenance.get("fetched_at") or latest.get("collected_at"))
        age_seconds = max(0.0, (now - fetched_at).total_seconds())
        stale = age_seconds > self.settings.hourly_weather_snapshot_max_age_seconds
        provider_coordinates = provenance.get("provider_coordinates") or {}
        status = "stale" if stale else ("partial" if missing or len(points) < hours else "available")
        limitations = [
            "Dữ liệu giờ được phục vụ từ snapshot Open-Meteo đã thu thập trước; request người dùng không gọi trực tiếp nhà cung cấp.",
            "Tọa độ là ô lưới thu thập gần nhất và dữ liệu vẫn là dự báo, không phải quan trắc tại ruộng.",
        ]
        if stale:
            limitations.append("Snapshot giờ đã quá giới hạn freshness; chỉ trả để tham khảo kèm trạng thái stale.")
        if missing:
            limitations.append("Một số biến giờ bị thiếu trong snapshot và được giữ là unavailable.")
        return HourlyWeatherContextResponse(
            status=status,
            requested_latitude=latitude,
            requested_longitude=longitude,
            provider_latitude=self._number(provider_coordinates.get("latitude")),
            provider_longitude=self._number(provider_coordinates.get("longitude")),
            timezone=str(provenance.get("timezone") or self.settings.hourly_weather_timezone),
            fetched_at=fetched_at,
            expires_at=fetched_at + timedelta(seconds=self.settings.hourly_weather_snapshot_max_age_seconds),
            hours_requested=hours,
            cache_status="stale" if stale else "fresh",
            provider_payload_sha256=hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
            provider_request_url=provenance.get('request_url'),
            snapshot_id=str(selected['provenance_path']),
            points=points,
            insights=hourly_insights(
                points,
                self.settings.hourly_weather_timezone,
                self.settings.hourly_weather_rainy_hour_min_mm,
            ),
            missing_variables=missing,
            limitations=limitations,
        )

    def _nearest_object(self, manifest: dict[str, Any], latitude: float, longitude: float) -> dict[str, Any]:
        candidates: list[tuple[float, dict[str, Any]]] = []
        for item in manifest.get("objects") or []:
            if not isinstance(item, dict):
                continue
            coordinates = _grid_coordinates(str(item.get("grid_id") or ""))
            if coordinates is None or not item.get("provenance_path"):
                continue
            distance = math.hypot(latitude - coordinates[0], longitude - coordinates[1])
            candidates.append((distance, item))
        if not candidates:
            raise HourlySnapshotUnavailable("Hourly manifest has no usable grid objects")
        distance, selected = min(candidates, key=lambda value: value[0])
        if distance > self.settings.hourly_weather_snapshot_max_grid_distance_degrees:
            raise HourlySnapshotUnavailable("Requested location is outside hourly snapshot coverage")
        return selected

    @staticmethod
    def _utc(value: object) -> datetime:
        if not value:
            raise HourlySnapshotUnavailable("Hourly snapshot has no collection time")
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise HourlySnapshotUnavailable("Hourly snapshot time has no timezone")
        return parsed.astimezone(UTC)

    @staticmethod
    def _number(value: object) -> float | None:
        return float(value) if isinstance(value, (float, int)) and not isinstance(value, bool) else None

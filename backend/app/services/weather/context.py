from __future__ import annotations

import json
import math
from datetime import datetime, timezone

from app.core.config import get_settings
from app.repositories.weather import WeatherRepository
from app.schemas.weather import ForecastValueResponse, WeatherContextResponse


EXPECTED_TARGETS = {"10u", "10v", "2d", "2t", "ssr", "str", "tp"}
# ``tp`` and ``ssr`` are accumulated non-negative physical quantities. A
# statistical correction may still produce a negative extrapolation. Keep
# that stored result intact for audit/model work, but never present it as a
# usable forecast value to an operator or chat response.
NON_NEGATIVE_TARGETS = {"tp", "ssr"}
LOCAL_TIMEZONE_NAME = "Asia/Ho_Chi_Minh"


def _as_utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _haversine_km(latitude_a: float, longitude_a: float, latitude_b: float, longitude_b: float) -> float:
    radius_km = 6371.0088
    phi_a, phi_b = math.radians(latitude_a), math.radians(latitude_b)
    delta_phi = math.radians(latitude_b - latitude_a)
    delta_lambda = math.radians(longitude_b - longitude_a)
    value = math.sin(delta_phi / 2) ** 2 + math.cos(phi_a) * math.cos(phi_b) * math.sin(delta_lambda / 2) ** 2
    return 2 * radius_km * math.asin(math.sqrt(value))


class WeatherContextService:
    """Reads one persisted forecast run; it never executes the ML model during chat."""

    def __init__(self, repository: WeatherRepository):
        self.repository = repository
        self.settings = get_settings()
        geography = json.loads(self.settings.geography_metadata_path.read_text(encoding="utf-8"))
        self.bounds = geography["retrieval_area"]

    def in_service_area(self, latitude: float, longitude: float) -> bool:
        return (
            self.bounds["south"] <= latitude <= self.bounds["north"]
            and self.bounds["west"] <= longitude <= self.bounds["east"]
        )

    @staticmethod
    def _window_kwargs(start: datetime, end: datetime) -> dict:
        return {
            "requested_start": _as_utc(start),
            "requested_end": _as_utc(end),
            "requested_timezone": LOCAL_TIMEZONE_NAME,
        }

    @staticmethod
    def _values_matching_window(values, start: datetime, end: datetime) -> tuple[list, set[str]]:
        """Keep all valid weather evidence that intersects a requested window.

        Instantaneous values must occur inside the window. Accumulated values
        are retained whenever their stored interval intersects it, including a
        partial overlap. The caller exposes the original interval and overlap
        coverage; it must never apportion an accumulated value to the smaller
        requested interval.
        """
        selected: list = []
        partial_accumulation_targets: set[str] = set()
        for value in values:
            interval_start = _as_utc(value.interval_start)
            interval_end = _as_utc(value.interval_end)
            if interval_start == interval_end:
                if start <= _as_utc(value.valid_time) <= end:
                    selected.append(value)
            elif interval_start < end and interval_end > start:
                selected.append(value)
                if not (start <= interval_start and interval_end <= end):
                    partial_accumulation_targets.add(value.target)
        return selected, partial_accumulation_targets

    def get_context(
        self, latitude: float, longitude: float, start: datetime, end: datetime
    ) -> WeatherContextResponse:
        start_utc, end_utc = _as_utc(start), _as_utc(end)
        window_kwargs = self._window_kwargs(start_utc, end_utc)
        if not self.in_service_area(latitude, longitude):
            return WeatherContextResponse(
                status="outside_service_area",
                coverage="none",
                limitations=["Vị trí nằm ngoài vùng lưới phục vụ Bình Định cũ / Gia Lai theo dữ liệu nghiên cứu."],
                **window_kwargs,
            )
        grids = self.repository.grids()
        if not grids:
            return WeatherContextResponse(
                status="missing",
                coverage="none",
                limitations=["Chưa có lưới forecast đã nhập cho vùng phục vụ."],
                **window_kwargs,
            )
        grid = min(grids, key=lambda item: _haversine_km(latitude, longitude, item.latitude, item.longitude))
        distance = _haversine_km(latitude, longitude, grid.latitude, grid.longitude)
        grid_kwargs = {
            "grid_id": grid.grid_id,
            "grid_latitude": grid.latitude,
            "grid_longitude": grid.longitude,
            "distance_km": round(distance, 3),
        }
        runs = self.repository.ready_runs()
        if not runs:
            return WeatherContextResponse(
                status="missing",
                coverage="none",
                limitations=["Chưa có forecast run hoàn tất; thời tiết không được suy diễn."],
                **window_kwargs,
                **grid_kwargs,
            )

        # Never fall back to an older run when the current run lacks suitable
        # values. That would make an old forecast look like a current answer.
        run = runs[0]
        candidates = self.repository.values_for_run(run.run_id, grid.grid_id, start_utc, end_utc)
        values, partial_accumulation_targets = self._values_matching_window(candidates, start_utc, end_utc)
        # Legacy runs can predate the importer-side physical guard. Keep their
        # coverage and clamp only their response representation.
        legacy_invalid_targets = {
            value.target
            for value in values
            if value.target in NON_NEGATIVE_TARGETS and value.corrected_value < 0
        }
        legacy_raw_invalid_targets = {
            value.target
            for value in values
            if value.target in NON_NEGATIVE_TARGETS and value.raw_value < 0
        }
        constrained_targets = {
            value.target
            for value in values
            if isinstance(value.quality_flags, dict) and value.quality_flags.get("physical_constraint_applied")
        }
        run_time = _as_utc(run.run_time)
        run_kwargs = {
            "forecast_run_id": run.run_id,
            "run_time": run_time,
            "model_version": run.model_version,
            "source": run.source,
        }
        if not values:
            limitations = ["Cơ sở dữ liệu có forecast, nhưng không có giá trị tức thời trong hoặc khoảng tích lũy giao với thời gian đã hỏi."]
            return WeatherContextResponse(
                status="missing",
                coverage="none",
                limitations=limitations,
                **window_kwargs,
                **grid_kwargs,
                **run_kwargs,
            )
        return self._response_for_run(
            run,
            grid_kwargs,
            values,
            partial_accumulation_targets,
            start_utc,
            end_utc,
            legacy_invalid_targets,
            legacy_raw_invalid_targets,
            constrained_targets,
        )

    def _response_for_run(
        self,
        run,
        grid_kwargs: dict,
        values,
        partial_accumulation_targets: set[str],
        requested_start: datetime,
        requested_end: datetime,
        legacy_invalid_targets: set[str] | None = None,
        legacy_raw_invalid_targets: set[str] | None = None,
        constrained_targets: set[str] | None = None,
    ) -> WeatherContextResponse:
        now = datetime.now(timezone.utc)
        run_time = _as_utc(run.run_time)
        age_hours = (now - run_time).total_seconds() / 3600
        stale = age_hours > self.settings.weather_stale_after_hours
        present_targets = {value.target for value in values}
        coverage = "complete" if EXPECTED_TARGETS.issubset(present_targets) and not partial_accumulation_targets else "partial"
        status = "stale" if stale else ("available" if coverage == "complete" else "partial")
        limitations: list[str] = []
        if stale:
            limitations.append("Forecast run đã quá ngưỡng mới dữ liệu cấu hình; chỉ hiển thị để tham khảo.")
        if False and legacy_invalid_targets:  # superseded by the response-time guard below
            labels = {"tp": "mưa tích lũy", "ssr": "bức xạ mặt trời tích lũy"}
            named = ", ".join(labels.get(target, target) for target in sorted(legacy_invalid_targets))
            limitations.append(
                f"Có giá trị hiệu chỉnh âm không hợp lý về vật lý cho {named}; các giá trị đó không được dùng trong trả lời."
            )
        if legacy_invalid_targets:
            named = ", ".join(sorted(legacy_invalid_targets))
            limitations.append(
                f"Giá trị hiệu chỉnh âm kế thừa của {named} được chặn về 0 ở tầng phản hồi; cần replay để lưu audit bền vững."
            )
        if legacy_raw_invalid_targets:
            named = ", ".join(sorted(legacy_raw_invalid_targets))
            limitations.append(
                f"Giá trị nguồn âm kế thừa của {named} được chặn về 0 ở tầng phản hồi; cần import lại từ nguồn đã kiểm tra để lưu audit bền vững."
            )
        if constrained_targets:
            named = ", ".join(sorted(constrained_targets))
            limitations.append(
                f"MOS physical guard clipped below-zero accumulated values for {named} to zero; the unguarded prediction is retained in quality metadata for audit."
            )
        if coverage == "partial" and not EXPECTED_TARGETS.issubset(present_targets):
            limitations.append("Forecast thiếu một số biến dự kiến cho thời gian bạn hỏi.")
        if "tp" in partial_accumulation_targets:
            limitations.append(
                "Lượng mưa được lưu theo các khoảng tích lũy; các khoảng giao một phần vẫn được hiển thị nguyên vẹn, không được phân bổ thành lượng mưa riêng cho thời gian hỏi."
            )
        elif partial_accumulation_targets:
            limitations.append("Một số biến tích lũy chỉ giao một phần thời gian hỏi; hệ thống hiển thị nguyên khoảng và không chia tỷ lệ giá trị.")
        return WeatherContextResponse(
            status=status,
            coverage=coverage,
            limitations=limitations,
            requested_start=requested_start,
            requested_end=requested_end,
            requested_timezone=LOCAL_TIMEZONE_NAME,
            **grid_kwargs,
            forecast_run_id=run.run_id,
            run_time=run_time,
            model_version=run.model_version,
            source=run.source,
            values=[
                ForecastValueResponse(
                    target=value.target,
                    raw_value=(
                        0.0
                        if value.target in NON_NEGATIVE_TARGETS and value.raw_value < 0
                        else value.raw_value
                    ),
                    corrected_value=(
                        0.0
                        if value.target in NON_NEGATIVE_TARGETS and value.corrected_value < 0
                        else value.corrected_value
                    ),
                    unit=value.unit,
                    valid_time=_as_utc(value.valid_time),
                    interval_start=_as_utc(value.interval_start),
                    interval_end=_as_utc(value.interval_end),
                    lead_time_hours=value.lead_time_hours,
                    quality_flags={
                        **(value.quality_flags or {}),
                        **(
                            {
                                "physical_constraint_applied": True,
                                "physical_constraint_reason": "legacy_response_non_negative_clamp",
                            }
                            if value.target in legacy_invalid_targets and value.corrected_value < 0
                            else {}
                        ),
                        **(
                            {
                                "source_physical_constraint_applied": True,
                                "source_physical_constraint_reason": "legacy_response_non_negative_source_clamp",
                            }
                            if value.target in legacy_raw_invalid_targets and value.raw_value < 0
                            else {}
                        ),
                    },
                )
                for value in values
            ],
        )

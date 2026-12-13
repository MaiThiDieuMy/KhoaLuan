from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from app.schemas.hourly_weather import (
    HourlyWeatherContextResponse,
    WeatherOverlapComparison,
    WeatherResolutionContext,
    WeatherResolutionSegment,
)
from app.schemas.weather import ForecastValueResponse, WeatherContextResponse


ONE_HOUR = timedelta(hours=1)


def _utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _converted(value: ForecastValueResponse, target: str) -> tuple[float, str] | None:
    unit = value.unit.strip().lower().replace(" ", "")
    number = value.corrected_value
    if target == "tp":
        if unit == "m":
            return number * 1000.0, "mm"
        if unit in {"mm", "kgm**-2", "kgm-2"}:
            return number, "mm"
        return None
    if target == "2t":
        if unit in {"k", "kelvin"}:
            return number - 273.15, "degC"
        if unit in {"c", "degc", "celsius", "°c"}:
            return number, "degC"
        return None
    if target in {"ssr", "str"}:
        return (number, "J m-2") if unit.startswith("j") else None
    if target in {"10u", "10v"}:
        return (number, "m s-1") if unit in {"ms**-1", "ms-1", "m/s", "m.s-1"} else None
    return number, value.unit


def _complete_hourly_block(points, start: datetime, end: datetime) -> tuple[list, int]:
    expected = int((end - start).total_seconds() // 3600)
    if expected <= 0 or start + expected * ONE_HOUR != end:
        return [], 0
    by_interval = {
        (_utc(point.precipitation_interval_start), _utc(point.precipitation_interval_end)): point
        for point in points
    }
    found = []
    cursor = start
    while cursor < end:
        point = by_interval.get((cursor, cursor + ONE_HOUR))
        if point is not None:
            found.append(point)
        cursor += ONE_HOUR
    return (found if len(found) == expected else []), len(found)


def _mos_blocks(values: list[ForecastValueResponse]) -> list[tuple[datetime, datetime, dict[str, ForecastValueResponse]]]:
    blocks: dict[tuple[datetime, datetime], dict[str, ForecastValueResponse]] = {}
    for value in values:
        if value.target not in {"tp", "ssr"}:
            continue
        start, end = _utc(value.interval_start), _utc(value.interval_end)
        if start < end:
            blocks.setdefault((start, end), {})[value.target] = value
    return [(start, end, blocks[(start, end)]) for start, end in sorted(blocks)]


def _instant_values(values: list[ForecastValueResponse]) -> dict[tuple[str, datetime], ForecastValueResponse]:
    return {(value.target, _utc(value.valid_time)): value for value in values}


def _comparison(
    start: datetime,
    end: datetime,
    block: dict[str, ForecastValueResponse],
    mos_instants: dict[tuple[str, datetime], ForecastValueResponse],
    hourly: HourlyWeatherContextResponse,
) -> WeatherOverlapComparison:
    expected = int((end - start).total_seconds() // 3600)
    selected, available = _complete_hourly_block(hourly.points, start, end)
    result = WeatherOverlapComparison(
        interval_start=start,
        interval_end=end,
        expected_hourly_points=expected,
        available_hourly_points=available,
        status="complete" if selected else "incomplete",
        not_comparable_targets=["2d", "str", "et0"],
    )
    if not selected:
        return result

    precipitation = [point.precipitation_mm for point in selected]
    mos_tp = _converted(block["tp"], "tp") if "tp" in block else None
    if mos_tp and all(value is not None for value in precipitation):
        hourly_tp = sum(float(value) for value in precipitation if value is not None)
        result.hourly_precipitation_mm = hourly_tp
        result.mos_precipitation_mm = mos_tp[0]
        result.precipitation_delta_mm = hourly_tp - mos_tp[0]

    radiation = [point.shortwave_radiation_w_m2 for point in selected]
    mos_ssr = _converted(block["ssr"], "ssr") if "ssr" in block else None
    if mos_ssr and all(value is not None for value in radiation):
        hourly_ssr = sum(float(value) * 3600.0 for value in radiation if value is not None)
        result.hourly_ssr_j_m2 = hourly_ssr
        result.mos_ssr_j_m2 = mos_ssr[0]
        result.ssr_delta_j_m2 = hourly_ssr - mos_ssr[0]

    endpoint = next((point for point in selected if _utc(point.valid_time) == end), None)
    mos_temperature = mos_instants.get(("2t", end))
    converted_temperature = _converted(mos_temperature, "2t") if mos_temperature else None
    if endpoint and endpoint.temperature_c is not None and converted_temperature:
        result.hourly_temperature_c = endpoint.temperature_c
        result.mos_temperature_c = converted_temperature[0]
        result.temperature_delta_c = endpoint.temperature_c - converted_temperature[0]

    mos_u = mos_instants.get(("10u", end))
    mos_v = mos_instants.get(("10v", end))
    converted_u = _converted(mos_u, "10u") if mos_u else None
    converted_v = _converted(mos_v, "10v") if mos_v else None
    if endpoint and endpoint.wind_speed_m_s is not None and converted_u and converted_v:
        mos_speed = math.hypot(converted_u[0], converted_v[0])
        result.hourly_wind_speed_m_s = endpoint.wind_speed_m_s
        result.mos_wind_speed_m_s = mos_speed
        result.wind_speed_delta_m_s = endpoint.wind_speed_m_s - mos_speed
    return result


def build_weather_resolution(
    mos: WeatherContextResponse,
    hourly: HourlyWeatherContextResponse,
) -> WeatherResolutionContext:
    """Route temporal resolution without fabricating an hourly MOS series."""

    hourly_ready = hourly.status in {"available", "partial", "stale"} and bool(hourly.points)
    mos_ready = mos.status in {"available", "partial", "stale"} and bool(mos.values)
    if not hourly_ready and not mos_ready:
        return WeatherResolutionContext(
            status="unavailable",
            limitations=["Neither hourly forecast nor six-hour MOS contains usable values."],
        )

    requested_start = _utc(mos.requested_start) if mos.requested_start else None
    requested_end = _utc(mos.requested_end) if mos.requested_end else None
    mos_starts = [_utc(value.interval_start) for value in mos.values]
    mos_ends = [_utc(value.interval_end) for value in mos.values]
    hourly_starts = [_utc(point.precipitation_interval_start) for point in hourly.points]
    hourly_ends = [_utc(point.valid_time) for point in hourly.points]
    source_starts = [*mos_starts, *hourly_starts]
    source_ends = [*mos_ends, *hourly_ends]
    horizon_start = max(requested_start, min(source_starts)) if requested_start else min(source_starts)
    horizon_end = min(requested_end, max(source_ends)) if requested_end else max(source_ends)

    segments: list[WeatherResolutionSegment] = []
    hourly_start = max(horizon_start, min(hourly_starts)) if hourly_ready else None
    hourly_end = min(horizon_end, max(hourly_ends)) if hourly_ready else None
    if mos_ready and (not hourly_ready or (hourly_start is not None and horizon_start < hourly_start)):
        before_end = hourly_start if hourly_start else horizon_end
        if horizon_start < before_end:
            segments.append(WeatherResolutionSegment(
                start=horizon_start,
                end=before_end,
                primary_source="ecmwf_open_data_mos",
                resolution_hours=6,
                allowed_use="Six-hour trend and interval context.",
                prohibited_use="Do not claim an exact event hour or divide accumulated fields into hourly values.",
            ))
    if hourly_ready and hourly_start and hourly_end and hourly_start < hourly_end:
        segments.append(WeatherResolutionSegment(
            start=hourly_start,
            end=hourly_end,
            primary_source="open_meteo_hourly",
            resolution_hours=1,
            allowed_use="Near-term event timing and complete hourly interval summaries.",
            prohibited_use="Do not describe this independent provider as MOS-corrected.",
        ))
    if mos_ready and hourly_end and hourly_end < horizon_end:
        segments.append(WeatherResolutionSegment(
            start=hourly_end,
            end=horizon_end,
            primary_source="ecmwf_open_data_mos",
            resolution_hours=6,
            allowed_use="Medium-range six-hour trend and interval context.",
            prohibited_use="Do not claim an exact event hour or interpolate a six-hour accumulation.",
        ))
    if mos_ready and not segments:
        segments.append(WeatherResolutionSegment(
            start=horizon_start,
            end=horizon_end,
            primary_source="ecmwf_open_data_mos",
            resolution_hours=6,
            allowed_use="Six-hour trend and interval context.",
            prohibited_use="Do not claim an exact event hour or interpolate accumulated fields.",
        ))

    comparisons = []
    if hourly_ready and mos_ready:
        instants = _instant_values(mos.values)
        for start, end, block in _mos_blocks(mos.values):
            if end <= min(hourly_starts) or start >= max(hourly_ends):
                continue
            comparisons.append(_comparison(start, end, block, instants, hourly))

    status = (
        "available"
        if hourly.status == "available" and mos.status == "available" and hourly_ready and mos_ready
        else "partial"
    )
    limitations = [
        "Hourly and MOS are independent forecasts; values are routed by horizon, not blended.",
        "Six-hour accumulated precipitation and radiation are never divided or interpolated into synthetic hourly values.",
        "Overlap deltas describe source agreement only; they are not observations and do not prove which source is more accurate.",
    ]
    if not hourly_ready:
        limitations.append("Hourly timing is unavailable; only six-hour MOS context may be used.")
    if not mos_ready:
        limitations.append("MOS medium-range context is unavailable; coverage ends with the hourly provider horizon.")
    return WeatherResolutionContext(
        status=status,
        hourly_until=max(hourly_ends) if hourly_ready else None,
        mos_until=max(mos_ends) if mos_ready else None,
        segments=segments,
        overlap_comparisons=comparisons,
        limitations=limitations,
    )

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from app.schemas.hourly_weather import HourlyWeatherInsight, HourlyWeatherPoint


def _max_point(points: list[HourlyWeatherPoint], field: str) -> HourlyWeatherPoint | None:
    candidates = [point for point in points if getattr(point, field) is not None]
    return max(candidates, key=lambda point: getattr(point, field)) if candidates else None


def _min_point(points: list[HourlyWeatherPoint], field: str) -> HourlyWeatherPoint | None:
    candidates = [point for point in points if getattr(point, field) is not None]
    return min(candidates, key=lambda point: getattr(point, field)) if candidates else None


def hourly_insights(
    points: list[HourlyWeatherPoint], timezone_name: str, rainy_hour_min_mm: float
) -> list[HourlyWeatherInsight]:
    """Describe forecast data deterministically, without inventing crop risk."""

    insights: list[HourlyWeatherInsight] = []
    rain_events: list[list[HourlyWeatherPoint]] = []
    active: list[HourlyWeatherPoint] = []
    for point in points:
        rainy = point.precipitation_mm is not None and point.precipitation_mm >= rainy_hour_min_mm
        contiguous = bool(active) and active[-1].precipitation_interval_end == point.precipitation_interval_start
        if rainy and (not active or contiguous):
            active.append(point)
        elif rainy:
            rain_events.append(active)
            active = [point]
        elif active:
            rain_events.append(active)
            active = []
    if active:
        rain_events.append(active)
    for event in rain_events:
        total = sum(point.precipitation_mm or 0.0 for point in event)
        maximum = _max_point(event, "precipitation_mm")
        probabilities = [point.precipitation_probability_percent for point in event if point.precipitation_probability_percent is not None]
        start, end = event[0].precipitation_interval_start, event[-1].precipitation_interval_end
        insights.append(HourlyWeatherInsight(
            kind="rain_event",
            title="Khoảng có mưa theo dự báo giờ",
            summary="Khoảng thời gian là ranh giới của các giờ có lượng mưa dự báo, không phải thời điểm quan sát mưa bắt đầu/kết thúc.",
            interval_start=start,
            interval_end=end,
            values={
                "total_precipitation_mm": round(total, 3),
                "maximum_hourly_precipitation_mm": maximum.precipitation_mm if maximum else None,
                "maximum_precipitation_probability_percent": max(probabilities) if probabilities else None,
            },
        ))
    high_temp, low_temp = _max_point(points, "temperature_c"), _min_point(points, "temperature_c")
    if high_temp or low_temp:
        insights.append(HourlyWeatherInsight(
            kind="temperature_extrema",
            title="Cực trị nhiệt độ theo dự báo giờ",
            summary="Đây là cực trị của dự báo giờ, chưa phải ngưỡng sinh trưởng hay ngưỡng stress theo tuổi cây.",
            values={
                "maximum_c": high_temp.temperature_c if high_temp else None,
                "maximum_at": high_temp.valid_time.isoformat() if high_temp else None,
                "minimum_c": low_temp.temperature_c if low_temp else None,
                "minimum_at": low_temp.valid_time.isoformat() if low_temp else None,
            },
        ))
    gust, wind = _max_point(points, "wind_gust_m_s"), _max_point(points, "wind_speed_m_s")
    if gust or wind:
        peak = gust or wind
        insights.append(HourlyWeatherInsight(
            kind="wind_peak",
            title="Gió 10 m theo dự báo giờ",
            summary="Tốc độ/gió giật ở độ cao 10 m không tự chứng minh tác động tại tán cây.",
            interval_start=peak.valid_time if peak else None,
            interval_end=peak.valid_time if peak else None,
            values={
                "maximum_wind_speed_m_s": wind.wind_speed_m_s if wind else None,
                "maximum_gust_m_s": gust.wind_gust_m_s if gust else None,
                "gust_at": gust.valid_time.isoformat() if gust else None,
            },
        ))
    vpd_high, rh_low = _max_point(points, "vapour_pressure_deficit_kpa"), _min_point(points, "relative_humidity_percent")
    if vpd_high or rh_low:
        insights.append(HourlyWeatherInsight(
            kind="humidity_vpd",
            title="Độ ẩm không khí và VPD",
            summary="Các giá trị khí quyển này không được dùng để suy ra độ ẩm vùng rễ.",
            values={
                "maximum_vpd_kpa": vpd_high.vapour_pressure_deficit_kpa if vpd_high else None,
                "maximum_vpd_at": vpd_high.valid_time.isoformat() if vpd_high else None,
                "minimum_relative_humidity_percent": rh_low.relative_humidity_percent if rh_low else None,
            },
        ))
    radiation = _max_point(points, "shortwave_radiation_w_m2")
    if radiation:
        insights.append(HourlyWeatherInsight(
            kind="radiation_peak",
            title="Bức xạ sóng ngắn cao nhất",
            summary="Bức xạ là giá trị trung bình của giờ dự báo tương ứng.",
            interval_start=radiation.radiation_interval_start,
            interval_end=radiation.radiation_interval_end,
            values={"maximum_w_m2": radiation.shortwave_radiation_w_m2},
        ))
    zone = ZoneInfo(timezone_name)
    et0_by_day: dict[str, float] = defaultdict(float)
    et0_hours: dict[str, int] = defaultdict(int)
    for point in points:
        if point.et0_mm is not None:
            day = point.et0_interval_start.astimezone(zone).date().isoformat()
            et0_by_day[day] += point.et0_mm
            et0_hours[day] += 1
    for day, total in sorted(et0_by_day.items()):
        insights.append(HourlyWeatherInsight(
            kind="et0_daily_total",
            title=f"Tổng ET0 dự báo ngày {day}",
            summary="ET0 là tổng các lượng tham chiếu của giờ dự báo có dữ liệu; chưa quy đổi ETc hay lượng nước tưới vì không có Kc đã được phê duyệt.",
            values={"date": day, "et0_mm": round(total, 3), "hour_count": float(et0_hours[day])},
        ))
    return insights

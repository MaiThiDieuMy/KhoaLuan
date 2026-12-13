"""Deterministic scheduling from forecasts, never a field water requirement.

The caller owns database provenance/release eligibility. This module adds a
second publication check, and keeps research candidates explicitly separate.
Policy numbers below are scheduling heuristics, NOT crop physiological limits,
rainfall effectiveness, water balance, Kc, ETc, irrigation doses or durations.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from math import hypot, isfinite
import re
import unicodedata
from typing import Any, Iterable

from app.schemas.chat import ChatRequest
from app.schemas.hourly_weather import HourlyWeatherContextResponse
from app.schemas.weather import WeatherContextResponse


POLICY = {
    "version": "forecast-scheduling-v2",
    "kind": "TRANSPARENT_PLANNING_HEURISTIC",
    "agronomic_threshold": False,
    "before_hours": 6, "after_hours": 12,
    "dry_window_max_mm": 0.2,
    "defer_rain_min_mm": 1.0,
    "no_additional_planned_rain_min_mm": 5.0,
    "dry_probability_max_percent": 30.0,
    "rain_probability_min_percent": 60.0,
    "conditional_dry_probability_max_percent": 60.0,
    "heavy_rain_window_min_mm": 20.0,
    "heavy_rain_hour_min_mm": 10.0,
    "heat_screen_c": 33.0,
    "persistent_screen_hours": 6,
    "humid_screen_percent": 85.0,
    "wind_screen_m_s": 10.0, "gust_screen_m_s": 15.0,
    "source_disagreement_min_mm": 5.0,
    "explanation_vi": "Các mốc chỉ phân loại cửa sổ thời tiết để lập lịch; không phải ngưỡng sinh lý cây hoặc bằng chứng cây cần nước.",
}

PREVIEW_LABELS = ["RESEARCH PREVIEW", "NOT AGRONOMICALLY VALIDATED", "NOT FOR FIELD APPLICATION"]
REFERENCE_LABEL = "Khuyến nghị tham khảo từ tài liệu nông nghiệp; chưa được thẩm định riêng cho địa phương."
CARE_POLICY_VERSION = "intent-and-evidence-care-v2"
PLANNING_LIMIT = "Đây là kế hoạch theo dự báo, không xác định nhu cầu nước thực tế, lượng nước hay thời gian tưới."


def _get(row: Any, key: str, default: Any = None) -> Any:
    return row.get(key, default) if isinstance(row, dict) else getattr(row, key, default)


def _number(value: Any, minimum: float | None = None, maximum: float | None = None) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        return None
    return float(value) if (minimum is None or value >= minimum) and (maximum is None or value <= maximum) else None


def _plain(value: Any) -> str:
    return "".join(char for char in unicodedata.normalize("NFD", str(value).lower().replace("đ", "d"))
                   if unicodedata.category(char) != "Mn")


def _window(request: ChatRequest, weather: WeatherContextResponse,
            start: datetime | None, end: datetime | None) -> tuple[datetime | None, datetime | None]:
    if start is not None or end is not None:
        result = start, end
    elif request.dashboard_window:
        result = request.dashboard_window.start, request.dashboard_window.end
    else:
        result = weather.requested_start, weather.requested_end
    left, right = result
    if not left or not right or not left.tzinfo or not right.tzinfo or right <= left:
        return None, None
    return left, right


def _interval_summary(rows: list[dict], start: datetime, end: datetime, *, unit: str = "mm") -> dict:
    """No interpolation, prorating, missing=0, deduplication or overlapping sums."""
    touching = sorted((row for row in rows if row["end"] > start and row["start"] < end),
                      key=lambda row: (row["start"], row["end"]))
    cursor, total, covered, valid_count = start, 0.0, 0.0, 0
    complete = bool(touching)
    intervals = []
    for row in touching:
        value = _number(row["value"], 0)
        contained = start <= row["start"] < row["end"] <= end
        intervals.append({"start": row["start"].isoformat(), "end": row["end"].isoformat(),
                          "value": value, "unit": unit, "contained_in_window": contained})
        if not contained or value is None or row["start"] != cursor:
            complete = False
        if contained and value is not None:
            total += value
            valid_count += 1
            # Coverage is diagnostic only. Overlap still invalidates a total.
            covered += max(0.0, (row["end"] - max(cursor, row["start"])).total_seconds())
            cursor = max(cursor, row["end"])
    complete = complete and cursor == end
    return {"start": start.isoformat(), "end": end.isoformat(), "statistic": "SUM", "unit": unit,
            "total": round(total, 6) if complete else None,
            "coverage": "complete" if complete else "partial" if touching else "none",
            "coverage_fraction": min(1.0, covered / (end - start).total_seconds()),
            "valid_interval_count": valid_count, "interval_count": len(touching), "intervals": intervals,
            "partial_interval_policy": "Do not split or prorate an accumulated provider interval."}


def _instant_summary(points: list, start: datetime, end: datetime, attribute: str,
                     unit: str, minimum: float | None = None, maximum: float | None = None) -> dict:
    selected = [point for point in points if start <= point.valid_time < end]
    values = [_number(getattr(point, attribute), minimum, maximum) for point in selected]
    valid = [value for value in values if value is not None]
    return {"unit": unit, "statistic": "INSTANT_SAMPLES", "sample_count": len(valid),
            "missing_sample_count": len(values) - len(valid),
            "min": min(valid) if valid else None, "max": max(valid) if valid else None,
            "mean": round(sum(valid) / len(valid), 3) if valid else None}


def _hourly_period(points: list, start: datetime, end: datetime) -> dict:
    def accumulated(attribute: str, prefix: str, unit: str = "mm") -> dict:
        rows = [{"start": getattr(point, prefix + "_interval_start"),
                 "end": getattr(point, prefix + "_interval_end"), "value": getattr(point, attribute)} for point in points]
        return _interval_summary(rows, start, end, unit=unit)
    rain = accumulated("precipitation_mm", "precipitation")
    probabilities = [_number(point.precipitation_probability_percent, 0, 100) for point in points
                     if point.precipitation_interval_start >= start and point.precipitation_interval_end <= end]
    probabilities = [value for value in probabilities if value is not None]
    rain["probability_max_percent"] = max(probabilities) if probabilities else None
    radiation = accumulated("shortwave_radiation_w_m2", "radiation", "W/m²")
    # Provider radiation is an interval MEAN: do not label its sum an irradiance.
    integral = None
    if radiation["coverage"] == "complete":
        integral = sum(row["value"] * (datetime.fromisoformat(row["end"]) - datetime.fromisoformat(row["start"])).total_seconds()
                       for row in radiation["intervals"])
    radiation["total"] = None
    radiation["statistic"] = "PROVIDER_INTERVAL_MEANS"
    radiation["energy_j_m2"] = integral
    radiation["max_interval_mean_w_m2"] = max((row["value"] for row in radiation["intervals"]
                                             if row["value"] is not None), default=None)
    return {"start": start.isoformat(), "end": end.isoformat(), "rain": rain,
            "temperature": _instant_summary(points, start, end, "temperature_c", "°C"),
            "relative_humidity": _instant_summary(points, start, end, "relative_humidity_percent", "%", 0, 100),
            "wind": _instant_summary(points, start, end, "wind_speed_m_s", "m/s", 0),
            "gust": _instant_summary(points, start, end, "wind_gust_m_s", "m/s", 0),
            "radiation": radiation, "et0": accumulated("et0_mm", "et0")}


def _mos_summary(weather: WeatherContextResponse, start: datetime, end: datetime) -> dict:
    usable = weather.status in {"available", "partial"}
    rain = []
    temperature, radiation, wind = [], [], []
    vectors: dict[datetime, dict] = {}
    for row in weather.values if usable else []:
        value = _number(row.corrected_value)
        if value is None:
            continue
        if row.target == "tp" and row.unit in {"m", "mm"}:
            rain.append({"start": row.interval_start, "end": row.interval_end,
                         "value": value * 1000 if row.unit == "m" else value})
        if row.target == "2t" and start <= row.valid_time < end and row.unit in {"K", "°C"}:
            temperature.append({"valid_time": row.valid_time.isoformat(), "value_c": value - 273.15 if row.unit == "K" else value})
        if row.target == "ssr" and row.interval_end > start and row.interval_start < end and row.unit == "J m**-2":
            radiation.append({"start": row.interval_start.isoformat(), "end": row.interval_end.isoformat(), "energy_j_m2": value,
                              "contained_in_window": start <= row.interval_start < row.interval_end <= end})
        if row.target in {"10u", "10v"} and row.unit == "m s**-1" and start <= row.valid_time < end:
            vectors.setdefault(row.valid_time, {})[row.target] = value
    for instant, pair in sorted(vectors.items()):
        if "10u" in pair and "10v" in pair:
            wind.append({"valid_time": instant.isoformat(), "speed_m_s": hypot(pair["10u"], pair["10v"])})
    return {"status": weather.status, "coverage_reported": weather.coverage, "source": weather.source,
            "run_time": weather.run_time.isoformat() if weather.run_time else None,
            "model_version": weather.model_version, "rain": _interval_summary(rain, start, end),
            "rain_quality": "LOW_LOCAL_SKILL_NOT_SUFFICIENT_ALONE", "temperature_samples": temperature,
            "wind_samples": wind, "radiation_intervals": radiation,
            "limitations": weather.limitations}


def _forecast_summary(request: ChatRequest, weather: WeatherContextResponse,
                      hourly: HourlyWeatherContextResponse | None, start: datetime | None, end: datetime | None) -> dict:
    left, right = _window(request, weather, start, end)
    if left is None or right is None:
        return {"window_status": "MISSING_EXPLICIT_WINDOW", "rain_forecast_confidence": {"level": "UNAVAILABLE", "usable_for_planning": False}}
    usable = hourly is not None and hourly.status in {"available", "partial"} and hourly.cache_status != "stale"
    points = hourly.points if usable else []
    periods = {"before": (left - timedelta(hours=POLICY["before_hours"]), left),
               "during": (left, right), "after": (right, right + timedelta(hours=POLICY["after_hours"]))}
    result = {name: _hourly_period(points, a, b) for name, (a, b) in periods.items()}
    mos = _mos_summary(weather, left, right)
    during = result["during"]["rain"]
    full_rain = during["coverage"] == "complete"
    declared_missing = bool(hourly and set(hourly.missing_variables) & {"precipitation", "precipitation_mm"})
    disagreement = False
    if full_rain and mos["rain"]["coverage"] == "complete":
        a, b = during["total"], mos["rain"]["total"]
        disagreement = (abs(a - b) >= POLICY["source_disagreement_min_mm"]
                        and (min(a, b) <= POLICY["dry_window_max_mm"]))
    declared_confidence = getattr(hourly, "forecast_rain_confidence", None) if hourly else None
    reliable = full_rain and not declared_missing and not disagreement and declared_confidence not in {"low", "unavailable"}
    reason = ("Hourly precipitation covers the exact requested interval; single-provider confidence is not locally calibrated."
              if reliable else "Rainfall coverage, freshness or source agreement is insufficient for a directional plan.")
    confidence = {"level": "MODERATE" if reliable else "LOW" if points or mos["rain"]["interval_count"] else "UNAVAILABLE",
                  "usable_for_planning": reliable, "reason": reason,
                  "hourly_status": hourly.status if hourly else None,
                  "hourly_cache_status": hourly.cache_status if hourly else None,
                  "hourly_provider": hourly.provider if hourly else None,
                  "declared_forecast_confidence": declared_confidence,
                  "hourly_fetched_at": hourly.fetched_at.isoformat() if hourly and hourly.fetched_at else None,
                  "hourly_precipitation_coverage": during["coverage"],
                  "source_disagreement": disagreement,
                  "mos_rain_quality": mos["rain_quality"], "calibrated_probability_of_correctness": None,
                  "probability_max_percent": during["probability_max_percent"]}
    result.update({"window_status": "EXPLICIT", "mos": mos, "hourly_source": {
        "provider": hourly.provider if hourly else None, "provider_url": hourly.provider_url if hourly else None,
        "status": hourly.status if hourly else None, "limitations": hourly.limitations if hourly else []},
        "rain_forecast_confidence": confidence})
    return result


def _evidence(knowledge: dict | None, identifiers: set[str] | None = None) -> list[dict]:
    rows = (knowledge or {}).get("evidence") or (knowledge or {}).get("citations") or []
    preview = bool((knowledge or {}).get("preview") or (knowledge or {}).get("mode") == "preview")
    reference = bool((knowledge or {}).get("reference") or (knowledge or {}).get("mode") == "reference")
    return [dict(row) for row in rows if isinstance(row, dict) and row.get("evidence_id")
            and (identifiers is None or row["evidence_id"] in identifiers)
            and not any(str(row.get(key, "")).upper() in {"REJECTED", "SUPERSEDED"}
                        for key in ("review_status", "source_status", "source_version_status", "version_status", "evidence_status", "fact_status"))
            and (row.get("review_status") == "PUBLISHED" or preview or reference and row.get("reference_eligible") is True)]


def _knowledge_context(request: ChatRequest, knowledge: dict | None) -> tuple[dict, list, list]:
    knowledge = knowledge or {}
    stage = knowledge.get("stage_estimate") or knowledge.get("growth_stage") or {
        "resolution_status": "STAGE_UNCONFIRMED", "stage_code": None,
        "note": "Kế hoạch thời tiết vẫn chạy khi chưa có khoảng tuổi–giai đoạn phù hợp."}
    factors = [{"kind": "CROP_CONTEXT", "crop": request.crop, "age_days": request.crop_age_days,
                "age_basis": request.age_basis, "stage_status": stage.get("resolution_status"),
                "decision_threshold": False}]
    for row in knowledge.get("requirements", []):
        if _get(row, "metric") in {"SOIL_MOISTURE", "SOIL_TEMPERATURE"}:
            continue
        if (_get(row, "review_status") == "PUBLISHED" or knowledge.get("preview") or knowledge.get("mode") == "preview"
                or knowledge.get("mode") == "reference" and _get(row, "reference_eligible") is True):
            factors.append({"kind": "SOURCE_REFERENCE", "metric": _get(row, "metric"),
                            "evidence_id": _get(row, "evidence_id"), "unit": _get(row, "unit"),
                            "value_min": _get(row, "value_min"), "value_max": _get(row, "value_max"),
                            "statistic": _get(row, "statistic"), "time_window": _get(row, "temporal_basis"),
                            "reference_kind": _get(row, "reference_kind"),
                            "scope": "STAGE_SPECIFIC" if _get(row, "stage_id") else "CROP_GENERAL",
                            "decision_threshold": False,
                            "note": "Nguồn tham khảo; không tự chuyển khoảng thích hợp thành ngưỡng tưới."})
    return stage, factors, list(knowledge.get("limitations", []))


def plan_irrigation(request: ChatRequest, weather: WeatherContextResponse,
                    hourly: HourlyWeatherContextResponse | None = None, knowledge: dict | None = None,
                    *, start: datetime | None = None, end: datetime | None = None) -> dict[str, Any]:
    """Reserve/reconsider a weather opportunity; never claim irrigation need.

    All branches are exposed in the returned rule trace. T/RH/wind/radiation/ET0
    remain relevant context, with no invented physiological or water balance
    comparison. In particular a hot sample alone cannot select irrigation.
    """
    summary = _forecast_summary(request, weather, hourly, start, end)
    stage, factors, limits = _knowledge_context(request, knowledge)
    uncertainty = [PLANNING_LIMIT, "Dự báo không phải quan sát ngoài ruộng; dự báo mưa không xác nhận ruộng đã ngập."] + limits
    decision, rule = "MONITOR_FORECAST", "rain_quality_or_coverage_insufficient"
    availability = {"missing_critical_information": [], "missing_optional_context": [],
                    "low_forecast_confidence": [], "sufficient_for_conditional_planning": False}
    strength = "UNDETERMINED"
    if summary["window_status"] == "EXPLICIT":
        rains = {name: summary[name]["rain"] for name in ("before", "during", "after")}
        totals = {name: row["total"] for name, row in rains.items()}
        complete_context = all(row["coverage"] == "complete" for row in rains.values())
        confidence = summary["rain_forecast_confidence"]
        during = totals["during"]
        if during is None:
            availability["missing_critical_information"].append("requested_window_precipitation")
        availability["missing_optional_context"] = [f"{name}_precipitation" for name in ("before", "after") if totals[name] is None]
        if not confidence["usable_for_planning"]:
            availability["low_forecast_confidence"].append("requested_window_rain_quality_or_coverage")
        if confidence["usable_for_planning"]:
            wet_probability = rains["during"]["probability_max_percent"]
            after_probability = rains["after"]["probability_max_percent"]
            amount_probability_conflict = (during >= POLICY["defer_rain_min_mm"] and wet_probability is not None
                                           and wet_probability < POLICY["dry_probability_max_percent"])
            if amount_probability_conflict:
                rule = "rain_amount_and_probability_disagree"
                uncertainty.append("Lượng mưa và xác suất mưa trong nguồn chưa cho cùng hướng lập lịch; giữ kế hoạch mở.")
            elif during >= POLICY["no_additional_planned_rain_min_mm"]:
                decision, rule = "NO_ADDITIONAL_IRRIGATION_PLANNED", "substantial_rain_in_requested_window"
            elif during >= POLICY["defer_rain_min_mm"]:
                decision, rule = "DEFER_IRRIGATION_FAVORED", "rain_in_requested_window"
            elif (totals["after"] is not None and totals["after"] >= POLICY["defer_rain_min_mm"]
                  and (after_probability is None or after_probability >= POLICY["rain_probability_min_percent"])):
                decision, rule = "DEFER_IRRIGATION_FAVORED", "rain_in_following_planning_context"
            elif totals["before"] is not None and totals["before"] >= POLICY["no_additional_planned_rain_min_mm"]:
                decision, rule = "NO_ADDITIONAL_IRRIGATION_PLANNED", "forecast_rain_precedes_requested_window"
            elif during <= POLICY["dry_window_max_mm"]:
                # The exact requested interval is critical. Missing surrounding
                # context remains unknown, but cannot veto an otherwise usable
                # conditional plan. Amount and probability are separate values.
                if wet_probability is None or wet_probability < POLICY["conditional_dry_probability_max_percent"]:
                    decision = "IRRIGATION_FAVORED"
                    rule = ("complete_dry_forecast_reserve_opportunity" if complete_context and
                            all(total <= POLICY["dry_window_max_mm"] for total in totals.values()) and
                            (wet_probability is None or wet_probability <= POLICY["dry_probability_max_percent"])
                            else "requested_window_dry_conditional_opportunity")
                else:
                    rule = "dry_amount_and_probability_disagree"
            else:
                rule = "requested_window_rain_transition"
            if decision != "MONITOR_FORECAST":
                availability["sufficient_for_conditional_planning"] = True
                strength = "CONDITIONAL_DIRECTIONAL" if (not complete_context or wet_probability is None or
                    decision == "IRRIGATION_FAVORED" and wet_probability > POLICY["dry_probability_max_percent"] or
                    decision != "IRRIGATION_FAVORED" and wet_probability < POLICY["rain_probability_min_percent"]) else "DIRECTIONAL_PLANNING"
                if strength == "CONDITIONAL_DIRECTIONAL":
                    uncertainty.append("Có đủ dữ liệu đúng cửa sổ để giữ một phương án có điều kiện; cần kiểm tra cập nhật gần giờ thực hiện.")
            if wet_probability is not None and POLICY["dry_probability_max_percent"] < wet_probability < POLICY["rain_probability_min_percent"]:
                availability["low_forecast_confidence"].append("requested_window_rain_probability_intermediate")
                uncertainty.append(f"Xác suất mưa cao nhất trong cửa sổ là {wet_probability:g}%; lượng dự báo không bảo đảm rằng sẽ không có mưa.")
        if not complete_context:
            uncertainty.append("Mưa trước hoặc sau cửa sổ chưa đủ phủ; không coi phần thiếu là 0 mm.")
        if confidence["source_disagreement"]:
            uncertainty.append("Hourly và MOS khác nhau về tín hiệu mưa; MOS có kỹ năng mưa cục bộ yếu, cần theo dõi bản tin tiếp theo.")
        if not confidence["usable_for_planning"]:
            uncertainty.append("Mưa thiếu, cũ hoặc chất lượng thấp; chưa đủ căn cứ xác định cửa sổ khô hay mưa.")
        if all(row["probability_max_percent"] is None for row in rains.values()):
            uncertainty.append("Không có xác suất mưa trong dữ liệu; mức tin cậy không phải xác suất dự báo đúng đã hiệu chỉnh.")
        for field, label in (("temperature", "nhiệt độ"), ("relative_humidity", "RH"), ("wind", "gió")):
            if not summary["during"][field]["sample_count"]:
                uncertainty.append(f"Chưa có mẫu hourly {label} trong cửa sổ; giữ giới hạn này trong kế hoạch.")
        if summary["during"]["et0"]["total"] is None:
            uncertainty.append("ET0 chưa phủ đủ cửa sổ; không thay thế bằng 0 và không suy ra ETc.")
        else:
            factors.append({"kind": "WEATHER_CONTEXT", "metric": "ET0", "value": summary["during"]["et0"]["total"],
                            "unit": "mm", "note": "ET0 là tham chiếu khí tượng; không phải nhu cầu nước của cây.", "decision_threshold": False})
        if summary["during"]["radiation"]["energy_j_m2"] is None:
            uncertainty.append("Bức xạ chưa phủ đủ cửa sổ; không nội suy phần thiếu.")
    else:
        availability["missing_critical_information"].append("requested_window")
        uncertainty.append("Chưa có cửa sổ thời gian rõ ràng để tổng hợp đúng khoảng dự báo.")
    evidence = _evidence(knowledge)
    if not evidence:
        uncertainty.append("Chưa có hướng dẫn cây trồng đủ điều kiện trong ngữ cảnh này; kết quả chỉ dựa trên chính sách lập lịch thời tiết.")
    preview = bool((knowledge or {}).get("preview") or (knowledge or {}).get("mode") == "preview")
    reference = bool((knowledge or {}).get("reference") or (knowledge or {}).get("mode") == "reference")
    left, right = _window(request, weather, start, end)
    result = {"decision": decision,
              "recommended_window": {"start": left.isoformat() if left else None, "end": right.isoformat() if right else None,
                                     "status": "RESERVE_AND_REVIEW" if decision == "IRRIGATION_FAVORED" else "RECONSIDER" if decision == "DEFER_IRRIGATION_FAVORED" else "UNPLANNED" if decision == "NO_ADDITIONAL_IRRIGATION_PLANNED" else "AWAIT_FORECAST_UPDATE"},
              "crop": request.crop, "age": {"days": request.crop_age_days, "basis": request.age_basis},
              "stage_estimate": stage, "weather_summary": summary,
              "rain_forecast_confidence": summary["rain_forecast_confidence"],
              "crop_relevant_factors": factors,
              "planning_strength": strength, "availability_classification": availability,
              "reasoning_trace": {"rule_version": POLICY["version"], "policy": dict(POLICY), "selected_rule": rule,
                                  "basis": "FORECAST_PLANNING", "confirmed_field_water_need": False,
                                  "uses_crop_physiological_threshold": False,
                                  "availability_classification": availability,
                                  "no_missing_rain_as_zero": True, "no_interval_proration": True},
              "evidence": evidence, "uncertainty": list(dict.fromkeys(uncertainty)),
              "next_action": {"IRRIGATION_FAVORED": "Giữ cửa sổ này để cân nhắc tưới và kiểm tra bản tin mới gần giờ thực hiện; chưa ấn định lượng hoặc thời gian tưới.",
                              "DEFER_IRRIGATION_FAVORED": "Ưu tiên xem lại lịch tưới sau bản tin mưa tiếp theo; chưa ấn định giờ thay thế ngoài phần dự báo đã phủ.",
                              "NO_ADDITIONAL_IRRIGATION_PLANNED": "Tạm chưa đưa tưới bổ sung vào cửa sổ này và đánh giá lại khi dự báo thay đổi; không kết luận cây đã đủ nước.",
                              "MONITOR_FORECAST": "Theo dõi bản tin mới cho đúng cửa sổ yêu cầu trước khi chốt lịch tưới."}[decision],
              "mode": "preview" if preview else "reference" if reference else "published_runtime",
              "labels": PREVIEW_LABELS if preview else [REFERENCE_LABEL] if reference else [],
              "application_status": "FORECAST_PLANNING_ONLY", "irrigation_required": None,
              "irrigation_amount_mm": None, "irrigation_duration_minutes": None, "kc": None, "etc_mm": None}
    result["answer_text_vi"] = irrigation_text_vi(result)
    return result


def irrigation_text_vi(plan: dict) -> str:
    """Safe deterministic wording usable instead of unconstrained LLM advice."""
    titles = {"IRRIGATION_FAVORED": "Có thể giữ cửa sổ được hỏi để cân nhắc lịch tưới và kiểm tra bản tin gần giờ thực hiện.",
              "DEFER_IRRIGATION_FAVORED": "Dự báo nghiêng về việc xem xét hoãn lịch tưới.",
              "NO_ADDITIONAL_IRRIGATION_PLANNED": "Tạm chưa lên lịch tưới bổ sung trong cửa sổ được hỏi.",
              "MONITOR_FORECAST": "Cần theo dõi thêm dự báo trước khi chốt lịch tưới."}
    parts = [titles[plan["decision"]]]
    summary = plan["weather_summary"]
    if summary.get("during"):
        for name, label in (("before", "6 giờ trước"), ("during", "trong cửa sổ"), ("after", "12 giờ sau")):
            total = summary[name]["rain"]["total"]
            parts.append(f"Mưa dự báo {label}: {total:g} mm." if total is not None else f"Mưa dự báo {label}: chưa đủ dữ liệu phủ khoảng.")
        during = summary["during"]
        probability = during["rain"]["probability_max_percent"]
        if probability is not None:
            parts.append(f"Xác suất mưa cao nhất trong cửa sổ: {probability:g}%; lượng dự báo không bảo đảm trời sẽ không mưa.")
        for metric, label, unit in (("temperature", "Nhiệt độ", "°C"), ("relative_humidity", "RH", "%"), ("wind", "Gió", "m/s")):
            values = during[metric]
            if values["min"] is not None:
                parts.append(f"{label} theo mẫu hourly trong cửa sổ: {values['min']:g}–{values['max']:g} {unit}.")
        if during["et0"]["total"] is not None:
            parts.append(f"ET0 tham chiếu: {during['et0']['total']:g} mm; chưa tính ETc.")
        if during["radiation"]["energy_j_m2"] is not None:
            parts.append(f"Bức xạ tích phân từ các khoảng hourly đầy đủ: {during['radiation']['energy_j_m2'] / 1_000_000:g} MJ/m².")
    parts.extend([plan["next_action"], PLANNING_LIMIT])
    if plan.get("mode") == "preview":
        parts.insert(0, "RESEARCH PREVIEW — chưa được thẩm định nông học, không áp dụng ngoài ruộng.")
    return " ".join(parts)


def _longest_run(points: list, attribute: str, threshold: float) -> int:
    longest = count = 0
    previous = None
    for point in sorted(points, key=lambda row: row.valid_time):
        value = _number(getattr(point, attribute))
        hit = value is not None and value >= threshold
        count = count + 1 if hit and previous is not None and point.valid_time - previous == timedelta(hours=1) else 1 if hit else 0
        longest = max(longest, count)
        previous = point.valid_time
    return longest


def _weather_tags(summary: dict, hourly: HourlyWeatherContextResponse | None) -> set[str]:
    if summary.get("window_status") != "EXPLICIT":
        return {"forecast_degraded"}
    tags = set()
    if not summary["rain_forecast_confidence"]["usable_for_planning"]:
        tags.add("forecast_degraded")
    for name in ("during", "after"):
        period = summary[name]
        rain = period["rain"]["total"]
        if rain is not None and rain >= POLICY["defer_rain_min_mm"]:
            tags.add("rain_forecast" if name == "during" else "rain_after_window")
        if rain is not None and rain >= POLICY["heavy_rain_window_min_mm"] or any(
                row["value"] is not None and row["contained_in_window"] and row["value"] >= POLICY["heavy_rain_hour_min_mm"] for row in period["rain"]["intervals"]):
            tags.add("heavy_rain_forecast")
        if period["temperature"]["max"] is not None and period["temperature"]["max"] >= POLICY["heat_screen_c"]:
            tags.add("heat_forecast")
        if (period["wind"]["max"] or 0) >= POLICY["wind_screen_m_s"] or (period["gust"]["max"] or 0) >= POLICY["gust_screen_m_s"]:
            tags.add("strong_wind_forecast")
    left = datetime.fromisoformat(summary["during"]["start"])
    right = datetime.fromisoformat(summary["after"]["end"])
    points = [row for row in hourly.points if left <= row.valid_time < right] if hourly and hourly.status in {"available", "partial"} and hourly.cache_status != "stale" else []
    if _longest_run(points, "temperature_c", POLICY["heat_screen_c"]) >= POLICY["persistent_screen_hours"]:
        tags.add("persistent_heat_forecast")
    if _longest_run(points, "relative_humidity_percent", POLICY["humid_screen_percent"]) >= POLICY["persistent_screen_hours"]:
        tags.add("persistent_humidity_forecast")
    if any(row.weather_code in {95, 96, 99} for row in points) or {"strong_wind_forecast", "heavy_rain_forecast"} <= tags:
        tags.add("storm_forecast")
    if summary["rain_forecast_confidence"]["usable_for_planning"] and summary["during"]["rain"]["total"] <= POLICY["dry_window_max_mm"]:
        tags.add("dry_forecast")
        if not tags & {"heat_forecast", "strong_wind_forecast", "storm_forecast"}:
            tags.add("favorable_weather_window")
    return tags


def _outside_scope(conditions: dict, preconditions: list, action: str = "") -> bool:
    text = _plain(str(conditions) + " " + " ".join(map(str, preconditions)) + " " + action)
    return any(token in text for token in ("soil", "root_zone", "root-zone", "last_irrigation", "irrigation_history",
                                           "last irrigation", "irrigation history", "water_deficit", "water deficit",
                                           "do am dat", "do am ruong", "trang thai dat", "loai dat", "lan tuoi truoc", "lich su tuoi"))


def _practice_match(practice: Any, request: ChatRequest, tags: set[str], *, preview: bool, reference: bool = False,
                    stage: dict | None = None) -> dict:
    row_id = _get(practice, "practice_id")
    result = {"practice_id": row_id, "evidence_id": _get(practice, "evidence_id"), "status": "MATCHED", "unverified_conditions": [],
              "uses_field_observations": False}
    def stop(status: str) -> dict:
        return {**result, "status": status}
    if not result["evidence_id"] or any(str(_get(practice, key, "")).upper() in {"REJECTED", "SUPERSEDED"}
            for key in ("review_status", "source_status", "source_version_status", "version_status", "evidence_status", "fact_status")):
        return stop("INELIGIBLE_EVIDENCE")
    if _get(practice, "review_status") != "PUBLISHED" and not (preview or reference):
        return stop("NOT_PUBLISHED")
    if reference and _get(practice, "review_status") != "PUBLISHED" and not (
            _get(practice, "reference_eligible") is True or _get(practice, "technically_verified") is True):
        return stop("REFERENCE_TECHNICAL_GATE_NOT_VERIFIED")
    if _get(practice, "crop_id") != request.crop:
        return stop("NOT_APPLICABLE")
    conditions = _get(practice, "trigger_conditions", {}) or {}
    if not isinstance(conditions, dict):
        return stop("UNSUPPORTED_TRIGGER")
    preconditions = list(_get(practice, "preconditions", []) or [])
    if _outside_scope(conditions, preconditions, _get(practice, "recommended_action", "")):
        return stop("OUTSIDE_PLANNING_SCOPE")
    # Structured management timing is an event constraint, not a biological
    # stage. A planted 12 DAS crop cannot receive a before-planting action.
    timing_tokens = {_plain(value).replace(" ", "_") for value in (
        conditions.get("event", ""), conditions.get("fertilizer_phase", ""),
        conditions.get("phase", ""), conditions.get("stage_scope", ""),
        _get(practice, "timing", "")) if isinstance(value, str)}
    preplant = {"before_planting", "before_sowing", "pre_planting", "preplant", "basal", "basal_fertilization", "bon_lot", "truoc_trong", "truoc_gieo"}
    if timing_tokens & preplant and request.crop_age_days is not None and request.crop_age_days > 0:
        return stop("EVENT_BEFORE_PLANTING_CONFLICTS_WITH_CROP_AGE")
    for key, actual in (("cultivation_system", request.production_system), ("variety", request.variety)):
        expected = _get(practice, key)
        if expected and actual is not None and expected != actual:
            return stop("NOT_APPLICABLE")
        if expected and actual is None:
            result["unverified_conditions"].append({"condition": key, "expected": expected})
    if _get(practice, "stage_id"):
        if (stage or {}).get("stage_id") != _get(practice, "stage_id"):
            if (stage or {}).get("stage_id"):
                return stop("NOT_APPLICABLE")
            result["unverified_conditions"].append({"condition": "source_stage_scope", "expected": _get(practice, "stage_id")})
    field = request.field_observations
    values = {"crop_id": request.crop, "crop": request.crop, "production_system": request.production_system,
              "production_goal": request.production_goal, "planting_method": request.planting_method,
              "cultivation_method": request.planting_method, "cultivar_group": request.variety, "variety": request.variety,
              "age_basis": request.age_basis, "true_leaf_count": request.observed_true_leaves,
              "age": request.crop_age_days, "field_observation_required": bool(field),
              "previous_fertilization_required": field.fertilization_history_known if field else None,
              **(field.model_dump(exclude={"confirmed_preconditions", "observed_at"}) if field else {})}
    aliases = {"waterlogging_observed": "flood_observed", "cover_in_use": "cover_present",
               "symptom_observation_required": "symptoms_observed", "symptoms_required": "symptoms_observed",
               "symptoms_observation_required": "symptoms_observed", "density_observation_required": "overcrowded"}
    age_keys = {"age_min", "age_min_days", "age_min_day", "age_max", "age_max_days", "age_max_day"}
    for key, expected in conditions.items():
        if key == "source_scope":
            # Reference mode explicitly permits unvalidated local transfer. It
            # does not remove cultivar, method, age or concrete source limits.
            if not reference:
                result["unverified_conditions"].append({"condition": key, "expected": expected})
            continue
        if key in age_keys:
            if not conditions.get("age_basis") or request.crop_age_days is None:
                result["unverified_conditions"].append({"condition": key, "expected": expected})
            elif _number(expected, 0) is None:
                return stop("UNSUPPORTED_TRIGGER")
            elif key.startswith("age_min") and request.crop_age_days < expected or key.startswith("age_max") and request.crop_age_days > expected:
                return stop("NOT_APPLICABLE")
            continue
        if key in {"condition", "event"} and isinstance(expected, str) and expected in {
            "standing_water_observed", "observed_flood", "flood_observed", "symptoms_observed", "disease_symptoms_observed"}:
            result["uses_field_observations"] = True
            actual = (field.flood_observed if "flood" in expected or "water" in expected else field.symptoms_observed) if field else None
            if actual is False:
                return stop("NOT_APPLICABLE")
            if actual is None:
                result["unverified_conditions"].append({"condition": key, "expected": expected})
            continue
        if key == "condition" and isinstance(expected, str) and expected in {"overcrowded", "overcrowding_observed"}:
            result["uses_field_observations"] = True
            if field and field.overcrowded is False:
                return stop("NOT_APPLICABLE")
            if not field or field.overcrowded is not True:
                result["unverified_conditions"].append({"condition": key, "expected": expected})
            continue
        if key == "event" and isinstance(expected, str):
            event = _plain(expected).replace(" ", "_")
            if event in preplant and request.crop_age_days == 0:
                continue
            if event in {"after_cutting", "regrowth", "post_cutting", "after_harvest_cut"}:
                if request.age_basis != "DAC":
                    return stop("AGE_BASIS_CONFLICT")
                continue
            if event in {"after_direct_sowing", "after_sowing", "after_planting"}:
                if request.crop_age_days is not None and request.age_basis in {"DAS", "DAT"}:
                    if event == "after_direct_sowing" and request.planting_method not in {None, "direct_sowing"}:
                        return stop("PLANTING_METHOD_CONFLICT")
                    continue
            if event in {"routine_care", "routine_monitoring", "forecast_planning", "routine_watering"}:
                continue
        if key in {"weather_hazard", "weather_relevance"}:
            desired = set(expected if isinstance(expected, list) else [expected])
            if desired & {"observed_flood", "flood_observed", "standing_water_observed"}:
                result["uses_field_observations"] = True
                if field and field.flood_observed is False:
                    return stop("NOT_APPLICABLE")
                if not field or field.flood_observed is not True:
                    result["unverified_conditions"].append({"condition": key, "expected": expected})
            elif not desired & tags:
                known_tags = {"forecast_degraded", "rain_forecast", "rain_after_window", "heavy_rain_forecast",
                              "heat_forecast", "persistent_heat_forecast", "strong_wind_forecast",
                              "persistent_humidity_forecast", "storm_forecast", "dry_forecast", "favorable_weather_window"}
                if desired <= known_tags:
                    return stop("FORECAST_TRIGGER_NOT_MET")
                # A source-specific season/hazard phrase is not silently
                # translated into a meteorological or field observation.
                result["unverified_conditions"].append({"condition": key, "expected": expected})
            continue
        actual_key = aliases.get(key, key)
        if actual_key in {"flood_observed", "symptoms_observed", "cover_present", "overcrowded", "pest", "suspected_disease"}:
            result["uses_field_observations"] = True
        if actual_key == "symptoms_observed" and values.get(actual_key) is None and any(
                phrase in _plain(request.question) for phrase in ("khong co trieu chung", "chua co trieu chung", "no symptoms")):
            return stop("USER_DENIES_REQUIRED_SYMPTOMS")
        if actual_key not in values or values[actual_key] is None or key == "field_observation_required" and not field:
            result["unverified_conditions"].append({"condition": key, "expected": expected})
        elif isinstance(expected, list):
            if values[actual_key] not in expected:
                return stop("NOT_APPLICABLE")
        elif values[actual_key] != expected:
            return stop("NOT_APPLICABLE")
    confirmed = set(field.confirmed_preconditions) if field else set()
    result["unverified_conditions"].extend({"condition": "source_precondition", "expected": value} for value in preconditions if value not in confirmed)
    result["unverified_conditions"].extend({"condition": "source_contraindication", "expected": value}
                                          for value in (_get(practice, "contraindications", []) or []))
    if not conditions:
        result["unverified_conditions"].append({"condition": "explicit_source_applicability", "expected": "verify"})
    return result


def _question_intents(question: str) -> set[str]:
    words = _plain(question)
    intents = set()
    expressions = {
        "watering": r"\b(tuoi|irrigation|watering)\b",
        "fertilization": r"\b(bon|phan bon|tuoi\s+phan|fertili\w*)\b",
        "ipm": r"\b(ipm|sau|benh|trieu chung|dich hai|pest\w*)\b",
        "harvest": r"\b(thu hoach|thu cat|harvest)\b",
        "regrowth": r"\b(tai sinh|sau cat|dac|regrowth)\b",
        "thinning": r"\b(tia|mat do|thinning)\b",
        "transplanting": r"\b(cay cay|cay con ra|trong cay con|transplant\w*)\b",
        "rain": r"\b(mua|ngap|ung|thoat nuoc|rain\w*)\b",
        "wind": r"\b(gio|vom che|luoi che|bao|wind\w*)\b",
        "heat": r"\b(nang|nong|heat|che mat)\b",
        "temperature": r"\b(nhiet do|temperature)\b",
        "growth_stage": r"\b(giai doan|thoi ky sinh truong|growth stage)\b",
    }
    for name, expression in expressions.items():
        if name == "watering":
            # Accent folding must not turn crop age ("tuổi") into watering
            # ("tưới"). Keep unaccented irrigation wording except age phrases.
            subject = _plain(re.sub(r"\btuổi\b", "", question, flags=re.I))
            subject = re.sub(r"\bngay\s+tuoi\b|\bdo\s+tuoi\b", "", subject)
            subject = re.sub(r"\btuoi\s+phan\b", "", subject)
        else:
            subject = words
        # Vietnamese "sau gieo/cắt" means "after", not a pest ("sâu").
        subject = re.sub(r"\bsau\s+(?:gieo|trong|cay|cat|thu hoach)\b", "", subject) if name == "ipm" else subject
        if name == "wind":
            # "Dự báo" is a forecast; only "bão" is a storm. Accent folding
            # must not turn every forecast question into a wind/cover intent.
            # Remove accented time words before folding: "mấy giờ" is not
            # "gió". Keep actual wind/storm/cover words in the same question.
            subject = _plain(re.sub(r"\bgiờ\b", "", question, flags=re.I))
            subject = re.sub(r"\b(?:du|canh|thong)\s+bao\b|\b(?:\d+|may|bao nhieu|luc|vao)\s+gio\b", "", subject)
        if re.search(expression, subject):
            intents.add(name)
    # "Chăm sóc" qualifies a narrow question; it must not expand a watering
    # question into every practice in the crop catalog.
    if not intents:
        intents.add("general_care")
    return intents


def _intent_relevance(kind: str, intents: set[str], tags: set[str], basis: str | None) -> bool:
    desired = {
        "WATERING": {"watering", "heat", "regrowth", "general_care"},
        "WATERING_CHECK": {"watering", "heat", "regrowth", "general_care"},
        "FERTILIZATION": {"fertilization"}, "IPM": {"ipm", "general_care"},
        "PEST_DISEASE_MONITORING": {"ipm", "general_care"},
        "HARVEST": {"harvest"}, "POST_HARVEST": {"harvest"},
        "REGROWTH_CARE": {"regrowth", "general_care"}, "THINNING": {"thinning", "general_care"},
        "TRANSPLANTING": {"transplanting"}, "SHADING": {"heat", "general_care"},
        "DRAINAGE": {"rain", "general_care"}, "FLOOD_RECOVERY": {"rain"},
        "RAIN_PROTECTION": {"rain", "general_care"}, "WIND_PROTECTION": {"wind", "general_care"},
        "NET_PROTECTION": {"wind", "general_care"},
    }
    if kind == "REGROWTH_CARE" and basis != "DAC":
        return False
    # A real adverse signal may add a protective check to a general weather
    # question, but never inject fertilizer or pest treatment into irrigation.
    return bool(desired.get(kind, set()) & intents)


def _safety_exclusion(practice: Any, *, reference: bool) -> str | None:
    kind = _get(practice, "practice_type")
    supported = {"WATERING", "WATERING_CHECK", "DRAINAGE", "FLOOD_RECOVERY", "SHADING", "RAIN_PROTECTION",
                 "WIND_PROTECTION", "NET_PROTECTION", "FERTILIZATION", "PEST_DISEASE_MONITORING", "IPM",
                 "HARVEST", "POST_HARVEST", "REGROWTH_CARE", "THINNING", "TRANSPLANTING"}
    if kind not in supported:
        return "UNSUPPORTED_OR_HIGH_RISK_ACTION"
    action = _plain(_get(practice, "recommended_action", ""))
    if _get(practice, "dosage_if_verified") or any(word in action for word in (
            "phun thuoc", "thuoc bvtv", "thuoc tru", "pesticide", "fungicide", "insecticide",
            "chemical dosage", "thoi gian cach ly", "pre-harvest interval")):
        return "DRUG_OR_DOSAGE_REQUIRES_REVIEW"
    if re.search(r"\d+(?:[.,]\d+)?\s*(?:kg|gam|g|mg|ml|lit|litre|l)\b", action) or re.search(r"\d+\s*(?:phut|gio)\b.*\btuoi\b|\btuoi\b.*\d+\s*(?:phut|gio|mm)\b", action):
        return "PRECISE_APPLICATION_REQUIRES_REVIEW"
    if reference and any(word in action for word in ("thiet ke", "tai trong", "chiu gio", "suc chiu", "wind load", "structural design")):
        return "STORM_STRUCTURAL_DESIGN_REQUIRES_REVIEW"
    if reference and (kind in {"FLOOD_RECOVERY", "TRANSPLANTING", "POST_HARVEST"} or
                      str(_get(practice, "risk_level", "")).upper() in {"HIGH", "CRITICAL"}):
        return "OUTSIDE_LOW_RISK_REFERENCE_ALLOWLIST"
    return None


def _condition_text(conditions: list[dict]) -> str:
    """Human words only. Internal condition keys remain exclusively in trace."""
    names = {row.get("condition") for row in conditions}
    notes = []
    if "forecast_trigger_confirmation" in names:
        notes.append("chỉ áp dụng nếu bản tin cập nhật xác nhận kịch bản thời tiết đang hỏi")
    if names & {"variety", "cultivar_group"}:
        notes.append("cần xác nhận đúng nhóm giống trong tài liệu")
    if names & {"planting_method", "cultivation_method"}:
        notes.append("cần xác nhận phương pháp trồng phù hợp")
    if any("age" in str(name) or "stage" in str(name) for name in names) or "true_leaf_count" in names:
        notes.append("cần đối chiếu mốc tuổi hoặc dấu hiệu phát triển được nguồn nêu")
    if names & {"symptoms_observed", "symptoms_required", "symptom", "symptom_observation_required", "suspected_disease", "pest", "pest_group", "eggs_or_larvae_observed"}:
        notes.append("chỉ cân nhắc khi đã quan sát và xác minh dấu hiệu tương ứng")
    if names & {"previous_fertilization_required", "fertilizer_phase", "fertilization_history_known"}:
        notes.append("cần kiểm tra mốc công việc và điều kiện của lịch bón nguồn")
    if names & {"source_stage_scope", "source_scope", "source_precondition", "explicit_source_applicability", "field_observation_required"}:
        notes.append("cần đối chiếu phạm vi và điều kiện áp dụng của tài liệu")
    events = {row.get("expected") for row in conditions if row.get("condition") == "event" and isinstance(row.get("expected"), str)}
    if "new_transplant" in events:
        notes.insert(0, "xác nhận cây vừa được cấy, không suy từ ngày sau gieo")
    if "after_first_cut" in events:
        notes.insert(0, "xác nhận đây là lứa tái sinh sau lần cắt đầu và đang giữ gốc để thu tiếp")
    if "harvest_cut" in events:
        notes.insert(0, "xác nhận đang chuẩn bị cắt thu và có chủ đích giữ gốc cho lứa tiếp")
    if names & {"cover_type", "cover_present"}:
        notes.append("kiểm tra loại che hiện có và độ thông thoáng, không tự suy khả năng chịu gió")
    if "growth_condition" in names:
        notes.append("quan sát cây mới hình thành hay đã ổn định, không suy từ tuổi")
    if "true_leaf_count" in names:
        values = [row["expected"] for row in conditions if row.get("condition") == "true_leaf_count"]
        if values and isinstance(values[0], list):
            notes.append("đếm lá thật để đối chiếu các mốc " + ", ".join(map(str, values[0])))
    return "; ".join(notes) if notes else "cần kiểm chứng điều kiện được tài liệu yêu cầu trước khi áp dụng"


def _action_text(kind: str, action: str, irrigation: dict, wet: bool) -> tuple[str, str]:
    title, classification = action, "FORECAST_PLANNING"
    if kind in {"WATERING", "WATERING_CHECK"}:
        title = irrigation["next_action"]
    elif kind == "FERTILIZATION":
        title = ("Xem xét dời công việc bón phân đã lên lịch khỏi khoảng mưa dự báo; đối chiếu mốc chăm sóc trong tài liệu trước khi chốt lịch."
                 if wet else "Đối chiếu mốc chăm sóc trong tài liệu và cửa sổ dự báo trước khi chốt lịch bón phân.")
    elif kind in {"PEST_DISEASE_MONITORING", "IPM"}:
        title = "Quan sát lá và cây, ghi nhận dấu hiệu sâu bệnh để đối chiếu tài liệu; dự báo ẩm hoặc mưa không phải chẩn đoán bệnh."
        classification = "PREVENTIVE_ACTION"
    elif kind == "HARVEST":
        title = "Đối chiếu mốc thu hoạch trong tài liệu và kiểm tra kích thước, chất lượng cây trước khi chốt ngày thu; tuổi cây chưa xác nhận sẵn sàng thu hoạch."
        classification = "OBSERVATION_DEPENDENT_ACTION"
    elif kind == "DRAINAGE":
        title = "Kiểm tra và chuẩn bị lối thoát nước trước khoảng mưa dự báo theo tài liệu; chỉ xử lý đọng nước khi thực tế có quan sát và điều kiện an toàn."
        classification = "PREVENTIVE_ACTION"
    elif kind == "RAIN_PROTECTION":
        title = "Đối chiếu hướng dẫn che mưa thông thường trong tài liệu và kiểm tra tấm che hiện có trước khoảng mưa; tránh thao tác khi thời tiết nguy hiểm."
        classification = "PREVENTIVE_ACTION"
    elif kind == "SHADING":
        title = "Cân nhắc che nắng thông thường theo hướng dẫn nguồn trong khoảng nhiệt độ cao; kiểm tra phản ứng của cây và điều kiện áp dụng."
        classification = "PREVENTIVE_ACTION"
    elif kind in {"WIND_PROTECTION", "NET_PROTECTION"}:
        title = "Kiểm tra tình trạng vòm hoặc lưới hiện có khi thời tiết còn an toàn và theo dõi bản tin gió; chưa đưa ra thiết kế hay khả năng chịu bão."
        classification = "PREVENTIVE_ACTION"
    return title, classification


def plan_weather_care(request: ChatRequest, weather: WeatherContextResponse,
                      hourly: HourlyWeatherContextResponse | None, practices: Iterable[Any], *,
                      knowledge: dict | None = None, start: datetime | None = None,
                      end: datetime | None = None, preview: bool = False, reference: bool = False) -> dict[str, Any]:
    """Select source-supported checks/planning; observations are never inferred.

    Unknown source conditions stay on conditional cards. A mismatch in an
    explicit crop/age/observation excludes the action; missing field facts do
    not become facts. Soil-dependent records are outside this planning flow.
    """
    preview = preview or bool((knowledge or {}).get("preview") or (knowledge or {}).get("mode") == "preview")
    reference = reference or bool((knowledge or {}).get("reference") or (knowledge or {}).get("mode") == "reference")
    if preview and reference:
        raise ValueError("Research preview and user reference advisory are distinct modes.")
    mode = "preview" if preview else "reference" if reference else "published_runtime"
    context = {**(knowledge or {}), "preview": preview, "reference": reference, "mode": mode}
    irrigation = plan_irrigation(request, weather, hourly, context, start=start, end=end)
    summary = irrigation["weather_summary"]
    tags = _weather_tags(summary, hourly)
    actions, trace, conditional, related, excluded = [], [], [], [], []
    intents = _question_intents(request.question)
    wet = bool(tags & {"rain_forecast", "rain_after_window", "heavy_rain_forecast", "storm_forecast"})
    for practice in practices:
        matched = _practice_match(practice, request, tags, preview=preview, reference=reference, stage=irrigation["stage_estimate"])
        kind = _get(practice, "practice_type")
        action = _get(practice, "recommended_action", "")
        conditions = _get(practice, "trigger_conditions", {}) or {}
        intent_relevant = _intent_relevance(kind, intents, tags, request.age_basis) or (
            "wind" in intents and kind == "RAIN_PROTECTION"
            and conditions.get("weather_hazard") == "storm_forecast"
            and conditions.get("cover_type") == "STRUCTURE_INSPECTION")
        if (reference and matched["status"] == "FORECAST_TRIGGER_NOT_MET"
                and intent_relevant
                and kind in {"RAIN_PROTECTION", "DRAINAGE", "SHADING", "WIND_PROTECTION", "NET_PROTECTION"}):
            matched["status"] = "MATCHED"
            matched["unverified_conditions"].append({"condition": "forecast_trigger_confirmation", "expected": True})
        safety = _safety_exclusion(practice, reference=reference)
        if matched["status"] == "MATCHED" and safety:
            matched["status"] = safety
        if matched["status"] == "MATCHED" and not intent_relevant:
            matched["status"] = "UNRELATED_TO_QUESTION_INTENT"
        trace.append(matched)
        if matched["status"] != "MATCHED":
            excluded.append({"practice_id": matched["practice_id"], "action_code": kind, "reason": matched["status"]})
            continue
        title, classification = _action_text(kind, action, irrigation, wet)
        missing_weather_trigger = (kind in {"DRAINAGE", "RAIN_PROTECTION"} and not wet
            and not (kind == "DRAINAGE" and request.field_observations and request.field_observations.flood_observed is True) or
            kind == "SHADING" and "heat_forecast" not in tags or
            kind in {"WIND_PROTECTION", "NET_PROTECTION"} and not tags & {"strong_wind_forecast", "storm_forecast"})
        if matched["unverified_conditions"] or matched["uses_field_observations"]:
            classification = "OBSERVATION_DEPENDENT_ACTION"
        identifiers = {matched["evidence_id"]}
        card = {"action_code": kind, "practice_id": matched["practice_id"], "title_vi": title,
                        "classification": classification, "action_class": classification,
                        "decision_status": "RECOMMENDED", "knowledge_mode": mode,
                        "basis": "forecast_planning" if classification != "OBSERVATION_DEPENDENT_ACTION" else "source_conditions_require_verification",
                        "reason": "Phù hợp trọng tâm câu hỏi và hướng dẫn nguồn trong cửa sổ dự báo đang xét.",
                        "weather_scenarios": sorted(tags), "recommended_time_window": irrigation["recommended_window"],
                        "source_action": action, "source_timing": _get(practice, "timing"),
                        "preconditions": _get(practice, "preconditions", []) or [],
                        "unverified_conditions": matched["unverified_conditions"],
                        "limitations": ["Không suy ra trạng thái ruộng hoặc bệnh từ dự báo."] + (["Candidate chưa được thẩm định, không áp dụng ngoài ruộng."] if preview else []),
                        "evidence_ids": sorted(identifiers), "evidence": _evidence(context, identifiers),
                        "review_status": _get(practice, "review_status"),
                        "reference_eligible": _get(practice, "reference_eligible") is True,
                        "labels": PREVIEW_LABELS if preview else [REFERENCE_LABEL] if reference else [],
                        "observed_at": request.field_observations.observed_at.isoformat() if request.field_observations else None}
        if matched["unverified_conditions"]:
            card["decision_status"] = "NEEDS_VERIFICATION"
            card["condition_text_vi"] = _condition_text(matched["unverified_conditions"])
            card["title_vi"] = "Chỉ xem xét hướng dẫn này sau khi xác minh điều kiện nguồn."
            card["reference_summary_vi"] = title
            matched["status"] = "NEEDS_VERIFICATION"
            conditional.append(card)
        elif missing_weather_trigger:
            # A hypothetical heat/rain question does not establish the event;
            # an age milestone does not establish harvest readiness.
            card["decision_status"] = "RELATED_REFERENCE"
            card["condition_text_vi"] = "Chỉ cân nhắc nếu bản tin cập nhật xác nhận điều kiện thời tiết được nêu."
            matched["status"] = "RELATED_REFERENCE"
            related.append(card)
        else:
            matched["status"] = "RECOMMENDED"
            actions.append(card)
    priorities = {"WATERING": 0, "WATERING_CHECK": 0, "WIND_PROTECTION": 1, "NET_PROTECTION": 1,
                  "RAIN_PROTECTION": 1, "DRAINAGE": 1, "SHADING": 1, "REGROWTH_CARE": 2, "FERTILIZATION": 2,
                  "PEST_DISEASE_MONITORING": 2, "IPM": 3, "THINNING": 3}
    def rank(item: dict) -> tuple:
        direct_intent = {"WATERING": "watering", "WATERING_CHECK": "watering", "FERTILIZATION": "fertilization",
                        "IPM": "ipm", "PEST_DISEASE_MONITORING": "ipm", "HARVEST": "harvest",
                        "REGROWTH_CARE": "regrowth", "SHADING": "heat", "THINNING": "thinning",
                        "DRAINAGE": "rain", "RAIN_PROTECTION": "rain", "WIND_PROTECTION": "wind", "NET_PROTECTION": "wind"}
        return (0 if direct_intent.get(item["action_code"]) in intents else 1,
                0 if item["review_status"] == "PUBLISHED" else 1,
                len(item["unverified_conditions"]), priorities.get(item["action_code"], 5), item["practice_id"] or "")
    actions.sort(key=rank)
    conditional.sort(key=rank)
    related.sort(key=rank)
    selected, seen = [], set()
    for card in actions:
        key = card["title_vi"].strip().casefold()
        if key not in seen and len(selected) < 3:
            selected.append(card)
            seen.add(key)
        else:
            card["decision_status"] = "RELATED_REFERENCE"
            related.append(card)
            next(row for row in trace if row["practice_id"] == card["practice_id"])["status"] = "RELATED_REFERENCE"
    # Keep the most relevant conditional category first, rather than ordering
    # by database UUID. Repeated variants remain source references for audit.
    conditional_selected, conditional_seen = [], set()
    for card in conditional:
        key = (card["action_code"], card.get("reference_summary_vi", ""))
        if key not in conditional_seen:
            conditional_selected.append(card)
            conditional_seen.add(key)
        else:
            card["decision_status"] = "RELATED_REFERENCE"
            related.append(card)
            next(row for row in trace if row["practice_id"] == card["practice_id"])["status"] = "RELATED_REFERENCE"
    conditional = conditional_selected
    reasons = {row["practice_id"]: row["reason"] for row in excluded}
    selection_trace = {"rule_version": CARE_POLICY_VERSION, "intents": sorted(intents),
        "selected_actions": [row["practice_id"] for row in selected],
        "conditional_actions": [row["practice_id"] for row in conditional],
        "related_references": [row["practice_id"] for row in related],
        "excluded_actions": excluded, "exclusion_reasons": reasons, "maximum_main_actions": 3,
        "knowledge_mode": mode, "publication_status_mutated": False}
    return {"actions": selected, "selected_actions": selected, "conditional_actions": conditional,
            "related_references": related, "excluded_actions": excluded, "exclusion_reasons": reasons,
            "selection_trace": selection_trace, "intents": sorted(intents),
            "match_trace": trace, "weather_summary": summary, "weather_scenarios": sorted(tags),
            "irrigation_planning": irrigation, "policy": dict(POLICY),
            "mode": mode, "labels": PREVIEW_LABELS if preview else [REFERENCE_LABEL] if reference else [],
            "limitations": [PLANNING_LIMIT] + (["Chưa có thực hành có nguồn đủ điều kiện để đưa vào khuyến nghị chính; các hướng dẫn còn điều kiện được tách riêng."] if not selected else [])}

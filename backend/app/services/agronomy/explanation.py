"""Source-bound advisory synthesis from selected Weather samples and crop facts.

Background knowledge explains a decision without becoming an executable care
practice, a confirmed growth stage, or a new irrigation threshold. The language
model can arrange these grounded claims; it cannot supply new numbers or facts.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from math import isfinite
import re
from zoneinfo import ZoneInfo

from app.schemas.chat import ChatRequest
from app.schemas.hourly_weather import HourlyWeatherContextResponse

LOCAL = ZoneInfo("Asia/Ho_Chi_Minh")

INTENTS = {"watering": "IRRIGATION", "temperature": "TEMPERATURE_SUITABILITY", "rain": "RAIN_PROTECTION",
    "wind": "WIND_PROTECTION", "fertilization": "FERTILIZATION", "ipm": "PEST_MANAGEMENT",
    "growth_stage": "GROWTH_STAGE", "harvest": "HARVEST", "heat": "SHADING", "regrowth": "REGROWTH_CARE",
    "thinning": "GENERAL_CARE", "transplanting": "GROWTH_STAGE", "general_care": "GENERAL_CARE"}
CARE_KINDS = {"FERTILIZATION": {"FERTILIZATION"}, "PEST_MANAGEMENT": {"IPM", "PEST_DISEASE_MONITORING"},
    "HARVEST": {"HARVEST"}, "SHADING": {"SHADING"}, "RAIN_PROTECTION": {"RAIN_PROTECTION", "DRAINAGE"},
    "WIND_PROTECTION": {"WIND_PROTECTION", "NET_PROTECTION"}, "GENERAL_CARE": {"THINNING"},
    "REGROWTH_CARE": {"REGROWTH_CARE"}, "GROWTH_STAGE": set()}


def question_intent(intents: list[str]) -> str:
    priority = ("watering", "fertilization", "harvest", "ipm", "growth_stage", "regrowth", "temperature", "rain", "wind", "heat", "thinning", "transplanting")
    return next((INTENTS[name] for name in priority if name in intents), "GENERAL_CARE")


def explanation_records(records: list[dict], request: ChatRequest, intents: list[str], care: dict | None = None, stage: dict | None = None) -> list[dict]:
    """Select original verified statements separately from action eligibility."""
    buckets: dict[str, list[dict]] = {"temperature": [], "water": [], "age": [], "care": []}
    intent = question_intent(intents)
    allowed = None if care is None else {e for key in ("actions", "conditional_actions", "related_references")
        for action in care.get(key, []) if action.get("action_code") in CARE_KINDS.get(intent, set()) for e in action.get("evidence_ids", [])}
    for row in records:
        payload = row.get("fact_payload") or {}
        if (row.get("crop_id") != request.crop or row.get("production_system") != request.production_system
                or row.get("review_status") in {"REJECTED", "SUPERSEDED"}
                or any(row.get(key) in {"REJECTED", "SUPERSEDED"} for key in ("source_status", "version_status", "source_version_status", "evidence_status"))
                or not row.get("evidence_id") or not row.get("statement")
                or payload.get("normalization_role") or payload.get("production_goal", "leaf") != request.production_goal):
            continue
        if row.get("review_status") != "PUBLISHED" and row.get("reference_eligible") is not True:
            continue
        practice = payload.get("structured_practice") or {}
        conditions = practice.get("trigger_conditions") or {}
        observation = row.get("observation") or {}
        if observation.get("age_basis") and observation["age_basis"] != request.age_basis:
            continue
        if request.crop_age_days is not None and (
                observation.get("age_min_days") is not None and request.crop_age_days < observation["age_min_days"] or
                observation.get("age_max_days") is not None and request.crop_age_days > observation["age_max_days"]):
            continue
        expected_stage = conditions.get("stage_code") or conditions.get("growth_stage") or row.get("stage_code")
        if expected_stage and expected_stage != (stage or {}).get("stage_code"):
            continue
        if request.planting_method and conditions.get("planting_method") and request.planting_method != conditions["planting_method"]:
            continue
        cultivar = conditions.get("cultivar_group") or (row.get("locator") or {}).get("cultivar_group")
        if request.variety and cultivar and cultivar != request.variety:
            continue
        kind = practice.get("practice_type")
        care_relevant = kind in CARE_KINDS.get(intent, set()) and (allowed is None or row["evidence_id"] in allowed)
        if intent != "WIND_PROTECTION" and re.search(r"bão|gia cố|giông|nhà màng", row["statement"], re.I):
            care_relevant = False
        if care_relevant:
            if not practice.get("dosage_if_verified") and conditions.get("planting_method", request.planting_method) in {None, request.planting_method}:
                buckets["care"].append(row)
            elif not request.planting_method and not practice.get("dosage_if_verified"):
                buckets["care"].append(row)
        for reference in row.get("environment_references", []) if intent in {"TEMPERATURE_SUITABILITY", "SHADING"} else []:
            if cultivar and not request.variety and not re.search(r"hầu hết rau cải|rau cải nói chung", row["statement"], re.I):
                continue
            if (reference.get("metric") == "AIR_TEMPERATURE" and reference.get("stage_scope") == "CROP_GENERAL"
                    and reference.get("value_min") is not None and reference.get("value_max") is not None
                    and reference.get("source_variable") != "germination_temperature"):
                buckets["temperature"].append(row)
                break
        if (intent in {"IRRIGATION", "GENERAL_CARE"} and practice.get("practice_type") == "WATERING_CHECK"
                and not practice.get("dosage_if_verified") and not conditions.get("research_protocol_only")
                and not re.search(r"\d\s*(?:mm|lít|lit|l/|m3|kg|g/|phút|giờ|inch|gallon|minute|hour)", row["statement"], re.I)
                and not any(token in row["statement"].casefold() for token in ("thuốc", "cảm biến", "soil", "ẩm đất"))):
            buckets["water"].append(row)
        observation = row.get("observation") or {}
        if ("transplanting" in intents and practice.get("practice_type") == "TRANSPLANTING" and request.planting_method != "direct_sowing"
                and conditions.get("planting_method") == "transplant"
                and observation.get("age_basis") == request.age_basis
                and observation.get("age_min_days") is not None and observation.get("age_max_days") is not None
                and request.crop_age_days is not None
                and observation["age_min_days"] <= request.crop_age_days <= observation["age_max_days"]):
            buckets["age"].append(row)
    selected = []
    for purpose, candidates in buckets.items():
        candidates.sort(key=lambda row: (row.get("review_status") != "PUBLISHED", row["fact_id"]))
        if candidates:
            selected.append({**candidates[0], "explanation_purpose": purpose})
    return selected


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _n(value: float) -> str:
    return f"{value:.6g}".replace(".", ",")


def _time(value: datetime | str) -> str:
    return (datetime.fromisoformat(value) if isinstance(value, str) else value).astimezone(LOCAL).strftime("%H:%M")


def window_label(left: datetime, right: datetime) -> str:
    """UTC instants, local human dates; an exclusive midnight is the next day."""
    left, right = left.astimezone(LOCAL), right.astimezone(LOCAL)
    if left.time().isoformat() == "00:00:00" and right == left + timedelta(days=1):
        return f"ngày {left:%d/%m/%Y}"
    if left.date() == right.date():
        return f"{left:%H:%M}–{right:%H:%M} ngày {left:%d/%m/%Y}"
    return f"{left:%H:%M} ngày {left:%d/%m/%Y} đến {right:%H:%M} ngày {right:%d/%m/%Y}"


def hourly_intervals(hourly: HourlyWeatherContextResponse, left: datetime, right: datetime) -> list[dict]:
    """Project existing Open-Meteo hours; retain an explicit row for every gap.

    Air values are instantaneous at start_time; precipitation/radiation/ET0
    belong to the matching interval ending one hour later. Never disaggregate
    MOS, fill gaps, or turn an endpoint's rain into the following hour's rain.
    """
    instants = {p.valid_time: p for p in hourly.points}
    rain = {(p.precipitation_interval_start, p.precipitation_interval_end): p for p in hourly.points}
    radiation = {(p.radiation_interval_start, p.radiation_interval_end): p for p in hourly.points}
    et0 = {(p.et0_interval_start, p.et0_interval_end): p for p in hourly.points}
    rows, cursor = [], left
    while cursor < right:
        end = min(cursor + timedelta(hours=1), right)
        air, wet, solar, evaporation = instants.get(cursor), rain.get((cursor, end)), radiation.get((cursor, end)), et0.get((cursor, end))
        values = {
            "temperature": air.temperature_c if air else None,
            "relative_humidity": air.relative_humidity_percent if air else None,
            "precipitation_mm": wet.precipitation_mm if wet else None,
            "precipitation_probability": wet.precipitation_probability_percent if wet else None,
            "wind_speed": air.wind_speed_m_s if air else None,
            "radiation": solar.shortwave_radiation_w_m2 if solar else None,
            "et0_mm": evaporation.et0_mm if evaporation else None,
        }
        missing = [key for key, value in values.items() if value is None]
        rows.append({"start_time": cursor.isoformat(), "end_time": end.isoformat(),
            "local_date": cursor.astimezone(LOCAL).date().isoformat(), "label": window_label(cursor, end),
            "instant_at": cursor.isoformat(), **values, "source": "Open-Meteo hourly" if hourly.provider == "open_meteo" else hourly.provider,
            "missing_fields": missing, "quality": "missing" if not air and not wet else "partial" if missing else "complete",
            "provider_status": hourly.status, "fetched_at": hourly.fetched_at.isoformat() if hourly.fetched_at else None})
        cursor = end
    return rows


def build_explanation(advisory: dict, request: ChatRequest, hourly: HourlyWeatherContextResponse,
                      sections: dict) -> dict | None:
    """Reason first: one intent-specific advice plan, then concise expression.

    Detailed hourly values remain available to charts/trace. They are not a
    list of independent facts for the language model to recite.
    """
    schedule = advisory.get("irrigation_planning", {})
    window = schedule.get("recommended_window", {})
    if not window.get("start") or not window.get("end"):
        return None
    left, right = (datetime.fromisoformat(window[k]) for k in ("start", "end"))
    points = sorted((p for p in hourly.points if left <= p.valid_time <= right), key=lambda p:p.valid_time)
    if not points:
        return None
    intents = advisory.get("reasoning_trace", {}).get("care_selection", {}).get("intents", [])
    intent = question_intent(intents)
    period = window_label(left, right)
    during = advisory.get("weather_summary", {}).get("during", {})
    rain = during.get("rain", {})
    temperatures = [p.temperature_c for p in points if _number(p.temperature_c)]
    humidities = [p.relative_humidity_percent for p in points if _number(p.relative_humidity_percent)]
    wind = [p.wind_speed_m_s for p in points if _number(p.wind_speed_m_s)]
    radiation = [p.shortwave_radiation_w_m2 for p in points if left <= p.radiation_interval_start < p.radiation_interval_end <= right and _number(p.shortwave_radiation_w_m2)]
    records = advisory.get("explanation_records", [])
    source_indexes = {r["evidence_id"]:i+1 for i,r in enumerate(advisory.get("evidence", []))}
    selected = [r for r in records if r["evidence_id"] in source_indexes]
    support = next((r for r in selected if r["explanation_purpose"] == ("water" if intent == "IRRIGATION" else "temperature" if intent == "TEMPERATURE_SUITABILITY" else "care")), None)
    citation = f" [{source_indexes[support['evidence_id']]}]" if support else ""
    crop = advisory.get("crop_profile", {}).get("name_vi") or {"cai_xanh":"cải xanh","xa_lach":"xà lách","ngo":"ngò rí","rau_muong":"rau muống","cai_cuc":"cải cúc"}.get(request.crop,"cây")
    basis = {"DAS":"sau gieo","DAT":"sau cấy","DAC":"sau cắt"}.get(request.age_basis,"")
    prefix = f"Với {crop.lower()}" + (f" {request.crop_age_days} ngày {basis}" if request.crop_age_days is not None else "")
    decision = schedule.get("decision")
    missing = schedule.get("availability_classification", {}).get("missing_critical_information", [])
    notes, comparisons, requirements = [], [], []
    weather = {"rain_mm":rain.get("total"),"max_hourly_rain_probability":rain.get("probability_max_percent")}
    if temperatures:
        weather.update(temperature_start_c=temperatures[0],temperature_end_c=temperatures[-1],
            temperature_min_c=min(temperatures),temperature_max_c=max(temperatures),
            temperature_trend="increasing" if temperatures[-1]>temperatures[0] else "decreasing" if temperatures[-1]<temperatures[0] else "steady")
    if humidities:
        weather.update(relative_humidity_start=humidities[0],relative_humidity_end=humidities[-1],
            relative_humidity_trend="decreasing" if humidities[-1]<humidities[0] else "increasing" if humidities[-1]>humidities[0] else "steady")
    stage = advisory.get("growth_stage") or {}
    stage_name = stage.get("stage_name_vi") or (stage.get("estimated_stage") or stage.get("stage") or {}).get("stage_name_vi")
    stage_citations = [source_indexes[e] for e in stage.get("evidence_ids", []) if e in source_indexes]
    stage_supported = bool(stage_name and stage_citations and stage.get("resolution_status") in {"STAGE_ESTIMATED","STAGE_CONFIRMED"})
    stage_text = (f"Cây có khả năng đang ở giai đoạn {stage_name.lower()}" + " ".join(f"[{i}]" for i in stage_citations) + ". " if stage_supported else "")
    rain_text = (f"Mưa dự báo trong khung {period} là {_n(rain['total'])} mm" if rain.get("total") is not None else f"Dự báo mưa {period} còn thiếu giờ")
    if rain.get("probability_max_percent") is not None:
        rain_text += f", xác suất mưa theo giờ cao nhất {_n(rain['probability_max_percent'])}%"
    rain_text += ". "
    trend_text = ""
    if temperatures:
        trend_text = f"Nhiệt độ từ {_n(temperatures[0])} lên {_n(temperatures[-1])} °C" if temperatures[-1]>temperatures[0] else f"Nhiệt độ từ {_n(temperatures[0])} xuống {_n(temperatures[-1])} °C" if temperatures[-1]<temperatures[0] else f"Nhiệt độ quanh {_n(temperatures[0])} °C"
        if humidities:
            trend_text += f", độ ẩm không khí từ {_n(humidities[0])}% đến {_n(humidities[-1])}%"
        trend_text += ". "
    eligible_care_ids = {r["evidence_id"] for r in selected if r["explanation_purpose"] == "care"}
    if intent == "HARVEST":
        eligible_care_ids.update(r["evidence_id"] for r in advisory.get("harvest_timing_references", []))
    cards = [r for key in ("selected_care_actions","conditional_actions","related_references") for r in advisory.get(key, [])
             if r.get("action_code") in CARE_KINDS.get(intent,set()) and eligible_care_ids.intersection(r.get("evidence_ids",[]))]
    card = next((row for row in cards if support and support["evidence_id"] in row.get("evidence_ids",[])), next(iter(cards),None))
    if support is None and card:
        indices = [source_indexes[e]for e in card.get("evidence_ids",[])if e in source_indexes]
        citation = " " + " ".join(f"[{i}]"for i in indices)
    knowledge = ""
    if intent == "IRRIGATION":
        when = f"trong khung {period}"
        time_reason = "Đây là lựa chọn lịch theo thời tiết, chưa xác định lượng nước cần tưới cho cây."
        if temperatures and radiation and temperatures[0]<temperatures[-1] and radiation[0]<radiation[-1]:
            when = f"vào đầu khung {period}"
            time_reason = "Đầu buổi mát hơn so với gần trưa, trong khi nhiệt độ và bức xạ tăng dần về cuối buổi; đây là căn cứ chọn thời điểm làm việc."
        elif temperatures and radiation and temperatures[0]>temperatures[-1] and radiation[0]>radiation[-1]:
            when = f"về cuối khung {period}"
            time_reason = "Cuối buổi mát hơn và bức xạ thấp hơn đầu buổi, thuận lợi hơn cho việc bố trí công việc trong cửa sổ đang hỏi."
        if decision == "IRRIGATION_FAVORED":
            main = f"nên ưu tiên bố trí tưới {when}."
        elif decision in {"DEFER_IRRIGATION_FAVORED","NO_ADDITIONAL_IRRIGATION_PLANNED"}:
            main = f"cần đối chiếu giờ mưa dự báo với giờ định tưới {period} và kiểm tra độ ẩm đất trước khi quyết định tưới bổ sung. Tổng mưa trong khoảng hỏi chưa đủ để kết luận phải ngừng tưới cả ngày."
            time_reason = "Mưa dự báo là căn cứ điều chỉnh lịch; kết quả này không xác nhận cây đã đủ nước và không thay thế hướng dẫn chăm sóc phù hợp."
        elif missing:
            main = f"chưa nên chốt giờ tưới {period}; ưu tiên cập nhật những giờ mưa còn thiếu trước khi bố trí công việc."
            time_reason = "Các giờ chưa có dữ liệu không chứng minh trời khô; vì thế chưa có căn cứ để ưu tiên một giờ tưới cụ thể."
        else:
            main = f"nên giữ lịch tưới linh hoạt {period}, ưu tiên tránh các giờ có tín hiệu mưa và kiểm tra lại bản tin sát giờ."
            time_reason = "Tín hiệu mưa còn chưa chắc chắn, nên yếu tố này giới hạn việc chốt lịch dù các chỉ số không khí đã có."
        knowledge = "Chăm sóc theo quy trình được trích dẫn hướng đến duy trì ẩm phù hợp cho cây" + citation + ". " if support else "Chưa có hướng dẫn tưới đủ phạm vi để xác định nhu cầu nước thực tế của cây. "
        reasoning = stage_text + knowledge + rain_text + trend_text + time_reason
        if not missing:
            notes = ["Nếu bản tin sát giờ thay đổi hoặc mưa đến sớm, hãy điều chỉnh lịch đã dự kiến; lượng tưới chưa được xác định."]
    elif intent == "TEMPERATURE_SUITABILITY":
        ref = next((x for x in support.get("environment_references",[])if x.get("metric")=="AIR_TEMPERATURE"and x.get("stage_scope")=="CROP_GENERAL"),None)if support else None
        if ref and temperatures:
            low,high=ref["value_min"],ref["value_max"]
            relation="above_reference"if min(temperatures)>high else "below_reference"if max(temperatures)<low else "within_reference"if min(temperatures)>=low and max(temperatures)<=high else "partly_outside_reference"
            description={"above_reference":"cao hơn","below_reference":"thấp hơn","within_reference":"nằm trong","partly_outside_reference":"có một phần nằm ngoài"}[relation]
            main=f"nhiệt độ dự báo {period} {description} khoảng sinh trưởng tham khảo chung."
            reasoning=stage_text+f"Khoảng tham khảo cho nhóm cây trong nguồn là {_n(low)}–{_n(high)} °C{citation}; các mẫu dự báo {_n(min(temperatures))}–{_n(max(temperatures))} °C {description} khoảng này. Đây là so sánh điều kiện không khí với khoảng sinh trưởng chung, chưa phải ngưỡng riêng cho giống hoặc giai đoạn hiện tại. Không thể từ chênh lệch này kết luận cây bị stress hay bắt buộc tưới."
            comparisons=[{"fact_id":support["fact_id"],"evidence_id":support["evidence_id"],"scope":"CROP_GENERAL","stage_specific":False,"forecast_min":min(temperatures),"forecast_max":max(temperatures),"value_min":low,"value_max":high,"relation":relation,"risk_inferred":False,"statistic_compatible_for_physiological_risk":False}]
            requirements=[{**ref,"scope":"CROP_GENERAL","evidence_id":support["evidence_id"]}]
        else:
            main=f"chưa có khoảng nhiệt độ tham khảo khớp phạm vi để kết luận phù hợp {period}."
            reasoning=trend_text+"Các mẫu không khí mô tả thời tiết nhưng chưa đủ để đặt ngưỡng phù hợp riêng cho cây."
    else:
        messages={"FERTILIZATION":"nên đối chiếu mốc bón đang áp dụng với giờ mưa trước khi chốt lịch, chưa thay đổi liều bón.",
            "RAIN_PROTECTION":"nên kiểm tra lớp che hiện có trước các giờ mưa; chỉ điều chỉnh khi đúng phương pháp trồng và dấu hiệu cây trong hướng dẫn.",
            "WIND_PROTECTION":"nên kiểm tra vòm hoặc lưới hiện có lúc còn an toàn và theo dõi bản tin gió; chưa xác định khả năng chịu gió của kết cấu.",
            "SHADING":"chỉ nên cân nhắc che nắng khi tình trạng cây khớp điều kiện trong hướng dẫn và bản tin xác nhận giờ nắng cần xem xét.",
            "PEST_MANAGEMENT":"nên quan sát lá và gốc để ghi nhận dấu hiệu sâu bệnh; chưa có căn cứ chẩn đoán hoặc phun thuốc từ dự báo.",
            "HARVEST":"chưa nên chốt thu hoạch chỉ từ số ngày tuổi; cần đối chiếu dấu hiệu thu được trong hướng dẫn phù hợp.",
            "GENERAL_CARE":"ưu tiên kiểm tra mật độ; chỉ cân nhắc tỉa nếu cây mọc quá dày theo hướng dẫn phù hợp.",
            "REGROWTH_CARE":"ưu tiên quan sát gốc và chồi tái sinh trước khi chọn công việc chăm sóc lứa tiếp.",
            "GROWTH_STAGE":"chỉ có thể ước tính giai đoạn khi tuổi và dấu hiệu cây khớp bằng chứng của nguồn."}
        main=messages.get(intent,messages["GENERAL_CARE"])
        summaries={"FERTILIZATION":"Mốc bón phải khớp quy trình đang áp dụng; tuổi cây và dự báo không tự xác nhận một đợt bón mới",
            "RAIN_PROTECTION":"Hướng dẫn che được chọn có điều kiện về phương pháp trồng và dấu hiệu phát triển, vì vậy không áp dụng cho mọi lứa chỉ theo tuổi",
            "WIND_PROTECTION":"Hướng dẫn nguồn giới hạn ở việc kiểm tra và bảo vệ công trình hiện có, không cung cấp căn cứ cho thiết kế chịu bão mới",
            "SHADING":"Việc che phụ thuộc tình trạng cây và phạm vi của quy trình; không thể coi một lứa sau gieo là cây vừa cấy",
            "PEST_MANAGEMENT":"Việc theo dõi triệu chứng giúp chọn bước kiểm tra phù hợp; độ ẩm hoặc mưa chỉ là bối cảnh thời tiết, không xác nhận cây đang có bệnh",
            "HARVEST":"Thời điểm thu phải đối chiếu kích thước, chất lượng và mốc quản lý phù hợp trong nguồn",
            "GENERAL_CARE":"Kiểm tra chỗ mọc dày giúp cân nhắc việc tỉa đúng điều kiện, không mặc định mọi cây cùng tuổi đều cần tỉa",
            "REGROWTH_CARE":"Cần xác nhận gốc đang được giữ để thu tiếp và chồi còn phát triển trước khi áp dụng hướng dẫn tái sinh"}
        knowledge=(summaries.get(intent,"")+citation+". ")if citation and intent!="GROWTH_STAGE"else ""
        if intent=="RAIN_PROTECTION" and card and card.get("action_code")=="DRAINAGE":
            main="chưa có căn cứ từ nguồn đang chọn để chỉ định cách che mưa; nên kiểm tra đường thoát nước và chỉ xử lý đọng nước nếu quan sát thấy."
            knowledge="Hướng dẫn được chọn nói về tiêu nước khi ngập úng"+citation+"; đây không phải hướng dẫn làm lớp che và dự báo mưa không xác nhận ruộng đã úng. "
        if intent=="GROWTH_STAGE":
            reasoning=stage_text or "Chưa có ánh xạ tuổi và hình thái phù hợp để gọi tên một pha sinh học. Có thể dùng hướng dẫn quan sát cây trong nguồn nếu khớp phương pháp trồng; không lấy mốc đem cấy hoặc cửa sổ thu hoạch làm ranh giới giai đoạn."
        elif intent=="GENERAL_CARE":
            reasoning=stage_text+knowledge+rain_text+"Kế hoạch tưới chỉ được cân nhắc từ các giờ đủ dự báo, còn việc tỉa phụ thuộc mật độ quan sát được."
        elif intent in {"WIND_PROTECTION","SHADING"}:
            weather["wind_max_m_s"]=max(wind)if wind else None
            context=(f"Gió dự báo cao nhất {_n(max(wind))} m/s trong {period}. "if wind and intent=="WIND_PROTECTION"else
                f"Các mẫu nhiệt độ dự báo trong {period} từ {_n(min(temperatures))} đến {_n(max(temperatures))} °C. "if temperatures else "Dữ liệu nhiệt độ trong cửa sổ đang hỏi còn thiếu. ")
            reasoning=stage_text+knowledge+context+"Hiện tượng giả định trong câu hỏi không được coi là đã xảy ra; chỉ cân nhắc thao tác khi bản tin và điều kiện nguồn cùng phù hợp."
        elif intent=="PEST_MANAGEMENT":
            humidity_text=(f"Độ ẩm không khí dự báo {_n(min(humidities))}–{_n(max(humidities))}% trong {period}. "if humidities else "Dữ liệu độ ẩm còn thiếu trong cửa sổ đang hỏi. ")
            reasoning=stage_text+knowledge+humidity_text+"Dùng diễn biến này để bố trí lượt quan sát lá và gốc, rồi đối chiếu dấu hiệu thực tế trước khi chọn bước xử lý phù hợp."
        else:
            reasoning=stage_text+knowledge+rain_text+"Điều chỉnh công việc theo giờ dự báo giúp tránh trùng mưa, nhưng không thay thế việc xác nhận điều kiện của cây và quy trình đang áp dụng."
        if intent=="RAIN_PROTECTION"and rain.get("total")==0:
            main=f"chưa cần bố trí che mưa theo forecast {period}, vì các khoảng đủ dữ liệu chưa dự báo mưa."
        if not citation and intent!="GROWTH_STAGE":
            main="chưa có hướng dẫn đủ phạm vi để chỉ định thao tác này; ưu tiên kiểm tra dự báo và điều kiện áp dụng trước."
            reasoning=reasoning+" Chưa có nguồn nông học khớp bối cảnh để khuyến nghị thao tác cụ thể."
        if card and card.get("condition_text_vi"):
            important=card["condition_text_vi"].split(';')[0].split(',')[0]
            if "xác nhận"in important or "chỉ"in important:
                notes=[important[0].upper()+important[1:]+"."]
    main=prefix+", "+main
    clauses=[{"id":"integrated_reasoning","text":reasoning.strip(),"kind":"synthesis"}]
    used=sorted({int(x)for text in [main,reasoning,*notes]for x in re.findall(r"\[(\d+)\]",text)})
    evidence=advisory.get("evidence",[])
    citations=[{"id":i,"evidence_id":evidence[i-1]["evidence_id"],"fact_ids":evidence[i-1].get("fact_ids",[])}for i in used if i<=len(evidence)]
    weather_keys = {"IRRIGATION":set(weather),"TEMPERATURE_SUITABILITY":{"temperature_min_c","temperature_max_c"},
        "RAIN_PROTECTION":{"rain_mm","max_hourly_rain_probability"},"FERTILIZATION":{"rain_mm","max_hourly_rain_probability"},
        "WIND_PROTECTION":{"wind_max_m_s"},"SHADING":{"temperature_min_c","temperature_max_c","temperature_trend"},
        "PEST_MANAGEMENT":{"relative_humidity_start","relative_humidity_end","rain_mm"},"GROWTH_STAGE":set()}
    weather={k:v for k,v in weather.items() if k in weather_keys.get(intent,set(weather))}
    advice_plan={"version":"intent-advice-plan-v1","intent":intent,"crop":request.crop,"age_days":request.crop_age_days,"age_basis":request.age_basis,
        "time_window":{"start":left.isoformat(),"end":right.isoformat(),"label":period},
        "stage_estimate":{"label":stage_name if stage_supported else None,"confidence":stage.get("confidence","UNDETERMINED"),"supported":stage_supported},
        "weather_summary":weather,"decision":decision,"main_reasons":[reasoning.strip()],
        "primary_actions":[main],"applicability":notes,"citations":citations,"direct_answer":main,
        "default_reasoning":reasoning.strip(),"forbidden_inferences":["new stage","new evidence","increased confidence","root-zone water status","dose"],
        "confidence":advisory.get("decision_confidence")}
    intervals=hourly_intervals(hourly,left,right)
    analysis={"crop":request.crop,"age":{"days":request.crop_age_days,"basis":request.age_basis},"intent":intent,
        "estimated_stage":stage,"relevant_requirements":requirements,
        "weather_window":{"start":left.isoformat(),"end":right.isoformat(),"label":period,"timezone":"Asia/Ho_Chi_Minh","end_exclusive":True},
        "hourly_intervals":intervals,"expected_intervals":len(intervals),"complete_rain_intervals":sum(r["precipitation_mm"]is not None for r in intervals),
        "actual_forecast_metrics":during,"comparisons":comparisons,"risk_assessment":advisory.get("risks",[]),
        "recommended_actions":advisory.get("selected_care_actions",[]),"planning_decision":decision,
        "evidence":[{"evidence_id":c["evidence_id"],"fact_ids":c["fact_ids"]}for c in citations],
        "confidence":advisory.get("decision_confidence"),"soil_inputs_used":False}
    return {"version":"source-bound-synthesis-v3","main_answer":main,"claims":clauses,"steps":[],"notes":notes[:2],
        "default_reason_ids":["integrated_reasoning"],"analysis":analysis,"advice_plan":advice_plan,"instantaneous_endpoint_included":True}


def validate_synthesis(packet: dict, generated: dict) -> tuple[bool,str]:
    """Accept fluency changes only inside the already decided advice plan."""
    import unicodedata
    plan=packet["advice_plan"];body=generated.get("reasoning","").strip()
    if generated.get("main_answer","").strip()!=plan["direct_answer"]:
        return False,"DECISION_TEXT_CHANGED"
    ids={c["id"]for c in plan["citations"]}
    if set(generated.get("citation_ids",[]))!=ids or set(map(int,re.findall(r"\[(\d+)\]",body)))!=ids:
        return False,"CITATION_COVERAGE_CHANGED"
    word_limit = 145
    if plan["intent"] == "IRRIGATION":
        word_limit = min(word_limit, 180-len(plan["direct_answer"].split())-sum(len(n.split()) for n in packet["notes"]))
    if not 25<=len(body.split())<=word_limit:
        return False,"REASONING_LENGTH"
    folded="".join(c for c in unicodedata.normalize("NFD",body.casefold())if not unicodedata.combining(c)).replace("đ","d")
    if re.search(r"ubnd|khuyen nong|theo tai lieu|hung yen|quang nam|da nang|ha noi|nguon nghien cuu|monito[r_]|stage_|\{",folded):
        return False,"SOURCE_METADATA_OR_INTERNALS"
    if (re.search(r"\b(phai tuoi|tuoi ngay|phun|bon phan|kc|etc|cam bien|thieu nuoc|du nuoc)\b",folded) or re.search(r"\bđất\b",body.casefold())) and plan["intent"]=="IRRIGATION":
        return False,"UNSUPPORTED_IRRIGATION_CLAIM"
    if plan["intent"]=="IRRIGATION"and re.search(r"dem cay|cay ghep|thu hoach|sau benh|\bphan bon\b|sau gieo|la that|et0|w/m|m/s|\blap\b|\bche\b|\btia\b|luong nuoc tuoi.*\b(tang|giam)\b",folded):
        return False,"UNRELATED_FACT"
    if re.search(r"chac chan|bao dam|dam bao|nhat dinh|hoan toan|thuan loi nhat|khong can|chua.*can thiet|thap nhat",folded):
        return False,"CONFIDENCE_INCREASED"
    if re.search(r"toi uu|hieu qua cung cap nuoc|on dinh|tang nang suat|giam stress",folded):
        return False,"UNSUPPORTED_BENEFIT"
    if any(note and len(set(body.casefold().split()) & set(note.casefold().split())) / max(1,len(set(note.casefold().split()))) > .8 for note in packet["notes"]):
        return False,"APPLICABILITY_REPEATED"
    if not plan["stage_estimate"]["supported"]and re.search(r"giai doan|cay con|cay non|ra hoa|tro ngong|sinh truong manh",folded):
        return False,"UNSUPPORTED_STAGE"
    numbers=lambda value:set(re.findall(r"\d+(?:[.,]\d+)?",value))
    ground=plan["direct_answer"]+plan["default_reasoning"]+" ".join(packet["notes"])
    ground += " ".join(_n(v) for v in plan["weather_summary"].values() if _number(v))
    if not numbers(body)<=numbers(ground):
        return False,"UNSUPPORTED_NUMBER"
    if re.search(r"\d+\s*(kg|gam|lit|phut|ml)\b",folded):
        return False,"UNSUPPORTED_DOSE"
    if plan["intent"]=="IRRIGATION":
        for key in ("rain_mm","max_hourly_rain_probability","temperature_start_c","temperature_end_c"):
            value=plan["weather_summary"].get(key)
            if value is not None and _n(value)not in body:
                return False,"DECISION_REASON_OMITTED"
        if ids and "ẩm"not in body:
            return False,"CROP_CARE_REASON_OMITTED"
        if re.search(r"(?<![:/\d])\d+\s+ngay|cai xanh|xa lach|ngo ri|rau muong|cai cuc",folded):
            return False,"PROFILE_REPEATED"
        if plan["weather_summary"].get("temperature_trend")=="increasing" and re.search(r"nhiet do (?:dang |duoc du bao )?(?:giam|ha)|mat dan|nguoi dan",folded):
            return False,"WEATHER_RELATION_CHANGED"
    if re.search(r"\bphun\b|thuoc tru|diet sau|da do|thuc do",folded):
        return False,"UNSUPPORTED_ACTION_OR_OBSERVATION"
    return True,"ACCEPTED"


def explanation_sections(sections: dict, packet: dict, reason_ids: list[str] | None = None, synthesis: dict | None = None) -> dict:
    """Only known claims can reach the answer, including after an LLM response."""
    claims = {row["id"]: row for row in packet["claims"]}
    selected = reason_ids if reason_ids is not None else packet["default_reason_ids"]
    # Omission, duplication or invented IDs cannot remove evidence or limits.
    if len(selected) != len(claims) or set(selected) != set(claims):
        selected = packet["default_reason_ids"]
    # Crop/age context comes before Weather; comparisons follow their forecast.
    selected = sorted(selected, key=lambda key: 0 if key in {"crop_stage", "crop_age", "crop_water"} else 2 if key in {"crop_temperature", "care_reference"} else 1)
    result = {**sections, "presentation": "source_bound_analysis", "main_answer": packet["main_answer"],
            "reasons": [claims[key]["text"] for key in selected], "steps": packet["steps"],
            "notes": packet["notes"], "conditional_references": [], "claim_ids": selected}
    result["concise"] = True
    result["synthesis_status"] = "DETERMINISTIC_PLAN"
    if synthesis:
        valid, reason = validate_synthesis(packet, synthesis)
        result["synthesis_status"] = reason
        if valid:
            result["reasons"] = [synthesis["reasoning"].strip()]
    # Only sources actually cited in the concise answer reach the user's card.
    texts = [result["main_answer"], *result["reasons"], *result["steps"], *result["notes"]]
    used = sorted({int(n) for text in texts for n in re.findall(r"\[(\d+)\]", text)})
    sources = sections.get("sources", [])
    used = [n for n in used if 1 <= n <= len(sources)]
    mapping = {old: new for new, old in enumerate(used, 1)}
    def remap(text):
        return re.sub(r"\[(\d+)\]", lambda m: f"[{mapping[int(m[1])]}]" if int(m[1]) in mapping else m[0], text)
    result["main_answer"] = remap(result["main_answer"])
    for key in ("reasons", "steps", "notes"):
        result[key] = [remap(text) for text in result[key]]
    result["sources"] = [sources[n-1] for n in used]
    return result

"""Deterministic crop-stage and weather comparison for reviewed knowledge.

This module deliberately has no agronomic thresholds. It only compares
dimensionally compatible forecast values with published, locatable evidence.
"""
from __future__ import annotations

from app.services.agronomy.explanation import explanation_records, build_explanation
from app.services.agronomy.presentation import advisory_sections

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import hypot, isfinite
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AgroEvidence, AgroFact, AgroSource, AgroSourceVersion, CropCarePractice, CropEnvironmentRequirement, CropGrowthStage, CropProfile
from app.schemas.chat import ChatRequest
from app.schemas.hourly_weather import HourlyWeatherContextResponse
from app.schemas.weather import WeatherContextResponse
from app.services.agronomy.editor import fact_supports_row
from app.services.agro_rag_v2.curated import active_curated_release
from app.services.agronomy.knowledge import load_knowledge, estimate_stage, published_fact_eligible
from app.services.agronomy.lifecycle import build_lifecycle_profiles, resolve_lifecycle
from app.services.agronomy.planning import plan_weather_care


LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
STAGES = frozenset({
    "GERMINATION", "SEEDLING", "VEGETATIVE", "RAPID_GROWTH", "HARVEST_READY",
    "REGROWTH", "HEAD_FORMATION", "BOLTING", "FLOWERING", "SEED_MATURITY",
})
AGE_BASES = frozenset({"DAS", "DAT", "DAC"})
METRICS = frozenset({
    "AIR_TEMPERATURE", "SOIL_TEMPERATURE", "RELATIVE_HUMIDITY", "SOIL_MOISTURE",
    "RAINFALL", "WIND_SPEED", "WIND_GUST", "SHORTWAVE_RADIATION", "PAR", "VPD", "ET0", "ETC",
})
PRACTICES = frozenset({
    "WATERING", "FERTILIZATION", "SHADING", "DRAINAGE", "PEST_DISEASE_MONITORING",
    "IPM", "HARVEST", "POST_HARVEST", "REGROWTH_CARE",
})


@dataclass(frozen=True)
class ForecastObservation:
    metric: str
    value: float
    unit: str
    statistic: str
    temporal_basis: str
    interval_start: datetime
    interval_end: datetime
    source: str
    measurement_height_m: float | None = None
    quality: str = "forecast"


def resolve_stage(
    stages: Iterable[CropGrowthStage], *, age_days: int | None, age_basis: str | None,
    cultivation_system: str | None, variety: str | None = None,
    observed_stage: str | None = None, planting_method: str | None = None,
    observed_true_leaves: int | None = None, observed_height_cm: float | None = None,
) -> dict[str, Any]:
    """An age interval estimates a stage; numeric morphology can corroborate it.

    Legacy ``status`` is retained for existing clients. ``resolution_status``
    distinguishes confirmed, estimated and unconfirmed claims. Free prose,
    management milestones and a grower's stage label cannot confirm morphology.
    """
    def result(status: str, note: str, **values: Any) -> dict[str, Any]:
        return {"status": status, "resolution_status": "STAGE_UNCONFIRMED", "stage": None,
                "estimated_stage": None, "confidence": "UNDETERMINED", "stage_code": None,
                "age_interval": None, "evidence_ids": [], "missing_information": [],
                "note": note, **values}

    observed = (observed_stage or "").upper()
    if age_days is None or not age_basis:
        return result("INSUFFICIENT_INFORMATION", "Cần ngày tuổi và mốc tính tuổi để ước tính giai đoạn.",
                      missing_information=[key for key, value in (("age", age_days), ("age_basis", age_basis)) if value is None])
    basis = age_basis.upper()
    if basis not in AGE_BASES:
        return result("INVALID_AGE_BASIS", "Mốc tuổi phải là DAS, DAT hoặc DAC.", missing_information=["valid_age_basis"])
    applicable = [row for row in stages if row.review_status == "PUBLISHED"
                  and row.evidence_id and row.age_basis == basis
                  and "record_kind:HARVEST_WINDOW" not in (getattr(row, "expected_changes", None) or [])
                  and row.age_min_day is not None and row.age_max_day is not None
                  and row.age_min_day <= age_days <= row.age_max_day
                  and (row.cultivation_system is None or row.cultivation_system == cultivation_system)
                  and (row.variety is None or row.variety == variety)
                  and (not getattr(row, "planting_method", None) or row.planting_method == planting_method)]
    if observed in STAGES:
        observed_matches = [row for row in applicable if row.stage_code == observed]
        if observed_matches:
            applicable = observed_matches
        elif applicable and observed != applicable[0].stage_code:
            return result("OBSERVATION_CONFLICT", "Dấu hiệu người dùng quan sát khác ước tính theo tuổi; cần xác minh ngoài vườn.",
                          missing_information=["verify_age_and_morphology"])
    if not applicable:
        return result("MISSING_EVIDENCE", "Chưa có ánh xạ tuổi–giai đoạn đã xuất bản cho đúng bối cảnh.",
                      missing_information=["published_stage_interval"])
    codes = {row.stage_code for row in applicable}
    if len(codes) > 1:
        return result("TRANSITION", "Tuổi cây nằm trong vùng giao nhau của nhiều giai đoạn.",
                      candidate_codes=sorted(codes), evidence_ids=sorted({row.evidence_id for row in applicable}),
                      missing_information=["nonconflicting_stage_evidence"])
    row = min(applicable, key=lambda item: (item.age_max_day - item.age_min_day, item.stage_id))
    numeric_checks = []
    missing = []
    # Only explicit, source-reviewed numeric predicates are machine-readable.
    # Never parse arbitrary prose or infer leaf count from a harvest window.
    for indicator in row.morphological_indicators or []:
        if not isinstance(indicator, dict) or indicator.get("metric") not in {"TRUE_LEAF_COUNT", "HEIGHT_CM"}:
            continue
        value = observed_true_leaves if indicator["metric"] == "TRUE_LEAF_COUNT" else observed_height_cm
        bounds = (indicator.get("min"), indicator.get("max"))
        if not any(bound is not None for bound in bounds):
            continue
        if any(bound is not None and (not isinstance(bound, (int, float)) or not isfinite(bound)) for bound in bounds):
            return result("MISSING_EVIDENCE", "Điều kiện hình thái có cấu trúc chưa hợp lệ.", missing_information=["valid_morphology_criterion"])
        if value is None:
            missing.append("observed_true_leaves" if indicator["metric"] == "TRUE_LEAF_COUNT" else "observed_height_cm")
            continue
        numeric_checks.append((bounds[0] is None or value >= bounds[0]) and (bounds[1] is None or value <= bounds[1]))
    if False in numeric_checks:
        return result("OBSERVATION_CONFLICT", "Số lá hoặc chiều cao quan sát không khớp khoảng tuổi có nguồn; cần kiểm tra lại.",
                      evidence_ids=[row.evidence_id], missing_information=["verify_age_and_morphology"])
    confirmed = bool(numeric_checks) and not missing
    stage_data = {"stage_code": row.stage_code, "stage_name_vi": row.stage_name_vi}
    return result("RESOLVED", "Giai đoạn được đối chiếu bằng tuổi và dấu hiệu hình thái có nguồn." if confirmed else
                  "Giai đoạn ước tính theo khoảng tuổi đã công bố; cần đối chiếu hình thái ngoài vườn.",
                  resolution_status="STAGE_CONFIRMED" if confirmed else "STAGE_ESTIMATED",
                  stage=stage_data if confirmed else None, estimated_stage=None if confirmed else stage_data,
                  confidence="CORROBORATED" if confirmed else "AGE_REFERENCE_ONLY",
                  stage_code=row.stage_code, stage_name_vi=row.stage_name_vi,
                  age_interval={"min": row.age_min_day, "max": row.age_max_day, "basis": basis},
                  morphological_indicators=[item for item in row.morphological_indicators or [] if isinstance(item, str)],
                  morphology_criteria=[item for item in row.morphological_indicators or [] if isinstance(item, dict)],
                  uncertainty=row.uncertainty, evidence_ids=[row.evidence_id],
                  missing_information=missing or ([] if confirmed else ["source_backed_morphology_check"]))


def match_care_practice(practice: CropCarePractice, request: ChatRequest,
                        comparisons: list[dict[str, Any]]) -> dict[str, Any]:
    """Match explicit observations without interpreting prose as a rule.

    Unsupported conditions fail closed and are returned to the operator trace.
    Numeric watering, pesticide application and doses are outside this matcher.
    """
    def outcome(status: str, missing: list[str] | None = None, **extra: Any) -> dict[str, Any]:
        return {"practice_id": practice.practice_id, "status": status,
                "missing_information": missing or [], **extra}

    if practice.review_status != "PUBLISHED" or not practice.evidence_id:
        return outcome("NOT_PUBLISHED")
    if practice.cultivation_system and practice.cultivation_system != request.production_system:
        return outcome("NOT_APPLICABLE")
    if practice.variety and practice.variety != request.variety:
        return outcome("NOT_APPLICABLE")
    if practice.practice_type not in PRACTICES | {"WATERING_CHECK", "THINNING", "TRANSPLANTING", "RAIN_PROTECTION", "FLOOD_RECOVERY"}:
        return outcome("UNSUPPORTED_ACTION")
    if practice.practice_type == "WATERING" or practice.dosage_if_verified:
        return outcome("REQUIRES_SEPARATE_ASSESSMENT", ["verified_water_or_dosage_assessment"])
    trigger = practice.trigger_conditions or {}
    field = request.field_observations
    missing = []
    if practice.preconditions:
        confirmed = set(field.confirmed_preconditions) if field else set()
        missing.extend(f"precondition:{value}" for value in practice.preconditions if value not in confirmed)
    if practice.practice_type == "FERTILIZATION" and not (field and field.fertilization_history_known is True):
        missing.append("fertilization_history_known")
    comparison = None
    if practice.trigger_type == "WEATHER_COMPARISON":
        comparison = next((item for item in comparisons
                           if item["requirement_id"] == trigger.get("requirement_id")
                           and item["status"] == trigger.get("comparison_status")), None)
        if comparison is None:
            return outcome("NO_COMPATIBLE_FORECAST_COMPARISON")
    elif practice.trigger_type == "OBSERVATION":
        if field is None:
            missing.append("field_observations")
    else:
        return outcome("MANUAL_REVIEW_REQUIRED")

    context = {"crop_id": request.crop, "production_system": request.production_system,
               "production_goal": request.production_goal, "planting_method": request.planting_method,
               "cultivation_method": request.planting_method, "cultivar_group": request.variety,
               "age_basis": request.age_basis, "true_leaf_count": request.observed_true_leaves,
               "age": request.crop_age_days,
               "field_observation_required": field is not None,
               "previous_fertilization_required": field.fertilization_history_known if field else None,
               **(field.model_dump(exclude={"confirmed_preconditions", "observed_at"}) if field else {})}
    metadata = {"source_scope"}
    forecast_keys = {"requirement_id", "comparison_status"}
    for key, expected in trigger.items():
        if key in metadata or key in forecast_keys and comparison is not None:
            continue
        if key in {"age_min", "age_min_days", "age_max", "age_max_days"}:
            if request.crop_age_days is None or not trigger.get("age_basis"):
                missing.append("age_and_age_basis")
            elif (key.startswith("age_min") and request.crop_age_days < expected or
                  key.startswith("age_max") and request.crop_age_days > expected):
                return outcome("NOT_APPLICABLE")
            continue
        if key not in context or context[key] is None:
            missing.append(key)
        elif isinstance(expected, list):
            # A list is a set of supported observations, not a fabricated range.
            if context[key] not in expected:
                return outcome("NOT_APPLICABLE")
        elif context[key] != expected:
            return outcome("NOT_APPLICABLE")
    if not trigger:
        missing.append("explicit_trigger")
    if missing:
        return outcome("MISSING_INFORMATION", sorted(set(missing)))
    return outcome("MATCHED", comparison=comparison,
                   basis="forecast_risk" if comparison else "field_observation",
                   observed_at=field.observed_at.isoformat() if field else None)


def compare_requirement(requirement: CropEnvironmentRequirement, observation: ForecastObservation, *,
                        stage_id: str | None, cultivation_system: str | None,
                        variety: str | None = None) -> dict[str, Any]:
    """A mismatch is INSUFFICIENT_EVIDENCE, never an inferred stress event."""
    base = {"requirement_id": requirement.requirement_id, "evidence_id": requirement.evidence_id,
            "metric": requirement.metric, "forecast_source": observation.source,
            "interval_start": observation.interval_start.isoformat(), "interval_end": observation.interval_end.isoformat()}
    if requirement.review_status != "PUBLISHED" or not requirement.evidence_id:
        return {**base, "status": "INSUFFICIENT_EVIDENCE", "reason": "Requirement chưa được xuất bản cùng bằng chứng."}
    if requirement.stage_id and requirement.stage_id != stage_id:
        return {**base, "status": "NOT_APPLICABLE", "reason": "Sai giai đoạn."}
    if requirement.cultivation_system and requirement.cultivation_system != cultivation_system:
        return {**base, "status": "NOT_APPLICABLE", "reason": "Sai hệ thống canh tác."}
    if requirement.variety and requirement.variety != variety:
        return {**base, "status": "NOT_APPLICABLE", "reason": "Sai nhóm giống."}
    if (requirement.metric != observation.metric or requirement.unit != observation.unit
            or requirement.statistic != observation.statistic
            or requirement.temporal_basis != observation.temporal_basis):
        return {**base, "status": "INSUFFICIENT_EVIDENCE", "reason": "Metric, đơn vị hoặc thống kê/thời gian không tương thích."}
    duration = (observation.interval_end - observation.interval_start).total_seconds() / 3600
    if requirement.exposure_duration_hours is not None and abs(requirement.exposure_duration_hours - duration) > 1e-6:
        return {**base, "status": "INSUFFICIENT_EVIDENCE", "reason": "Độ dài khoảng phơi nhiễm không tương thích."}
    if requirement.measurement_height_m is not None and (
        observation.measurement_height_m is None or abs(requirement.measurement_height_m - observation.measurement_height_m) > 1e-6
    ):
        return {**base, "status": "INSUFFICIENT_EVIDENCE", "reason": "Độ cao đo không tương thích."}
    if requirement.value_min is None and requirement.value_max is None:
        return {**base, "status": "INSUFFICIENT_EVIDENCE", "reason": "Nguồn chưa cho ngưỡng số."}
    if requirement.value_min is not None and observation.value < requirement.value_min:
        relation = "BELOW_REFERENCE"
    elif requirement.value_max is not None and observation.value > requirement.value_max:
        relation = "ABOVE_REFERENCE"
    else:
        relation = "WITHIN_REFERENCE"
    # An optimal range is never silently promoted to a stress threshold.
    status = "EVIDENCE_BACKED_RISK" if requirement.reference_kind == "STRESS" and relation != "WITHIN_REFERENCE" else relation
    return {**base, "status": status, "relation": relation, "observed_value": observation.value,
            "reference_min": requirement.value_min, "reference_max": requirement.value_max,
            "unit": requirement.unit, "reference_kind": requirement.reference_kind,
            "scope": "STAGE_SPECIFIC" if requirement.stage_id else "CROP_GENERAL"}


def weather_observations(weather: WeatherContextResponse, hourly: HourlyWeatherContextResponse | None) -> list[ForecastObservation]:
    """Adapt existing contexts without network calls or temporal interpolation."""
    result: list[ForecastObservation] = []
    if hourly and hourly.status in {"available", "partial"}:
        hourly_source = "synthetic_evaluation" if hourly.provider == "synthetic_evaluation" else "open_meteo_hourly"
        for point in hourly.points:
            instant = point.valid_time
            for metric, value, unit, height in (
                ("AIR_TEMPERATURE", point.temperature_c, "°C", 2.0),
                ("RELATIVE_HUMIDITY", point.relative_humidity_percent, "%", 2.0),
                ("WIND_SPEED", point.wind_speed_m_s, "m/s", 10.0),
                ("WIND_GUST", point.wind_gust_m_s, "m/s", 10.0),
                ("VPD", point.vapour_pressure_deficit_kpa, "kPa", None),
            ):
                if value is not None:
                    result.append(ForecastObservation(metric, value, unit, "INSTANT", "HOUR", instant, instant,
                                                      hourly_source, height, hourly.status))
            for metric, value, unit, start, end, statistic in (
                ("RAINFALL", point.precipitation_mm, "mm", point.precipitation_interval_start, point.precipitation_interval_end, "SUM"),
                ("SHORTWAVE_RADIATION", point.shortwave_radiation_w_m2, "W/m²", point.radiation_interval_start, point.radiation_interval_end, "MEAN"),
                ("ET0", point.et0_mm, "mm", point.et0_interval_start, point.et0_interval_end, "SUM"),
            ):
                if value is not None:
                    result.append(ForecastObservation(metric, value, unit, statistic, "HOUR", start, end,
                                                      hourly_source, None, hourly.status))
    for value in weather.values if weather.status in {"available", "partial"} else []:
        if value.target == "2t" and value.unit in {"K", "°C"}:
            number = value.corrected_value - 273.15 if value.unit == "K" else value.corrected_value
            result.append(ForecastObservation("AIR_TEMPERATURE", number, "°C", "INSTANT", "MOS_STEP",
                                              value.valid_time, value.valid_time, "ecmwf_open_data_mos", 2.0, weather.status))
        elif value.target == "tp" and value.unit in {"m", "mm"}:
            number = value.corrected_value * 1000 if value.unit == "m" else value.corrected_value
            result.append(ForecastObservation("RAINFALL", number, "mm", "SUM", "MOS_INTERVAL",
                                              value.interval_start, value.interval_end, "ecmwf_open_data_mos", None, weather.status))
        elif value.target == "ssr" and value.unit == "J m**-2":
            result.append(ForecastObservation("SHORTWAVE_RADIATION", value.corrected_value, "J/m²",
                                              "SUM", "MOS_INTERVAL", value.interval_start, value.interval_end,
                                              "ecmwf_open_data_mos", None, weather.status))
    vectors: dict[datetime, dict[str, float]] = {}
    for value in weather.values if weather.status in {"available", "partial"} else []:
        if value.target in {"10u", "10v"} and value.unit == "m s**-1":
            vectors.setdefault(value.valid_time, {})[value.target] = value.corrected_value
    for instant, components in vectors.items():
        if "10u" in components and "10v" in components:
            result.append(ForecastObservation("WIND_SPEED", hypot(components["10u"], components["10v"]),
                                              "m/s", "INSTANT", "MOS_STEP", instant, instant,
                                              "ecmwf_open_data_mos", 10.0, weather.status))
    return result


def complete_interval_total(observations: Iterable[ForecastObservation], start: datetime, end: datetime) -> float | None:
    """Sum only disjoint, numeric intervals that exactly cover [start, end)."""
    ordered = sorted((item for item in observations if item.interval_end > start and item.interval_start < end),
                     key=lambda item: (item.interval_start, item.interval_end))
    cursor = start
    total = 0.0
    for item in ordered:
        if item.interval_start != cursor or item.interval_end > end or item.interval_end <= cursor:
            return None
        total += item.value
        cursor = item.interval_end
    return total if cursor == end else None


class AgronomicDecisionEngine:
    def __init__(self, session: Session, release_id: str, mode: str = "published"):
        if mode not in {"published", "preview", "reference"}:
            raise ValueError("Unknown agronomic execution mode.")
        self.session = session
        self.release_id = release_id
        self.mode = mode
        # A sealed projection restricts every structured row to the active
        # curated IDs. Without activation the legacy V2 release is unchanged.
        self.curated = active_curated_release(get_settings()) if mode == "published" and release_id == get_settings().rag_v2_release_id else None

    def _published(self, rows: Iterable[Any]) -> list[Any]:
        """Cross-check the V2 evidence review gate, not only a row status."""
        eligible = []
        for row in rows:
            if row.review_status != "PUBLISHED" or row.release_id != self.release_id or not row.evidence_id:
                continue
            if isinstance(row, CropGrowthStage) and "record_kind:HARVEST_WINDOW" in (row.expected_changes or []):
                continue
            if self.curated is not None:
                id_field = ("stage_id" if isinstance(row, CropGrowthStage) else
                            "requirement_id" if isinstance(row, CropEnvironmentRequirement) else "practice_id")
                allowed_field = ("stage_ids" if id_field == "stage_id" else
                                 "requirement_ids" if id_field == "requirement_id" else "practice_ids")
                if getattr(row, id_field) not in self.curated[allowed_field]:
                    continue
            evidence = self.session.get(AgroEvidence, row.evidence_id)
            if (not evidence or evidence.review_status != "PUBLISHED"
                    or evidence.source_version_id != row.source_version_id
                    or evidence.crop_id != row.crop_id
                    or not row.cultivation_system or evidence.production_system != row.cultivation_system):
                continue
            version = self.session.get(AgroSourceVersion, row.source_version_id)
            source = self.session.get(AgroSource, version.source_id) if version else None
            if (not version or version.lifecycle_status != "PUBLISHED"
                    or not source or source.lifecycle_status != "PUBLISHED"
                    or source.crop_id != row.crop_id
                    or source.production_system != row.cultivation_system):
                continue
            published_facts = self.session.scalars(select(AgroFact).where(
                AgroFact.evidence_id == row.evidence_id,
                AgroFact.source_version_id == row.source_version_id,
                AgroFact.crop_id == row.crop_id,
                AgroFact.production_system == row.cultivation_system,
                AgroFact.release_id == self.release_id,
                AgroFact.review_status == "PUBLISHED",
                AgroFact.published_at.is_not(None),
            )).all()
            if any(fact_supports_row(fact, row) for fact in published_facts):
                eligible.append(row)
        return eligible

    def evaluate(self, request: ChatRequest, weather: WeatherContextResponse,
                 hourly: HourlyWeatherContextResponse | None = None, *, knowledge_disabled: bool = False,
                 research_observations: list[ForecastObservation] | None = None,
                 knowledge_selection: dict[str, set[str]] | None = None) -> dict[str, Any]:
        if research_observations is not None and (self.mode!='reference' or weather.status!='missing'):
            raise ValueError('Research diagnostic observations require reference mode and non-actionable weather')
        if not request.crop:
            return {"status": "INSUFFICIENT_INFORMATION", "limitations": ["Chưa chọn cây trồng."]}
        profile = self.session.get(CropProfile, request.crop)
        profile_data = ({"crop_id": profile.crop_id, "name_vi": profile.name_vi,
                         "scientific_name": profile.scientific_name, "varieties": profile.varieties,
                         "cultivation_systems": profile.cultivation_systems} if profile else
                        {"crop_id": request.crop, "status": "CATALOG_UNAVAILABLE"})
        if self.curated is not None:
            profile_data = next((item for item in self.curated["_artifacts"]["crop_profiles.json"]
                                 if item["crop_id"] == request.crop),
                                {"crop_id": request.crop, "status": "CATALOG_UNAVAILABLE"})
        knowledge = load_knowledge(self.session, self.release_id, self.mode,
                                   crop_id=request.crop, production_system=request.production_system)
        if knowledge_selection is not None:
            # The gated unified adapter supplies IDs only. Published SQL data
            # and all existing comparison/action rules remain authoritative;
            # indexed text or caller-provided numeric values never enter here.
            if self.mode != "published" or set(knowledge_selection) != {"fact_ids", "stage_ids", "requirement_ids", "practice_ids"}:
                raise ValueError("Published unified knowledge selection requires explicit ID sets.")
            if any(not isinstance(values, (set, frozenset)) or any(not isinstance(v, str) for v in values)
                   for values in knowledge_selection.values()):
                raise ValueError("Unified knowledge selection must contain IDs only.")
            selected_records = [row for row in knowledge["records"] if row["fact_id"] in knowledge_selection["fact_ids"]]
            selected_facts = {row["fact_id"]: self.session.get(AgroFact, row["fact_id"]) for row in selected_records}
            def supported(row):
                return any(fact is not None and fact.evidence_id == row.evidence_id
                           and fact.source_version_id == row.source_version_id and fact.crop_id == row.crop_id
                           and fact.production_system == row.cultivation_system and fact_supports_row(fact, row)
                           for fact in selected_facts.values())
            selected_stages = [row for row in knowledge["stages"]
                               if row.stage_id in knowledge_selection["stage_ids"] and supported(row)]
            selected_stage_ids = {row.stage_id for row in selected_stages}
            selected_requirements = [row for row in knowledge["requirements"]
                if row.requirement_id in knowledge_selection["requirement_ids"] and supported(row)
                and (not row.stage_id or row.stage_id in selected_stage_ids)]
            selected_practice_rows = [row for row in knowledge["practice_rows"]
                if row.practice_id in knowledge_selection["practice_ids"] and supported(row)
                and (not row.stage_id or row.stage_id in selected_stage_ids)]
            practice_ids = {row.practice_id for row in selected_practice_rows}
            selected_practices = [row for row in knowledge["practices"] if row["practice_id"] in practice_ids
                                 and set(row["fact_ids"]) <= set(selected_facts)]
            knowledge = {**knowledge, "records": selected_records,
                "groups": {kind: [row for row in selected_records if row["record_kind"] == kind] for kind in knowledge["groups"]},
                "stages": selected_stages, "requirements": selected_requirements,
                "practices": selected_practices, "practice_rows": selected_practice_rows,
                "eligible_fact_ids": sorted(selected_facts)}
            knowledge["counts"] = {**{kind: len(rows) for kind, rows in knowledge["groups"].items()},
                "stages": len(selected_stages), "requirements": len(selected_requirements), "practices": len(selected_practices)}
        if knowledge_disabled:
            knowledge = {**knowledge, "records": [], "practices": [], "stages": [], "requirements": []}
        records = [row for row in knowledge["records"] if row["crop_id"] == request.crop
                   and row["production_system"] == request.production_system]
        practices = [row for row in knowledge["practices"] if row["crop_id"] == request.crop
                     and row["cultivation_system"] == request.production_system]
        stages = [row for row in knowledge["stages"] if row.crop_id == request.crop
                  and row.cultivation_system == request.production_system]
        requirements = [row for row in knowledge["requirements"] if row.crop_id == request.crop
                        and row.cultivation_system == request.production_system]
        stage = resolve_stage(stages, age_days=request.crop_age_days, age_basis=request.age_basis,
                              cultivation_system=request.production_system, observed_stage=request.growth_stage,
                              variety=request.variety, planting_method=request.planting_method,
                              observed_true_leaves=request.observed_true_leaves, observed_height_cm=request.observed_height_cm)
        if stage["resolution_status"] == "STAGE_UNCONFIRMED":
            stage = resolve_lifecycle(request, {**knowledge, "records": records})
        stage_id = next((row.stage_id for row in stages if row.stage_code == stage.get("stage_code")
                         and row.evidence_id in stage.get("evidence_ids", [])), None)
        stage["stage_id"] = stage_id
        observations = weather_observations(weather, hourly) if research_observations is None else research_observations
        # Reference-only and experimental records are displayed as references,
        # never promoted to instantaneous crop stress thresholds.
        comparable = [row for row in requirements if row.reference_kind not in {"REFERENCE", "QUALITATIVE", "EXPERIMENTAL"}
                      and row.statistic != "UNSPECIFIED" and row.temporal_basis != "UNSPECIFIED"
                      and (row.applicability_conditions or {}).get("forecast_comparison_eligible", True)]
        comparisons = [compare_requirement(req, obs, stage_id=stage_id,
                        cultivation_system=request.production_system, variety=request.variety) for req in comparable for obs in observations]
        comparisons = [row for row in comparisons if row["status"] in {
            "WITHIN_REFERENCE", "BELOW_REFERENCE", "ABOVE_REFERENCE", "EVIDENCE_BACKED_RISK"}]
        citations_by_id = {}
        for row in records:
            item = citations_by_id.setdefault(row["evidence_id"], {
                "evidence_id": row["evidence_id"], "fact_ids": [], "title": row["source_title"],
                "source_id": row["source_id"], "source_url": row["source_url"], "locator": row["locator"],
                "source_org": row.get("source_org"), "verification_status": row.get("verification_status"),
                "reference_eligible": row.get("reference_eligible", False),
                "source_version_id": row["source_version_id"], "content_hash": row["content_hash"],
                "statement": row["statement"], "applicability": row["applicability"],
                "review_status": row["review_status"], "limitations": row["limitations"]})
            item["fact_ids"].append(row["fact_id"])
        citations = list(citations_by_id.values())
        context = {"mode": self.mode, "preview": self.mode == "preview", "growth_stage": stage,
                   "requirements": requirements, "evidence": citations, "limitations": knowledge["limitations"]}
        care = plan_weather_care(request, weather, hourly, practices, knowledge=context,
                                 preview=self.mode == "preview")
        actions = care["actions"]
        eligible_practices = {row["practice_id"]: row for row in knowledge["practices"]}
        match_by_id = {row["practice_id"]: row for row in care["match_trace"]}
        selected_ids = {row["practice_id"] for row in actions}
        selection_trace = []
        raw_practices = ([] if knowledge_disabled else self.session.scalars(select(CropCarePractice).where(
            CropCarePractice.release_id == self.release_id)).all())
        audit_facts = ([] if knowledge_disabled else self.session.scalars(select(AgroFact).where(AgroFact.release_id == self.release_id)).all())
        audit_versions = {} if knowledge_disabled else {row.source_version_id: row for row in self.session.scalars(select(AgroSourceVersion)).all()}
        audit_evidence = {} if knowledge_disabled else {row.evidence_id: row for row in self.session.scalars(select(AgroEvidence)).all()}
        audit_sources = {} if knowledge_disabled else {row.source_id: row for row in self.session.scalars(select(AgroSource)).all()}
        for candidate in raw_practices:
            projection = eligible_practices.get(candidate.practice_id)
            audit_fact = next((row for row in audit_facts if row.evidence_id == candidate.evidence_id
                               and fact_supports_row(row, candidate)), None)
            audit_version = audit_versions.get(candidate.source_version_id)
            audit_source = audit_sources.get(audit_version.source_id) if audit_version else None
            audit_excerpt = audit_evidence.get(candidate.evidence_id)
            source_eligible = projection is not None or bool(self.mode == "published" and audit_fact
                and candidate.review_status == "PUBLISHED" and published_fact_eligible(self.session, audit_fact, self.release_id))
            match = match_by_id.get(candidate.practice_id, {})
            included = candidate.practice_id in selected_ids
            reason = match.get("status") or ("CROP_MISMATCH" if candidate.crop_id != request.crop else
                "CULTIVATION_SYSTEM_MISMATCH" if candidate.cultivation_system != request.production_system else "SOURCE_OR_APPROVAL_GATE")
            selection_trace.append({"candidate_id": candidate.practice_id, "fact_id": (projection or {}).get("source_fact_id") or (audit_fact.fact_id if audit_fact else None),
                "evidence_id": candidate.evidence_id, "source_id": (projection or {}).get("source_id") or (audit_version.source_id if audit_version else None),
                "source_approval": {"eligible": source_eligible, "review_status": candidate.review_status,
                    "source_status": audit_source.lifecycle_status if audit_source else None,
                    "version_status": audit_version.lifecycle_status if audit_version else None,
                    "evidence_status": audit_excerpt.review_status if audit_excerpt else None,
                    "fact_status": audit_fact.review_status if audit_fact else None,
                    "mode": self.mode, "reuse_rights": "NOT_ASSERTED_BY_RUNTIME"},
                "crop_identity": {"expected": candidate.crop_id, "actual": request.crop, "matched": candidate.crop_id == request.crop},
                "production_goal": {"actual": request.production_goal, "source_conditions": (candidate.trigger_conditions or {}).get("production_goal")},
                "cultivation_system": {"expected": candidate.cultivation_system, "actual": request.production_system},
                "age_stage": {"age": request.crop_age_days, "age_basis": request.age_basis,
                    "stage_code": stage.get("stage_code"), "stage_status": stage.get("resolution_status"),
                    "source_conditions": candidate.trigger_conditions if self.mode == "preview" or projection else None},
                "weather_preconditions": {"scenarios": care["weather_scenarios"], "unverified": match.get("unverified_conditions", [])},
                "rule_outcome": reason, "included": included, "reason": reason,
                "citation_id": candidate.evidence_id if included else None})
        for action in actions:
            matched = next((item for item in care["match_trace"] if item["practice_id"] == action["practice_id"]), {})
            if matched.get("uses_field_observations") and not matched.get("unverified_conditions"):
                action["basis"] = "field_observation"
        limits = list(care["limitations"])
        if stage["resolution_status"] == "STAGE_UNCONFIRMED":
            limits.append(stage["note"])
        if not requirements:
            limits.append("Chưa có yêu cầu môi trường có cấu trúc đủ điều kiện; chính sách lập lịch dự báo không phải ngưỡng sinh lý của cây.")
        plan = care["irrigation_planning"]
        water = {"status": "FORECAST_PLANNING_ONLY", "irrigation_required": None, "note": plan["answer_text_vi"]}
        if weather.requested_start and weather.requested_end:
            water["complete_hourly_rain_mm"] = complete_interval_total(
                [row for row in observations if row.metric == "RAINFALL" and row.source == "open_meteo_hourly"],
                weather.requested_start, weather.requested_end)
        trace = {"rule_version": "agronomy-v2-forecast-planning", "mode": self.mode,
                 "release_id": self.release_id, "active_curated_release": self.curated["release_id"] if self.curated else None,
                 "stage_evidence_ids": stage["evidence_ids"],
                 "requirement_ids": [row["requirement_id"] for row in comparisons],
                 "practice_ids": [row["practice_id"] for row in actions],
                 "eligible_fact_ids": [row["fact_id"] for row in records],
                 "forecast_sources": sorted({row.source for row in observations}),
                 "care_matches": care["match_trace"], "selection_trace": selection_trace, "irrigation": plan["reasoning_trace"],
                 "care_selection": care.get("selection_trace", {}),
                 "soil_inputs_used": False, "candidate_access": self.mode in {"preview", "reference"}}
        lifecycle = build_lifecycle_profiles({**knowledge, "records": records, "practices": practices}, [profile_data])[request.crop]
        harvest_references = []
        if "harvest" in care.get("intents", []):
            for row in lifecycle["harvest_windows"]:
                observation = row.get("observation") or {}
                payload = row.get("fact_payload") or {}
                if (observation.get("age_basis") == request.age_basis
                        and observation.get("age_min_days") is not None and observation.get("age_max_days") is not None
                        and observation["age_min_days"] <= request.crop_age_days <= observation["age_max_days"]
                        and payload.get("production_goal", "leaf") == request.production_goal):
                    harvest_references.append({"age_min_days": observation["age_min_days"],
                        "age_max_days": observation["age_max_days"], "age_basis": request.age_basis,
                        "evidence_id": row["evidence_id"], "statement": row["statement"]})
            harvest_references = harvest_references[:2]
        supporting = care.get("conditional_actions", [])[:2] + care.get("related_references", [])[:2]
        background = explanation_records(records, request, care.get("intents", []), care, stage) if not knowledge_disabled else []
        trace["explanation_knowledge"] = [{"fact_id": row["fact_id"], "evidence_id": row["evidence_id"],
            "purpose": row["explanation_purpose"], "use": "BACKGROUND_NOT_EXECUTION"} for row in background]
        used_evidence = set(stage.get("evidence_ids", [])) | {identifier for row in actions + supporting for identifier in row.get("evidence_ids", [])}
        used_evidence.update(row["evidence_id"] for row in background)
        used_evidence.update(row["evidence_id"] for row in comparisons if row.get("evidence_id"))
        used_evidence.update(row["evidence_id"] for row in harvest_references)
        compact_citations = [row for row in citations if row["evidence_id"] in used_evidence]
        result = {"status": "EVALUATED", "mode": self.mode, "labels": knowledge["labels"],
                "crop_profile": profile_data, "growth_stage": stage,
                "lifecycle_profile": lifecycle,
                "target_time_window": plan.get("recommended_window"), "stage_estimate": stage,
                "forecast_source": {"mos": weather.source, "hourly": hourly.provider if hourly else None},
                "forecast_coverage": {"mos": weather.coverage, "hourly": care["weather_summary"].get("during", {})},
                "forecast_quality": plan.get("rain_forecast_confidence"),
                "requirements_used": comparisons, "selected_care_actions": actions,
                "conditional_actions": care.get("conditional_actions", []),
                "related_references": care.get("related_references", []),
                "harvest_timing_references": harvest_references,
                "excluded_actions": care.get("excluded_actions", []),
                "exclusion_reasons": care.get("exclusion_reasons", []),
                "excluded_action_reasons": [row for row in selection_trace if not row["included"]],
                "decision_confidence": plan.get("rain_forecast_confidence"), "citations": compact_citations,
                "expression_context": {"stage": stage, "weather": plan.get("weather_summary"),
                    "actions": actions[:5], "citations": compact_citations[:10], "mode": self.mode,
                    "limitations": list(dict.fromkeys(limits))},
                "environment_requirements": [{"requirement_id": row.requirement_id, "metric": row.metric,
                    "value_min": row.value_min, "value_max": row.value_max, "unit": row.unit,
                    "statistic": row.statistic, "temporal_basis": row.temporal_basis,
                    "reference_kind": row.reference_kind, "review_status": row.review_status,
                    "scope": (row.applicability_conditions or {}).get("stage_scope") or ("STAGE_SPECIFIC" if row.stage_id else "CROP_GENERAL"),
                    "applicability": row.applicability_conditions, "evidence_id": row.evidence_id} for row in requirements],
                "knowledge_references": records, "weather_summary": {**care["weather_summary"],
                    "mos_status": weather.status, "hourly_status": hourly.status if hourly else None,
                    "mos_source": weather.source, "hourly_source": hourly.provider if hourly else None},
                "weather_scenarios": care["weather_scenarios"], "weather_comparisons": comparisons,
                "water_assessment": water,
                "irrigation_planning": plan,
                "risks": [row for row in comparisons if row["status"] == "EVIDENCE_BACKED_RISK"],
                "care_recommendations": actions, "care_schedule": [], "weather_charts": {}, "evidence": compact_citations,
                "explanation_records": background,
                "limitations": list(dict.fromkeys(limits)), "answer_text_vi": plan["answer_text_vi"],
                "reasoning_trace": trace}
        if hourly and self.mode != "preview":
            packet = build_explanation(result, request, hourly, advisory_sections(result, request.question))
            result["advice_plan"] = packet["advice_plan"] if packet else None
        return result

"""Source-bound agronomic classification, candidate normalization and age anchors.

This module never approves knowledge. Normalization only prepares pending rows in
the existing tables; the caller owns the transaction. Published prose remains
prose until a reviewer publishes the corresponding explicit structural assertion.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from math import isfinite
import re
import time
import unicodedata
from typing import Any
from urllib.parse import urlparse
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AdminOperation, AgroEvidence, AgroFact, AgroSource, AgroSourceVersion,
    CropCarePractice, CropEnvironmentRequirement, CropGrowthStage, CropProfile,
)
from app.services.agronomy.editor import fact_supports_row


NORMALIZATION_VERSION = "agronomy-knowledge-v1"
RECORD_KINDS = (
    "CROP_PROFILE", "PHENOLOGY_OBSERVATION", "GROWTH_STAGE",
    "MANAGEMENT_MILESTONE", "HARVEST_WINDOW", "ENVIRONMENT_REFERENCE",
    "CARE_ACTION", "WEATHER_CARE_GUIDANCE",
)
PREVIEW_LABELS = ["RESEARCH PREVIEW", "NOT AGRONOMICALLY VALIDATED", "NOT FOR FIELD APPLICATION"]
REFERENCE_LABEL = "Khuyến nghị tham khảo từ tài liệu nông nghiệp; chưa được thẩm định riêng cho địa phương."
_TABLES = {
    "facts": (AgroFact, "fact_id"), "stages": (CropGrowthStage, "stage_id"),
    "requirements": (CropEnvironmentRequirement, "requirement_id"),
    "practices": (CropCarePractice, "practice_id"),
}
_ASSERTIONS = {"stages": "structured_stage", "requirements": "structured_requirement", "practices": "structured_practice"}
_STAGE_NAMES = {"GERMINATION": "Nảy mầm", "SEEDLING": "Cây con", "REGROWTH": "Tái sinh",
                "VEGETATIVE_GROWTH": "Phát triển thân lá"}
_WEATHER_ACTIONS = {"RAIN_PROTECTION", "SHADING", "DRAINAGE", "FLOOD_RECOVERY", "WIND_PROTECTION"}
_METRICS = {
    "air_temperature": "AIR_TEMPERATURE", "source_air_relative_humidity": "RELATIVE_HUMIDITY",
    "relative_humidity": "RELATIVE_HUMIDITY", "humidity": "RELATIVE_HUMIDITY",
    "rain": "RAINFALL", "rainfall": "RAINFALL", "wind": "WIND_SPEED",
    "wind_speed": "WIND_SPEED", "radiation": "SHORTWAVE_RADIATION",
    "shortwave_radiation": "SHORTWAVE_RADIATION", "light": "LIGHT_REFERENCE",
    "temperature": "TEMPERATURE_UNSPECIFIED", "source_growth_temperature": "TEMPERATURE_UNSPECIFIED",
    "source_suitable_temperature": "TEMPERATURE_UNSPECIFIED", "source_optimal_temperature": "TEMPERATURE_UNSPECIFIED",
    "germination_temperature": "TEMPERATURE_UNSPECIFIED", "actual_drought": "WATER_NEED_REFERENCE",
    "moisture_unspecified": "MOISTURE_UNSPECIFIED", "water_stress": "WATER_NEED_REFERENCE",
    "hot_short_day_context": "ENVIRONMENT_UNSPECIFIED", "very_wet_or_heavy_rain": "RAINFALL",
    "daylength": "PHOTOPERIOD_REFERENCE",
    "water": "WATER_NEED_REFERENCE", "water_availability": "WATER_NEED_REFERENCE",
    "et0": "ET0", "etc": "ETC", "kc": "KC",
}
_COMPARABLE = {"AIR_TEMPERATURE", "RELATIVE_HUMIDITY", "RAINFALL", "WIND_SPEED",
               "SHORTWAVE_RADIATION", "PAR", "VPD", "ET0", "ETC"}


def _mode(mode: str) -> str:
    if mode in {"preview", "admin_preview", "research_preview"}:
        return "preview"
    if mode not in {"published", "reference"}:
        raise ValueError("Knowledge mode must be published or preview.")
    return mode


def _source_fold(value: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", value)).strip().casefold()


@lru_cache(maxsize=64)
def _verified_snapshot(object_path: str, content_hash: str, epoch: int) -> tuple[str, tuple[str, ...]]:
    """Read immutable original bytes, verify their hash, then extract locally.

    Cache expires every five minutes; failed reads are never cached. No source
    document is returned to the browser or sent to a language provider.
    """
    from app.services.object_store import ObjectStore
    raw = ObjectStore().get_bytes(object_path)
    if hashlib.sha256(raw).hexdigest() != content_hash.lower():
        raise ValueError("Snapshot hash mismatch")
    if raw.lstrip().startswith(b"%PDF"):
        import fitz
        with fitz.open(stream=raw, filetype="pdf") as document:
            pages = tuple(_source_fold(page.get_text()) for page in document)
        return _source_fold(" ".join(pages)), pages
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "nav", "noscript"]):
        tag.decompose()
    return _source_fold(soup.get_text(" ", strip=True)), ()


def reference_evidence_verified(evidence: Any, version: Any) -> bool:
    """Technical integrity only, never an agronomic approval or reuse grant."""
    try:
        text, pages = _verified_snapshot(version.object_path, version.content_hash, int(time.time() // 300))
        statement = _source_fold(evidence.statement)
        locator = evidence.locator or {}
        page = locator.get("pdf_page_zero_based")
        if pages and page is not None:
            return isinstance(page, int) and 0 <= page < len(pages) and statement in pages[page]
        if pages:
            printed = locator.get("printed_page", locator.get("page"))
            if isinstance(printed, int):
                return any(statement in value and re.search(r"(?<!\d)" + str(printed) + r"(?!\d)", value[-180:]) for value in pages)
            return False
        if not statement or statement not in text:
            return False
        # HTML section locators must contain a real heading/paragraph anchor,
        # rather than merely a nonempty fabricated locator dictionary.
        anchor = str(locator.get("section") or locator.get("paragraph") or locator.get("source_locator") or "")
        anchors = re.split(r"\s+[—–]\s+|\s+—|—\s+", _source_fold(anchor))
        for value in anchors[:2]:
            value = re.sub(r"^\s*[\d.a-z]+[./)]\s*", "", value)
            if len(value) >= 4 and value in text:
                return True
        return False
    except Exception:
        return False


def _identifier(*parts: Any) -> str:
    return str(uuid5(NAMESPACE_URL, ":".join([NORMALIZATION_VERSION, *map(str, parts)])))


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _finite(value: Any) -> float | int | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) else None


def _specified(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not any(
        token in value.lower() for token in ("unspecified", "not_specified", "not specified", "unresolved", "unknown"))


def classify_fact(fact: AgroFact, evidence: AgroEvidence | None = None) -> str:
    """Classify identifiers and supplied assertions, without turning prose into a rule."""
    payload = fact.fact_payload or {}
    kind = fact.fact_type.lower()
    if isinstance(payload.get("structured_practice"), dict):
        practice = payload["structured_practice"]
        trigger = practice.get("trigger_conditions") or {}
        return ("WEATHER_CARE_GUIDANCE" if practice.get("practice_type") in _WEATHER_ACTIONS
                or practice.get("trigger_type") == "WEATHER_COMPARISON" or trigger.get("weather_hazard") else "CARE_ACTION")
    if payload.get("record_kind") in RECORD_KINDS:
        return payload["record_kind"]
    if payload.get("record_kind") == "HARVEST_WINDOW" or "harvest" in kind:
        return "HARVEST_WINDOW"
    if isinstance(payload.get("structured_stage"), dict) and payload.get("stage_interval_supported") is not False:
        return "GROWTH_STAGE"
    if kind in {"crop_identity", "upland_production_scope", "lettuce_type_scope_reference", "leaf_vs_seed_goal",
                "production_system", "production_goal_distinction", "lettuce_type_morphology_comparison"}:
        return "CROP_PROFILE"
    if any(token in kind for token in ("transplant", "thinning", "milestone", "seed_treatment")):
        return "MANAGEMENT_MILESTONE"
    if any(token in kind for token in ("fertilizer", "fertilization", "nutrient", "irrigation_period")):
        return "CARE_ACTION"
    if any(token in kind for token in ("observation", "growth_measurement", "leaf_age", "stage_duration", "relative_growth")):
        return "PHENOLOGY_OBSERVATION"
    if any(token in kind for token in ("protection", "cover", "raised_bed", "care_protocol")):
        return "WEATHER_CARE_GUIDANCE"
    if (payload.get("weather_dimensions") or payload.get("environmental_reference")
            or payload.get("environmental_factor") or any(token in kind for token in ("environment", "temperature", "light", "moisture", "coefficient", "heat", "rain", "bolting", "water_"))):
        return "ENVIRONMENT_REFERENCE"
    if evidence and evidence.evidence_kind in {"crop_identity", "production_system", "production_goal_distinction"}:
        return "CROP_PROFILE"
    return "PHENOLOGY_OBSERVATION"


def _catalog(session: Session, release_id: str) -> dict[str, Any]:
    return {
        "facts": list(session.scalars(select(AgroFact).where(AgroFact.release_id == release_id).order_by(AgroFact.fact_id)).all()),
        "evidence": {row.evidence_id: row for row in session.scalars(select(AgroEvidence)).all()},
        "versions": {row.source_version_id: row for row in session.scalars(select(AgroSourceVersion)).all()},
        "sources": {row.source_id: row for row in session.scalars(select(AgroSource)).all()},
    }


def _active_projection(release_id: str) -> dict[str, Any] | None:
    from app.core.config import get_settings
    from app.services.agro_rag_v2.curated import active_curated_release

    settings = get_settings()
    return active_curated_release(settings) if release_id == settings.rag_v2_release_id else None


def _soil_fact(fact: AgroFact) -> bool:
    payload = fact.fact_payload or {}
    metric = str(payload.get("metric", "")).upper()
    structured = payload.get("structured_requirement") or {}
    return ("soil_environment" in fact.fact_type.lower() or metric.startswith("SOIL")
            or str(structured.get("metric", "")).upper().startswith("SOIL"))


def _chain(fact: AgroFact, catalog: dict[str, Any], mode: str) -> tuple[Any, Any, Any] | None:
    evidence = catalog["evidence"].get(fact.evidence_id)
    version = catalog["versions"].get(fact.source_version_id)
    source = catalog["sources"].get(version.source_id) if version else None
    if not evidence or not version or not source:
        return None
    url = urlparse(source.canonical_url or "")
    if (fact.source_version_id != evidence.source_version_id or not fact.production_system
            or any(row.crop_id != fact.crop_id or row.production_system != fact.production_system for row in (evidence, source))
            or url.scheme not in {"http", "https"} or not url.netloc or not version.object_path
            or not re.fullmatch(r"[0-9a-fA-F]{64}", version.content_hash or "")
            or not evidence.locator or not evidence.statement):
        return None
    statuses = (fact.review_status, evidence.review_status, version.lifecycle_status, source.lifecycle_status)
    payload = fact.fact_payload or {}
    nested_review = payload.get("review") if isinstance(payload.get("review"), dict) else {}
    if any(status in {"REJECTED", "SUPERSEDED"} for status in (*statuses, payload.get("review_status"), nested_review.get("status"))):
        return None
    if mode == "published" and (any(status != "PUBLISHED" for status in statuses) or not fact.published_at):
        return None
    if mode == "reference" and not reference_evidence_verified(evidence, version):
        return None
    return evidence, version, source


def published_fact_eligible(session: Session, fact: AgroFact, release_id: str) -> bool:
    """Shared provenance predicate for farmer-facing V2 retrieval.

    This admits an original reviewed reference, not an unreviewed transformation
    of that reference into a threshold, action or growth-stage assertion.
    """
    if fact.release_id != release_id or _soil_fact(fact):
        return False
    curated = _active_projection(release_id)
    if curated is not None and fact.fact_id not in curated["fact_ids"]:
        return False
    catalog = {"evidence": {fact.evidence_id: session.get(AgroEvidence, fact.evidence_id)},
               "versions": {fact.source_version_id: session.get(AgroSourceVersion, fact.source_version_id)}}
    version = catalog["versions"][fact.source_version_id]
    catalog["sources"] = {version.source_id: session.get(AgroSource, version.source_id)} if version else {}
    return _chain(fact, catalog, "published") is not None


def _observation(fact: AgroFact) -> dict[str, Any] | None:
    p = fact.fact_payload or {}
    if p.get("excluded_from_stage_and_age_resolution") or p.get("excluded_from_leaf_stage_resolution"):
        return None
    supplied = p.get("normalized_observation")
    if isinstance(supplied, dict):
        return deepcopy(supplied)
    growth = p.get("growth_observation") if isinstance(p.get("growth_observation"), dict) else {}
    basis = fact.age_basis or growth.get("age_basis") or p.get("age_reference_basis")
    minimum = fact.age_min_days if fact.age_min_days is not None else growth.get("normalized_age_min_days", growth.get("age_min_days"))
    maximum = fact.age_max_days if fact.age_max_days is not None else growth.get("normalized_age_max_days", growth.get("age_max_days"))
    point = p.get("approximate_age_days", p.get("approximate_days_after_sowing"))
    if minimum is None and maximum is None and _finite(point) is not None:
        minimum = maximum = point
    if not growth and minimum is None and maximum is None:
        return None
    valid_age = basis in {"DAS", "DAT", "DAC"} and any(_finite(x) is not None for x in (minimum, maximum))
    kind = classify_fact(fact)
    stage = None
    # These are observations of seedlings, never intervals defining the whole stage.
    if fact.fact_type in {"leaf_age_reference", "transplant_ready_stage", "transplant_milestone", "experimental_transplant_timing"}:
        stage = "SEEDLING"
    elif p.get("observed_event") == "germination" and minimum == maximum and valid_age:
        stage = "GERMINATION"
    explicit = p.get("stage_estimate_code")
    if explicit in _STAGE_NAMES and kind not in {"HARVEST_WINDOW", "CARE_ACTION"}:
        stage = explicit
    if kind == "HARVEST_WINDOW":
        stage = None
    anchors = sorted({x for x in (minimum, maximum) if _finite(x) is not None and x >= 0}) if valid_age and stage else []
    return {"record_kind": kind, "age_basis": basis, "age_min_days": minimum, "age_max_days": maximum,
            "source_observation": deepcopy(growth), "stage_estimate_code": stage,
            "supported_age_anchors_days": anchors, "stage_interval": False,
            "age_precision": p.get("age_precision", "SOURCE_REFERENCE"),
            "planting_method": "transplant" if "transplant" in fact.fact_type else p.get("planting_method"),
            "variety": p.get("variety"), "production_goal": p.get("production_goal"),
            "limitations": p.get("limitations"), "inference_risk": p.get("inference_risk")}


def _environment_references(fact: AgroFact) -> list[dict[str, Any]]:
    """Project supplied values; a missing statistic/window stays unspecified."""
    p = fact.fact_payload or {}
    if isinstance(p.get("environment_references"), list):
        return deepcopy(p["environment_references"])
    if isinstance(p.get("structured_practice"), dict) or isinstance(p.get("structured_requirement"), dict):
        return []
    inputs: list[dict[str, Any]] = []
    if isinstance(p.get("environmental_reference"), dict):
        inputs.append(p["environmental_reference"])
    for item in p.get("measurements") or []:
        if not isinstance(item, dict):
            continue
        variable = str(item.get("variable", "")).lower()
        if variable in _METRICS or variable.startswith("kc_"):
            inputs.append(item)
    variables = p.get("variables") or ([p.get("variable") or p.get("environmental_factor") or p.get("metric")] if any(p.get(k) for k in ("variable", "environmental_factor", "metric")) else [])
    for variable in variables:
        ranges = [(name, p[name]) for name in ("possible_range", "favourable_range", "source_range") if isinstance(p.get(name), dict)]
        if ranges:
            inputs.extend({**bounds, "variable": variable, "source_relation": name} for name, bounds in ranges)
        else:
            inputs.append({**p, "variable": variable})
    if not inputs and classify_fact(fact) == "ENVIRONMENT_REFERENCE":
        inputs.extend({"variable": value} for value in p.get("weather_dimensions") or [])
        if not inputs:
            inputs.append({"variable": "environment_unspecified"})
    result = []
    for item in inputs:
        variable = str(item.get("variable", "environment_unspecified")).lower()
        # Preserve legacy soil statements in facts, outside this weather knowledge projection.
        if "soil" in variable or variable == "source_field_moisture":
            continue
        metric = _METRICS.get(variable, "KC" if variable.startswith("kc_") else variable.upper())
        unit = item.get("unit") or p.get("unit") or "UNSPECIFIED"
        low = _finite(item.get("min", item.get("minimum")))
        high = _finite(item.get("max", item.get("maximum")))
        value = _finite(item.get("value", item.get("numeric_value")))
        # A measured scalar is a reference value, not a fabricated acceptable range.
        if item.get("value_c") is not None:
            value, unit = _finite(item["value_c"]), "°C"
        statistic = item.get("statistic", p.get("statistic"))
        window = item.get("time_window", item.get("temporal_basis", p.get("time_window", p.get("temporal_basis"))))
        statistic = statistic if _specified(statistic) else "UNSPECIFIED"
        window = window if _specified(window) else "UNSPECIFIED"
        experimental = "experiment" in str(p.get("claim_type", "")) or "experimental" in fact.fact_type
        reference_kind = ("EXPERIMENTAL" if experimental else "QUALITATIVE" if low is None and high is None and value is None else "REFERENCE")
        stage_scope = p.get("stage_scope") or ("STAGE_SPECIFIC" if p.get("fact_scope") == "STAGE_SPECIFIC"
                                               or variable == "germination_temperature" else "CROP_GENERAL")
        result.append({"crop_id": fact.crop_id, "stage_scope": stage_scope,
                       "stage_id": None, "metric": metric, "value_min": low, "value_max": high,
                       "reference_value": value, "unit": unit, "statistic": statistic, "time_window": window,
                       "temporal_basis": window, "reference_kind": reference_kind,
                       "exposure_duration_hours": _finite(item.get("exposure_duration_hours", p.get("exposure_duration_hours"))),
                       "measurement_height_m": _finite(item.get("measurement_height_m", p.get("measurement_height_m"))),
                       "source_variable": variable, "source_expression": deepcopy(item),
                       "applicability": deepcopy(p.get("applicability")), "limitations": deepcopy(p.get("limitations")),
                       "comparison_eligible": (metric in _COMPARABLE and unit != "UNSPECIFIED"
                           and statistic != "UNSPECIFIED" and window != "UNSPECIFIED"
                           and (low is not None or high is not None) and not experimental
                           and item.get("forecast_comparison_eligible", True) is True and stage_scope == "CROP_GENERAL"),
                       "evidence_id": fact.evidence_id, "review_status": "REVIEW_REQUIRED"})
    return list({_digest(item): item for item in result}.values())


def _record(fact: AgroFact, chain: tuple[Any, Any, Any], mode: str) -> dict[str, Any]:
    evidence, version, source = chain
    payload = fact.fact_payload or {}
    observation = (deepcopy(payload.get("normalized_observation")) if mode == "published" else _observation(fact))
    return {"record_id": fact.fact_id, "fact_id": fact.fact_id, "fact_ids": [fact.fact_id], "record_kind": classify_fact(fact, evidence),
            "fact_type": fact.fact_type, "crop_id": fact.crop_id, "production_system": fact.production_system,
            "review_status": fact.review_status, "release_id": fact.release_id,
            "statement": evidence.statement, "fact_payload": deepcopy(payload),
            "observation": observation, "environment_references": (deepcopy(payload.get("environment_references", []))
                if mode == "published" else _environment_references(fact)),
            "structured_assertion_reviewed": mode == "published" and bool(
                payload.get("normalized_observation") or any(payload.get(key) for key in _ASSERTIONS.values())
                or any(payload.get(key) for key in ("morphological_stage_definitions", "lifecycle_observations",
                       "source_supported_stage_intervals", "water_use_phases"))),
            "evidence_id": evidence.evidence_id, "source_version_id": version.source_version_id,
            "source_id": source.source_id, "source_url": source.canonical_url, "source_title": source.title,
            "source_org": source.source_org,
            "verification_status": "PUBLISHED" if (mode == "published" or fact.published_at and all(status == "PUBLISHED" for status in (fact.review_status, evidence.review_status, version.lifecycle_status, source.lifecycle_status))) else "EXACT_SNAPSHOT_VERIFIED" if mode == "reference" else "RESEARCH_PREVIEW",
            "reference_eligible": mode == "reference",
            "locator": deepcopy(evidence.locator), "content_hash": version.content_hash,
            "object_path": version.object_path, "source_metadata": deepcopy(source.source_metadata),
            "applicability": deepcopy(payload.get("applicability")), "limitations": deepcopy(payload.get("limitations")),
            "preview_labels": list(PREVIEW_LABELS) if mode == "preview" else []}


def load_knowledge(session: Session, release_id: str, mode: str = "published", *,
                   crop_id: str | None = None, production_system: str | None = None) -> dict[str, Any]:
    """Load source-linked records and eligible ORM projections for one release.

    ``records``, ``groups`` and ``practices`` are JSON-friendly; ``stages``,
    ``requirements`` and ``practice_rows`` expose existing ORM projections.
    A generic published fact can appear as a reference but cannot support a new
    structured row or an inferred stage assertion.
    """
    mode = _mode(mode)
    catalog = _catalog(session, release_id)
    # A Chat request verifies only the selected crop/system. Admin inventory
    # and lifecycle export retain the complete catalog when no scope is given.
    catalog["facts"] = [fact for fact in catalog["facts"] if (not crop_id or fact.crop_id == crop_id)
                        and (not production_system or fact.production_system == production_system)]
    curated = _active_projection(release_id) if mode == "published" else None
    facts = {fact.fact_id: fact for fact in sorted(catalog["facts"], key=lambda item: item.review_status != "PUBLISHED") if not _soil_fact(fact) and _chain(fact, catalog, mode)
             and (curated is None or fact.fact_id in curated["fact_ids"])}
    records = [_record(fact, _chain(fact, catalog, mode), mode) for fact in facts.values()]
    groups = {kind: [row for row in records if row["record_kind"] == kind] for kind in RECORD_KINDS}
    result: dict[str, Any] = {"release_id": release_id, "mode": mode, "records": records, "groups": groups,
                              "labels": list(PREVIEW_LABELS) if mode == "preview" else [],
                              "limitations": (["Candidate structure and local applicability require agronomic review; preview is not field advice."] if mode == "preview" else [REFERENCE_LABEL] if mode == "reference" else [])}
    by_evidence: dict[str, list[AgroFact]] = {}
    for fact in facts.values():
        by_evidence.setdefault(fact.evidence_id, []).append(fact)
    for name in ("stages", "requirements", "practices"):
        model, id_field = _TABLES[name]
        eligible = []
        for row in session.scalars(select(model).where(model.release_id == release_id).order_by(getattr(model, id_field))).all():
            if row.review_status in {"REJECTED", "SUPERSEDED"} or mode == "published" and row.review_status != "PUBLISHED":
                continue
            if name == "stages" and "record_kind:HARVEST_WINDOW" in (row.expected_changes or []):
                continue
            if name == "requirements" and row.metric.startswith("SOIL"):
                continue
            curated_key = {"stages": "stage_ids", "requirements": "requirement_ids", "practices": "practice_ids"}[name]
            if curated is not None and getattr(row, id_field) not in curated[curated_key]:
                continue
            if name != "stages" and row.stage_id and row.stage_id not in {stage.stage_id for stage in result["stages"]}:
                continue
            if any(fact.crop_id == row.crop_id and fact.production_system == row.cultivation_system
                   and fact.source_version_id == row.source_version_id and fact_supports_row(fact, row)
                   for fact in by_evidence.get(row.evidence_id, [])):
                eligible.append(row)
        result[name] = eligible
    result["counts"] = {**{kind: len(rows) for kind, rows in groups.items()},
                        **{name: len(result[name]) for name in ("stages", "requirements", "practices")}}
    result["practice_rows"] = result["practices"]
    practice_records = {row["fact_id"]: row for row in records}
    result["practices"] = []
    for practice in result["practice_rows"]:
        fact = next(fact for fact in by_evidence[practice.evidence_id] if fact_supports_row(fact, practice)
                    and fact.crop_id == practice.crop_id and fact.source_version_id == practice.source_version_id
                    and fact.production_system == practice.cultivation_system)
        provenance = practice_records[fact.fact_id]
        result["practices"].append({**{column.name: deepcopy(getattr(practice, column.name)) for column in practice.__table__.columns},
            "source_fact_id": fact.fact_id, "fact_ids": [fact.fact_id], "source_id": provenance["source_id"], "source_url": provenance["source_url"],
            "source_title": provenance["source_title"], "locator": provenance["locator"],
            "source_org": provenance["source_org"], "verification_status": provenance["verification_status"],
            "reference_eligible": provenance["reference_eligible"],
            "evidence_statement": provenance["statement"], "applicability": provenance["applicability"],
            "limitations": provenance["limitations"], "preview_labels": result["labels"]})
    result["eligible_fact_ids"] = sorted(facts)
    result["excluded_fact_count"] = len(catalog["facts"]) - len(records)
    return result


def _counts(session: Session, release_id: str) -> dict[str, Any]:
    rows = {name: list(session.scalars(select(model).where(model.release_id == release_id)).all())
            for name, (model, _) in _TABLES.items()}
    return {**{name: len(values) for name, values in rows.items()},
            "fact_status": dict(Counter(row.review_status for row in rows["facts"]))}


def _requirement_assertion(reference: dict[str, Any], fact: AgroFact) -> dict[str, Any]:
    return {"metric": reference["metric"], "value_min": reference["value_min"], "value_max": reference["value_max"],
            "unit": reference["unit"], "statistic": reference["statistic"], "temporal_basis": reference["temporal_basis"],
            "exposure_duration_hours": reference["exposure_duration_hours"], "measurement_height_m": reference["measurement_height_m"],
            "reference_kind": reference["reference_kind"], "cultivation_system": fact.production_system, "variety": None,
            "stage_id": None, "applicability_conditions": {
                "stage_scope": reference["stage_scope"], "applicability": reference["applicability"],
                "limitations": reference["limitations"], "source_variable": reference["source_variable"],
                "reference_value": reference["reference_value"], "forecast_comparison_eligible": reference["comparison_eligible"],
                "use": "REFERENCE_ONLY", "normalization_version": NORMALIZATION_VERSION}}


def normalize_candidates(session: Session, release_id: str, actor: str, dry_run: bool = True) -> dict[str, Any]:
    """Prepare pending structure with deterministic identifiers and an audit.

    Published/rejected rows are immutable here. New structure derived from a
    published reference receives its own pending fact. No source, evidence,
    rights, reviewer or publication state is changed. Writes are flushed, and the
    caller must commit or roll back the transaction.
    """
    if not dry_run and not actor.strip():
        raise ValueError("An identified actor is required for candidate normalization.")
    catalog = _catalog(session, release_id)
    before = _counts(session, release_id)
    proposals: list[dict[str, Any]] = []
    existing = {name: {getattr(row, key): row for row in session.scalars(select(model).where(model.release_id == release_id)).all()}
                for name, (model, key) in _TABLES.items()}
    profiles = {row.crop_id for row in session.scalars(select(CropProfile)).all()}
    fact_ids = set(existing["facts"])
    def propose(table: str, identifier: str, data: dict[str, Any], source_fact: AgroFact, operation: str = "CREATE") -> None:
        proposals.append({"operation": operation, "table": table, "record_id": identifier,
                          "source_fact_id": source_fact.fact_id, "evidence_id": source_fact.evidence_id, "data": data})

    def candidate_fact(parent: AgroFact, payload: dict[str, Any], suffix: str) -> str:
        identifier = _identifier(release_id, parent.fact_id, suffix)
        if identifier not in fact_ids:
            candidate_payload = {**deepcopy(payload), "normalization_parent_fact_id": parent.fact_id, "normalization_role": suffix}
            propose("facts", identifier, {"fact_id": identifier, "evidence_id": parent.evidence_id,
                "source_version_id": parent.source_version_id, "crop_id": parent.crop_id,
                "production_system": parent.production_system, "release_id": release_id,
                "fact_type": parent.fact_type, "fact_payload": candidate_payload, "age_basis": parent.age_basis,
                "age_min_days": parent.age_min_days, "age_max_days": parent.age_max_days,
                "review_status": "REVIEW_REQUIRED", "published_at": None}, parent)
            fact_ids.add(identifier)
        return identifier

    for fact in catalog["facts"]:
        if not _chain(fact, catalog, "preview") or _soil_fact(fact) or (fact.fact_payload or {}).get("normalization_role"):
            continue
        payload = deepcopy(fact.fact_payload or {})
        payload.update(canonical_record_kind=classify_fact(fact), normalization_version=NORMALIZATION_VERSION)
        observation = _observation(fact)
        references = _environment_references(fact)
        if observation:
            payload["normalized_observation"] = observation
        if references:
            payload["environment_references"] = references
        if isinstance(payload.get("source_schedule"), list):
            payload["management_milestones"] = deepcopy(payload["source_schedule"])
        if fact.review_status == "REVIEW_REQUIRED" and payload != fact.fact_payload:
            propose("facts", fact.fact_id, {"fact_payload": payload}, fact, "UPDATE")
        elif (fact.review_status == "PUBLISHED" and observation and observation.get("stage_estimate_code")
              and not fact.fact_payload.get("normalized_observation")):
            candidate_fact(fact, payload, "observation")
        if fact.crop_id not in profiles:
            continue
        for reference in references:
            assertion = _requirement_assertion(reference, fact)
            suffix = "requirement-" + _digest(assertion)
            identifier = _identifier(release_id, fact.fact_id, suffix)
            if identifier in existing["requirements"]:
                continue
            candidate_fact(fact, {**payload, "structured_requirement": assertion}, suffix)
            propose("requirements", identifier, {"requirement_id": identifier, **assertion,
                "crop_id": fact.crop_id, "evidence_kind": "NORMALIZED_REFERENCE_CANDIDATE",
                "evidence_id": fact.evidence_id, "source_version_id": fact.source_version_id,
                "release_id": release_id, "review_status": "REVIEW_REQUIRED"}, fact)
        for table, assertion_key in _ASSERTIONS.items():
            assertion = payload.get(assertion_key)
            if not isinstance(assertion, dict):
                continue
            if table == "stages" and (payload.get("record_kind") == "HARVEST_WINDOW" or payload.get("stage_interval_supported") is False):
                continue
            if table == "stages" and (assertion.get("age_basis") not in {"DAS", "DAT", "DAC"}
                    or _finite(assertion.get("age_min_day")) is None or _finite(assertion.get("age_max_day")) is None
                    or assertion["age_min_day"] > assertion["age_max_day"]):
                continue
            model, key = _TABLES[table]
            fields = set(model.__table__.columns.keys()) - {key, "crop_id", "evidence_id", "source_version_id", "release_id", "review_status"}
            data = {name: deepcopy(value) for name, value in assertion.items() if name in fields}
            defaults = ({"stage_name_vi": _STAGE_NAMES.get(data.get("stage_code"), data.get("stage_code")),
                         "morphological_indicators": [], "expected_changes": []} if table == "stages" else
                        {"applicability_conditions": {}} if table == "requirements" else
                        {"preconditions": [], "contraindications": [], "trigger_conditions": {}, "priority": 0})
            for field, value in defaults.items():
                data.setdefault(field, value)
            # Compare the exact supplied assertion to existing rows, including optional defaults.
            if any(fact_supports_row(fact, row) and row.evidence_id == fact.evidence_id for row in existing[table].values()):
                continue
            required = {"stages": {"stage_code", "stage_name_vi"}, "requirements": {"metric", "unit", "statistic", "temporal_basis", "reference_kind"},
                        "practices": {"practice_type", "trigger_type", "recommended_action"}}[table]
            if not all(data.get(field) is not None for field in required):
                continue
            identifier = _identifier(release_id, fact.fact_id, assertion_key, _digest(data))
            if identifier not in existing[table]:
                propose(table, identifier, {key: identifier, **data, "crop_id": fact.crop_id,
                    "evidence_id": fact.evidence_id, "source_version_id": fact.source_version_id,
                    "release_id": release_id, "review_status": "REVIEW_REQUIRED"}, fact)

    after = deepcopy(before)
    for proposal in proposals:
        if proposal["operation"] == "CREATE":
            after[proposal["table"]] += 1
            if proposal["table"] == "facts":
                after["fact_status"]["REVIEW_REQUIRED"] = after["fact_status"].get("REVIEW_REQUIRED", 0) + 1
    report = {"release_id": release_id, "normalization_version": NORMALIZATION_VERSION, "dry_run": dry_run,
              "before": before, "after": after, "proposal_count": len(proposals), "proposals": proposals,
              "review_status": "DRAFT_REVIEW", "approval_performed": False}
    if not dry_run and proposals:
        for proposal in proposals:
            model, _ = _TABLES[proposal["table"]]
            if proposal["operation"] == "UPDATE":
                row = existing[proposal["table"]][proposal["record_id"]]
                if row.review_status != "REVIEW_REQUIRED":
                    raise ValueError("Only pending facts can be normalized.")
                row.fact_payload = proposal["data"]["fact_payload"]
            else:
                session.add(model(**proposal["data"]))
        audit = AdminOperation(operation_type="agronomy_normalization", status="completed", actor=actor,
            payload={"release_id": release_id, "normalization_version": NORMALIZATION_VERSION,
                     "changes": [{key: proposal[key] for key in ("operation", "table", "record_id", "source_fact_id", "evidence_id")} for proposal in proposals],
                     "proposal_hash": _digest(proposals)}, progress={}, result={"before": before, "after": after},
            completed_at=datetime.now(timezone.utc))
        session.add(audit)
        session.flush()
        report["operation_id"] = audit.operation_id
    return report


def estimate_stage(request: Any, knowledge: dict[str, Any]) -> dict[str, Any]:
    """Conservative fallback at supported observation/milestone anchors only.

    Call the explicit interval resolver first. This fallback never expands an
    anchor into an interval, treats a harvest window as a stage, or confirms a
    biological stage from the user's stage label.
    """
    def result(status: str, note: str, **extra: Any) -> dict[str, Any]:
        return {"status": status, "resolution_status": "STAGE_UNCONFIRMED", "stage": None,
                "estimated_stage": None, "confidence": "UNDETERMINED", "stage_code": None,
                "age_interval": None, "evidence_ids": [], "missing_information": [], "note": note, **extra}

    age, basis = request.crop_age_days, request.age_basis
    if age is None or not basis:
        return result("INSUFFICIENT_INFORMATION", "Cần tuổi cây và mốc DAS/DAT/DAC để đối chiếu tài liệu.",
                      missing_information=[name for name, value in (("age", age), ("age_basis", basis)) if value is None])
    if basis not in {"DAS", "DAT", "DAC"}:
        return result("INVALID_AGE_BASIS", "Mốc tuổi phải là DAS, DAT hoặc DAC.", missing_information=["valid_age_basis"])
    matches = []
    for record in knowledge.get("records", []):
        observation = record.get("observation")
        if (not isinstance(observation, dict) or record["crop_id"] != request.crop
                or record["record_kind"] in {"HARVEST_WINDOW", "CARE_ACTION", "WEATHER_CARE_GUIDANCE"}
                or record["production_system"] != request.production_system
                or knowledge["mode"] == "published" and not record.get("structured_assertion_reviewed")
                or observation.get("age_basis") != basis or not observation.get("stage_estimate_code")
                or age not in observation.get("supported_age_anchors_days", [])):
            continue
        if observation.get("planting_method") and observation["planting_method"] != request.planting_method:
            continue
        if observation.get("variety") and observation["variety"] != request.variety:
            continue
        goal = observation.get("production_goal")
        if goal in {"leaf", "seed"} and goal != request.production_goal:
            continue
        matches.append(record)
    if not matches:
        return result("MISSING_EVIDENCE", "Chưa có mốc quan sát phù hợp để ước tính giai đoạn; vẫn có thể đối chiếu chăm sóc theo cây và mốc công việc.",
                      missing_information=["source_backed_stage_anchor"])
    codes = {record["observation"]["stage_estimate_code"] for record in matches}
    evidence_ids = sorted({record["evidence_id"] for record in matches})
    if len(codes) != 1:
        return result("TRANSITION", "Các mốc quan sát cho ước tính khác nhau; cần đối chiếu cây thực tế.",
                      evidence_ids=evidence_ids, candidate_codes=sorted(codes), missing_information=["nonconflicting_stage_evidence"])
    code = next(iter(codes))
    if request.growth_stage and request.growth_stage.upper() != code:
        return result("OBSERVATION_CONFLICT", "Giai đoạn người dùng nêu khác mốc tài liệu; cần kiểm tra hình thái thực tế.",
                      evidence_ids=evidence_ids, missing_information=["verify_age_and_morphology"])
    return result("RESOLVED", "Ước tính tại mốc tuổi được nguồn ghi nhận; không phải khoảng giai đoạn đã xác nhận.",
        resolution_status="STAGE_ESTIMATED", estimated_stage={"stage_code": code, "stage_name_vi": _STAGE_NAMES.get(code, code)},
        stage_code=code, stage_name_vi=_STAGE_NAMES.get(code, code), confidence="SOURCE_ANCHOR_ONLY",
        evidence_ids=evidence_ids, fact_ids=[row["fact_id"] for row in matches],
        reference_age={"age": age, "basis": basis, "basis_type": "OBSERVATION_ANCHOR"},
        uncertainty=[row["limitations"] for row in matches if row.get("limitations")],
        missing_information=["source_backed_morphology_check"], preview_labels=knowledge.get("labels", []))

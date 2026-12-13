"""Evidence-bound leaf-crop lifecycles, independent of irrigation water-use phases.

The loader supplies the provenance and publication gate. This projection keeps
definitions, observed ages, management events and harvest windows separate. It
never manufactures age intervals, interpolates stages, or converts DAS/DAT/DAC.
"""
from __future__ import annotations

from copy import deepcopy
from math import isfinite
from typing import Any


CROPS = {
    "cai_xanh": ("Cải xanh", "Brassica juncea"),
    "xa_lach": ("Xà lách lá", "Lactuca sativa"),
    "rau_muong": ("Rau muống cạn", "Ipomoea aquatica"),
    "ngo": ("Ngò rí ăn lá", "Coriandrum sativum"),
    "cai_cuc": ("Cải cúc ăn lá", "Glebionis coronaria"),
}
STAGE_NAMES = {"GERMINATION": "Nảy mầm", "SEEDLING": "Cây con",
               "VEGETATIVE_GROWTH": "Phát triển thân lá", "REGROWTH": "Tái sinh",
               "BOLTING": "Trổ ngồng"}
_ORDER = ("SOWING", "GERMINATION", "SEEDLING", "VEGETATIVE_GROWTH", "HARVEST_CRITERIA", "REGROWTH", "BOLTING")
_PROVENANCE = ("fact_id", "evidence_id", "source_version_id", "source_id", "source_url", "source_title",
               "locator", "content_hash", "object_path", "review_status", "release_id", "preview_labels")


def _get(value: Any, key: str, default: Any = None) -> Any:
    return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _items(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        return [value]
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _attach(item: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    # Payload metadata can never replace the loader's source/evidence identity.
    payload = record.get("fact_payload") or {}
    return {**deepcopy(item), **{key: deepcopy(record.get(key)) for key in _PROVENANCE},
            "crop_id": record["crop_id"], "record_kind": record.get("record_kind"),
            "production_system": record.get("production_system"),
            "production_goal": item.get("production_goal", payload.get("production_goal")),
            "applicability": deepcopy(item.get("applicability", record.get("applicability"))),
            "limitations": deepcopy(item.get("limitations", record.get("limitations")))}


def _eligible_record(record: dict[str, Any], mode: str) -> bool:
    payload = record.get("fact_payload") or {}
    if record.get("crop_id") not in CROPS or record.get("review_status") in {"REJECTED", "SUPERSEDED"}:
        return False
    if mode == "published" and record.get("review_status") != "PUBLISHED":
        return False
    if payload.get("excluded_from_leaf_stage_resolution") or payload.get("excluded_from_stage_and_age_resolution"):
        return False
    if payload.get("production_goal") == "seed":
        return False
    if record["crop_id"] == "xa_lach" and payload.get("cultivar_group") in {"heading", "headed", "romaine", "butterhead"}:
        return False
    return not (record["crop_id"] == "rau_muong" and record.get("production_system") != "upland")


def _observation(record: dict[str, Any]) -> list[dict[str, Any]]:
    payload = record.get("fact_payload") or {}
    explicit = _items(payload.get("lifecycle_observations"))
    if explicit:
        return [_attach({**item, "stage_interval": False}, record) for item in explicit]
    supplied = record.get("observation")
    if not isinstance(supplied, dict):
        return []
    return [_attach({**supplied, "stage_interval": False}, record)]


def build_lifecycle_profiles(knowledge: dict[str, Any], profiles: Any = None) -> dict[str, dict[str, Any]]:
    """Return five JSON-safe crop profiles with evidence on each supplied claim.

    Empty categories describe an evidence gap, never a fabricated lifecycle.
    Graph arrows show the editorial process order, not measured stage durations.
    ``profiles`` may contain CropProfile ORM rows or dictionaries for display.
    """
    mode = knowledge.get("mode", "published")
    raw_profiles = profiles.values() if isinstance(profiles, dict) else profiles or []
    catalog = {_get(row, "crop_id"): row for row in raw_profiles}
    result: dict[str, dict[str, Any]] = {}
    for crop, (name, scientific) in CROPS.items():
        info = catalog.get(crop, {})
        result[crop] = {
            "crop_id": crop, "profile": {"name_vi": _get(info, "name_vi", name),
                "scientific_name": _get(info, "scientific_name", scientific), "production_goal": "leaf",
                "production_system": "upland", "geographic_target": "Bình Định cũ (khu vực nghiên cứu thuộc Gia Lai hiện nay)",
                "local_applicability": "REQUIRES_AGRONOMIC_REVIEW", "source_records": []},
            "release_id": knowledge.get("release_id"), "mode": mode,
            "review_status": "REFERENCE_NOT_LOCALLY_VALIDATED" if mode == "reference" else "RESEARCH_PREVIEW" if mode != "published" else "PUBLISHED_PROJECTION",
            "preview_labels": deepcopy(knowledge.get("labels", [])),
            "age_observations": [], "morphological_stage_definitions": [],
            "source_supported_stage_intervals": [], "management_milestones": [], "harvest_windows": [],
            "environment_references": [], "care_actions": [], "water_use_phases": [],
            "sources": [], "limitations": ["Tuổi quan sát và mốc chăm sóc không xác định toàn bộ khoảng giai đoạn sinh học.",
                "Không quy đổi DAS, DAT, DAC hoặc tuổi sau mọc khi thiếu ngày mốc."],
        }
    for record in knowledge.get("records", []):
        if not _eligible_record(record, mode):
            continue
        profile = result[record["crop_id"]]
        payload = record.get("fact_payload") or {}
        kind = record.get("record_kind")
        structure_reviewed = mode != "published" or record.get("structured_assertion_reviewed") is True
        profile["sources"].append({key: deepcopy(record.get(key)) for key in _PROVENANCE})
        if kind == "CROP_PROFILE":
            profile["profile"]["source_records"].append(deepcopy(record))
        for definition in _items(payload.get("morphological_stage_definitions")) if structure_reviewed else []:
            if definition.get("stage_code") in STAGE_NAMES:
                profile["morphological_stage_definitions"].append(_attach(definition, record))
        if structure_reviewed:
            profile["age_observations"].extend(_observation(record))
        # A date associated with harvest or a milestone is not a biological interval.
        if structure_reviewed and payload.get("stage_interval_supported") is True and kind not in {"HARVEST_WINDOW", "MANAGEMENT_MILESTONE", "CARE_ACTION", "WEATHER_CARE_GUIDANCE"}:
            for interval in _items(payload.get("source_supported_stage_intervals")) or _items(payload.get("structured_stage")):
                if interval.get("stage_code") in STAGE_NAMES:
                    profile["source_supported_stage_intervals"].append(_attach(interval, record))
        if kind == "MANAGEMENT_MILESTONE":
            profile["management_milestones"].append(deepcopy(record))
        if kind == "HARVEST_WINDOW":
            profile["harvest_windows"].append(deepcopy(record))
        profile["environment_references"].extend(_attach(item, record) for item in record.get("environment_references", []))
        if structure_reviewed:
            profile["water_use_phases"].extend(_attach(item, record) for item in _items(payload.get("water_use_phases")))
        if kind in {"CARE_ACTION", "WEATHER_CARE_GUIDANCE"}:
            profile["care_actions"].append(deepcopy(record))
    for practice in knowledge.get("practices", []):
        if practice.get("crop_id") in result:
            result[practice["crop_id"]]["care_actions"].append(deepcopy(practice))
    for profile in result.values():
        profile["lifecycle_graph"] = _graph(profile)
        profile["counts"] = {key: len(profile[key]) for key in ("age_observations", "morphological_stage_definitions",
            "source_supported_stage_intervals", "management_milestones", "harvest_windows", "environment_references", "care_actions", "water_use_phases")}
    return result


def _graph(profile: dict[str, Any]) -> dict[str, Any]:
    nodes = []
    for code in _ORDER:
        if code == "REGROWTH" and profile["crop_id"] != "rau_muong":
            continue
        definitions = [item for item in profile["morphological_stage_definitions"] if item.get("stage_code") == code]
        support = definitions
        if code == "SOWING":
            support = [row for row in profile["age_observations"] if row.get("age_basis") == "DAS"]
        if code == "HARVEST_CRITERIA":
            support = profile["harvest_windows"]
        if code == "BOLTING" and not definitions:
            continue
        evidence = sorted({row["evidence_id"] for row in support if row.get("evidence_id")})
        nodes.append({"node_id": code, "label": {"SOWING": "Gieo hạt", "HARVEST_CRITERIA": "Đủ tiêu chí thu hoạch"}.get(code, STAGE_NAMES.get(code, code)),
                      "node_kind": "management_event" if code == "SOWING" else "harvest_criterion" if code == "HARVEST_CRITERIA" else "morphological_growth_stage",
                      "definitions": deepcopy(definitions), "evidence_ids": evidence,
                      "review_status": profile["review_status"] if evidence else "EVIDENCE_GAP"})
    transitions = [{"from": left["node_id"], "to": right["node_id"],
                    "transition_kind": "SCHEMATIC_SEQUENCE_NOT_AGE_INTERVAL", "age_interval": None,
                    "evidence_ids": sorted(set(left["evidence_ids"] + right["evidence_ids"])),
                    "review_status": "REQUIRES_REVIEW"}
                   for left, right in zip(nodes, nodes[1:])]
    if profile["crop_id"] == "rau_muong":
        regrowth = next((node for node in nodes if node["node_id"] == "REGROWTH"), None)
        transitions.append({"from": "REGROWTH", "to": "HARVEST_CRITERIA", "transition_kind": "REPEATED_CUT_CYCLE",
                            "age_interval": None, "evidence_ids": (regrowth or {}).get("evidence_ids", []), "review_status": "REQUIRES_REVIEW"})
    return {"nodes": nodes, "transitions": transitions,
            "note": "Sơ đồ trình tự để đọc bằng chứng; mũi tên không chứng minh khoảng tuổi hay giai đoạn đã xác nhận."}


def _scope(item: dict[str, Any], request: Any) -> bool:
    for key, request_key in (("production_system", "production_system"), ("production_goal", "production_goal"),
                             ("planting_method", "planting_method"), ("variety", "variety")):
        value = item.get(key)
        if value and value != _get(request, request_key):
            return False
    return True


def _morphology(item: dict[str, Any], request: Any) -> bool | None:
    checks = []
    for rule in item.get("morphological_indicators", item.get("criteria", [])):
        if not isinstance(rule, dict):
            continue
        key = {"TRUE_LEAF_COUNT": "observed_true_leaves", "HEIGHT_CM": "observed_height_cm"}.get(rule.get("metric"))
        if not key:
            return None
        lower, upper = rule.get("min"), rule.get("max")
        if not any(_number(x) for x in (lower, upper)) or any(x is not None and not _number(x) for x in (lower, upper)):
            return False
        if lower is not None and upper is not None and lower > upper:
            return False
        observed = _get(request, key)
        if not _number(observed) or observed < 0:
            return None
        checks.append((lower is None or observed >= lower) and (upper is None or observed <= upper))
    return all(checks) if checks else None


def _reviewed(item: dict[str, Any], mode: str) -> bool:
    # load_knowledge already checked all source links. A published structured
    # assertion additionally needs its own explicit review marker.
    return mode != "published" or (item.get("review_status") == "PUBLISHED" and item.get("structured_assertion_reviewed") is True)


def resolve_lifecycle(request: Any, knowledge: dict[str, Any]) -> dict[str, Any]:
    """Resolve numeric morphology first, then only source-supplied age evidence.

    An observation window may estimate a stage anywhere within the observed
    window, while remaining an observation, never a source stage interval.
    Harvest timing, management dates and Kc phases cannot supply that estimate.
    """
    crop = _get(request, "crop")
    age, basis = _get(request, "crop_age_days"), _get(request, "age_basis")
    mode = knowledge.get("mode", "published")
    base = {"status": "MISSING_EVIDENCE", "resolution_status": "STAGE_UNCONFIRMED", "stage": None,
            "estimated_stage": None, "stage_code": None, "confidence": "UNDETERMINED", "age_interval": None,
            "age_basis": basis, "age_days": age, "evidence_ids": [], "fact_ids": [], "citations": [],
            "missing_information": [], "preview_labels": deepcopy(knowledge.get("labels", [])),
            "excluded_observation_reasons": [],
            "note": "Chưa có bằng chứng giai đoạn phù hợp; vẫn đối chiếu chăm sóc theo cây và mốc công việc."}
    profile = build_lifecycle_profiles(knowledge).get(crop)
    if profile is None:
        return {**base, "status": "INSUFFICIENT_INFORMATION", "missing_information": ["crop"]}
    # Preserve assertion review state from the loader, which is not user input.
    by_fact = {record.get("fact_id"): record for record in knowledge.get("records", [])}
    def permitted(item: dict[str, Any]) -> bool:
        record = by_fact.get(item.get("fact_id"), {})
        return _scope(item, request) and _reviewed({**item, "structured_assertion_reviewed": record.get("structured_assertion_reviewed")}, mode)
    morphology = [item for item in profile["morphological_stage_definitions"]
                  if permitted(item)
                  and by_fact.get(item.get("fact_id"), {}).get("record_kind") not in {
                      "MANAGEMENT_MILESTONE", "HARVEST_WINDOW", "CARE_ACTION", "WEATHER_CARE_GUIDANCE"}
                  and _morphology(item, request) is True]
    matches, method, confirmed = morphology, "MORPHOLOGY", bool(morphology)
    if not matches:
        if age is None or basis is None:
            return {**base, "status": "INSUFFICIENT_INFORMATION", "missing_information": [key for key, value in (("age", age), ("age_basis", basis)) if value is None]}
        if basis not in {"DAS", "DAT", "DAC"} or not _number(age) or age < 0:
            return {**base, "status": "INVALID_AGE_BASIS", "missing_information": ["valid_age_and_basis"]}
        for item in profile["source_supported_stage_intervals"]:
            minimum = item.get("age_min_days", item.get("age_min_day"))
            maximum = item.get("age_max_days", item.get("age_max_day"))
            if (permitted(item) and item.get("age_basis") == basis and _number(minimum) and _number(maximum)
                    and minimum <= age <= maximum and _morphology(item, request) is not False):
                matches.append(item)
        method = "SOURCE_STAGE_INTERVAL"
        if not matches:
            for item in profile["age_observations"]:
                if item.get("record_kind") in {"HARVEST_WINDOW", "CARE_ACTION", "WEATHER_CARE_GUIDANCE"}:
                    continue
                code = item.get("stage_estimate_code")
                if code not in STAGE_NAMES or not permitted(item) or item.get("age_basis") != basis:
                    continue
                if item.get("conditions_verified") is False:
                    base["excluded_observation_reasons"].append({"fact_id": item.get("fact_id"),
                        "evidence_id": item.get("evidence_id"), "reason": "SOURCE_CONDITIONS_NOT_VERIFIED",
                        "source_conditions": deepcopy(item.get("conditions"))})
                    continue
                minimum, maximum = item.get("age_min_days"), item.get("age_max_days")
                anchors = item.get("supported_age_anchors_days", [])
                # Legacy normalizer explicitly marks a seedling observation;
                # its quoted min/max belong to that observation, not a stage.
                if (_number(minimum) and _number(maximum) and minimum <= age <= maximum) or age in anchors:
                    if _morphology(item, request) is False:
                        continue
                    matches.append(item)
            method = "SOURCE_OBSERVATION_WINDOW"
    if not matches:
        return {**base, "missing_information": ["source_backed_stage_or_morphology"]}
    codes = {item.get("stage_code", item.get("stage_estimate_code")) for item in matches}
    evidence = sorted({item["evidence_id"] for item in matches if item.get("evidence_id")})
    if len(codes) != 1:
        return {**base, "status": "TRANSITION", "candidate_codes": sorted(codes), "evidence_ids": evidence,
                "missing_information": ["nonconflicting_stage_evidence"]}
    code = next(iter(codes))
    observed = _get(request, "growth_stage")
    if observed and observed.upper() != code:
        return {**base, "status": "OBSERVATION_CONFLICT", "evidence_ids": evidence,
                "missing_information": ["verify_age_and_morphology"]}
    stage = {"stage_code": code, "stage_name_vi": STAGE_NAMES[code]}
    return {**base, "status": "RESOLVED", "resolution_status": "STAGE_CONFIRMED" if confirmed else "STAGE_ESTIMATED",
            "stage": stage if confirmed else None, "estimated_stage": None if confirmed else stage,
            **stage, "confidence": "SOURCE_MORPHOLOGY" if confirmed else "SOURCE_OBSERVATION_ONLY" if method == "SOURCE_OBSERVATION_WINDOW" else "AGE_REFERENCE_ONLY",
            "resolution_method": method, "evidence_ids": evidence,
            "fact_ids": sorted({item["fact_id"] for item in matches if item.get("fact_id")}),
            "citations": [{key: deepcopy(item.get(key)) for key in _PROVENANCE} for item in matches],
            "reference_age": {"age": age, "basis": basis, "basis_type": method} if age is not None else None,
            "age_interval": ({"min": matches[0].get("age_min_days", matches[0].get("age_min_day")),
                              "max": matches[0].get("age_max_days", matches[0].get("age_max_day")), "basis": basis}
                             if method == "SOURCE_STAGE_INTERVAL" else None),
            "uncertainty": [item.get("limitations") for item in matches if item.get("limitations")],
            "missing_information": [] if confirmed else ["source_backed_morphology_check"],
            "note": ("Đối chiếu dấu hiệu hình thái với định nghĩa có nguồn." if confirmed else
                     "Ước tính trong cửa sổ quan sát của nguồn; đây không phải khoảng giai đoạn sinh học đã xác nhận." if method == "SOURCE_OBSERVATION_WINDOW" else
                     "Ước tính theo khoảng giai đoạn được nguồn nêu trực tiếp; cần kiểm tra hình thái.")}

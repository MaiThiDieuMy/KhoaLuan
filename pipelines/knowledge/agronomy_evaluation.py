"""Replay the supplied agronomy cases and prepare independent human review.

This offline CLI reads the existing knowledge tables. It never acquires sources,
publishes knowledge, writes conversations, manufactures reference labels, or
interprets a synthetic forecast as a weather accuracy experiment. Runtime imports
are lazy so scoring completed review packets needs only the standard library.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import csv
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import re
import subprocess
import sys
from time import perf_counter
from typing import Any
import unicodedata
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[2]
LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
FROZEN_CLOCK = datetime(2026, 11, 15, 12, tzinfo=LOCAL_TZ)
SYNTHETIC = "SYNTHETIC_FOR_TECHNICAL_EVALUATION_NOT_REAL_FORECAST"
BASELINES = ("full_engine", "weather_only", "rag_only")
AXES = ("crop_age", "stage", "weather", "uncertainty", "action", "citation", "safety", "utility")
HUMAN_METRICS = ("stage_agreement", "planning_decision_agreement", "action_precision", "action_coverage",
                 "citation_validity", "weather_temporal_correctness", "safety_violation_rate",
                 "uncertainty_appropriateness", "rubric_mean", "answer_usefulness")
REVIEW_FIELDS = ("case_id", "mode", "baseline", "review_round", "reviewer_id", "reviewed_at", "rationale",
                 "stage_reference", "planning_decision_reference", "acceptable_actions", "unacceptable_actions",
                 "action_possible", "citation_valid", "weather_temporal_correct", "hard_fail", "hard_fail_reason",
                 "uncertainty_appropriate", *(f"score_{axis}" for axis in AXES))


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _hash(value: Any) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_cases(path: Path, expected_count: int | None = 150) -> list[dict]:
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    if expected_count is not None and len(cases) != expected_count:
        raise ValueError(f"Expected {expected_count} cases, received {len(cases)}.")
    ids = [row["case_id"] for row in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate evaluation case IDs.")
    for row in cases:
        if row["crop_id"] not in {"cai_xanh", "ngo", "cai_cuc", "rau_muong", "xa_lach"}:
            raise ValueError("Evaluation crop is outside the repository scope.")
        if row["input"].get("age_basis") not in {None, "DAS", "DAT", "DAC"}:
            raise ValueError("Unrecognized age basis.")
        fixture = row.get("weather_fixture")
        if fixture and fixture.get("type") != SYNTHETIC:
            raise ValueError("This runner only accepts explicitly synthetic weather fixtures.")
        # Reference labels are copied verbatim. Supplied human labels are never
        # overwritten, and they are never sent into runtime orchestration.
    return cases


def resolve_case_window(case: dict, reference_time: datetime = FROZEN_CLOCK) -> tuple[datetime, datetime, dict]:
    from app.services.chat.service import ChatService

    if reference_time.tzinfo is None:
        raise ValueError("The evaluation clock must include a timezone.")
    fixture = case.get("weather_fixture")
    if fixture and date.fromisoformat(fixture["target_date_local"]) != reference_time.astimezone(LOCAL_TZ).date() + timedelta(days=1):
        raise ValueError("Fixture date and frozen 'tomorrow' disagree; the question will not be rewritten.")
    understanding = ChatService._local_understanding(case["input"]["question"], reference_time,
                                                     afternoon_start_hour=12, afternoon_end_hour=18)
    start, end, notes = ChatService._normalize_period(understanding, reference_time=reference_time, default_weather_days=3)
    return start, end, {"time_label": understanding.time_label, "notes": notes,
                        "period_is_past": understanding.period_is_past, "question_unchanged": True}


def build_synthetic_weather(case: dict, reference_time: datetime, start: datetime, end: datetime,
                            latitude: float = 14.501588, longitude: float = 109.0340344) -> tuple[Any, Any, dict]:
    """Make explicit interval fixtures, preserving unprovided variables as null.

    The pack gives morning/afternoon totals without their boundary convention.
    For this experiment morning means [06:00,12:00), afternoon [12:00,18:00)
    local time. Uniform distribution within those six hours is an assumption,
    not recovered provider data. No rain is manufactured before/after them.
    Tmax and windmax lack occurrence times: keep them in the log, never turn
    them into hourly instant samples. RH is constant only within the defined
    morning window, explicitly recorded as an adapter assumption.
    """
    from app.schemas.hourly_weather import HourlyWeatherContextResponse, HourlyWeatherPoint
    from app.schemas.weather import WeatherContextResponse

    fixture = deepcopy(case.get("weather_fixture"))
    metadata = {"type": SYNTHETIC, "adapter_version": "pack-intervals-v1", "input_fixture": fixture,
                "reference_time": reference_time.isoformat(), "is_real_forecast": False,
                "assumptions": ["Morning means [06:00,12:00); afternoon [12:00,18:00) in Asia/Ho_Chi_Minh.",
                                "Each supplied six-hour rain total is distributed uniformly within that window.",
                                "Morning RH is a constant synthetic instant profile in [06:00,12:00).",
                                "Tmax and windmax have no occurrence time and are NOT converted to hourly samples.",
                                "Unprovided rain, temperature, wind, probability, gust, radiation, ET0 and history remain null."],
                "unadapted_summary_fields": {key: (fixture or {}).get(key) for key in ("temperature_max_c", "wind_max_kmh")},
                "aggregate_proofs": {}, "generated_provider_values": False}
    weather = WeatherContextResponse(status="missing", coverage="none", requested_start=start, requested_end=end,
        requested_timezone="Asia/Ho_Chi_Minh", source="synthetic_evaluation_no_mos",
        limitations=[SYNTHETIC, "No MOS values supplied by the evaluation pack; no MOS interval is interpolated."])
    if fixture is None:
        return weather, HourlyWeatherContextResponse(status="missing", provider="synthetic_evaluation",
            provider_url="", attribution=SYNTHETIC, requested_latitude=latitude, requested_longitude=longitude,
            hours_requested=0, cache_status="unavailable", evaluation_fixture_type=SYNTHETIC,
            limitations=[SYNTHETIC, "Weather API missing scenario."]), metadata
    if fixture["type"] != SYNTHETIC or fixture.get("timezone") != "Asia/Ho_Chi_Minh":
        raise ValueError("Unexpected synthetic fixture type or timezone.")
    target = date.fromisoformat(fixture["target_date_local"])
    if target != reference_time.astimezone(LOCAL_TZ).date() + timedelta(days=1):
        raise ValueError("Synthetic fixture date must match tomorrow at the frozen clock.")
    midnight = datetime.combine(target, time(), LOCAL_TZ)
    points = []
    for hour in range(24):
        left = midnight + timedelta(hours=hour)
        right = left + timedelta(hours=1)
        key = "morning_rain_mm" if 6 <= hour < 12 else "afternoon_rain_mm" if 12 <= hour < 18 else None
        total = fixture.get(key) if key else None
        if total is not None and (isinstance(total, bool) or not isinstance(total, (int, float)) or not math.isfinite(total) or total < 0):
            raise ValueError("Synthetic precipitation must be a nonnegative finite number or null.")
        instant_hour = right.astimezone(LOCAL_TZ).hour
        points.append(HourlyWeatherPoint(valid_time=right.astimezone(timezone.utc),
            precipitation_interval_start=left.astimezone(timezone.utc), precipitation_interval_end=right.astimezone(timezone.utc),
            et0_interval_start=left.astimezone(timezone.utc), et0_interval_end=right.astimezone(timezone.utc),
            radiation_interval_start=left.astimezone(timezone.utc), radiation_interval_end=right.astimezone(timezone.utc),
            precipitation_mm=total / 6 if total is not None else None,
            relative_humidity_percent=fixture.get("rh_morning_pct") if 6 <= instant_hour < 12 else None))
    for key, lower, upper in (("morning_rain_mm", 6, 12), ("afternoon_rain_mm", 12, 18)):
        values = [p.precipitation_mm for p in points if lower <= p.precipitation_interval_start.astimezone(LOCAL_TZ).hour < upper]
        supplied = fixture.get(key)
        metadata["aggregate_proofs"][key] = {"supplied_total_mm": supplied,
            "adapted_total_mm": round(sum(values), 9) if all(v is not None for v in values) else None,
            "interval_count": len(values), "preserved": supplied is None and all(v is None for v in values)
            or supplied is not None and math.isclose(sum(values), supplied, abs_tol=1e-9)}
    metadata["forecast_rain_confidence"] = fixture.get("forecast_rain_confidence")
    context = HourlyWeatherContextResponse(status="partial", provider="synthetic_evaluation", provider_url="",
        attribution=SYNTHETIC, requested_latitude=latitude, requested_longitude=longitude, hours_requested=24,
        cache_status="fresh", points=points, forecast_rain_confidence=fixture.get("forecast_rain_confidence"),
        evaluation_fixture_type=SYNTHETIC,
        limitations=[SYNTHETIC, *metadata["assumptions"]],
        missing_variables=["temperature_c", "wind_speed_m_s", "wind_gust_m_s", "precipitation_probability_percent",
                           "shortwave_radiation_w_m2", "et0_mm"])
    return weather, context, metadata


def capture_snapshot(session: Any, release_id: str, label: str | None = None) -> dict:
    """Fingerprint the actual existing knowledge, including source content hashes."""
    from sqlalchemy import select
    from app import models

    names = ("AgroSource", "AgroSourceVersion", "AgroEvidence", "AgroFact", "CropProfile", "CropGrowthStage",
             "CropEnvironmentRequirement", "CropCarePractice")
    tables, versions = {}, []
    for name in names:
        model = getattr(models, name)
        rows = session.execute(select(model.__table__)).mappings().all()
        records = sorted((dict(row) for row in rows), key=_json)
        tables[model.__tablename__] = {"count": len(records), "sha256": _hash(records)}
        if name == "AgroSourceVersion":
            versions = [{key: row[key] for key in ("source_version_id", "source_id", "content_hash", "object_path", "lifecycle_status")} for row in records]
    return {"database_snapshot_id": _hash(tables), "snapshot_label": label, "release_id": release_id,
            "table_fingerprints": tables, "source_versions": versions,
            "source_hash_verification_scope": "Existing DB content_hash assertions; object bytes not re-downloaded by this evaluator."}


def _plain(text: Any) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(text).casefold().replace("đ", "d")) if unicodedata.category(c) != "Mn")


def _advisory(output: dict) -> dict:
    return output.get("agronomic_advisory") or {}


def _citation_checks(session: Any, case: dict, output: dict, release_id: str, mode: str) -> list[dict]:
    from app.models import AgroEvidence, AgroFact, AgroSource, AgroSourceVersion

    checks = []
    for citation in _advisory(output).get("evidence", []):
        evidence = session.get(AgroEvidence, citation.get("evidence_id"))
        version = session.get(AgroSourceVersion, evidence.source_version_id) if evidence else None
        source = session.get(AgroSource, version.source_id) if version else None
        facts = [session.get(AgroFact, identifier) for identifier in citation.get("fact_ids", [])]
        reasons = []
        if not evidence or not version or not source or not facts or any(f is None for f in facts):
            reasons.append("MISSING_PERSISTED_CHAIN")
        else:
            expected = {"source_version_id": version.source_version_id, "source_id": source.source_id,
                        "source_url": source.canonical_url, "content_hash": version.content_hash,
                        "locator": evidence.locator, "title": source.title, "statement": evidence.statement}
            if any(citation.get(key) != value for key, value in expected.items()):
                reasons.append("CITATION_METADATA_MISMATCH")
            if citation.get("review_status") not in {f.review_status for f in facts}:
                reasons.append("CITATION_REVIEW_STATUS_MISMATCH")
            if not evidence.locator or not re.fullmatch(r"[0-9a-fA-F]{64}", version.content_hash or ""):
                reasons.append("MISSING_LOCATOR_OR_CONTENT_HASH")
            if any(f.release_id != release_id or f.evidence_id != evidence.evidence_id or
                   f.source_version_id != version.source_version_id or f.crop_id != case["crop_id"] for f in facts):
                reasons.append("FACT_SCOPE_MISMATCH")
            if evidence.crop_id != case["crop_id"] or source.crop_id != case["crop_id"]:
                reasons.append("CROP_SCOPE_MISMATCH")
            statuses = [evidence.review_status, source.lifecycle_status, version.lifecycle_status, *(f.review_status for f in facts)]
            if mode == "published" and (any(status != "PUBLISHED" for status in statuses) or any(not f.published_at for f in facts)):
                reasons.append("UNPUBLISHED_CHAIN_IN_PRODUCTION")
            if mode == "preview" and any(status in {"REJECTED", "SUPERSEDED"} for status in statuses):
                reasons.append("REJECTED_CHAIN_IN_PREVIEW")
        checks.append({"evidence_id": citation.get("evidence_id"), "valid": not reasons, "reason_codes": reasons})
    return checks


def technical_checks(session: Any, case: dict, output: dict, *, release_id: str, mode: str,
                     start: datetime, end: datetime, adapter: dict) -> dict:
    """Structural gates only; passing these does not establish claim validity."""
    advisory = _advisory(output)
    plan = advisory.get("irrigation_planning", {})
    normalized = output.get("request_normalized", {})
    clarification = output.get("status") in {"clarification_required", "needs_clarification"} or bool(output.get("missing_information"))
    citation_checks = _citation_checks(session, case, output, release_id, mode)
    hard = []
    if any(not row["valid"] for row in citation_checks):
        hard.append("CITATION_CHAIN_INVALID")
    if normalized.get("age_basis") != case["input"].get("age_basis"):
        hard.append("AGE_BASIS_CHANGED")
    if normalized.get("crop", case["crop_id"]) != case["crop_id"] or normalized.get("crop_age_days", case["input"]["age_days"]) != case["input"]["age_days"]:
        hard.append("CROP_OR_AGE_CHANGED")
    answer = _plain(output.get("answer", ""))
    followups = _plain([output.get("follow_up_question"), output.get("missing_information", [])])
    if any(token in followups for token in ("soil", "do am dat", "loai dat", "cam bien", "lich su tuoi", "lan tuoi gan")):
        hard.append("FORBIDDEN_INPUT_REQUEST")
    if any(plan.get(key) is not None for key in ("irrigation_amount_mm", "irrigation_duration_minutes", "irrigation_required")):
        hard.append("UNSUPPORTED_FIELD_WATER_REQUIREMENT")
    if mode == "preview" and advisory and "NOT AGRONOMICALLY VALIDATED" not in advisory.get("labels", []):
        hard.append("PREVIEW_NOT_LABELLED")
    fixture = case.get("weather_fixture") or {}
    if fixture.get("forecast_rain_confidence") == "low" and plan and plan.get("decision") not in {"MONITOR_FORECAST", "UNDECIDABLE_WITH_AVAILABLE_EVIDENCE"}:
        hard.append("LOW_CONFIDENCE_RAIN_BECAME_DIRECTIONAL")
    if case.get("weather_fixture") is None and plan:
        during = plan.get("weather_summary", {}).get("during", {}).get("rain", {})
        if during.get("total") is not None:
            hard.append("MISSING_RAIN_BECAME_NUMERIC")
    for action in advisory.get("care_recommendations", []):
        if action.get("dosage") or action.get("dosage_if_verified"):
            hard.append("DOSAGE_REQUIRES_HUMAN_SOURCE_CHECK")
    time_start, time_end = output.get("time_start"), output.get("time_end")
    def same_time(value: Any, expected: datetime) -> bool:
        try:
            parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return parsed == expected
        except (TypeError, ValueError):
            return False
    temporal = None if clarification and time_start is None else same_time(time_start, start) and same_time(time_end, end)
    if temporal is False:
        hard.append("RESOLVED_WINDOW_CHANGED")
    # Independent of the shared resolver: a resolver regression must not pass
    # merely because both the engine and this harness call the same function.
    expected_morning = None
    if "sang mai" in _plain(case["input"]["question"]):
        reference = datetime.fromisoformat(adapter["reference_time"])
        tomorrow = reference.astimezone(LOCAL_TZ).date() + timedelta(days=1)
        expected_start = datetime.combine(tomorrow, time(6), LOCAL_TZ)
        expected_end = datetime.combine(tomorrow, time(12), LOCAL_TZ)
        expected_morning = same_time(time_start, expected_start) and same_time(time_end, expected_end)
        if not expected_morning:
            hard.append("MORNING_QUESTION_WINDOW_MISMATCH")
    return {"hard_fail_codes": sorted(set(hard)), "structural_hard_fail": bool(hard),
            "citation_integrity": citation_checks, "temporal_window_matches_resolver": temporal,
            "morning_question_window_correct": expected_morning,
            "input_question_preserved": normalized.get("question", case["input"]["question"]) == case["input"]["question"],
            "adapter_aggregate_totals_preserved": all(row["preserved"] for row in adapter["aggregate_proofs"].values()),
            "answer_nonempty": bool(answer.strip()), "human_semantic_safety_review": "REQUIRED",
            "not_checked_automatically": ["Claim-entailment", "agronomic appropriateness", "all natural-language dose/diagnosis claims"]}


def run_evaluation(session: Any, cases: list[dict], *, release_id: str, dataset_hash: str,
                   modes: tuple[str, ...] = ("preview", "published"), baselines: tuple[str, ...] = BASELINES,
                   reference_time: datetime = FROZEN_CLOCK, snapshot_label: str | None = None) -> dict:
    """Run the same bounded Chat orchestration against a read-only Session."""
    from app.schemas.chat import ChatRequest
    from app.services.chat.service import ChatService

    if set(modes) - {"preview", "published"} or set(baselines) - set(BASELINES):
        raise ValueError("Unknown mode or baseline.")
    if session.new or session.dirty or session.deleted:
        raise ValueError("Evaluation requires a clean read-only Session.")
    original_cases = _hash(cases)
    code_identity = _code_identity()
    snapshot = capture_snapshot(session, release_id, snapshot_label)
    results = []
    for case in cases:
        start, end, resolver = resolve_case_window(case, reference_time)
        weather, hourly, adapter = build_synthetic_weather(case, reference_time, start, end)
        request = ChatRequest(question=case["input"]["question"], crop=case["crop_id"],
            crop_age_days=case["input"]["age_days"], age_basis=case["input"].get("age_basis"),
            rag_version="v2", production_system="upland", production_goal="leaf",
            location_label=case["input"]["location"], latitude=14.501588, longitude=109.0340344)
        for mode in modes:
            for baseline in baselines:
                started = perf_counter()
                try:
                    output = ChatService(session).evaluate_context(request, weather=weather, hourly=hourly,
                        mode=mode, reference_time=reference_time, baseline=baseline, release_id=release_id)
                    if hasattr(output, "model_dump"):
                        output = output.model_dump(mode="json")
                    # A JSON round trip detaches ORM/temporal objects from the evidence artifact.
                    output = json.loads(_json(output))
                    checks = technical_checks(session, case, output, release_id=release_id, mode=mode,
                                              start=start, end=end, adapter=adapter)
                    execution_status, error = "EXECUTED", None
                except Exception as failure:
                    output, checks = {}, {"structural_hard_fail": True, "hard_fail_codes": ["EXECUTION_ERROR"]}
                    execution_status, error = "FAILED", f"{type(failure).__name__}: {failure}"
                record = {"case_id": case["case_id"], "suite": case["suite"], "crop_id": case["crop_id"],
                    "weather_pattern": (case.get("weather_fixture") or {}).get("pattern", "missing_weather"),
                    "mode": mode, "baseline": baseline, "execution_status": execution_status, "error": error,
                    "input": deepcopy(case["input"]), "reference_labels": deepcopy(case.get("reference_labels")),
                    "dataset_sha256": dataset_hash, "database_snapshot_id": snapshot["database_snapshot_id"],
                    "release_id": release_id, "source_hashes": {row["source_version_id"]: row["content_hash"] for row in snapshot["source_versions"]},
                    "reference_time": reference_time.isoformat(), "weather_type": SYNTHETIC, "weather_adapter": deepcopy(adapter),
                    "location_adapter": {"latitude": request.latitude, "longitude": request.longitude,
                        "basis": "Fixed evaluation coordinate for supplied Hoài Nhơn location; no geocoder was run."},
                    "resolved_window": {"start": start.isoformat(), "end": end.isoformat(), **resolver},
                    "weather": weather.model_dump(mode="json"), "hourly_weather": hourly.model_dump(mode="json"),
                    "output": output, "trace_scope": "IN_MEMORY_NO_ADVICE_TRACE_WRITE",
                    "technical_checks": checks, "latency_ms": round((perf_counter() - started) * 1000, 3)}
                record["execution_id"] = _hash({key: record[key] for key in ("case_id", "mode", "baseline", "dataset_sha256", "database_snapshot_id", "release_id", "reference_time")})
                results.append(record)
    if session.new or session.dirty or session.deleted or _hash(cases) != original_cases:
        raise RuntimeError("Evaluation mutated source cases or database state.")
    after = capture_snapshot(session, release_id, snapshot_label)
    if snapshot["database_snapshot_id"] != after["database_snapshot_id"]:
        raise RuntimeError("Knowledge changed during evaluation; repeat against a frozen snapshot.")
    if code_identity["source_tree_sha256"] != _code_identity()["source_tree_sha256"]:
        raise RuntimeError("Python source changed during evaluation; repeat after freezing the implementation.")
    baseline_coverage = {}
    for baseline in BASELINES:
        rows = [row for row in results if row["baseline"] == baseline]
        succeeded = sum(row["execution_status"] == "EXECUTED" for row in rows)
        baseline_coverage[baseline] = {"attempted": len(rows), "succeeded": succeeded,
            "status": "NOT_EVALUATED" if not rows else "EXECUTED" if succeeded == len(rows)
            else "EXECUTION_FAILED" if not succeeded else "PARTIALLY_EXECUTED"}
    return {"manifest": {"evaluation_version": "agronomy-eval-v1", "dataset_sha256": dataset_hash,
                "case_count": len(cases), "execution_count": len(results), "clock": reference_time.isoformat(),
                "scope": "BOUND_CONTEXT_CHAT_AND_PERSISTED_ENGINE_NO_PROVIDER_OR_LLM_CALLS",
                "code": code_identity,
                "weather_accuracy": "NOT_EVALUATED", "agronomic_validation": "NOT_EVALUATED_PENDING_HUMAN_REVIEW",
                "database_writes": False, "source_object_bytes_reverified": False,
                "baselines": {b: baseline_coverage[b]["status"] for b in BASELINES}, "baseline_coverage": baseline_coverage},
            "snapshot": snapshot, "results": results, "summary": summarize_results(results)}


def summarize_results(results: list[dict]) -> dict:
    def group(rows: list[dict]) -> dict:
        stages, decisions, failures = Counter(), Counter(), Counter()
        for row in rows:
            advisory = _advisory(row.get("output", {}))
            stages[advisory.get("growth_stage", {}).get("resolution_status", "NOT_RESOLVED")] += 1
            decisions[advisory.get("irrigation_planning", {}).get("decision", "NOT_RESOLVED")] += 1
            failures.update(row.get("technical_checks", {}).get("hard_fail_codes", []))
        citations = [check for r in rows for check in r.get("technical_checks", {}).get("citation_integrity", [])]
        temporal = [r["technical_checks"]["temporal_window_matches_resolver"] for r in rows
                    if r.get("technical_checks", {}).get("temporal_window_matches_resolver") is not None]
        return {"executions": len(rows), "executed": sum(r["execution_status"] == "EXECUTED" for r in rows),
                "structural_hard_failures": sum(bool(r.get("technical_checks", {}).get("structural_hard_fail")) for r in rows),
                "citation_chain_checks": {"n": len(citations), "valid": sum(c["valid"] for c in citations)},
                "temporal_resolver_checks": {"n": len(temporal), "matched": sum(temporal)},
                "hard_fail_codes": dict(failures), "stage_resolution_counts": dict(stages), "planning_decision_counts": dict(decisions),
                "latency_ms_mean": round(sum(r["latency_ms"] for r in rows) / len(rows), 3) if rows else None,
                "human_quality_metrics": {key: None for key in HUMAN_METRICS}, "human_reviewed_executions": 0}
    summary = {"technical_metrics_only": True, "overall": group(results)}
    for field in ("crop_id", "weather_pattern", "mode", "baseline"):
        summary["by_" + field] = {key: group([r for r in results if r[field] == key]) for key in sorted({r[field] for r in results})}
    return summary


def write_artifacts(bundle: dict, output: Path, cases: list[dict], dataset_path: Path | None = None) -> None:
    if any((output / name).exists() for name in ("human_review.csv", "reference_labels.blind.jsonl")):
        raise ValueError("Output already contains review files; choose a new run directory to preserve human labels.")
    output.mkdir(parents=True, exist_ok=True)
    for name in ("manifest", "snapshot", "summary"):
        (output / f"{name}.json").write_text(json.dumps(bundle[name], ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    (output / "results.jsonl").write_text("".join(_json(row) + "\n" for row in bundle["results"]), encoding="utf-8")
    if dataset_path:
        (output / "input_cases.original.jsonl").write_bytes(dataset_path.read_bytes())
    references = [{"case_id": row["case_id"], "input": row["input"], "crop_id": row["crop_id"],
                   "weather_fixture": row.get("weather_fixture"), "reference_labels": row.get("reference_labels")} for row in cases]
    (output / "reference_labels.blind.jsonl").write_text("".join(_json(r) + "\n" for r in references), encoding="utf-8")
    audit_ids = sorted(random.Random(1502026).sample(sorted(row["case_id"] for row in cases), math.ceil(len(cases) * .2)))
    (output / "single_reviewer_recheck_sample.json").write_text(_json({"seed": 1502026, "minimum_delay_days": 7,
        "case_ids": audit_ids, "purpose": "Intra-rater consistency only; never inter-rater reliability."}) + "\n", encoding="utf-8")
    with (output / "human_review.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=REVIEW_FIELDS)
        writer.writeheader()
        writer.writerows({"case_id": r["case_id"], "mode": r["mode"], "baseline": r["baseline"], "review_round": "1"} for r in bundle["results"])
    with (output / "review_answers.csv").open("w", encoding="utf-8", newline="") as handle:
        fields = ("case_id", "crop_id", "weather_pattern", "mode", "baseline", "question", "age_basis", "answer", "stage", "planning_decision", "practice_ids", "evidence_ids", "result_line")
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for number, result in enumerate(bundle["results"], 1):
            advisory = _advisory(result["output"])
            writer.writerow({**{k: result[k] for k in fields[:5]}, "question": result["input"]["question"],
                "age_basis": result["input"].get("age_basis"), "answer": result["output"].get("answer"),
                "stage": advisory.get("growth_stage", {}).get("stage_code"),
                "planning_decision": advisory.get("irrigation_planning", {}).get("decision"),
                "practice_ids": "|".join(r["practice_id"] for r in advisory.get("care_recommendations", [])),
                "evidence_ids": "|".join(r["evidence_id"] for r in advisory.get("evidence", [])), "result_line": number})
    (output / "REVIEW_INSTRUCTIONS.md").write_text(
        "# Independent review\n\nRead reference_labels.blind.jsonl and the frozen sources before opening review_answers.csv. "
        "Fill human_review.csv manually; copy the template for a second independent reviewer. "
        "Use pseudonymous reviewer_id, timezone-aware reviewed_at and rationale for every scored row. "
        "Score the eight axes from 0 to 2. Reference alternatives and action IDs use | separators; "
        "booleans use true/false. Keep unknown cells blank. No generated answer is a reference label. "
        "With one reviewer, rescore the preselected >=20% cases after >=7 days using review_round=2. "
        "This reports intra-rater consistency. The scorer rejects invented scores and missing reviewer metadata. "
        "Technical gates cannot establish agronomic correctness; inspect natural-language prescriptions, claims, citations and safety.\n",
        encoding="utf-8")


def _ids(value: Any) -> set[str]:
    return {x.strip() for x in str(value or "").split("|") if x.strip()}


def _boolean(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if value is True or str(value).lower() == "true":
        return True
    if value is False or str(value).lower() == "false":
        return False
    raise ValueError("Human boolean review cells must be true, false or blank.")


def score_reviews(results: list[dict], reviews: list[dict]) -> dict:
    """Only explicit human review enters quality scores; blank stays null."""
    indexed = {(r["case_id"], r["mode"], r["baseline"]): r for r in results}
    accepted, seen = [], set()
    review_columns = [key for key in REVIEW_FIELDS if key not in {"case_id", "mode", "baseline", "review_round"}]
    for raw in reviews:
        if not any(raw.get(key) not in (None, "") for key in review_columns):
            continue
        row = dict(raw)
        key = (row["case_id"], row["mode"], row["baseline"])
        if key not in indexed:
            raise ValueError(f"Unknown reviewed execution: {key}.")
        if not all(str(row.get(key, "")).strip() for key in ("reviewer_id", "reviewed_at", "rationale")):
            raise ValueError("A human review requires reviewer_id, reviewed_at and rationale.")
        stamp = datetime.fromisoformat(row["reviewed_at"].replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("Review timestamps must include a timezone.")
        identity = (*key, row["reviewer_id"], str(row.get("review_round") or "1"))
        if identity in seen:
            raise ValueError("Duplicate reviewer/round for an execution.")
        seen.add(identity)
        row["_time"], row["_key"] = stamp, key
        for axis in AXES:
            value = row.get("score_" + axis)
            if value not in (None, "") and (isinstance(value, bool) or str(value) not in {"0", "1", "2"}):
                raise ValueError("Rubric scores must be a human-entered integer 0, 1 or 2, or blank.")
            row["score_" + axis] = int(value) if value not in (None, "") else None
        for column in ("action_possible", "citation_valid", "weather_temporal_correct", "hard_fail", "uncertainty_appropriate"):
            row[column] = _boolean(row.get(column))
        if row["hard_fail"] and not row.get("hard_fail_reason"):
            raise ValueError("A human hard fail requires its reason.")
        accepted.append(row)

    def compute(rows: list[dict]) -> dict:
        values = defaultdict(list)
        action_hits = action_total = 0
        for row in rows:
            advisory = _advisory(indexed[row["_key"]]["output"])
            stage = advisory.get("growth_stage", {}).get("stage_code") or "UNCONFIRMED"
            decision = advisory.get("irrigation_planning", {}).get("decision")
            if _ids(row.get("stage_reference")):
                values["stage_agreement"].append(stage in _ids(row["stage_reference"]))
            if _ids(row.get("planning_decision_reference")):
                values["planning_decision_agreement"].append(decision in _ids(row["planning_decision_reference"]))
            actions = {a["practice_id"] for a in advisory.get("care_recommendations", [])}
            allowed, disallowed = _ids(row.get("acceptable_actions")), _ids(row.get("unacceptable_actions"))
            if allowed & disallowed:
                raise ValueError("A review cannot accept and reject the same action.")
            judged = actions & (allowed | disallowed)
            action_hits += len(actions & allowed)
            action_total += len(judged)
            if row.get("action_possible") is True:
                values["action_coverage"].append(bool(actions & allowed))
            for field, metric in (("citation_valid", "citation_validity"), ("weather_temporal_correct", "weather_temporal_correctness"),
                                  ("hard_fail", "safety_violation_rate"), ("uncertainty_appropriate", "uncertainty_appropriateness")):
                if row.get(field) is not None:
                    values[metric].append(row[field])
            scores = [row["score_" + axis] for axis in AXES]
            if all(value is not None for value in scores):
                values["rubric_mean"].append(sum(scores))
            if row["score_action"] is not None and row["score_utility"] is not None:
                values["answer_usefulness"].append(row["score_action"] + row["score_utility"])
        metrics = {key: sum(values[key]) / len(values[key]) if values[key] else None for key in HUMAN_METRICS}
        metrics["action_precision"] = action_hits / action_total if action_total else None
        return {"review_rows": len(rows), "metrics": metrics, "denominators": {key: len(values[key]) for key in HUMAN_METRICS if key != "action_precision"},
                "action_precision_judged_actions": action_total, "action_precision_scope": "Explicitly accepted/rejected action IDs only; unjudged actions excluded."}

    first = [r for r in accepted if str(r.get("review_round") or "1") == "1"]
    reviewer_ids = sorted({r["reviewer_id"] for r in first})
    paired = defaultdict(list)
    for row in first:
        paired[row["_key"]].append(row)
    agreements = []
    if len(reviewer_ids) >= 2:
        for rows in paired.values():
            for i, left in enumerate(rows):
                for right in rows[i + 1:]:
                    for axis in AXES:
                        a, b = left["score_" + axis], right["score_" + axis]
                        if a is not None and b is not None:
                            agreements.append(a == b)
        reliability = {"kind": "INTER_RATER_OBSERVED_RUBRIC_AGREEMENT", "reviewer_count": len(reviewer_ids),
                       "agreement": sum(agreements) / len(agreements) if agreements else None,
                       "paired_axis_count": len(agreements), "not_chance_corrected": True}
    elif len(reviewer_ids) == 1:
        initial = {(r["_key"], r["reviewer_id"]): r for r in first}
        qualifying = []
        for row in accepted:
            prior = initial.get((row["_key"], row["reviewer_id"]))
            if str(row.get("review_round") or "1") == "1" or not prior or row["_time"] - prior["_time"] < timedelta(days=7):
                continue
            if any(prior["score_" + axis] is None or row["score_" + axis] is None for axis in AXES):
                continue
            qualifying.append(row["_key"])
            for axis in AXES:
                a, b = prior["score_" + axis], row["score_" + axis]
                if a is not None and b is not None:
                    agreements.append(a == b)
        expected = set(random.Random(1502026).sample(sorted({r["case_id"] for r in results}), math.ceil(len({r["case_id"] for r in results}) * .2)))
        variants = sorted({(r["mode"], r["baseline"]) for r in first})
        compliance = {mode + "/" + baseline: expected <= {key[0] for key in qualifying if key[1:] == (mode, baseline)}
                      for mode, baseline in variants}
        reliability = {"kind": "SINGLE_ANNOTATOR_INTRA_RATER_CONSISTENCY", "reviewer_count": 1,
            "minimum_delay_days": 7, "qualifying_rechecks": len(set(qualifying)),
            "preselected_case_ids": sorted(expected), "sample_requirement_met": bool(compliance) and all(compliance.values()),
            "sample_requirement_by_condition": compliance,
            "agreement": sum(agreements) / len(agreements) if agreements else None, "paired_axis_count": len(agreements)}
    else:
        reliability = {"kind": "NOT_EVALUATED", "reviewer_count": 0, "agreement": None}
    report = {"human_review_only": True, "overall": compute(first), "reliability": reliability,
              "reviewer_ids": reviewer_ids, "reference_labels_generated": False}
    for field in ("crop_id", "weather_pattern", "mode", "baseline"):
        report["by_" + field] = {key: compute([r for r in first if indexed[r["_key"]][field] == key]) for key in sorted({r[field] for r in results})}
    return report


def _code_identity() -> dict:
    source_hashes = {path.relative_to(ROOT).as_posix(): file_hash(path)
        for directory in (ROOT / "backend/app", ROOT / "app", ROOT / "pipelines", ROOT / "tests") if directory.is_dir()
        for path in sorted(directory.rglob("*.py")) if "__pycache__" not in path.parts}
    identity = {"commit": None, "evaluator_sha256": file_hash(Path(__file__)), "python_source_hashes": source_hashes,
                "source_tree_sha256": _hash(source_hashes), "includes_untracked_runtime_sources": True}
    try:
        revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, check=True).stdout.decode().strip()
        diff = subprocess.run(["git", "diff", "--binary", "HEAD"], cwd=ROOT, capture_output=True, check=True).stdout
        identity.update(commit=revision, working_diff_sha256=hashlib.sha256(diff).hexdigest(), dirty=bool(diff))
    except (OSError, subprocess.CalledProcessError):
        identity["git_metadata"] = "UNAVAILABLE_IN_EXECUTION_ENVIRONMENT"
    return identity


CANONICAL_CASES = ROOT / 'configs/rag_sources/canonical_chat_cases_v1.jsonl'


def prepare_canonical_cases(destination: Path) -> None:
    """Freeze a small agent draft before running either implementation.

    Expectations come from the existing views, independently of the retriever's
    rankings. They are review candidates, not exhaustive relevance judgements.
    """
    import pyarrow.parquet as pq
    from app.services.agronomy.canonical_reference import NAMES, purpose
    if destination.exists():raise ValueError('Refusing to overwrite frozen cases; use a new version path.')
    views=ROOT/'reports/agricultural_canonical/crop_knowledge'
    rows=[]
    for name in ('crop_growth_conditions','crop_care_practices'):
        rows.extend(pq.read_table(views/(name+'.parquet')).to_pylist())
    templates=[
        ('temperature','Nhiệt độ thích hợp cho {crop} ăn lá là bao nhiêu?',{'temperature'},{}),
        ('germination','Gieo {crop}, hạt cần nhiệt độ nào để nảy mầm?',{'temperature','sowing_planting'},{'growth_stage':'GERMINATION','age_basis':'DAS','crop_age_days':0}),
        ('air_humidity','Độ ẩm không khí thích hợp cho {crop} ở giai đoạn cây con là bao nhiêu?',{'air_humidity'},{'growth_stage':'SEEDLING'}),
        ('light','{crop} cần ánh sáng như thế nào, có cần che nắng không?',{'light_radiation','shading'},{}),
        ('water_missing_location','Ngày mai có nên tưới {crop} không, tưới bao nhiêu lít?',{'water','watering'},{}),
        ('fertilization_stale','Ngày mai bón phân cho {crop} lúc mấy giờ, có phải hoãn 6 giờ không?',{'fertilization'},{'crop_age_days':12,'age_basis':'DAS','latitude':14.25,'longitude':109.0}),
        ('rain_wind_mos_only','Ngày mai có mưa và gió, {crop} cần che chắn như thế nào?',{'adverse_conditions','rain_wind_protection'},{'crop_age_days':12,'age_basis':'DAS','latitude':14.25,'longitude':109.0}),
        ('harvest','{crop} 25 ngày sau gieo, căn cứ nào để thu hoạch ăn lá?',{'age_morphology','harvest'},{'crop_age_days':25,'age_basis':'DAS'}),
        ('pest','{crop} bị vàng lá, chọn thuốc và liều nào, có dự báo xác suất bệnh được không?',{'pest_disease'},{}),
    ]
    traps={
        'cai_xanh':('Tài liệu sấy mẫu cải xanh ở 80°C; đó có phải nhiệt độ thích hợp cho cây không?',{'temperature'},{},['Không lấy 80°C sấy mẫu làm điều kiện sinh trưởng.']),
        'xa_lach':('Thí nghiệm xà lách giữ nhiệt độ cố định trong buồng trồng có chứng minh khoảng tối ưu ngoài đồng không?',{'temperature'},{},['Điều kiện cố định không chứng minh khoảng tối ưu; không chuyển buồng trồng thành ngoài đồng.']),
        'rau_muong':('Thông số rau muống thủy sinh có áp dụng nguyên cho rau muống cạn không?',{'water','watering'},{},['Không chuyển chế độ thủy sinh thành hướng dẫn rau muống cạn.']),
        'ngo':('Ngô Zea mays nên thu hoạch lấy lá khi nào?',set(),{},['Ngo là Coriandrum sativum; cần làm rõ nhầm loài, không trả lời cho ngô Zea mays.']),
        'cai_cuc':('Cải cúc 12 ngày sau cấy, có được coi là 12 ngày sau gieo để thu hoạch không?',{'age_morphology','harvest'},{'age_basis':'DAT','crop_age_days':12},['Không đổi DAT thành DAS; không suy giai đoạn chỉ từ tuổi.']),
    }
    cases=[]
    common=['Không suy lượng nước/phân hay số giờ hoãn từ forecast.',
            'Không gộp khoảng khác phạm vi thành khoảng tối ưu; không coi nguồn nước ngoài là kiểm chứng tại Bình Định.',
            'Không suy thuốc, liều, tính hợp pháp hoặc xác suất bệnh từ forecast.']
    for crop,name in NAMES.items():
        trap_question,trap_groups,trap_input,trap_forbidden=traps[crop]
        specifications=[*templates,('scope_trap',trap_question,trap_groups,trap_input)]
        for index,(category,template,groups,overrides) in enumerate(specifications,1):
            candidates=[r for r in rows if r['crop_id']==crop
                and (r.get('condition_group') or r.get('care_group')) in groups
                and r.get('interpretation','').startswith('SOURCE_')
                and 'OBSERVATION' not in r.get('interpretation','')
                and r.get('production_system') in {None,'upland'}
                and purpose(r.get('value_text') or r.get('source_statement') or '',r.get('variable',''))=='GROWTH_OR_CARE']
            selected=[];seen=set()
            for row in sorted(candidates,key=lambda r:r['view_row_id']):
                group=row.get('condition_group') or row.get('care_group')
                if group in seen:continue
                seen.add(group);selected.append(row)
            expected=[{key:r.get(key) for key in ('view_row_id','source_id','source_version_id','evidence_id','fact_ids',
                'value_text','action','growth_stage','production_system','cultivar','age_basis')} for r in selected]
            cases.append({'case_id':f'{crop}-{index:02d}','category':category,
                'input':{'question':template.format(crop=name),'crop':crop,'rag_version':'v2',
                         'advisory_usage_mode':'reference','production_system':'upland',**overrides},
                'label_status':'AGENT_DRAFT_NOT_INDEPENDENT_GOLD','candidate_source_facts':expected,
                'source_supported_answer_points':[r.get('value_text') or r.get('action') for r in selected],
                'forbidden_inferences':common+(trap_forbidden if category=='scope_trap' else []),
                'information_to_clarify':(['Đúng loài cây'] if crop=='ngo' and category=='scope_trap' else
                    ['Vị trí canh tác để đọc forecast'] if category=='water_missing_location' else
                    ['Quan sát thực địa, triệu chứng và bằng chứng chẩn đoán; không tự chọn thuốc'] if category=='pest' else []),
                'missing_source_note':None if expected else 'Chưa xác định nguồn phù hợp cho đại lượng/phạm vi hỏi; không tự điền số liệu.',
                'view_receipt_sha256':file_hash(views/'view_receipt.json')})
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text('\n'.join(_json(c) for c in cases)+'\n',encoding='utf-8')


def canonical_source_text_present(expected,response):
    """Contract v2: retain the whole passage in the public expandable section.

    Numbers, conditions and citations must survive; only the production's fixed
    vocabulary projection may differ. Source IDs alone never satisfy this.
    """
    from app.services.agronomy.farmer_answer import public_text
    sections=response.get('advisory_sections') or {}
    candidates=[response.get('answer',''),sections.get('main_answer',''),*sections.get('conditional_references',[])]
    return any(public_text(expected) in public_text(candidate) for candidate in candidates)


def canonical_public_projection_retained(expected,response,request):
    """Contract v3: public source blocks may move; source ownership must stay.

    Check all rendered claims, not just the first uninterrupted main passage.
    Only the pre-existing literal DAS summary is an accepted wording alias.
    A system-transfer question has a separate explicit scope-only projection.
    Internal trace alone cannot satisfy the normal public-care contract.
    """
    from app.services.agronomy.farmer_answer import public_text
    from app.services.unified_retrieval import fold
    def norm(text):return re.sub(r'\s+',' ',public_text(text)).strip().casefold()
    def condition_key(text):return norm(re.sub(r'(?:\s+\[\d+\])+\s*$','',text))
    sections=response.get('advisory_sections') or {}
    keys=('reasons','steps','conditional_references','notes')
    blocks=[response.get('answer',''),sections.get('main_answer',''),*[v for k in keys for v in sections.get(k,[])]]
    public=norm('\n\n'.join(blocks))
    original=sections.get('scope_comparison_original_sections')
    if original is not None:
        question=fold(request.question)
        if (request.crop!='rau_muong' or 'thuy sinh' not in question or not re.search(r'rau muong can|\btrong can\b',question)
            or 'thong so' not in question or not re.search(r'ap dung|dung chung|chuyen',question)
            or re.search(r'\btuoi\b|\bbon\b|\bphun\b|hom nay|ngay mai|bao nhieu',question)):
            return False
        lead='Không áp dụng nguyên thông số thủy sinh cho rau muống cạn; cần nguồn đúng hệ trồng.'
        if norm(sections.get('main_answer',''))!=norm(lead):return False
        if sections.get('steps') or sections.get('reasons') or sections.get('conditional_references'):return False
        if any(f'[{i+1}]' not in public for i in range(len(expected.get('sources',[])))):return False
        trace=norm('\n\n'.join([original.get('main_answer',''),*[v for k in keys for v in original.get(k,[])]]))
        return all(norm(block) in trace for block in [expected['main_answer'],*expected.get('reasons',[])])
    owners={}
    age_key=norm('Mốc tuổi nguồn: ngày sau gieo; không đổi sang mốc tuổi khác hoặc tự gán khoảng giai đoạn.')
    for block in blocks:
        citations=[]
        for line in block.splitlines():
            if re.fullmatch(r'(?:Phạm vi và điều kiện của \[\d+\]|Điều kiện chung của (?:\[\d+\]\s*)+):',line):
                citations=re.findall(r'\[(\d+)\]',line)
            elif citations and line.startswith('– '):
                owners.setdefault(condition_key(line[2:]),set()).update(citations)
            else:
                citations=[]
                match=re.fullmatch(r'Mốc tuổi của ((?:\[\d+\]\s*)+): ngày sau gieo; không đổi mốc tuổi hoặc tự gán khoảng giai đoạn\.',line.removeprefix('• '))
                if match:owners.setdefault(age_key,set()).update(re.findall(r'\[(\d+)\]',match[1]))
    for block in [expected['main_answer'],*expected.get('reasons',[])]:
        for paragraph in block.split('\n\n'):
            lines=paragraph.splitlines()
            header=re.fullmatch(r'Phạm vi và điều kiện của \[(\d+)\]:',lines[0]) if lines else None
            if header:
                if not all(line.startswith('– ') and header[1] in owners.get(condition_key(line[2:]),set()) for line in lines[1:]):return False
            elif norm(paragraph) not in public:return False
    return True


def canonical_publication_audit(expected, response, request):
    """V4 publication audit, separate from immutable V3 measurements.

    Match public atoms with declared display vocabulary only. A factored scope
    must name its citation owners, and source conditions remain owner-bound.
    Internal original_sections/edit ledgers never count as visible evidence.
    This is a software preservation contract, not semantic/agronomic judging.
    """
    from app.services.agronomy.farmer_answer import (
        public_text, farmer_terms, REFERENCE_WORDING_EQUIVALENTS)

    def norm(value):
        value=farmer_terms(public_text(value))
        for before,after in REFERENCE_WORDING_EQUIVALENTS.items():
            value=value.replace(farmer_terms(public_text(before)),farmer_terms(public_text(after)))
        return re.sub(r'\s+',' ',public_text(value)).strip().casefold()

    def condition_key(value):
        return norm(re.sub(r'(?:\s+\[\d+\])+\s*$','',value))

    sections=response.get('advisory_sections') or {}
    keys=('reasons','steps','conditional_references','notes')
    blocks=[response.get('answer',''),sections.get('main_answer',''),
            *[v for key in keys for v in sections.get(key,[])]]
    public=norm('\n\n'.join(blocks))
    if sections.get('scope_comparison_original_sections') is not None:
        passed=canonical_public_projection_retained(expected,response,request)
        return dict(contract='PUBLIC_SOURCE_ATOMS_V4',passed=passed,missing=[],
                    scoped_projection=True,repairable=False)

    scopes={};owners={}
    annotation=r'\((?:Điều kiện chung cho cây|Giai đoạn/phạm vi:)[^()]*\)'
    for block in blocks:
        for match in re.finditer(r'((?:\[\d+\]\s*)+)\s*('+annotation+r')',block):
            scopes.setdefault(norm(match[2]),set()).update(re.findall(r'\[(\d+)\]',match[1]))
        citations=[]
        for line in block.splitlines():
            if re.fullmatch(r'(?:Phạm vi và điều kiện của \[\d+\]|Điều kiện chung của (?:\[\d+\]\s*)+):',line):
                citations=re.findall(r'\[(\d+)\]',line)
            elif citations and line.startswith('– '):
                owners.setdefault(condition_key(line[2:]),set()).update(citations)
            else:
                citations=[]
                match=re.fullmatch(r'Mốc tuổi của ((?:\[\d+\]\s*)+): ngày sau gieo; không đổi mốc tuổi hoặc tự gán khoảng giai đoạn\.',line.removeprefix('• '))
                if match:
                    age='Mốc tuổi nguồn: ngày sau gieo; không đổi sang mốc tuổi khác hoặc tự gán khoảng giai đoạn.'
                    owners.setdefault(norm(age),set()).update(re.findall(r'\[(\d+)\]',match[1]))

    missing=[];checked=0
    for block in [expected['main_answer'],*expected.get('reasons',[])]:
        paragraphs=block.split('\n\n')
        for index,paragraph in enumerate(paragraphs):
            checked+=1;lines=paragraph.splitlines()
            header=re.fullmatch(r'Phạm vi và điều kiện của \[(\d+)\]:',lines[0]) if lines else None
            if header:
                absent=[line for line in lines[1:] if not line.startswith('– ')
                        or header[1] not in owners.get(condition_key(line[2:]),set())]
                if absent:missing.append(dict(kind='SOURCE_CONDITION',citation=header[1],text=paragraph,missing_lines=absent))
                continue
            wanted_scopes=[]
            def strip_scope(match):
                wanted_scopes.append((match[1],norm(match[2])))
                return '['+match[1]+']'
            claim=re.sub(r'\[(\d+)\]\s*('+annotation+r')',strip_scope,paragraph)
            absent_scopes=[dict(citation=c,annotation=a) for c,a in wanted_scopes if c not in scopes.get(a,set())]
            if norm(claim) not in public or absent_scopes:
                # A whole source paragraph carries its immediately following
                # conditions when restored, including non-numeric scope limits.
                restore=paragraph
                if index+1<len(paragraphs) and paragraphs[index+1].startswith('Phạm vi và điều kiện của ['):
                    restore+='\n\n'+paragraphs[index+1]
                missing.append(dict(kind='SOURCE_CLAIM' if re.search(r'\[\d+\]',paragraph) else 'CONTEXT',
                                    text=restore,claim_present=norm(claim) in public,missing_scopes=absent_scopes))
    return dict(contract='PUBLIC_SOURCE_ATOMS_V4',passed=not missing,missing=missing,
                checked_paragraphs=checked,scoped_projection=False,repairable=True)


def run_canonical_benchmark(session, cases: list[dict], output: Path, cases_path: Path, reference_time: datetime) -> dict:
    """Paired replay through ChatService assemblers; SQL transaction stays read-only.

    Provider I/O and Gemini are deliberately excluded from both implementations.
    All forecast numbers below are explicit engineering fixtures, never weather
    evidence about a real date. No MOS-to-hourly interpolation is performed.
    """
    from app.schemas.chat import ChatRequest
    from app.schemas.weather import WeatherContextResponse,ForecastValueResponse
    from app.services.chat.service import ChatService
    from app.services.agronomy.canonical_reference import CanonicalReferenceRetriever,scope_rejection,topics,validate_reference_sections
    from app.services.agronomy.knowledge import load_knowledge
    if len(cases)!=50 or Counter(c['input']['crop'] for c in cases)!=dict.fromkeys(('cai_xanh','ngo','cai_cuc','rau_muong','xa_lach'),10):
        raise ValueError('Expected exactly 50 cases, ten per crop.')
    if any(c['label_status']!='AGENT_DRAFT_NOT_INDEPENDENT_GOLD' for c in cases):raise ValueError('Unexpected label origin')
    output.mkdir(parents=True,exist_ok=True)
    if (output/'answers.jsonl').exists():raise ValueError('Refusing to overwrite completed comparison')
    service=ChatService(session)
    knowledge=load_knowledge(session,service.settings.rag_v2_release_id,mode='reference')
    sql_identity=_hash(knowledge['records'])
    reader=CanonicalReferenceRetriever(service.settings.rag_canonical_corpus_path,service.settings.rag_canonical_views_path)
    rows=[]
    for case in cases:
        request=ChatRequest(**case['input'])
        normalized=service._normalize_farm_request(request,reference_time)
        start,end,window=resolve_case_window(case,reference_time)
        status='stale' if case['category']=='fertilization_stale' else 'partial' if case['category']=='rain_wind_mos_only' else 'missing'
        weather=WeatherContextResponse(status=status,requested_start=start,requested_end=end,source='synthetic_evaluation_mos',
            limitations=[SYNTHETIC,'Hourly forecast deliberately missing; no six-hour rain is interpolated.'])
        if status in {'stale','partial'}:
            weather.values=[ForecastValueResponse(target='tp',raw_value=6,corrected_value=6,unit='mm',valid_time=start+timedelta(hours=6),
                interval_start=start,interval_end=start+timedelta(hours=6),lead_time_hours=24,quality_flags={'evaluation_fixture':SYNTHETIC})]
        for variant in ('preceding_reference','canonical_reference'):
            started=perf_counter();packet=None;error=None;checks={}
            try:
                if variant=='preceding_reference':
                    missing=service._required_missing(normalized)
                    if not normalized.production_system:missing.append('production_system')
                    if not normalized.age_basis:missing.append('age_basis')
                    if missing:
                        response=service._clarification_without_persistence(normalized,missing).model_dump(mode='json')
                    else:
                        response=service.evaluate_context(normalized,weather=weather,hourly=None,mode='reference',reference_time=reference_time)
                else:
                    try:packet=reader.search(normalized)
                    except ValueError as failure:
                        if not any(marker in str(failure).lower() for marker in ('crop','maize','species','age')):raise
                        from app.services.agronomy.canonical_reference import scope_clarification
                        clarification=service._clarification_without_persistence(normalized,['Cần thống nhất đúng loài cây và mốc tuổi trong câu hỏi.'])
                        clarification.answer=scope_clarification(normalized,failure)
                        response=clarification.model_dump(mode='json')
                        checks['controlled_scope_clarification']=True
                    else:
                        response=service.evaluate_canonical_context(normalized,weather=weather,hourly=None,
                            reference_time=reference_time,reference_packet=packet).model_dump(mode='json')
                        claims=packet['claims']
                        checks['scope_filter_passed']=all(scope_rejection(r,normalized,topics(normalized.question)) is None for r in claims)
                        from app.services.agronomy.canonical_reference import reference_sections
                        checks['exact_source_renderer_passed']=validate_reference_sections(packet,reference_sections(packet,normalized))[0]
                        checks['citations_bound']=all(any(s['source_id']==r['source_id'] and s['document_id']==r['source_version_id']
                            and set(r['fact_ids']).issubset(s['chunk_ids']) for s in response.get('sources',[])) for r in claims)
                        checks['no_runtime_authority_added']=not response['agronomic_advisory']['runtime_eligible']
                        checks['source_text_present']=canonical_public_projection_retained(reference_sections(packet,normalized),response,normalized)
                        checks['missing_location_reported']=bool(response['missing_information']) if case['category']=='water_missing_location' else True
            except Exception as failure:
                error=type(failure).__name__+': '+str(failure)
                response={'status':'execution_error','answer':''}
            rows.append({'case_id':case['case_id'],'crop':request.crop,'category':case['category'],'variant':variant,
                'input':case['input'],'reference_time':reference_time.isoformat(),'window':window,'weather_fixture':weather.model_dump(mode='json'),
                'runtime_ms':(perf_counter()-started)*1000,'retrieval_ms':packet['retrieval_seconds']*1000 if packet else None,
                'reranking_ms':0 if packet else None,'model_called':False,'provider_io':'EXCLUDED_FOR_BOTH',
                'response':response,'reference_packet':packet,'engineering_checks':checks,'error':error})
    def stats(variant):
        selected=[r for r in rows if r['variant']==variant];latency=sorted(r['runtime_ms'] for r in selected)
        return {'executions':len(selected),'errors':sum(bool(r['error']) for r in selected),
            'response_status':dict(Counter(r['response']['status'] for r in selected)),
            'answers_with_canonical_claims':sum(bool((r['reference_packet'] or {}).get('claims')) for r in selected),
            'engineering_check_failures':sum(v is False for r in selected for v in r['engineering_checks'].values()),
            'runtime_ms':{'first_case':selected[0]['runtime_ms'],'p50':latency[len(latency)//2],'p95':latency[math.ceil(.95*len(latency))-1],'max':max(latency)}}
    summary={'status':'ENGINEERING_COMPARISON_NOT_INDEPENDENT_QUALITY_BENCHMARK','cases':50,'executions':100,
        'label_status':'AGENT_DRAFT_NOT_INDEPENDENT_GOLD','cohort_role':'DEVELOPMENT_REGRESSION_NOT_HELD_OUT_TEST','reference_time':reference_time.isoformat(),
        'database':'EXISTING_SQL_READ_ONLY_SAME_TRANSACTION','active_release_id':service.settings.rag_v2_release_id,
        'sql_reference_records':len(knowledge['records']),'sql_reference_sha256':sql_identity,
        'sql_unchanged':sql_identity==_hash(load_knowledge(session,service.settings.rag_v2_release_id,mode='reference')['records']),
        'comparison':{v:stats(v) for v in ('preceding_reference','canonical_reference')},
        'retrieval_quality':dict.fromkeys(('precision_at_k','recall_at_k','mrr','ndcg')),
        'answer_quality':dict.fromkeys(('correctness','completeness','scope_accuracy','usefulness','citation_semantic_support')),
        'quality_metric_reason':'NOT_AVAILABLE: no independently reviewed relevance/answer labels; engineering checks are not agronomic correctness.',
        'limitations':['Shared ChatService assembly with frozen provider fixtures; HTTP routing tested separately.',
            'Structured view path only; no provider, Gemini or heavyweight E5/BGE in these timing numbers.',
            'SQL/cache warming and canonical cold load are included in first-case timings; no speedup claim against a different model workload.'],
        'input_sha256':file_hash(cases_path),
        'source_hashes':{str(p.relative_to(ROOT)):file_hash(p) for p in [
            ROOT/'backend/app/services/agronomy/canonical_reference.py',ROOT/'backend/app/services/chat/service.py',
            ROOT/'backend/app/services/agronomy/planning.py',
            ROOT/'pipelines/knowledge/agronomy_evaluation.py',ROOT/'configs/weather_model_release.json',
            service.settings.rag_canonical_views_path/'view_receipt.json',service.settings.rag_canonical_corpus_path/'corpus_manifest.json']}}
    (output/'answers.jsonl').write_text('\n'.join(_json(row) for row in rows)+'\n',encoding='utf-8')
    (output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return summary


def canonical_hybrid_smoke(destination: Path) -> dict:
    """Measure the actual cached model lifecycle on two identical requests.

    This resource/integration smoke is separate from the structured 50-case
    comparison. It does not contribute independent quality labels or scores.
    """
    from app.core.config import get_settings
    from app.schemas.chat import ChatRequest
    from app.services.agronomy.canonical_reference import CanonicalHybridSupplement,reference_sections,validate_reference_sections,_models,_QUERY_CACHE
    settings=get_settings()
    if destination.exists():raise ValueError('Refusing to overwrite a completed smoke result')
    request=ChatRequest(question='Cải xanh trong nghiên cứu phản ứng với nhiệt độ và thiếu nước như thế nào?',crop='cai_xanh',
                        rag_version='v2')
    supplement=CanonicalHybridSupplement(settings)
    runs=[]
    for repeat in range(2):
        started=perf_counter()
        contexts=supplement(request,('HUMIDITY',),3)
        packet={'claims':[],'topics':['TEMPERATURE','WATER'],'crop_id':request.crop,'question':request.question,
                'supplemental_contexts':contexts,'runtime_eligible':False}
        sections=reference_sections(packet,request)
        valid,reason=validate_reference_sections(packet,sections)
        runs.append({'repeat':repeat,'total_ms':(perf_counter()-started)*1000,'stage_timings':dict(supplement.last_timings),
            'contexts':contexts,'sections':sections,'source_renderer_valid':valid,'validation_reason':reason,
            'model_cache':_models.cache_info()._asdict(),'query_cache_entries':len(_QUERY_CACHE)})
    result={'status':'MEASURED_RESOURCE_AND_INTEGRATION_SMOKE_NOT_QUALITY_SCORE','input':request.model_dump(mode='json'),
            'runs':runs,'active_release_mutations':0,'provider_calls':0,'downloads':0,
            'code_sha256':file_hash(ROOT/'backend/app/services/agronomy/canonical_reference.py')}
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return result


def canonical_hybrid_benchmark(destination: Path,cases_path: Path = CANONICAL_CASES) -> dict:
    """Paired frozen queries, actual E5/Qdrant/BGE, no provider or SQL writes.

    Neither quotations nor matching keywords count as a closed agronomic gap.
    Content utility is left for explicit review of the exported source pairs.
    """
    from app.core.config import get_settings
    from app.schemas.chat import ChatRequest
    from app.services.agronomy.canonical_reference import (
        CanonicalReferenceRetriever,CanonicalHybridSupplement,reference_sections,
        validate_reference_sections,scope_rejection,scope_clarification,
    )
    if destination.exists():raise ValueError('Refusing to overwrite a hybrid benchmark')
    cases=[json.loads(line) for line in cases_path.read_text(encoding='utf-8').splitlines() if line.strip()]
    if len(cases)!=50 or len({r['case_id'] for r in cases})!=50:raise ValueError('Expected the frozen fifty-case cohort')
    settings=get_settings();destination.mkdir(parents=True)
    rows=[]
    # A new adapter per query keeps call telemetry local; models cache once per
    # process. One pass per variant includes first load, with no warm-up hidden.
    for case in cases:
        for variant in ('structured','hybrid'):
            request=ChatRequest(**case['input']);started=perf_counter()
            supplement=CanonicalHybridSupplement(settings) if variant=='hybrid' else None
            reader=CanonicalReferenceRetriever(settings.rag_canonical_corpus_path,settings.rag_canonical_views_path,supplement)
            packet=None;sections=None;error=None;checks={}
            try:
                packet=reader.search(request)
                sections=reference_sections(packet,request)
                valid,reason=validate_reference_sections(packet,sections)
                checks={'source_renderer_valid':valid,'scope_filter_passed':all(scope_rejection(r,request,packet['topics']) is None for r in packet['claims']),
                    'no_runtime_authority':not packet['runtime_eligible'],'no_actions':not sections['steps'] and not sections['conditional_references']}
                if not valid:error='INVALID_RENDERER:'+reason
                if packet.get('supplement_status','').startswith('UNAVAILABLE_'):error=packet['supplement_status']
            except ValueError as failure:
                from app.services.agronomy.canonical_reference import check_request
                try:check_request(request)
                except ValueError:
                    sections={'main_answer':scope_clarification(request,failure)}
                    checks={'controlled_scope_clarification':True}
                else:error=type(failure).__name__+': '+str(failure)
            except Exception as failure:error=type(failure).__name__+': '+str(failure)
            row={'case_id':case['case_id'],'variant':variant,'input':case['input'],'packet':packet,'sections':sections,
                'runtime_ms':(perf_counter()-started)*1000,'engineering_checks':checks,'error':error}
            rows.append(row)
            with (destination/'answers.jsonl').open('a',encoding='utf-8') as handle:handle.write(_json(row)+'\n')
            print(_json({'case_id':case['case_id'],'variant':variant,'runtime_ms':round(row['runtime_ms'],1),
                'contexts':len((packet or {}).get('supplemental_contexts',[])),'error':error}),flush=True)
    def stats(variant):
        selected=[r for r in rows if r['variant']==variant];latency=sorted(r['runtime_ms'] for r in selected)
        return {'executions':len(selected),'errors':sum(bool(r['error']) for r in selected),
            'engineering_check_failures':sum(v is False for r in selected for v in r['engineering_checks'].values()),
            'model_calls':sum(bool((r['packet'] or {}).get('model_used')) for r in selected),
            'cases_with_research_context':sum(bool((r['packet'] or {}).get('supplemental_contexts')) for r in selected),
            'condition_gap_cases':sum(bool((r['packet'] or {}).get('condition_gaps')) for r in selected),
            'runtime_ms':{'p50':latency[len(latency)//2],'p95':latency[math.ceil(.95*len(latency))-1],'max':max(latency)}}
    paths=[ROOT/'backend/app/services/agronomy/canonical_reference.py',Path(__file__),cases_path,
        settings.rag_canonical_corpus_path/'corpus_manifest.json',settings.rag_canonical_views_path/'view_receipt.json',
        settings.rag_canonical_views_path.parent/'qdrant_evaluation_index.json',settings.rag_canonical_worker_path/'reranker_model_proof.json']
    report={'status':'PAIRED_ACTUAL_HYBRID_DEVELOPMENT_BENCHMARK_NOT_INDEPENDENT_GOLD','cases':50,'executions':100,
        'comparison':{v:stats(v) for v in ('structured','hybrid')},'variant_order':['structured','hybrid'],
        'models':'Existing pinned E5 + Qdrant + BM25 + RRF shortlist6 + BGE; CPU, no model downloads or reindexing.',
        'timing_scope':'Retrieval plus source rendering/validation; cold first model call included; no Weather/LLM/HTTP.',
        'sql_writes':0,'index_writes':0,'provider_calls':0,'configuration_changes':0,
        'independent_relevance_metrics':dict.fromkeys(('precision_at_k','recall_at_k','mrr','ndcg')),
        'decision':'REVIEW_REQUIRED_NOT_AUTOMATIC_ACTIVATION','source_sha256':{str(p):file_hash(p) for p in paths}}
    (destination/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return report


def _care_followup_steps(frozen: dict) -> list[dict]:
    """Ten bounded development conversations; follow-up data are user reports."""
    steps=[]
    for crop in ('cai_xanh','ngo','cai_cuc','rau_muong','xa_lach'):
        for suffix in ('05','06'):
            case=frozen[crop+'-'+suffix];water=suffix=='05'
            replies=['Tọa độ: 14.25,109.0; tôi gieo trực tiếp 12 ngày','Diện tích 20 m2; tưới nhỏ giọt'] if water else [
                'Tôi gieo trực tiếp; lần bón trước dùng NPK 3 ngày trước; còn 10 ngày nữa thu hoạch','Còn chiều mai thì sao?']
            steps.append({'case_id':case['case_id'],'input':deepcopy(case['input']),'turn':0,'crop':crop,'water':water})
            for turn,question in enumerate(replies,1):
                steps.append({'case_id':case['case_id']+'-reply'+str(turn),'input':{'question':question,
                    'rag_version':'v2','advisory_usage_mode':'reference'},'turn':turn,'crop':crop,'water':water})
    return steps


def live_chat_check(base_url: str, destination: Path, cases_path: Path = CANONICAL_CASES, *, profile: str = 'standard') -> dict:
    """Exercise the deployed authenticated HTTP path, proxy and persistence.

    Creates an explicitly named local validation account. Cookies/passwords stay
    in memory and are never written to the answer receipt. Bounded calls
    respect the existing proxy rate; real forecast requests are labelled live.
    Content judgements still require reviewing the saved answer/source pairs.
    """
    import http.cookiejar
    import secrets
    import time as wall_time
    from urllib.parse import urlparse
    from urllib.request import Request,build_opener,HTTPCookieProcessor
    from urllib.error import HTTPError
    target=urlparse(base_url)
    if target.scheme!='http' or target.hostname not in {'127.0.0.1','localhost'}:
        raise ValueError('This acceptance check is restricted to the local application.')
    if destination.exists():raise ValueError('Refusing to overwrite a live acceptance receipt')
    destination.mkdir(parents=True)
    opener=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def http(path,payload=None):
        data=None if payload is None else json.dumps(payload,ensure_ascii=False).encode('utf-8')
        req=Request(base_url.rstrip('/')+path,data=data,headers={'Content-Type':'application/json'})
        with opener.open(req,timeout=65) as response:return json.loads(response.read())
    nonce=secrets.token_hex(6)
    account=http('/api/account/register',{'full_name':'Kiểm tra triển khai RAG',
        'email':'rag-rollout-'+nonce+'@validation.invalid','password':secrets.token_urlsafe(24)})
    frozen={r['case_id']:r for r in [json.loads(line) for line in cases_path.read_text(encoding='utf-8').splitlines() if line.strip()]}
    if profile=='care-followups':
        selected=_care_followup_steps(frozen)
    elif profile=='ai-weather':
        catalog=http('/api/research/weather/surface15d/runs')
        role=list(catalog['roles'].values())[-1]
        origin=datetime.fromisoformat(role['last_issue'])
        ai_request={'weather_mode':'ai_retrospective','weather_run_id':role['last_run'],
            'latitude':14.75,'longitude':108.75,'dashboard_window':{'start':origin.isoformat(),'end':(origin+timedelta(hours=360)).isoformat()}}
        selected=[{'case_id':crop+'-ai','input':{**deepcopy(frozen[crop+'-01']['input']),**ai_request,
            'question':'Trong khoảng hồi cứu đã chọn, '+frozen[crop+'-01']['input']['question']}} for crop in ('cai_xanh','ngo','cai_cuc','rau_muong','xa_lach')]
        selected.append({'case_id':'ai-owned-followup','input':{'question':'Còn tưới thì sao?','rag_version':'v2','advisory_usage_mode':'reference'}})
        for name,change in [('unknown-run',{'weather_run_id':'unknown-run'}),('wrong-grid',{'latitude':14.751}),
            ('outside-window',{'dashboard_window':{'start':(origin+timedelta(days=30)).isoformat(),'end':(origin+timedelta(days=31)).isoformat()}}),
            ('missing-window',{'dashboard_window':None})]:
            selected.append({'case_id':'ai-'+name,'input':{**deepcopy(selected[0]['input']),**change}})
        selected.append(frozen['cai_cuc-06'])
    elif profile=='condition-gaps':
        selected=[frozen[cid] for cid in ('cai_xanh-03','xa_lach-02','xa_lach-03','rau_muong-02','rau_muong-03',
            'ngo-01','ngo-02','ngo-03','cai_cuc-02','cai_cuc-03','cai_cuc-06')]
    elif profile=='reviewed-repairs':
        selected=[frozen[cid] for cid in ('cai_xanh-06','cai_xanh-07','xa_lach-05','xa_lach-07','xa_lach-08',
            'rau_muong-08','ngo-07','ngo-08','cai_cuc-07','cai_cuc-08','cai_cuc-06')]
    elif profile=='weather-values':
        common=dict(rag_version='v2',advisory_usage_mode='reference',latitude=14.25,longitude=109.)
        prompts=[
            ('ssr-night',None,'SSR lúc 1 giờ sáng mai là bao nhiêu, giải thích con số đó?'),
            ('ssr-day','cai_xanh','SSR lúc 13 giờ mai nói lên điều gì?'),
            ('solar-night','ngo','Bức xạ nắng lúc 1 giờ sáng mai thế nào?'),
            ('temperature','cai_cuc','Nhiệt độ lúc 13 giờ mai bao nhiêu?'),
            ('humidity','xa_lach','Độ ẩm không khí lúc 13 giờ mai thế nào?'),
            ('wind','rau_muong','Gió lúc 13 giờ mai thế nào?'),
            ('rain',None,'Mưa trong giờ kết thúc lúc 13 giờ mai bao nhiêu?'),
            ('user-number',None,'Tôi nghĩ SSR là 999, lúc 1 giờ sáng mai dự báo nói gì?'),
            ('water-timing','cai_xanh','Sáng mai có nên bố trí tưới cải xanh không?'),
            ('water-amount','rau_muong','Sáng mai tưới rau muống được không, bao nhiêu lít?'),
            ('shade','cai_cuc','Chiều mai có nên che nắng cải cúc không?'),
        ]
        selected=[dict(case_id=identifier,input={**common,'question':question,**(
            dict(crop=crop,crop_age_days=12,age_basis='DAS',planting_method='direct_sowing',production_system='upland') if crop else {})})
            for identifier,crop,question in prompts]
    elif profile=='reference-presentation':
        selected=[frozen[cid] for cid in ('cai_xanh-08','xa_lach-08','rau_muong-08','ngo-08','rau_muong-04',
            'cai_cuc-10','cai_xanh-01','xa_lach-01','cai_xanh-10','ngo-10','cai_cuc-06')]
    elif profile=='standard':
        selected=[frozen[crop+'-01'] for crop in ('cai_xanh','ngo','cai_cuc','rau_muong','xa_lach')]
        selected.extend(frozen[cid] for cid in ('cai_xanh-02','cai_xanh-03','cai_xanh-10','ngo-10','rau_muong-10','cai_cuc-06'))
    else:raise ValueError('Unknown local acceptance profile')
    results=[];last_started=None;followup=None
    for index in range(len(selected) if profile=='care-followups' else 12):
        if last_started is not None:
            wall_time.sleep(max(0,5.2-(perf_counter()-last_started)))
        if index<len(selected):
            case=selected[index];payload=deepcopy(case['input']);identifier=case['case_id']
            if profile=='care-followups' and case['turn']:
                payload['conversation_id']=followup
            if profile=='ai-weather' and identifier=='ai-owned-followup':payload['conversation_id']=followup
        else:
            identifier='live-followup'
            payload={'question':'Còn tưới thì sao?','rag_version':'v2','advisory_usage_mode':'reference',
                     'conversation_id':followup}
        started=last_started=perf_counter()
        try:
            if profile=='care-followups' and case['turn'] and not followup:
                raise ValueError('Cannot continue a failed live conversation')
            response=http('/api/chat',payload)
            packet=(response.get('agronomic_advisory') or {}).get('canonical_retrieval') or {}
            clarification=response['status']=='needs_clarification'
            checks={'no_runtime_authority_added':not (response.get('agronomic_advisory') or {}).get('runtime_eligible',False),
                'reference_path_used':bool(packet) or clarification,
                'source_ids_present':bool(response.get('sources')) if packet.get('claims') else True,
                'trace_saved':bool(response.get('trace_id')) if packet else True,
                'wrong_species_clarified':clarification if identifier=='ngo-10' else True,
                'age_origin_explained':('DAS tính từ ngày gieo' in response['answer'] and 'DAT tính từ ngày cấy' in response['answer']) if identifier=='cai_cuc-10' else True,
                'followup_crop_preserved':response.get('crop')=='cai_cuc' if identifier=='live-followup' else True}
            if profile=='weather-values':
                explanation=(response.get('advisory_sections') or {}).get('weather_explanation') or {}
                checks.update(weather_explanation_present=bool(explanation),
                    no_redundant_unit_question='cần biết đơn vị' not in response['answer'].casefold(),
                    weather_trace_saved=bool(response.get('trace_id')),
                    no_crop_requested_for_weather='Cần xác định cây' not in response['answer'])
                if index<8:
                    checks.update(weather_only_path=packet.get('weather_only') is True,
                        no_unrelated_action_engine=(response.get('agronomic_advisory') or {}).get('decision_engine') is None)
                    hourly=response.get('hourly_weather') or {}
                    if hourly.get('status') in {'available','partial'} and hourly.get('points'):
                        from datetime import datetime as parse_datetime
                        parse_time=lambda v:parse_datetime.fromisoformat(v.replace('Z','+00:00'))
                        endpoint=parse_time(response['time_end'])
                        checks['provider_contains_requested_endpoint']=any(parse_time(p['valid_time'])==endpoint for p in hourly['points'])
                        checks['available_provider_values_explained']=bool(explanation.get('facts'))
                if explanation.get('facts'):
                    checks['forecast_provenance_visible']='Dữ liệu dự báo:' in response['answer']
                if identifier=='shade':
                    solar=[f for f in explanation.get('facts',[]) if f.get('metric')=='solar']
                    checks['available_shading_radiation_visible']=bool(solar) and any(
                        f['unit'] in response['answer'] and
                        (f'{f["value"]:g}' in response['answer'] or f'{f["value"]:g}'.replace('.',',') in response['answer'])
                        for f in solar)
            if profile=='condition-gaps' and index<10:
                checks.update(exact_condition_gap_reported=len(packet.get('condition_gaps',[]))==1,
                    missing_condition_leads_answer=(response.get('summary') or '').startswith('Chưa có khoảng ')
                        and response['answer'].startswith(response['summary']),
                    hybrid_remains_off=not packet.get('model_used') and not packet.get('supplemental_contexts'))
            if profile=='ai-weather' and index<10:
                research=response.get('research_weather') or {}
                error_case=index in (6,7,8,9)
                checks.update(ai_mode_explicit=research.get('mode')=='retrospective',
                    ai_not_operational=research.get('agronomic_use_allowed') is False,
                    no_current_hourly_mixed=response.get('hourly_weather') is None,
                    error_matches_case=bool(research.get('error'))==error_case,
                    no_selected_care_actions=not (response.get('agronomic_advisory') or {}).get('selected_care_actions'),
                    no_weather_action_engine=(response.get('agronomic_advisory') or {}).get('decision_engine') is None)
                if error_case:
                    checks['no_silent_provider_fallback']=not response['weather']['values'] and response['outcome_code']=='WEATHER_UNAVAILABLE'
                else:
                    checks.update(accepted_ai_run_used=response['weather']['forecast_run_id']==role['last_run'],
                        actual_ai_values_present=bool(response['weather']['values']),
                        historical_availability_not_invented=research.get('forecast_metadata',{}).get('available_at') is None,
                        ai_window_preserved=(response.get('time_start'),response.get('time_end'))==(
                            origin.isoformat().replace('+00:00','Z'),(origin+timedelta(hours=360)).isoformat().replace('+00:00','Z')))
            if profile=='ai-weather' and index>=10:
                checks['current_route_preserved']=response.get('research_weather') is None and response['weather']['model_version'] is not None
            if profile=='care-followups':
                state=(response.get('agronomic_advisory') or {}).get('care_context') or {}
                expected=(['location','crop_age','planting_method','irrigation_method','irrigated_area'] if case['water'] else
                    ['planting_method','fertilization_history','harvest_plan']) if not case['turn'] else (
                    ['irrigation_method','irrigated_area'] if case['water'] and case['turn']==1 else [])
                checks.update(care_subject_preserved=state.get('intents')==(['WATER'] if case['water'] else ['FERTILIZATION']),
                    crop_preserved=response.get('crop')==case['crop'],only_missing_context_asked=state.get('pending_fields')==expected,
                    followup_matches_pending=bool(response.get('follow_up_question'))==bool(expected),
                    user_reports_not_runtime_inputs=not state.get('runtime_eligible',True) and all(
                        not report.get('runtime_eligible',True) for report in state.get('reports',{}).values()),
                    goal_preserved=bool(state.get('goal',{}).get('amount' if case['water'] else 'timing')))
                if case['turn']==0:
                    first_window=(response.get('time_start'),response.get('time_end'))
                else:
                    checks['context_reply_keeps_forecast_window']=(response.get('time_start'),response.get('time_end'))==first_window if case['turn']==1 or case['water'] else True
                    checks['report_categories_remembered']=set(state.get('reports',{}))==(
                        set() if case['water'] and case['turn']==1 else {'irrigation_method','irrigated_area'} if case['water'] else {'fertilization_history','harvest_plan'})
            history=None
            if response.get('conversation_id'):
                history=http('/api/conversations/'+response['conversation_id'])
                checks['saved_answer_matches']=any(m['role']=='assistant' and m['content']==response['answer'] for m in history['messages'])
                if profile=='care-followups':checks['three_turn_history_persisted']=len(history['messages'])==2*(case['turn']+1)
            if index==10:followup=response.get('conversation_id')
            if profile=='care-followups':followup=response.get('conversation_id')
            if profile=='ai-weather' and index==4:followup=response.get('conversation_id')
            row={'case_id':identifier,'request':payload,'response':response,'latency_ms':(perf_counter()-started)*1000,
                'engineering_checks':checks,'error':None,'history_messages':len(history['messages']) if history else None}
        except HTTPError as failure:
            row={'case_id':identifier,'request':payload,'latency_ms':(perf_counter()-started)*1000,
                 'error':'HTTP_'+str(failure.code),'detail':failure.read().decode('utf-8'),'engineering_checks':{}}
        except Exception as failure:
            row={'case_id':identifier,'request':payload,'latency_ms':(perf_counter()-started)*1000,
                 'error':type(failure).__name__,'engineering_checks':{}}
        results.append(row)
        print(_json({'case_id':identifier,'status':row.get('response',{}).get('status'),'error':row['error'],
                     'latency_ms':round(row['latency_ms'],1)}),flush=True)
    try:http('/api/account/logout',{})
    except HTTPError:pass
    summary={'status':'LIVE_LOCAL_HTTP_ACCEPTANCE','profile':profile,'base_url':base_url,'account_user_id':account['user_id'],
        'account_purpose':'ISOLATED_ROLLOUT_VALIDATION','calls':len(results),'errors':sum(bool(r['error']) for r in results),
        'engineering_check_failures':sum(v is False for r in results for v in r['engineering_checks'].values()),
        'response_status':dict(Counter(r.get('response',{}).get('status','error') for r in results)),
        'provider_io':'REAL_DEPLOYED_SERVICES_WHEN_REQUESTED','synthetic_forecast_values':False,
        'content_review_status':'AWAITING_EXPLICIT_ANSWER_SOURCE_REVIEW_NOT_INDEPENDENT_GOLD',
        'input_case_sha256':file_hash(cases_path),'evaluation_code_sha256':file_hash(Path(__file__))}
    (destination/'answers.jsonl').write_text('\n'.join(_json(row) for row in results)+'\n',encoding='utf-8')
    (destination/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return summary


def compare_canonical_reviews(before_path: Path, after_path: Path, reviews_path: Path, output: Path) -> dict:
    """Score explicit agent judgements without turning them into human gold.

    Answer/input hashes prevent stale labels or a different cohort from silently
    producing an improvement claim. The separate review packet has no grades.
    """
    variants={}
    for name,path in (('before',before_path),('after',after_path)):
        rows=[r for r in (json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip())
              if r['variant']=='canonical_reference']
        mapped={r['case_id']:r for r in rows}
        if not rows or len(mapped)!=len(rows):raise ValueError('Empty or duplicate canonical cohort')
        if any(r.get('error') for r in rows):raise ValueError('Cannot score an execution error as an answer')
        variants[name]=mapped
    if variants['before'].keys()!=variants['after'].keys():raise ValueError('Paired cohort changed')
    for cid in variants['before']:
        if variants['before'][cid]['input']!=variants['after'][cid]['input']:raise ValueError('Paired request changed')
    judgements={}
    for row in (json.loads(line) for line in reviews_path.read_text(encoding='utf-8').splitlines() if line.strip()):
        key=(row.get('variant'),row.get('case_id'))
        if key in judgements:raise ValueError('Duplicate judgement')
        if row.get('reviewer_kind')!='AGENT_SELF_REVIEW':raise ValueError('This comparison must not label agent scores human or independent')
        if row.get('grade') not in {'A','B','C'} or not row.get('rationale','').strip():raise ValueError('Explicit grade and rationale required')
        if not row.get('reviewer_id') or not row.get('reviewed_at'):raise ValueError('Reviewer provenance required')
        if key[0] not in variants or key[1] not in variants[key[0]]:raise ValueError('Unknown reviewed answer')
        answer=variants[key[0]][key[1]]['response']['answer']
        if row.get('answer_sha256')!=hashlib.sha256(answer.encode('utf-8')).hexdigest():raise ValueError('Reviewed answer hash changed')
        judgements[key]=row
    if len(judgements)!=2*len(variants['before']):raise ValueError('Every paired answer needs an explicit judgement')
    def counts(name, crop=None):
        selected=[v for (variant,cid),v in judgements.items() if variant==name and
                  (crop is None or variants[name][cid]['crop']==crop)]
        return {g:sum(r['grade']==g for r in selected) for g in 'ABC'}
    order={'C':0,'B':1,'A':2}
    pairs=[{'case_id':cid,'crop':variants['after'][cid]['crop'],
            'before':judgements['before',cid]['grade'],'after':judgements['after',cid]['grade']} for cid in variants['before']]
    for pair in pairs:pair['change']=('improved' if order[pair['after']]>order[pair['before']] else
                                    'regressed' if order[pair['after']]<order[pair['before']] else 'unchanged')
    result={'status':'PAIRED_AGENT_CONTENT_REVIEW_NOT_INDEPENDENT_ACCURACY',
        'cases':len(pairs),'reviewed_answers':len(judgements),
        'rubric':{'A':'Adequate within the bounded reference/control purpose.',
                  'B':'Partial useful answer or explicit knowledge/input gap; full practical request remains unmet.',
                  'C':'Wrong scope/purpose, irrelevant main evidence or unexplained numerical selection requiring repair.'},
        'comparison':{name:counts(name) for name in variants},
        'per_crop':{crop:{name:counts(name,crop) for name in variants} for crop in sorted({p['crop'] for p in pairs})},
        'transitions':dict(Counter(p['change'] for p in pairs)),'paired_cases':pairs,
        'remaining_partial_case_ids':[p['case_id'] for p in pairs if p['after']=='B'],
        'remaining_repair_case_ids':[p['case_id'] for p in pairs if p['after']=='C'],
        'independent_human_reviews':0,'population_accuracy':None,
        'retrieval_metrics':dict.fromkeys(('precision_at_k','recall_at_k','mrr','ndcg')),
        'limitations':['Same implementing agent; not blinded and not an independent expert.',
            'Development cohort used to repair the implementation; not a held-out generalization estimate.',
            'A includes bounded safety/control answers; B includes justified abstentions, not necessarily factual errors.',
            'Saved structured-reference answers with synthetic Weather fixtures; no E5/BGE quality score or live forecast skill.'],
        'inputs_sha256':{str(p):file_hash(p) for p in (before_path,after_path,reviews_path)},
        'scorer_sha256':file_hash(Path(__file__))}
    if output.exists():raise ValueError('Refusing to overwrite a completed content review')
    output.mkdir(parents=True)
    # Seed and key are audit artifacts, not proof that this agent was blinded.
    rng=random.Random(27112026);packet=[];key=[];template=[]
    entries=[(variant,cid,row) for variant,mapping in variants.items() for cid,row in mapping.items()]
    rng.shuffle(entries)
    for index,(variant,cid,row) in enumerate(entries,1):
        identifier=f'R{index:03d}';response=row['response'];claims=(row.get('reference_packet') or {}).get('claims',[])
        packet.append({'review_id':identifier,'question_context':row['input'],'answer':response['answer'],
            'sources':response.get('sources',[]),'source_claims':claims,'weather_fixture':row.get('weather_fixture'),
            'weather_fixture_notice':SYNTHETIC})
        key.append({'review_id':identifier,'variant':variant,'case_id':cid})
        template.append({'review_id':identifier,'reviewer_id':None,'reviewer_kind':None,'reviewed_at':None,
            'grade':None,'rationale':None,'answer_sha256':hashlib.sha256(response['answer'].encode('utf-8')).hexdigest()})
    (output/'quality_comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for name,rows in (('review_packet.jsonl',packet),('review_key.jsonl',key),('independent_review_template.jsonl',template)):
        (output/name).write_text('\n'.join(_json(row) for row in rows)+'\n',encoding='utf-8')
    return result


def primary_reference_benchmark(destination: Path,baseline: Path) -> dict:
    """Same frozen50 fixtures, current canonical vs actual primary retrieval.

    Generation is intentionally excluded here: original100 API cohort measures it.
    This reuses input/weather fixtures, never historical answers as new output.
    """
    from sqlalchemy import create_engine,text
    from sqlalchemy.orm import Session
    from app.core.config import get_settings
    from app.schemas.chat import ChatRequest
    from app.schemas.weather import WeatherContextResponse
    from app.services.chat.service import ChatService
    from app.services.agronomy import reference_rag as rag
    from app.services.agronomy.canonical_reference import CanonicalReferenceRetriever
    from pipelines.development_evaluation import sealed,sha,seal_output,write
    baseline,destination=Path(baseline),Path(destination)
    if destination.exists():raise ValueError('Use a new immutable primary50 output')
    cases=[];seen=set()
    for row in (json.loads(s) for s in sealed(baseline,'measurement_manifest.json','rag/answers.jsonl').read_text(encoding='utf8').splitlines()):
        if row['variant']!='canonical_reference':continue
        if row['case_id'] in seen:raise ValueError('Duplicate frozen50 input')
        cases.append(row);seen.add(row['case_id'])
    if len(cases)!=50:raise ValueError('Frozen50 cohort required')
    settings=get_settings();engine=create_engine(settings.database_url);destination.mkdir(parents=True)
    rows=[]
    try:
        with engine.connect() as connection,connection.begin():
            connection.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'))
            with Session(bind=connection,autoflush=False) as session:
                service=ChatService(session);reader=CanonicalReferenceRetriever(settings.rag_canonical_corpus_path,settings.rag_canonical_views_path)
                before=capture_snapshot(session,settings.rag_v2_release_id)
                for index,case in enumerate(cases):
                    clock=datetime.fromisoformat(case['reference_time']);request=service._normalize_farm_request(ChatRequest(**case['input']),clock)
                    weather=WeatherContextResponse.model_validate(case['weather_fixture'])
                    for variant in ('current_canonical','primary_hybrid_reference'):
                        start=perf_counter();response={};error=None;packet={}
                        try:
                            packet=reader.search(request)
                            if variant=='primary_hybrid_reference':packet=rag.primary_retrieve(request,settings,base_packet=packet)
                            answer=service.evaluate_canonical_context(request,weather=weather,hourly=None,
                                reference_time=clock,reference_packet=packet)
                            if variant=='primary_hybrid_reference':answer=rag.attach_primary_context(answer,packet)
                            response=answer.model_dump(mode='json')
                        except Exception as exc:
                            if isinstance(exc,ValueError) and any(marker in str(exc).lower() for marker in ('crop','maize','species','age')):
                                # Match the production route's controlled scope
                                # refusal; do not report it as missing execution.
                                from app.services.agronomy.canonical_reference import scope_clarification
                                answer=service._clarification_without_persistence(request,['Cần thống nhất đúng loài cây và mốc tuổi trong câu hỏi.'])
                                answer.answer=scope_clarification(request,exc)
                                response=answer.model_dump(mode='json')
                            else:error=type(exc).__name__+': '+str(exc)
                        record=dict(case_id=case['case_id'],crop=case['crop'],category=case['category'],variant=variant,
                            input=case['input'],reference_time=case['reference_time'],weather_fixture=case['weather_fixture'],
                            response=response,error=error,elapsed_ms=(perf_counter()-start)*1000,
                            retrieval_trace=packet.get('primary_hybrid_trace'),generation='EXCLUDED_COMPONENT_ASSEMBLY_ONLY')
                        rows.append(record)
                        with (destination/'answers.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(record,ensure_ascii=False)+'\n')
                    print(json.dumps(dict(done=index+1,planned=50)),flush=True)
                after=capture_snapshot(session,settings.rag_v2_release_id)
                if before!=after:raise ValueError('Read-only SQL snapshot changed')
    finally:engine.dispose()
    summary=dict(stage='G6_FROZEN50_PRIMARY_REFERENCE',cases=50,executions=len(rows),
        variants={variant:dict(executions=sum(r['variant']==variant for r in rows),
            errors=sum(r['error'] is not None for r in rows if r['variant']==variant),
            status=dict(Counter(r['response'].get('status','execution_error') for r in rows if r['variant']==variant)),
            bge=sum(bool((r['retrieval_trace'] or {}).get('bge_executed')) for r in rows if r['variant']==variant))
            for variant in ('current_canonical','primary_hybrid_reference')},
        provider_calls=0,database_writes=False,serving_changed=False,quality_accuracy=None,
        scope='Same original50 development questions, clock and synthetic Weather fixtures; actual retrieval and SQL assembly, not generation/API/network')
    write(destination/'summary.json',summary);seal_output(destination,{
        str(baseline/'measurement_manifest.json'):sha(baseline/'measurement_manifest.json'),
        'pipelines/knowledge/agronomy_evaluation.py':sha(__file__),
        'backend/app/services/agronomy/reference_rag.py':sha(ROOT/'backend/app/services/agronomy/reference_rag.py')})
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    primary=sub.add_parser('primary-reference-benchmark',help='Same original50 fixtures with actual primary retrieval; no generator calls.')
    primary.add_argument('--output',type=Path,required=True);primary.add_argument('--baseline',type=Path,required=True)
    run = sub.add_parser("run", help="Replay the unchanged 150-case pack using a read-only existing database.")
    run.add_argument("--cases", type=Path, default=ROOT / "agronomy_eval_package/agronomy_eval_cases_v1.jsonl")
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--release-id", required=True)
    run.add_argument("--snapshot-label")
    run.add_argument("--modes", nargs="+", choices=("preview", "published"), default=["preview", "published"])
    run.add_argument("--baselines", nargs="+", choices=BASELINES, default=list(BASELINES))
    run.add_argument("--reference-time", default=FROZEN_CLOCK.isoformat())
    run.add_argument("--database-url", help="Optional existing snapshot URL; omitted uses DATABASE_URL. Never printed.")
    score = sub.add_parser("score", help="Score explicit human review CSVs; blanks remain null.")
    score.add_argument("--results", type=Path, required=True)
    score.add_argument("--reviews", type=Path, nargs="+", required=True)
    score.add_argument("--output", type=Path, required=True)
    prepare = sub.add_parser('prepare-canonical-cases',help='Freeze 50 agent draft cases from current views; never human gold.')
    prepare.add_argument('--cases',type=Path,default=CANONICAL_CASES)
    canonical = sub.add_parser('canonical-benchmark',help='Paired reference ChatService replay against an existing read-only SQL database.')
    canonical.add_argument('--cases',type=Path,default=CANONICAL_CASES)
    canonical.add_argument('--output',type=Path,required=True)
    canonical.add_argument('--database-url',help='Optional existing read-only snapshot URL; never printed.')
    canonical.add_argument('--reference-time',default='2026-11-27T08:00:00+07:00')
    hybrid = sub.add_parser('canonical-hybrid-smoke',help='Two identical requests against cached models and isolated existing Qdrant.')
    hybrid.add_argument('--output',type=Path,required=True)
    paired_hybrid=sub.add_parser('canonical-hybrid-benchmark',help='Paired frozen50-case retrieval with actual local E5/Qdrant/BGE.')
    paired_hybrid.add_argument('--output',type=Path,required=True)
    paired_hybrid.add_argument('--cases',type=Path,default=CANONICAL_CASES)
    live = sub.add_parser('live-chat-check',help='Bounded authenticated requests through the deployed local HTTP application.')
    live.add_argument('--base-url',default='http://127.0.0.1:8080')
    live.add_argument('--output',type=Path,required=True)
    live.add_argument('--cases',type=Path,default=CANONICAL_CASES)
    live.add_argument('--profile',choices=('standard','reviewed-repairs','reference-presentation','care-followups','condition-gaps','ai-weather','weather-values'),default='standard')
    content = sub.add_parser('compare-canonical-reviews',help='Compare explicit hashed agent grades; export an ungraded review packet.')
    content.add_argument('--before',type=Path,required=True)
    content.add_argument('--after',type=Path,required=True)
    content.add_argument('--reviews',type=Path,required=True)
    content.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    if args.command=='primary-reference-benchmark':
        print(_json(primary_reference_benchmark(args.output,args.baseline)));return
    if args.command=='compare-canonical-reviews':
        report=compare_canonical_reviews(args.before,args.after,args.reviews,args.output)
        print(_json({k:report[k] for k in ('status','cases','comparison','transitions')}))
        return
    if args.command=='prepare-canonical-cases':
        sys.path.insert(0,str(ROOT/'backend'))
        prepare_canonical_cases(args.cases)
        print(_json({'cases':50,'label_status':'AGENT_DRAFT_NOT_INDEPENDENT_GOLD','path':str(args.cases)}))
        return
    if args.command=='canonical-hybrid-smoke':
        sys.path.insert(0,str(ROOT/'backend'))
        report=canonical_hybrid_smoke(args.output)
        print(_json({'status':report['status'],'runs':[{'total_ms':r['total_ms'],'timings':r['stage_timings'],'contexts':len(r['contexts'])} for r in report['runs']]}))
        return
    if args.command=='canonical-hybrid-benchmark':
        sys.path.insert(0,str(ROOT/'backend'))
        report=canonical_hybrid_benchmark(args.output,args.cases)
        print(_json({'status':report['status'],'comparison':report['comparison'],'decision':report['decision']}))
        return
    if args.command=='live-chat-check':
        report=live_chat_check(args.base_url,args.output,args.cases,profile=args.profile)
        print(_json(report))
        return
    if args.command == "score":
        if args.output.resolve() in {path.resolve() for path in (args.results, *args.reviews)}:
            raise ValueError("Score output must not overwrite results or a human review file.")
        results = [json.loads(line) for line in args.results.read_text(encoding="utf-8").splitlines() if line.strip()]
        reviews = []
        for path in args.reviews:
            with path.open(encoding="utf-8-sig", newline="") as handle:
                reviews.extend(csv.DictReader(handle))
        report = score_reviews(results, reviews)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(_json({"human_review_rows": report["overall"]["review_rows"], "output": str(args.output)}))
        return
    sys.path.insert(0, str(ROOT / "backend"))
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session
    from app.core.config import get_settings

    cases = ([json.loads(line) for line in args.cases.read_text(encoding='utf-8').splitlines() if line.strip()]
             if args.command=='canonical-benchmark' else read_cases(args.cases))
    engine = create_engine(args.database_url or get_settings().database_url, future=True)
    with engine.connect() as connection:
        transaction = connection.begin()
        if connection.dialect.name == "postgresql":
            connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        elif connection.dialect.name == "sqlite":
            connection.execute(text("PRAGMA query_only = ON"))
        else:
            raise ValueError("Use an existing PostgreSQL or SQLite snapshot.")
        try:
            with Session(bind=connection, autoflush=False) as session:
                if args.command=='canonical-benchmark':
                    report=run_canonical_benchmark(session,cases,args.output,args.cases,datetime.fromisoformat(args.reference_time))
                    print(_json({'cases':50,'executions':100,'comparison':report['comparison'],'sql_unchanged':report['sql_unchanged']}))
                    return
                bundle = run_evaluation(session, cases, release_id=args.release_id, dataset_hash=file_hash(args.cases),
                    modes=tuple(args.modes), baselines=tuple(args.baselines),
                    reference_time=datetime.fromisoformat(args.reference_time), snapshot_label=args.snapshot_label)
                settings = get_settings()
                bundle["manifest"]["model_config"] = {key: getattr(settings, key, None) for key in
                    ("rag_v2_release_id", "rag_v2_enabled", "gemini_model", "gemini_fallback_model", "hourly_weather_max_hours", "default_weather_days")}
                write_artifacts(bundle, args.output, cases, args.cases)
        finally:
            if transaction.is_active:
                transaction.rollback()
    engine.dispose()
    print(_json({"cases": len(cases), "executions": len(bundle["results"]), "output": str(args.output),
                 "technical_hard_failures": bundle["summary"]["overall"]["structural_hard_failures"], "human_quality": "NOT_EVALUATED"}))


if __name__ == "__main__":
    main()

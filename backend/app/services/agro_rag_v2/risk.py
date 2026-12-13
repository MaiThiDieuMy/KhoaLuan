"""Evidence-bound age and weather-risk helpers for Agro-RAG V2.

No agronomic threshold lives in code.  A comparison is evaluated only when an
approved fact carries the numeric condition, citation IDs and locator supplied
by a reviewer for one release/crop/production-system scope.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from app.services.agro_rag_v2.retrieval import resolve_fact_scope


@dataclass(frozen=True)
class FactScope:
    fact_id: str
    evidence_id: str
    crop_id: str
    production_system: str
    release_id: str
    age_basis: str | None
    age_min_days: int | None
    age_max_days: int | None
    review_status: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class WeatherRiskMatch:
    fact_id: str
    evidence_id: str
    weather_kind: str
    observed_value: float
    operator: str
    comparison_value: float
    citation_locator: dict[str, Any]


@dataclass(frozen=True)
class ReferenceComparison:
    """A source-backed general reference comparison, never a stress verdict."""

    fact_id: str
    evidence_id: str
    weather_kind: str
    observed_value: float
    reference_min: float
    reference_max: float
    unit: str
    relation: str
    citation_locator: dict[str, Any]
    disclaimer: str = "General crop reference only; not an age-specific stress threshold."


def age_compatible(fact: FactScope, *, age_basis: str, age_days: int) -> bool:
    """Use only source-supplied age bounds; general facts are never thresholds."""
    try:
        scope = resolve_fact_scope(
            fact.payload,
            age_basis=fact.age_basis,
            age_min_days=fact.age_min_days,
            age_max_days=fact.age_max_days,
            stage_code=str(fact.payload.get("stage_code") or "") or None,
        )
    except ValueError:
        return False
    if scope != "AGE_SPECIFIC":
        return False
    if fact.age_basis is None or fact.age_basis.upper() != age_basis.upper():
        return False
    if fact.age_min_days is None or fact.age_max_days is None:
        return False
    return fact.age_min_days <= age_days <= fact.age_max_days


def eligible_facts(
    facts: Iterable[FactScope],
    *,
    crop_id: str,
    production_system: str,
    release_id: str,
    age_basis: str,
    age_days: int,
) -> list[FactScope]:
    return [
        fact
        for fact in facts
        if fact.review_status in {"APPROVED", "PUBLISHED"}
        and fact.crop_id == crop_id
        and fact.production_system == production_system
        and fact.release_id == release_id
        and age_compatible(fact, age_basis=age_basis, age_days=age_days)
    ]


def evidence_backed_risks(
    facts: Iterable[FactScope], weather_values: Iterable[dict[str, Any]]
) -> list[WeatherRiskMatch]:
    """Evaluate only explicit, cited comparisons stored in approved facts.

    Each usable ``fact.payload`` must have ``weather_condition`` containing
    ``kind``, ``operator`` and numeric ``value``, plus a non-empty
    ``citation_locator``. Facts that omit any piece are ignored rather than
    inferred from a forecast.
    """
    by_kind = {
        str(item.get("kind")): item
        for item in weather_values
        if item.get("kind") and isinstance(item.get("value"), (int, float))
    }
    matches: list[WeatherRiskMatch] = []
    for fact in facts:
        condition = fact.payload.get("weather_condition") if isinstance(fact.payload, dict) else None
        locator = fact.payload.get("citation_locator") if isinstance(fact.payload, dict) else None
        if not isinstance(condition, dict) or not isinstance(locator, dict) or not locator:
            continue
        kind = str(condition.get("kind") or "")
        operator = str(condition.get("operator") or "")
        expected = condition.get("value")
        observed = by_kind.get(kind, {}).get("value")
        if not isinstance(expected, (int, float)) or not isinstance(observed, (int, float)):
            continue
        if _compare(float(observed), operator, float(expected)):
            matches.append(
                WeatherRiskMatch(
                    fact_id=fact.fact_id,
                    evidence_id=fact.evidence_id,
                    weather_kind=kind,
                    observed_value=float(observed),
                    operator=operator,
                    comparison_value=float(expected),
                    citation_locator=locator,
                )
            )
    return matches


def evaluate_weather_modifiers(
    facts: Iterable[FactScope], weather_values: Iterable[dict[str, Any]]
) -> list[WeatherRiskMatch]:
    """Backward-compatible name for evidence-backed, age-specific risks."""
    return evidence_backed_risks(facts, weather_values)


def reference_comparisons(
    facts: Iterable[FactScope], weather_values: Iterable[dict[str, Any]]
) -> list[ReferenceComparison]:
    """Compare forecast values with cited CROP_GENERAL reference ranges.

    This function intentionally returns a neutral relation (below/within/above
    the reported reference) instead of a risk level.  It cannot turn a general
    range into a stress band, infer soil moisture from rain/RH, or supply an
    age/stage claim.  Only reviewed facts with an exact source locator and a
    range in matching units are eligible.
    """
    by_kind = {
        str(item.get("kind")): item
        for item in weather_values
        if item.get("kind") and isinstance(item.get("value"), (int, float))
    }
    results: list[ReferenceComparison] = []
    for fact in facts:
        if fact.review_status not in {"APPROVED", "PUBLISHED"}:
            continue
        try:
            scope = resolve_fact_scope(
                fact.payload,
                age_basis=fact.age_basis,
                age_min_days=fact.age_min_days,
                age_max_days=fact.age_max_days,
                stage_code=str(fact.payload.get("stage_code") or "") or None,
            )
        except (AttributeError, ValueError):
            continue
        if scope != "CROP_GENERAL":
            continue
        locator = fact.payload.get("citation_locator") if isinstance(fact.payload, dict) else None
        dimensions = fact.payload.get("weather_dimensions") if isinstance(fact.payload, dict) else None
        measurements = fact.payload.get("measurements") if isinstance(fact.payload, dict) else None
        if not isinstance(locator, dict) or not locator or not isinstance(dimensions, list) or not isinstance(measurements, list):
            continue
        for kind in dimensions:
            forecast = by_kind.get(str(kind))
            if not isinstance(forecast, dict):
                continue
            observed = forecast.get("value")
            forecast_unit = _normalized_unit(forecast.get("unit"))
            if not isinstance(observed, (int, float)) or not forecast_unit:
                continue
            for measurement in measurements:
                if not isinstance(measurement, dict):
                    continue
                minimum = measurement.get("min")
                maximum = measurement.get("max")
                unit = _normalized_unit(measurement.get("unit"))
                if not isinstance(minimum, (int, float)) or not isinstance(maximum, (int, float)) or minimum > maximum:
                    continue
                if unit != forecast_unit or not _measurement_matches_kind(measurement, str(kind)):
                    continue
                relation = "below_reference" if observed < minimum else "above_reference" if observed > maximum else "within_reference"
                results.append(
                    ReferenceComparison(
                        fact_id=fact.fact_id,
                        evidence_id=fact.evidence_id,
                        weather_kind=str(kind),
                        observed_value=float(observed),
                        reference_min=float(minimum),
                        reference_max=float(maximum),
                        unit=str(measurement["unit"]),
                        relation=relation,
                        citation_locator=locator,
                    )
                )
    return results


def _normalized_unit(value: Any) -> str:
    normalized = str(value or "").strip().casefold().replace("°", "deg").replace(" ", "_")
    return {
        "%": "percent",
        "percentage": "percent",
        "deg_c": "degc",
        "celsius": "degc",
    }.get(normalized, normalized)


def _measurement_matches_kind(measurement: dict[str, Any], kind: str) -> bool:
    """Avoid comparing an unrelated general numeric field (for example Kc)."""
    variable = str(measurement.get("variable") or "").casefold()
    if kind == "temperature":
        return "temperature" in variable
    if kind == "humidity":
        return "humidity" in variable or "relative_humidity" in variable
    if kind == "light":
        return "light" in variable or "daylight" in variable
    return False


def _compare(observed: float, operator: str, expected: float) -> bool:
    return {
        "<": observed < expected,
        "<=": observed <= expected,
        "==": observed == expected,
        ">=": observed >= expected,
        ">": observed > expected,
    }.get(operator, False)

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


@lru_cache
def weather_contract(path: str) -> dict[str, Any]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def expected_target_units(contract: dict[str, Any]) -> dict[str, str]:
    return {
        target: str(values["canonical"])
        for target, values in contract["alignment_probe"]["unit_contract"].items()
    }


def accumulated_targets(contract: dict[str, Any]) -> set[str]:
    return set(contract["alignment_probe"]["accumulated_targets"])


def non_negative_targets(contract: dict[str, Any]) -> set[str]:
    """Return contract-declared accumulated targets with a zero lower bound.

    Accumulation alone does not imply a non-negative quantity: ``str`` is net
    thermal radiation and legitimately has a sign.  The list is explicit so
    it cannot accidentally expand to every accumulated field.
    """

    values = contract.get("physical_constraints", {}).get("non_negative_targets", [])
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise ValueError("physical_constraints.non_negative_targets must be a list of target names.")
    targets = set(values)
    invalid = targets - accumulated_targets(contract)
    if invalid:
        raise ValueError(
            "physical_constraints.non_negative_targets must be accumulated targets; "
            f"invalid={sorted(invalid)}"
        )
    return targets


def feature_keys(contract: dict[str, Any]) -> dict[tuple[str, int | None], str]:
    values: dict[tuple[str, int | None], str] = {}
    for group_name in ("surface_instantaneous", "surface_accumulated"):
        for item in contract["predictors"][group_name]["variables"]:
            values[(str(item["short_name"]), None)] = f"feature_{item['short_name']}"
    for item in contract["predictors"]["pressure_levels"]["variables"]:
        for level in item["levels_hpa"]:
            values[(str(item["short_name"]), int(level))] = f"feature_{item['short_name']}_{int(level)}hpa"
    return values

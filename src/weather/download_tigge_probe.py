"""Download the small ECMWF TIGGE availability probe defined by the contract."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import cdsapi
import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTRACT = PROJECT_ROOT / "configs" / "data_contract.yaml"


def load_contract(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as stream:
        contract = yaml.safe_load(stream)
    if not isinstance(contract, dict):
        raise ValueError(f"Invalid YAML contract: {path}")
    return contract


def _parameter_ids(contract: dict[str, Any], groups: tuple[str, ...]) -> list[str]:
    return [
        str(variable["request_param_id"])
        for group in groups
        for variable in contract["predictors"][group]["variables"]
    ]


def build_requests(contract: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Build exact-field CDS API requests using ECDS-supported MARS syntax."""
    forecast = contract["forecast"]
    probe = contract["probe"]
    grid = contract["grid"]
    north, west, south, east = contract["study_area"]["bounding_box"]

    common = {
        "class": "ti",
        "date": "/".join(probe["dates"]),
        "expver": "prod",
        "grid": f'{grid["latitude_degrees"]}/{grid["longitude_degrees"]}',
        "area": f"{north}/{west}/{south}/{east}",
        "origin": forecast["origin"],
        "step": "/".join(str(value) for value in probe["lead_time_hours"]),
        "time": forecast["run_time_utc"],
        "type": forecast["forecast_type"],
    }

    requests = {
        "surface": {
            **common,
            "levtype": "sfc",
            "param": "/".join(
                _parameter_ids(
                    contract, ("surface_instantaneous", "surface_accumulated")
                )
            ),
        },
    }
    # A single multi-level MARS request creates the parameter x level Cartesian
    # product. Group by level so the probe asks for exactly t/q/u/v@850 and
    # gh@500, with no silent or extra fields.
    pressure_by_level: dict[int, list[str]] = {}
    for variable in contract["predictors"]["pressure_levels"]["variables"]:
        for level in variable["levels_hpa"]:
            pressure_by_level.setdefault(int(level), []).append(
                str(variable["request_param_id"])
            )
    for level, parameter_ids in sorted(pressure_by_level.items()):
        requests[f"pressure_{level}hpa"] = {
            **common,
            "levtype": "pl",
            "levelist": str(level),
            "param": "/".join(parameter_ids),
        }
    return requests


def download_probe(
    contract: dict[str, Any], requests: dict[str, dict[str, str]], force: bool
) -> None:
    output_directory = PROJECT_ROOT / contract["probe"]["raw_directory"]
    output_directory.mkdir(parents=True, exist_ok=True)
    client = cdsapi.Client()
    dataset = contract["forecast"]["dataset"]
    forecast = contract["forecast"]
    origin_slug = forecast["origin_name"].lower().replace(" ", "_")
    date_stamp = "_".join(
        date.replace("-", "") for date in contract["probe"]["dates"]
    )

    for group, request in requests.items():
        target = output_directory / (
            f"tigge_{origin_slug}_{forecast['forecast_type']}_"
            f"{group}_{date_stamp}.grib2"
        )
        if target.exists() and target.stat().st_size > 0 and not force:
            print(f"SKIP: {target} already exists (use --force to replace it)")
            continue
        print(f"REQUEST {group}: {target}")
        client.retrieve(dataset, request, str(target))
        if not target.exists() or target.stat().st_size == 0:
            raise RuntimeError(f"ECDS returned no data for {group}: {target}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the exact-field requests without contacting ECDS.",
    )
    parser.add_argument(
        "--force", action="store_true", help="Replace existing probe GRIB files."
    )
    parser.add_argument(
        "--group",
        action="append",
        help=(
            "Run only a named request group (surface, pressure_500hpa, or "
            "pressure_850hpa). May be repeated."
        ),
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    contract = load_contract(args.contract.resolve())
    requests = build_requests(contract)
    if args.group:
        unknown = sorted(set(args.group) - set(requests))
        if unknown:
            raise ValueError(
                f"Unknown request group(s): {', '.join(unknown)}; "
                f"choose from {', '.join(requests)}"
            )
        requests = {name: requests[name] for name in args.group}
    if args.dry_run:
        print(
            json.dumps(
                {"dataset": contract["forecast"]["dataset"], **requests}, indent=2
            )
        )
        return 0
    download_probe(contract, requests, args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

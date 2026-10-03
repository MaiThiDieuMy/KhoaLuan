"""Inventory TIGGE probe GRIB messages and validate them against the contract."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import cfgrib
import pandas as pd
import yaml
from eccodes import codes_get, codes_grib_new_from_file, codes_release


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONTRACT = PROJECT_ROOT / "configs" / "data_contract.yaml"
METADATA_KEYS = (
    "shortName",
    "name",
    "typeOfLevel",
    "level",
    "units",
    "dataDate",
    "dataTime",
    "step",
    "stepType",
    "validityDate",
    "validityTime",
    "Ni",
    "Nj",
    "centre",
    "dataType",
)


def load_contract(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as stream:
        contract = yaml.safe_load(stream)
    if not isinstance(contract, dict):
        raise ValueError(f"Invalid YAML contract: {path}")
    return contract


def _get(message: Any, key: str) -> Any:
    try:
        return codes_get(message, key)
    except Exception:
        return None


def inspect_file(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("rb") as stream:
        while message := codes_grib_new_from_file(stream):
            try:
                record = {key: _get(message, key) for key in METADATA_KEYS}
                record["stepRange"] = _get(message, "stepRange")
                record["iDirectionIncrementInDegrees"] = _get(
                    message, "iDirectionIncrementInDegrees"
                )
                record["jDirectionIncrementInDegrees"] = _get(
                    message, "jDirectionIncrementInDegrees"
                )
                record["source_file"] = path.name
                records.append(record)
            finally:
                codes_release(message)
    return records


def validate_cfgrib(paths: Iterable[Path]) -> list[str]:
    errors: list[str] = []
    for path in paths:
        datasets = []
        try:
            datasets = cfgrib.open_datasets(path, backend_kwargs={"indexpath": ""})
            if not datasets:
                errors.append(f"{path.name}: cfgrib returned no dataset")
        except Exception as exc:
            errors.append(f"{path.name}: {type(exc).__name__}: {exc}")
        finally:
            for dataset in datasets:
                dataset.close()
    return errors


def _datetime(date_value: Any, time_value: Any) -> datetime:
    date_text = str(int(date_value))
    time_text = str(int(time_value)).zfill(4)
    return datetime.strptime(date_text + time_text, "%Y%m%d%H%M").replace(
        tzinfo=timezone.utc
    )


def _lead_hour(value: Any) -> int | None:
    try:
        # ecCodes normally exposes the end step as an integer, but some GRIB
        # templates expose an accumulation range such as "0-6".
        return int(float(str(value).split("-")[-1]))
    except (TypeError, ValueError):
        return None


def expected_fields(contract: dict[str, Any]) -> dict[tuple[str, int | None], str]:
    expected: dict[tuple[str, int | None], str] = {}
    for group in contract["predictors"].values():
        for variable in group["variables"]:
            levels = variable.get("levels_hpa", [None])
            for level in levels:
                expected[(variable["short_name"], level)] = group["expected_step_type"]
    return expected


def validate_inventory(
    frame: pd.DataFrame, contract: dict[str, Any], cfgrib_errors: list[str]
) -> list[str]:
    issues: list[str] = []
    expected = expected_fields(contract)
    expected_dates = {date.replace("-", "") for date in contract["probe"]["dates"]}
    expected_leads = set(contract["probe"]["lead_time_hours"])

    actual_variables = set(frame["shortName"].dropna().astype(str))
    missing_variables = sorted({key[0] for key in expected} - actual_variables)
    if missing_variables:
        issues.append("missing variables: " + ", ".join(missing_variables))

    for (short_name, level), expected_step_type in expected.items():
        subset = frame[frame["shortName"] == short_name]
        label = short_name if level is None else f"{short_name}@{level}hPa"
        if level is not None:
            level_types = set(subset["typeOfLevel"].dropna().astype(str))
            if subset.shape[0] and level_types != {"isobaricInhPa"}:
                issues.append(
                    f"wrong typeOfLevel for {label}: expected isobaricInhPa, "
                    f"got {sorted(level_types)}"
                )
            levels = set(
                pd.to_numeric(subset["level"], errors="coerce").dropna().astype(int)
            )
            if level not in levels:
                issues.append(f"missing level: {label}")
            subset = subset[pd.to_numeric(subset["level"], errors="coerce") == level]

        actual_step_types = set(subset["stepType"].dropna().astype(str))
        wrong_types = sorted(actual_step_types - {expected_step_type})
        if wrong_types:
            issues.append(
                f"wrong stepType for {label}: expected {expected_step_type}, got {wrong_types}"
            )

        for date in sorted(expected_dates):
            dated = subset[
                pd.to_numeric(subset["dataDate"], errors="coerce") == int(date)
            ]
            actual_leads = {
                lead
                for lead in (_lead_hour(value) for value in dated["step"])
                if lead is not None
            }
            missing_leads = sorted(expected_leads - actual_leads)
            if missing_leads:
                issues.append(
                    f"missing leads for {label} on {date}: "
                    + ", ".join(str(value) for value in missing_leads)
                )

    for index, row in frame.iterrows():
        lead = _lead_hour(row["step"])
        if lead is None:
            issues.append(f"invalid lead at inventory row {index + 2}: {row['step']}")
            continue
        try:
            run_time = _datetime(row["dataDate"], row["dataTime"])
            encoded_valid = _datetime(row["validityDate"], row["validityTime"])
        except (TypeError, ValueError) as exc:
            issues.append(f"invalid date/time at inventory row {index + 2}: {exc}")
            continue
        expected_valid = run_time + timedelta(hours=lead)
        if encoded_valid != expected_valid:
            issues.append(
                f"valid_time mismatch for {row['shortName']} row {index + 2}: "
                f"expected {expected_valid.isoformat()}, got {encoded_valid.isoformat()}"
            )

    duplicate_columns = [
        "shortName",
        "typeOfLevel",
        "level",
        "dataDate",
        "dataTime",
        "step",
    ]
    duplicates = frame[frame.duplicated(duplicate_columns, keep=False)]
    if not duplicates.empty:
        grouped = duplicates.groupby(duplicate_columns, dropna=False).size()
        details = [f"{key} x{count}" for key, count in grouped.items()]
        issues.append("duplicate records: " + "; ".join(details))

    expected_run_time = int(contract["forecast"]["run_time_utc"].replace(":", "")[:4])
    actual_run_times = set(
        pd.to_numeric(frame["dataTime"], errors="coerce").dropna().astype(int)
    )
    if actual_run_times != {expected_run_time}:
        issues.append(
            f"wrong run time: expected {expected_run_time:04d} UTC, "
            f"got {sorted(actual_run_times)}"
        )
    actual_centres = set(frame["centre"].dropna().astype(str))
    if actual_centres != {contract["forecast"]["origin"]}:
        issues.append(
            f"wrong origin: expected {contract['forecast']['origin']}, "
            f"got {sorted(actual_centres)}"
        )
    actual_data_types = set(frame["dataType"].dropna().astype(str))
    if actual_data_types != {contract["forecast"]["forecast_type"]}:
        issues.append(
            f"wrong forecast type: expected {contract['forecast']['forecast_type']}, "
            f"got {sorted(actual_data_types)}"
        )

    latitude_grid = float(contract["grid"]["latitude_degrees"])
    longitude_grid = float(contract["grid"]["longitude_degrees"])
    bad_grid = frame[
        (
            pd.to_numeric(frame["iDirectionIncrementInDegrees"], errors="coerce")
            != longitude_grid
        )
        | (
            pd.to_numeric(frame["jDirectionIncrementInDegrees"], errors="coerce")
            != latitude_grid
        )
    ]
    if not bad_grid.empty:
        issues.append(
            f"grid mismatch: {len(bad_grid)} GRIB message(s) are not "
            f"{latitude_grid} x {longitude_grid} degrees"
        )

    issues.extend(f"cfgrib decode error: {error}" for error in cfgrib_errors)
    return issues


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT)
    parser.add_argument(
        "--input-dir", type=Path, help="Override the probe raw-data directory."
    )
    parser.add_argument("--inventory", type=Path, help="Override inventory CSV path.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    contract = load_contract(args.contract.resolve())
    input_directory = (
        args.input_dir.resolve()
        if args.input_dir
        else PROJECT_ROOT / contract["probe"]["raw_directory"]
    )
    inventory_path = (
        args.inventory.resolve()
        if args.inventory
        else PROJECT_ROOT / contract["probe"]["inventory_path"]
    )
    paths = sorted(input_directory.glob("*.grib*"))
    if not paths:
        expected = expected_fields(contract)
        missing_levels = sorted({level for _, level in expected if level is not None})
        print(f"No GRIB files found under {input_directory}")
        print("Duplicate records: none")
        print(
            "- missing variables: "
            + ", ".join(sorted({key[0] for key in expected}))
        )
        print(
            "- missing leads: "
            + ", ".join(map(str, contract["probe"]["lead_time_hours"]))
        )
        print(
            "- missing levels: "
            + ", ".join(f"{level} hPa" for level in missing_levels)
        )
        print("DATA CONTRACT: FAIL")
        return 1

    records = [record for path in paths for record in inspect_file(path)]
    frame = pd.DataFrame(
        records,
        columns=[
            *METADATA_KEYS,
            "stepRange",
            "iDirectionIncrementInDegrees",
            "jDirectionIncrementInDegrees",
            "source_file",
        ],
    )
    inventory_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(inventory_path, index=False, encoding="utf-8")
    issues = validate_inventory(frame, contract, validate_cfgrib(paths))

    print(f"GRIB messages: {len(frame)}")
    print(f"Inventory: {inventory_path}")
    for step_type, names in sorted(
        frame.groupby("stepType")["shortName"]
        .agg(lambda values: sorted(set(values)))
        .items()
    ):
        print(f"Fields [{step_type}]: {', '.join(names)}")
    if issues:
        if not any(issue.startswith("duplicate records:") for issue in issues):
            print("Duplicate records: none")
        for issue in issues:
            print(f"- {issue}")
        print("DATA CONTRACT: FAIL")
        return 1
    print("Missing records: none")
    print("Duplicate records: none")
    print("DATA CONTRACT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

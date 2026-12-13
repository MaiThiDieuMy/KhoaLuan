"""Build integrity-checked Kaggle upload archives for the MOS candidate.

There are deliberately two uploads: a small code archive and a separate Gold
data archive. The data archive is created only after every available month has
passed schema and coverage checks and every unavoidable source gap is named
explicitly. This keeps the old 2018--2023 archive from being mistaken for the
current 2018--2026-06 cohort.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Iterable

try:  # Supports both ``python package_for_kaggle.py`` and package imports.
    from .features import load_config
    from .prepare_data import inventory, source_files
except ImportError:  # pragma: no cover
    from features import load_config
    from prepare_data import inventory, source_files


PACKAGE_ROOT = Path(__file__).resolve().parent
VERSION_CHANGE_REQUIRED_FIELDS = {
    "component",
    "before",
    "after",
    "scientific_basis",
    "expected_metrics",
    "protected_metrics",
    "actual_status",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def code_files(package_root: Path = PACKAGE_ROOT) -> list[Path]:
    """Return portable source files, excluding local caches and outputs."""
    allowed = {".py", ".yaml", ".yml", ".md", ".txt", ".ipynb"}
    return sorted(
        path
        for path in package_root.iterdir()
        if path.is_file() and path.suffix.lower() in allowed and path.name != "package_manifest.json"
    )


def validate_version_change(config: dict) -> dict:
    """Fail closed when a Kaggle code version lacks an auditable change contract."""
    candidate_version = str(config.get("candidate_version", "")).strip()
    contract = config.get("version_change")
    if not candidate_version:
        raise ValueError("config.yaml must declare candidate_version")
    if not isinstance(contract, dict):
        raise ValueError(f"{candidate_version} must declare version_change")
    if not str(contract.get("base_version", "")).strip() or not str(contract.get("objective", "")).strip():
        raise ValueError("version_change requires base_version and objective")
    changes = contract.get("changes")
    if not isinstance(changes, list) or not changes:
        raise ValueError("version_change.changes must be a non-empty list")
    for index, change in enumerate(changes):
        missing = sorted(VERSION_CHANGE_REQUIRED_FIELDS - set(change or {}))
        if missing:
            raise ValueError(f"version_change.changes[{index}] missing: {', '.join(missing)}")
        if not isinstance(change["scientific_basis"], list) or not change["scientific_basis"]:
            raise ValueError(f"version_change.changes[{index}].scientific_basis must not be empty")
        if not isinstance(change["expected_metrics"], list) or not change["expected_metrics"]:
            raise ValueError(f"version_change.changes[{index}].expected_metrics must not be empty")
        if not isinstance(change["protected_metrics"], list) or not change["protected_metrics"]:
            raise ValueError(f"version_change.changes[{index}].protected_metrics must not be empty")
    return contract


def _write_archive(output: Path, entries: Iterable[tuple[str, Path | bytes]]) -> None:
    """Write once, atomically; never overwrite an earlier handover artifact."""
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing Kaggle archive: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{output.stem}-", suffix=".zip", dir=output.parent)
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for relative, source in entries:
                if isinstance(source, bytes):
                    archive.writestr(relative, source)
                else:
                    # Parquet already uses column compression. Storing it
                    # directly avoids a long second compression pass and does
                    # not change the validated file bytes/checksum.
                    compression = zipfile.ZIP_STORED if source.suffix.lower() == ".parquet" else zipfile.ZIP_DEFLATED
                    archive.write(source, arcname=relative, compress_type=compression)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)


def package_code(output: Path, package_root: Path = PACKAGE_ROOT) -> dict:
    files = code_files(package_root)
    config = load_config(package_root / "config.yaml")
    version_change = validate_version_change(config)
    manifest = {
        "schema_version": 2,
        "archive_kind": "weather_mos_candidate_code",
        "candidate_version": config["candidate_version"],
        "version_change": version_change,
        "package_root": package_root.name,
        "files": [
            {"path": path.name, "bytes": path.stat().st_size, "sha256": sha256_file(path)}
            for path in files
        ],
        "data_contract": "A separate validated Gold archive is required; this archive contains no training labels.",
    }
    _write_archive(
        output,
        [(path.name, path) for path in files]
        + [("package_manifest.json", (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))],
    )
    return manifest


def package_gold(
    output: Path,
    input_root: Path,
    config_path: Path,
    raw_tigge_root: Path | None = None,
    raw_era5_root: Path | None = None,
    allowed_missing_months: set[str] | None = None,
) -> dict:
    """Package Gold rows with no gaps except explicitly declared source gaps."""
    config = load_config(config_path)
    manifest, _, missing_plan = inventory(
        input_root,
        config,
        smoke_rows=1,
        raw_tigge_root=raw_tigge_root,
        raw_era5_root=raw_era5_root,
    )
    allowed_missing = allowed_missing_months or set()
    missing_months = set(manifest["missing_monthly_partitions"])
    unexpected_missing = sorted(missing_months - allowed_missing)
    if unexpected_missing:
        raise RuntimeError(
            "Refusing to package Gold data with unexpected gaps. Missing monthly partitions: "
            f"{', '.join(sorted(missing_months))}. Allowed gaps: {', '.join(sorted(allowed_missing)) or 'none'}. "
            "Materialize and validate available raw sources first; raw directories are not Gold."
        )
    manifest.update(
        {
            "archive_kind": "weather_mos_candidate_gold" if not missing_months else "weather_mos_candidate_gold_with_known_source_gaps",
            "source_rows_validated_before_packaging": True,
            "allowed_missing_monthly_partitions": sorted(missing_months),
            "coverage_status": "COMPLETE" if not missing_months else "USABLE_WITH_KNOWN_SOURCE_GAPS",
            "raw_source_inventory": missing_plan,
        }
    )
    files = source_files(input_root)
    entries: list[tuple[str, Path | bytes]] = [
        (str(path.relative_to(input_root)).replace("\\", "/"), path) for path in files
    ]
    entries.extend(
        [
            ("dataset_manifest.json", (json.dumps(manifest, indent=2) + "\n").encode("utf-8")),
            ("config.yaml", config_path),
        ]
    )
    _write_archive(output, entries)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("code", "gold"), required=True)
    parser.add_argument("--output", type=Path, required=True, help="New .zip path; existing archives are never overwritten.")
    parser.add_argument("--input-root", type=Path, help="Gold root; required for --mode gold.")
    parser.add_argument("--config", type=Path, default=PACKAGE_ROOT / "config.yaml")
    parser.add_argument("--raw-tigge-root", type=Path, help="Optional source inventory only; never substituted for Gold.")
    parser.add_argument("--raw-era5-root", type=Path, help="Optional source inventory only; never substituted for Gold.")
    parser.add_argument("--allow-missing-month", action="append", default=[], help="Explicit YYYY-MM source gap allowed in a usable Gold archive.")
    args = parser.parse_args()
    if args.mode == "code":
        result = package_code(args.output)
    else:
        if args.input_root is None:
            parser.error("--input-root is required for --mode gold")
        result = package_gold(
            args.output,
            args.input_root,
            args.config,
            args.raw_tigge_root,
            args.raw_era5_root,
            set(args.allow_missing_month),
        )
    print(json.dumps({"archive": str(args.output), "kind": result["archive_kind"], "files": len(result["files"])}))


if __name__ == "__main__":
    main()

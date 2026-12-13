"""Bounded ECMWF Open Data retrieval for the configured IFS control product."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from time import sleep
from typing import Any


class OpenDataError(RuntimeError):
    pass


def _retrieve(client: Any, target: Path, request: dict[str, Any]) -> None:
    try:
        client.retrieve(target=str(target), **request)
    except Exception as error:
        raise OpenDataError(f"ECMWF Open Data request failed for {target.name}: {error}") from error
    if not target.is_file() or target.stat().st_size == 0:
        raise OpenDataError(f"ECMWF Open Data returned no bytes for {target.name}.")


def download_run(
    contract: dict[str, Any], run_time: datetime, destination: Path, max_attempts: int, retry_seconds: int
) -> list[Path]:
    """Download the three non-cartesian field groups needed by the model.

    Surface and pressure-level requests are deliberately separate so a request
    cannot accidentally produce invalid variable/level combinations.  The
    ECMWF Open Data serves native global messages (and rejects ``area``
    post-processing).  The strict GRIB adapter crops only the configured
    native 0.25-degree points after download; the raw global messages remain
    traceable in MinIO.
    """
    try:
        from ecmwf.opendata import Client
    except ImportError as error:  # pragma: no cover
        raise OpenDataError("ecmwf-opendata is not installed in the worker image.") from error
    operational = contract["operational"]
    destination.mkdir(parents=True, exist_ok=True)
    client = Client(
        source="ecmwf",
        model=str(operational["model"]),
        resol=str(operational["resolution"]),
        maximum_retries=1,
        retry_after=max(1, retry_seconds),
    )
    common = {
        "date": run_time.strftime("%Y-%m-%d"),
        "time": run_time.hour,
        "stream": operational["stream"],
        "type": operational["type"],
        "step": list(range(0, 361, 6)),
    }
    requests: list[tuple[str, dict[str, Any]]] = [
        ("surface.grib2", {**common, "param": operational["surface_parameters"]}),
    ]
    for pressure in operational["pressure_requests"]:
        requests.append(
            (
                f"pressure-{pressure['level_hpa']}hpa.grib2",
                {**common, "param": pressure["parameters"], "levelist": pressure["level_hpa"]},
            )
        )
    outputs: list[Path] = []
    for filename, request in requests:
        target = destination / filename
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                _retrieve(client, target, request)
                outputs.append(target)
                break
            except Exception as error:
                last_error = error
                target.unlink(missing_ok=True)
                if attempt < max_attempts:
                    sleep(retry_seconds * attempt)
        else:
            raise OpenDataError(
                f"ECMWF Open Data failed after {max_attempts} bounded attempts for {filename}: {last_error}"
            ) from last_error
    return outputs

from pathlib import Path

import pandas as pd

from pipelines.weather.open_data_era5_evaluation import (
    _direct_event_head_metrics,
    _metrics,
    _open_data_et0_records,
    _paired_issue_uncertainty,
    _parse_reference_csv,
    _rain_metrics,
    _read_forecasts,
    _reference_match_status,
    _validate_arco_metadata,
    _validate_accumulation_metadata,
)


def test_direct_event_heads_are_scored_separately_from_corrected_amount():
    frame = pd.DataFrame({
        "target": ["tp"] * 4,
        "era5_value": [0.0, 0.2, 2.0, 6.0],
        "raw_value": [0.2, 0.0, 2.0, 6.0],
        "lead_time_hours": [6] * 4,
        "active_event_decision_route": ["raw"] * 4,
        "candidate_event_decision_route": ["calibrated_head"] * 4,
        "active_event_0_1mm": [True, False, True, True],
        "candidate_event_0_1mm": [False, True, True, True],
        "active_event_1mm": [False, False, True, True],
        "candidate_event_1mm": [False, False, True, True],
        "active_event_5mm": [False, False, False, True],
        "candidate_event_5mm": [False, False, False, True],
        "active_event_10mm": [False] * 4,
        "candidate_event_10mm": [False] * 4,
    })

    rows = _direct_event_head_metrics(frame)
    overall = [row for row in rows if row["grouping"] == "overall"]
    candidate = next(
        row for row in overall
        if row["method"] == "candidate_event_head" and row["threshold_kg_m2_per_6h"] == 0.1
    )
    active = next(
        row for row in overall
        if row["method"] == "active_event_head" and row["threshold_kg_m2_per_6h"] == 0.1
    )
    assert candidate["hits"] == 3
    assert candidate["false_alarms"] == 0
    assert candidate["event_decision_route"] == "calibrated_head"
    assert active["hits"] == 2
    assert active["false_alarms"] == 1


def test_et0_skips_partial_reference_without_blocking_target_metrics():
    frame = pd.DataFrame({
        "run_id": ["run-1"] * 3,
        "run_time": [pd.Timestamp("2026-11-01T00:00:00Z")] * 3,
        "lead_time_hours": [6] * 3,
        "latitude": [14.0] * 3,
        "longitude": [109.0] * 3,
        "valid_time": [pd.Timestamp("2026-11-01T06:00:00Z")] * 3,
        "target": ["tp", "ssr", "str"],
        "raw_value": [1.0, 2.0, -1.0],
        "mos_value": [1.1, 2.1, -0.9],
        "mos_constrained_value": [1.1, 2.1, -0.9],
        "era5_value": [0.8, 1.9, -1.1],
    })

    assert _open_data_et0_records(frame) == []
    assert {row["target"] for row in _metrics(frame, "target_overall", None)} == {"tp", "ssr", "str"}


def test_metrics_compare_raw_mos_and_constrained_on_same_rows():
    frame = pd.DataFrame({
        "target": ["tp", "tp"], "era5_value": [0.0, 1.0], "raw_value": [0.5, 0.0],
        "mos_value": [-0.2, 1.0], "mos_constrained_value": [0.0, 1.0], "corrected_value": [0.0, 1.0], "lead_time_hours": [6, 6],
    })
    metrics = _metrics(frame, "target_overall", None)
    assert {item["method"] for item in metrics} == {"raw_open_data", "mos", "mos_constrained"}
    constrained = next(item for item in metrics if item["method"] == "mos_constrained")
    assert constrained["invalid_count"] == 0
    rain = _rain_metrics(frame, "overall", None)
    assert len(rain) == 3


def test_read_forecasts_requires_quality_flags_and_timezone(tmp_path: Path):
    source = tmp_path / "forecast.csv"
    source.write_text("run_id,run_time,latitude,longitude,target,lead_time_hours,valid_time,interval_start,interval_end,raw_value,corrected_value\n", encoding="utf-8")
    try:
        _read_forecasts(source)
    except ValueError as error:
        assert "quality_flags" in str(error)
    else:  # pragma: no cover
        raise AssertionError("missing quality flags must fail")


def test_accumulation_metadata_and_missing_reference_reason_are_explicit():
    _validate_accumulation_metadata("tp", 228, "accum", 5, 6, "m")
    try:
        _validate_accumulation_metadata("ssr", 177, "accum", 5, 6, "J m**-2")
    except ValueError as error:
        assert "paramId" in str(error)
    else:  # pragma: no cover
        raise AssertionError("wrong paramId must fail")

    row = pd.Series({
        "target": "tp", "latitude": 13.5, "longitude": 108.75,
        "interval_start": pd.Timestamp("2026-10-23T00:00:00Z"),
        "interval_end": pd.Timestamp("2026-10-23T06:00:00Z"),
        "valid_time": pd.Timestamp("2026-10-23T06:00:00Z"),
    })
    assert _reference_match_status(row, {}) == (None, "MISSING_ERA5_ACCUMULATION_TARGET")
    one_hour = {("tp", pd.Timestamp("2026-10-23T01:00:00Z"), 13.5, 108.75): 1.0}
    assert _reference_match_status(row, one_hour) == (None, "MISSING_ERA5_HOURLY_MESSAGE")


def test_arco_metadata_requires_target_units_and_era5t_coverage():
    metadata = {
        ".zattrs": {"valid_time_stop_era5t": "2026-10-30"},
        "time/.zattrs": {"units": "hours since 1900-01-01 00:00:00"},
    }
    names = {"tp": "total_precipitation", "ssr": "surface_net_solar_radiation", "str": "surface_net_thermal_radiation"}
    units = {"tp": "m", "ssr": "J m**-2", "str": "J m**-2"}
    for target, name in names.items():
        metadata[f"{name}/.zattrs"] = {"short_name": target, "units": units[target]}
        metadata[f"{name}/.zarray"] = {"chunks": [1, 721, 1440], "dtype": "<f4"}
    assert _validate_arco_metadata(metadata)["valid_time_stop_era5t"] == "2026-10-30"


def test_arco_reference_csv_requires_hour_ending_interval_and_tp_unit(tmp_path: Path):
    reference = tmp_path / "arco.csv"
    reference.write_text(
        "target,valid_time,latitude,longitude,value,unit,source,product,hour_interval\n"
        "tp,2026-10-23T01:00:00+00:00,13.5,108.75,0.2,kg m**-2,Google ARCO ERA5,ARCO,\"(2026-10-23T00:00:00+00:00, 2026-10-23T01:00:00+00:00]\"\n",
        encoding="utf-8",
    )
    values = _parse_reference_csv(reference, {(13.5, 108.75)})
    assert values[("tp", pd.Timestamp("2026-10-23T01:00:00Z"), 13.5, 108.75)] == 0.2


def test_issue_block_uncertainty_does_not_treat_grid_rows_as_independent():
    frame = pd.DataFrame({
        "run_id": ["a", "a", "b", "b"], "raw_value": [2.0, 2.0, 2.0, 2.0],
        "mos_value": [1.0, 1.0, 1.0, 1.0], "era5_value": [0.0, 0.0, 0.0, 0.0],
    })
    result = _paired_issue_uncertainty(frame, "mos_value")
    assert result["paired_issue_blocks"] == 2
    assert result["rmse_difference_vs_raw"] == 1.0
    assert result["bootstrap_replicates"] > 0

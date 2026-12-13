from __future__ import annotations

import pandas as pd
import pytest
import numpy as np

from pipelines.weather.ecmwf_grib import GribAdapterError, classify_packed_accumulation, constrain_source_accumulation
from pipelines.weather.import_forecast import (
    ForecastInputError,
    apply_physical_constraints,
    apply_source_physical_constraints,
    attach_source_provenance,
    validate_interval_contract,
)


def test_non_negative_constraint_preserves_unguarded_mos_audit_values() -> None:
    source = pd.DataFrame(
        [
            {"target": "tp", "tigge_value": 0.4, "predicted_error": -0.9, "corrected_value": -0.5},
            {"target": "ssr", "tigge_value": 0.2, "predicted_error": -4.0, "corrected_value": -3.8},
            {"target": "str", "tigge_value": -30.0, "predicted_error": 2.0, "corrected_value": -28.0},
            {"target": "2t", "tigge_value": 300.0, "predicted_error": -1.0, "corrected_value": 299.0},
        ]
    )

    result = apply_physical_constraints(source, {"tp", "ssr"})

    assert result.loc[0, "unguarded_corrected_value"] == -0.5
    assert result.loc[0, "corrected_value"] == 0.0
    assert result.loc[0, "predicted_error"] == -0.9
    assert result.loc[0, "physical_constraint_applied"]
    assert result.loc[0, "physical_constraint_reason"] == "non_negative_accumulation_clipped_to_zero"
    assert result.loc[1, "final_value_state"] == "clipped_to_zero"
    assert result.loc[2, "corrected_value"] == -28.0
    assert not result.loc[2, "physical_constraint_applied"]
    assert result.loc[3, "corrected_value"] == 299.0


def test_tabular_negative_non_negative_source_is_rejected_without_grib_packing_evidence() -> None:
    source = pd.DataFrame([
        {"target": "tp", "tigge_value": -0.2},
        {"target": "ssr", "tigge_value": -20.0},
        {"target": "str", "tigge_value": -20.0},
    ])

    with pytest.raises(ForecastInputError, match="completed GRIB packing-QC"):
        apply_source_physical_constraints(source, {"tp", "ssr"})


def test_model_output_reattaches_all_source_qc_provenance() -> None:
    source = apply_source_physical_constraints(
        pd.DataFrame([
            {"target": "2t", "tigge_value": 300.0},
            {"target": "tp", "tigge_value": 1.25},
        ]),
        {"tp", "ssr"},
    )
    predictions = pd.DataFrame([
        {"target": "2t", "corrected_value": 301.0},
        {"target": "tp", "corrected_value": 1.0},
    ])

    result = attach_source_provenance(predictions, source)

    assert result["source_physical_constraint_applied"].tolist() == [False, False]
    assert result["source_accumulation_qc"].tolist() == [
        "external_tabular_no_grib_packing_metadata",
        "external_tabular_no_grib_packing_metadata",
    ]
    assert result["source_deaccumulated_raw_value"].tolist() == [300.0, 1.25]


def test_packing_qc_zeroes_small_false_positive_and_negative_intervals_with_provenance() -> None:
    processed, classes, changed, bound = classify_packed_accumulation(
        np.array([-0.06, 0.0, 0.05, 0.30]),
        target="tp",
        non_negative={"tp", "ssr"},
        current_packing_error=0.04,
        previous_packing_error=0.03,
        current_cumulative=np.array([4.50, 0.0, 4.50, 9.0]),
        previous_cumulative=np.array([4.56, 0.0, 4.45, 8.7]),
    )
    assert bound == pytest.approx(0.07)
    assert processed.tolist() == [0.0, 0.0, 0.0, 0.30]
    assert classes.tolist() == [
        "negative_consistent_with_packing",
        "exact_robust_zero",
        "near_zero_ambiguous_due_to_packing",
        "valid_positive",
    ]
    assert changed.tolist() == [True, False, True, False]


def test_packing_qc_rejects_negative_beyond_the_two_message_error_bound() -> None:
    with pytest.raises(GribAdapterError, match="packing-error bound"):
        classify_packed_accumulation(
            np.array([-0.081]),
            target="ssr",
            non_negative={"tp", "ssr"},
            current_packing_error=0.04,
            previous_packing_error=0.03,
        )


def test_offline_packing_qc_can_exclude_but_not_repair_invalid_source_sample() -> None:
    processed, classes, changed, bound = classify_packed_accumulation(
        np.array([-0.081, 0.30]),
        target="tp",
        non_negative={"tp", "ssr"},
        current_packing_error=0.04,
        previous_packing_error=0.03,
        on_inconsistent_negative="exclude",
    )
    assert bound == pytest.approx(0.07)
    assert np.isnan(processed[0])
    assert processed[1] == pytest.approx(0.30)
    assert classes.tolist() == ["negative_inconsistent_with_packing_excluded", "valid_positive"]
    assert changed.tolist() == [False, False]


def test_packing_qc_preserves_signed_str() -> None:
    processed, classes, changed, bound = classify_packed_accumulation(
        np.array([-32767.7425]),
        target="str",
        non_negative={"tp", "ssr"},
        current_packing_error=0.04,
        previous_packing_error=0.03,
    )
    assert processed.tolist() == [-32767.7425]
    assert classes.tolist() == ["signed_interval_valid"]
    assert not changed.any()
    assert bound is None


def test_interval_contract_rejects_wrong_accumulation_and_instantaneous_windows() -> None:
    data = pd.DataFrame({
        "target": ["tp", "2t"],
        "valid_time": pd.to_datetime(["2026-01-01T06:00:00Z", "2026-01-01T06:00:00Z"], utc=True),
        "interval_start": pd.to_datetime(["2026-01-01T01:00:00Z", "2026-01-01T05:00:00Z"], utc=True),
        "interval_end": pd.to_datetime(["2026-01-01T06:00:00Z", "2026-01-01T06:00:00Z"], utc=True),
    })
    with pytest.raises(ForecastInputError, match="Accumulated targets"):
        validate_interval_contract(data, {"tp", "ssr", "str"}, 6)


def test_grib_derived_source_constraint_keeps_signed_str_and_marks_tp_ssr() -> None:
    values, applied = constrain_source_accumulation(
        np.array([-0.244140625, 2.0]), "tp", {"tp", "ssr"}
    )
    assert values.tolist() == [0.0, 2.0]
    assert applied.tolist() == [True, False]
    signed, signed_applied = constrain_source_accumulation(
        np.array([-32767.7425]), "str", {"tp", "ssr"}
    )
    assert signed.tolist() == [-32767.7425]
    assert not signed_applied.any()
    with pytest.raises(ValueError, match="NaN or infinity"):
        constrain_source_accumulation(np.array([float("nan")]), "tp", {"tp", "ssr"})

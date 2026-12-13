from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from pipelines.weather.candidate_inference import (
    CandidateArtifactError,
    CandidateWeatherCorrector,
    RAIN_CONTEXT_COLUMNS,
    TARGETS,
    _add_rain_context_features,
    _event_decisions,
    _occurrence_probabilities,
    _project_probabilities,
    add_candidate_features,
)
from pipelines.weather.candidate_shadow import _context_grid_contract, compare_shadow


ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / "data/weather/candidate_artifacts/full_20261108_v12"


def _weather_rows() -> pd.DataFrame:
    records = []
    for target in sorted(TARGETS):
        records.append({
            "run_time_utc": "2026-10-23T00:00:00Z",
            "valid_time_utc": "2026-10-23T06:00:00Z",
            "lead_time_hours": 6,
            "latitude": 14.0,
            "longitude": 109.0,
            "target": target,
            "tigge_value": 0.2 if target == "tp" else (300.0 if target in {"2t", "2d"} else 1.0),
            "feature_10u": 1.0,
            "feature_10v": 2.0,
            "feature_2d": 296.0,
            "feature_2t": 300.0,
            "feature_gh_500hpa": 5800.0,
            "feature_q_850hpa": 0.01,
            "feature_sp": 100000.0,
            "feature_ssr": 1_000_000.0,
            "feature_str": -100_000.0,
            "feature_t_850hpa": 290.0,
            "feature_tcc": 0.5,
            "feature_tcw": 30.0,
            "feature_tp": 0.2,
            "feature_u_850hpa": 3.0,
            "feature_v_850hpa": 4.0,
        })
    return pd.DataFrame(records)


def test_candidate_features_are_time_consistent_and_finite() -> None:
    result = add_candidate_features(_weather_rows())
    expected = {
        "run_doy_sin", "solar_daylight_fraction_6h", "raw_relative_humidity_2m",
        "raw_net_radiation_6h", "raw_tp_ge_0_1mm",
    }
    assert expected <= set(result)
    assert np.isfinite(result[list(expected)].to_numpy(float)).all()


def test_candidate_features_reject_wrong_valid_time() -> None:
    frame = _weather_rows()
    frame["valid_time_utc"] = "2026-10-23T12:00:00Z"
    with pytest.raises(CandidateArtifactError, match="valid_time_utc"):
        add_candidate_features(frame)


def test_v14_rain_context_matches_training_feature_contract() -> None:
    rows = []
    for latitude, amounts in ((13.5, (0.5, 2.0, 6.0)), (13.75, (1.5, 4.0, 8.0))):
        for lead, amount in zip((6, 12, 18), amounts, strict=True):
            row = _weather_rows().loc[lambda values: values.target.eq("tp")].iloc[0].to_dict()
            row.update({
                "latitude": latitude,
                "run_time_utc": "2026-10-23T00:00:00Z",
                "valid_time_utc": pd.Timestamp("2026-10-23T00:00:00Z") + pd.Timedelta(hours=lead),
                "lead_time_hours": lead,
                "feature_tp": amount,
                "tigge_value": amount,
                "feature_tcw": 20.0 + amount,
                "feature_q_850hpa": 0.005 + amount / 1000.0,
                "feature_tcc": min(amount / 10.0, 1.0),
            })
            rows.append(row)
    frame = pd.DataFrame(rows)

    runtime = _add_rain_context_features(frame)
    from training.kaggle_weather.features import add_rain_context_features
    training = add_rain_context_features(frame)

    assert np.allclose(
        runtime[RAIN_CONTEXT_COLUMNS].to_numpy(float),
        training[RAIN_CONTEXT_COLUMNS].to_numpy(float),
    )
    middle = runtime.loc[
        runtime.latitude.eq(13.5) & runtime.lead_time_hours.eq(12)
    ].iloc[0]
    assert middle["raw_tp_prev_6h"] == 0.5
    assert middle["raw_tp_next_6h"] == 6.0
    assert middle["raw_tp_temporal_18h_sum"] == 8.5
    assert middle["raw_tp_temporal_neighbor_count"] == 3
    assert middle["raw_tp_domain_mean"] == 3.0
    assert middle["raw_local_neighbor_count"] == 2
    assert middle["raw_tp_local_mean"] == 3.0
    assert middle["raw_tp_local_max"] == 4.0


def test_rain_probabilities_and_decisions_remain_nested() -> None:
    thresholds = [0.1, 1.0, 5.0, 10.0]
    probabilities = _project_probabilities({
        "0.1": np.array([0.2]), "1": np.array([0.8]),
        "5": np.array([0.6]), "10": np.array([0.7]),
    }, thresholds)
    assert [probabilities[key][0] for key in ("0.1", "1", "5", "10")] == [0.2, 0.2, 0.2, 0.2]
    decisions = _event_decisions(
        probabilities, thresholds, {"0.1": 0.5, "1": 0.4, "5": 0.25, "10": 0.15},
        np.array([6.0]), "raw",
    )
    assert [bool(decisions[key][0]) for key in ("0.1", "1", "5", "10")] == [True, True, True, False]


def test_runtime_multiplies_conditional_hurdle_probabilities() -> None:
    class ConstantHead:
        def __init__(self, probability: float) -> None:
            self.probability = probability

        def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
            positive = np.full(len(frame), self.probability, dtype=float)
            return np.column_stack([1.0 - positive, positive])

    thresholds = [0.1, 1.0, 5.0, 10.0]
    artifact = {
        "family": "conditional_exceedance_hgb",
        "feature_columns": ["x"],
        "thresholds_mm_6h": thresholds,
        "heads": {
            "0.1": ConstantHead(0.8),
            "1": ConstantHead(0.5),
            "5": ConstantHead(0.25),
            "10": ConstantHead(0.1),
        },
    }
    probabilities = _occurrence_probabilities(
        artifact, pd.DataFrame({"x": [1.0, 2.0]}), ["x"], thresholds
    )
    assert [probabilities[key][0] for key in ("0.1", "1", "5", "10")] == pytest.approx(
        [0.8, 0.4, 0.1, 0.01]
    )


def test_runtime_sums_ordered_category_probabilities_into_nested_exceedances() -> None:
    class CategoryModel:
        classes_ = np.arange(5)

        def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
            return np.tile(
                np.array([0.4, 0.25, 0.2, 0.1, 0.05]), (len(frame), 1)
            )

    thresholds = [0.1, 1.0, 5.0, 10.0]
    artifact = {
        "family": "ordered_category_classifier",
        "feature_columns": ["x"],
        "thresholds_mm_6h": thresholds,
        "model": CategoryModel(),
    }
    probabilities = _occurrence_probabilities(
        artifact, pd.DataFrame({"x": [1.0, 2.0]}), ["x"], thresholds
    )
    assert [probabilities[key][0] for key in ("0.1", "1", "5", "10")] == pytest.approx(
        [0.6, 0.35, 0.15, 0.05]
    )


def test_real_candidate_load_is_fail_closed_on_wrong_sklearn() -> None:
    if not CANDIDATE.is_dir():
        pytest.skip("local V12 artifact is not present")
    spec = json.loads((CANDIDATE / "candidate_spec.json").read_text(encoding="utf-8"))
    import sklearn
    if sklearn.__version__ == spec["sklearn_version"]:
        pytest.skip("covered by pinned-environment integration smoke")
    with pytest.raises(CandidateArtifactError, match="requires scikit-learn"):
        CandidateWeatherCorrector(CANDIDATE)


def test_shadow_comparison_labels_absent_reference_as_disagreement_only() -> None:
    frame = _weather_rows()

    class Active:
        def predict(self, values):
            return pd.DataFrame({"corrected_value": values["tigge_value"].to_numpy(float) + 1.0})

    class Candidate:
        def predict(self, values):
            output = pd.DataFrame({
                "corrected_value": values["tigge_value"].to_numpy(float) + 2.0,
                "candidate_version": ["test"] * len(values),
                "event_decision_route": ["raw"] * len(values),
                "candidate_probability": [np.nan] * len(values),
            })
            return output

    predictions, summary = compare_shadow(frame, Active(), Candidate())
    assert len(predictions) == 7
    assert set(summary["reference_status"]) == {"NOT_PROVIDED_DISAGREEMENT_ONLY"}
    assert np.allclose(predictions["candidate_minus_active"], 1.0)


def test_shadow_preserves_active_candidate_event_heads() -> None:
    frame = _weather_rows()

    class ActiveCandidate:
        def predict(self, values):
            return pd.DataFrame({
                "corrected_value": values["tigge_value"].to_numpy(float),
                "candidate_version": ["v12"] * len(values),
                "event_decision_route": ["raw"] * len(values),
                "candidate_probability": [0.25] * len(values),
                "candidate_event_1mm": [False] * len(values),
            })

    class Challenger:
        def predict(self, values):
            return pd.DataFrame({
                "corrected_value": values["tigge_value"].to_numpy(float),
                "candidate_version": ["v14"] * len(values),
                "event_decision_route": ["calibrated_head"] * len(values),
                "candidate_probability": [0.5] * len(values),
                "candidate_event_1mm": [True] * len(values),
            })

    predictions, _ = compare_shadow(frame, ActiveCandidate(), Challenger())
    assert set(predictions["active_version"]) == {"v12"}
    assert set(predictions["active_event_decision_route"]) == {"raw"}
    assert not predictions["active_event_1mm"].any()
    assert predictions["candidate_event_1mm"].all()


def test_v14_shadow_requires_complete_operational_context_grid() -> None:
    contract = {
        "study_area": {"bounding_box": [14.75, 108.75, 13.5, 109.25]},
        "grid": {"latitude_degrees": 0.25, "longitude_degrees": 0.25},
    }
    rows = []
    for latitude in np.arange(13.5, 14.75 + 0.125, 0.25):
        for longitude in np.arange(108.75, 109.25 + 0.125, 0.25):
            rows.append({
                "run_time_utc": pd.Timestamp("2026-10-23T00:00:00Z"),
                "lead_time_hours": 6,
                "latitude": float(latitude),
                "longitude": float(longitude),
                "target": "tp",
            })
    frame = pd.DataFrame(rows)
    candidate = SimpleNamespace(
        columns=["feature_tp"],
        occurrence_columns=["feature_tp", *RAIN_CONTEXT_COLUMNS],
    )

    result = _context_grid_contract(frame, candidate, contract)
    assert result["status"] == "PASS"
    assert result["coordinate_count"] == 18
    with pytest.raises(ValueError, match="complete operational grid"):
        _context_grid_contract(frame.iloc[:-1], candidate, contract)

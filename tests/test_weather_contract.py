from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
import yaml

from artifacts.weather.inference import WeatherCorrector, make_features


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts" / "weather"


def example_rows() -> pd.DataFrame:
    return pd.DataFrame(json.loads((ARTIFACTS / "inference_example.json").read_text(encoding="utf-8")))


def test_inference_example_has_exact_feature_order() -> None:
    spec = json.loads((ARTIFACTS / "model_spec.json").read_text(encoding="utf-8"))
    matrix = make_features(example_rows(), spec)
    assert list(matrix.columns) == spec["model_columns"]
    assert matrix.shape[1] == len(spec["model_columns"])


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [("target", "unknown", "Unknown targets"), ("lead_time_hours", 361, "Lead time outside")],
)
def test_model_input_rejects_invalid_target_or_horizon(column: str, value: object, message: str) -> None:
    spec = json.loads((ARTIFACTS / "model_spec.json").read_text(encoding="utf-8"))
    frame = example_rows().iloc[:1].copy()
    frame.loc[frame.index[0], column] = value
    with pytest.raises(ValueError, match=message):
        make_features(frame, spec)


def test_trained_model_smoke_example_when_pinned_environment_is_used() -> None:
    """Loads the real joblib only under its declared scikit-learn version."""
    import sklearn

    spec = json.loads((ARTIFACTS / "model_spec.json").read_text(encoding="utf-8"))
    if sklearn.__version__ != spec["sklearn_version"]:
        pytest.skip(f"requires scikit-learn {spec['sklearn_version']}; current {sklearn.__version__}")
    output = WeatherCorrector(ARTIFACTS).predict(example_rows())
    assert len(output) == len(example_rows())
    assert output["corrected_value"].notna().all()


def test_operational_rectangle_covers_every_registered_binh_dinh_cell() -> None:
    contract = yaml.safe_load((ROOT / "configs/weather_contract.yaml").read_text(encoding="utf-8"))
    registry = json.loads(
        (ROOT / "data/weather/geography/binh_dinh_weather_grid_025.geojson").read_text(encoding="utf-8")
    )
    north, west, south, east = contract["study_area"]["bounding_box"]
    latitude_step = float(contract["grid"]["latitude_degrees"])
    longitude_step = float(contract["grid"]["longitude_degrees"])
    latitudes = {
        round(south + index * latitude_step, 6)
        for index in range(round((north - south) / latitude_step) + 1)
    }
    longitudes = {
        round(west + index * longitude_step, 6)
        for index in range(round((east - west) / longitude_step) + 1)
    }
    acquisition = {(latitude, longitude) for latitude in latitudes for longitude in longitudes}
    selected = {
        (round(float(feature["properties"]["grid_lat"]), 6), round(float(feature["properties"]["grid_lon"]), 6))
        for feature in registry["features"]
        if feature["properties"]["cell_intersects_province"]
    }
    assert len(selected) == 16
    assert len(acquisition) == 18
    assert selected <= acquisition
    assert len(acquisition - selected) == 2


def test_mlops_policy_is_consistent_with_weather_horizon_and_grid() -> None:
    policy = yaml.safe_load((ROOT / "configs/weather_mlops_policy.yaml").read_text(encoding="utf-8"))
    contract = yaml.safe_load((ROOT / "configs/weather_contract.yaml").read_text(encoding="utf-8"))
    leads = contract["forecast"]["lead_time_hours"]
    lead_count = (int(leads["end"]) - int(leads["start"])) // int(leads["step"]) + 1
    expected_rows = (
        int(policy["scope"]["acquisition_rectangle_cells"])
        * lead_count
        * len(policy["evaluation_policy"]["continuous_targets"])
    )
    assert policy["automatic_training"] is False
    assert policy["automatic_promotion"] is False
    assert policy["training_policy"]["daily_retraining"] == "prohibited"
    assert policy["data_maturity"]["full_horizon_reference_delay_days_after_issue"] == 20
    assert policy["monitoring"]["immediate_per_run"]["expected_lead_count"] == lead_count == 60
    assert policy["monitoring"]["immediate_per_run"]["expected_forecast_value_rows"] == expected_rows == 7560
    assert policy["training_policy"]["first_open_data_specific_full_candidate"]["minimum_issue_runs"] >= 730
    hourly = policy["sources"]["hourly_forecast"]
    assert hourly["temporal_resolution_hours"] == 1
    assert hourly["requested_horizon_hours"]["maximum"] == 168
    assert hourly["mos_correction_applied"] is False
    assert policy["training_policy"]["source_handling"]["hourly_is_a_separate_forecast_product"] is True
    assert policy["monitoring"]["service"]["hourly_mos_overlap_rule"] == "compare_only_exact_complete_six_hour_blocks"

from __future__ import annotations

import numpy as np
import pandas as pd

from pipelines.weather.skill_evaluation import _continuous_metrics, _prediction, _precipitation_records


def test_constrained_prediction_only_clips_declared_nonnegative_targets() -> None:
    frame = pd.DataFrame({"Raw TIGGE": [-1.0], "HGB operational": [-2.0]})

    assert _prediction(frame, "tp", "mos_constrained").tolist() == [0.0]
    assert _prediction(frame, "ssr", "mos_constrained").tolist() == [0.0]
    assert _prediction(frame, "str", "mos_constrained").tolist() == [-2.0]


def test_continuous_metrics_use_prediction_minus_reference_bias() -> None:
    result = _continuous_metrics("2t", "mos", np.array([3.0, 1.0]), np.array([1.0, 1.0]), "overall", "ALL")

    assert result.n == 2
    assert result.mae == 1.0
    assert result.rmse == np.sqrt(2.0)
    assert result.bias == 1.0


def test_precipitation_event_metrics_are_based_on_same_rows() -> None:
    frame = pd.DataFrame({
        "target": ["tp", "tp", "tp", "tp"],
        "era5_value": [0.0, 0.2, 0.2, 0.0],
        "Raw TIGGE": [0.0, 0.2, 0.0, 0.2],
        "HGB operational": [-1.0, 0.2, 0.0, 0.2],
        "lead_time_hours": [6, 6, 6, 6],
        "season": ["DJF", "DJF", "DJF", "DJF"],
    })

    rows = _precipitation_records(frame)
    constrained = next(row for row in rows if row["grouping"] == "overall" and row["method"] == "mos_constrained")
    assert constrained["hits"] == 1
    assert constrained["misses"] == 1
    assert constrained["false_alarms"] == 1
    assert constrained["invalid_count"] == 0

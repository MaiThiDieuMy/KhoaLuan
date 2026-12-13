from __future__ import annotations

import numpy as np
import pandas as pd

from pipelines.weather.agro_weather_evaluation import _contingency, _daily_et0


def test_daily_et0_requires_four_complete_six_hour_intervals() -> None:
    timestamp = pd.Timestamp("2023-01-01T18:00:00Z")
    rows = []
    for offset in (0, 6, 12, 18):
        rows.append({
            "issue_time": pd.Timestamp("2023-01-01T00:00:00Z"), "lead_time_hours": offset + 18,
            "latitude": 13.75, "longitude": 109.0, "valid_time": timestamp + pd.Timedelta(hours=offset),
            "10u": 2.0, "10v": 1.0, "2d": 294.15, "2t": 298.15, "ssr": 2_000_000.0, "str": -500_000.0,
            "tp": 0.0,
        })
    daily = _daily_et0(pd.DataFrame(rows))
    assert len(daily) == 1
    assert daily.iloc[0].interval_count == 4
    assert daily.iloc[0].et0_mm_day >= 0


def test_contingency_uses_standard_pod_far_and_csi_denominators() -> None:
    values = _contingency(np.array([True, True, False, False]), np.array([True, False, True, False]))
    assert values["hits"] == values["misses"] == values["false_alarms"] == 1
    assert values["pod"] == 0.5
    assert values["far"] == 0.5
    assert values["csi"] == 1 / 3

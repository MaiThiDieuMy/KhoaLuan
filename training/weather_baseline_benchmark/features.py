"""Inference-available predictors shared exactly by Ridge and HGB."""
from __future__ import annotations

import numpy as np
import pandas as pd

NWP_COLUMNS = [
    "feature_10u", "feature_10v", "feature_2d", "feature_2t",
    "feature_gh_500hpa", "feature_q_850hpa", "feature_sp", "feature_ssr",
    "feature_str", "feature_t_850hpa", "feature_tcc", "feature_tcw",
    "feature_tp", "feature_u_850hpa", "feature_v_850hpa",
]
KEYS = ["run_time_utc", "lead_time_hours", "latitude", "longitude", "target"]
UNITS = {"2t": "K", "2d": "K", "10u": "m s-1", "10v": "m s-1",
         "tp": "mm/6h (water equivalent kg m-2)", "ssr": "J m-2/6h", "str": "J m-2/6h"}
REQUIRED = [*KEYS, "valid_time_utc", "field_kind", "tigge_value", "era5_value", "target_error", *NWP_COLUMNS]


def make_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Explicit allowlist: no label, target_error or learned context statistics."""
    issue = pd.to_datetime(frame.run_time_utc, utc=True)
    valid = pd.to_datetime(frame.valid_time_utc, utc=True)
    result = frame[["lead_time_hours", "latitude", "longitude", *NWP_COLUMNS]].astype(float).copy()
    result["raw_target"] = frame.tigge_value.to_numpy(dtype=float)
    for name, phase in (
        ("issue_month", (issue.dt.month - 1) / 12),
        ("issue_doy", (issue.dt.dayofyear - 1) / 365.25),
        ("issue_hour", issue.dt.hour / 24),
        ("valid_hour", valid.dt.hour / 24),
    ):
        result[f"{name}_sin"] = np.sin(2 * np.pi * phase)
        result[f"{name}_cos"] = np.cos(2 * np.pi * phase)
    if not np.isfinite(result.to_numpy()).all():
        raise ValueError("Nonfinite inference predictors")
    return result


def constrain(target: str, values: np.ndarray) -> np.ndarray:
    """Same guard for all corrected methods; RAW is exported unchanged."""
    values = np.asarray(values, dtype=float)
    return np.maximum(values, 0.0) if target in {"tp", "ssr"} else values

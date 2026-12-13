"""P2 agricultural-weather evaluation on the immutable historical test set.

This module deliberately evaluates only the stored 2023 TIGGE/ERA5 predictions.
It never downloads data, fits a MOS model, changes a release, or uses Open Data
IFS as if it were the historical TIGGE product.  Its FAO-56 calculation is a
paired, standard-pressure sensitivity calculation: surface pressure/elevation
are not retained in the frozen prediction file, so it is not a farm ET0 product.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd

from pipelines.weather.skill_evaluation import NON_NEGATIVE_TARGETS, SEASONS


TARGETS = ("10u", "10v", "2d", "2t", "ssr", "str", "tp")
METHODS = ("raw_tigge", "mos", "mos_constrained")
METHOD_COLUMNS = {"raw_tigge": "Raw TIGGE", "mos": "HGB operational"}
TIMEZONE_OFFSET_HOURS = 7
STANDARD_PRESSURE_KPA = 101.3
GAMMA_KPA_PER_C = 0.000665 * STANDARD_PRESSURE_KPA
WIND_10M_TO_2M = 4.87 / np.log(67.8 * 10.0 - 5.42)
RAIN_PRESENCE_THRESHOLD_KG_M2_6H = 0.1
ET0_FORMULA = (
    "FAO-56 daily Penman-Monteith: ET0=[0.408*Delta*(Rn-G)+gamma*"
    "900/(T+273)*u2*(es-ea)]/[Delta+gamma*(1+0.34*u2)]; G=0; "
    "Rn=sum(ssr+str)/1e6 MJ m-2 d-1; P=101.3 kPa standardized"
)
SOURCE_SCOPE = "Historical TIGGE ecmf/cf forecasts paired with ERA5; frozen 2023 test artifact only"


def _values(frame: pd.DataFrame, target: str, method: str) -> np.ndarray:
    if method == "era5":
        return frame.loc[frame.target == target, "era5_value"].to_numpy(dtype=float)
    base_method = "mos" if method == "mos_constrained" else method
    column = METHOD_COLUMNS[base_method]
    values = frame.loc[frame.target == target, column].to_numpy(dtype=float)
    return np.maximum(values, 0.0) if method == "mos_constrained" and target in NON_NEGATIVE_TARGETS else values


def _method_wide(frame: pd.DataFrame, method: str) -> pd.DataFrame:
    """Return seven target values on each immutable forecast identity."""

    keys = ["issue_time", "lead_time_hours", "latitude", "longitude", "valid_time"]
    work = frame[keys + ["target"]].copy()
    if method == "era5":
        work["value"] = frame["era5_value"].to_numpy(dtype=float)
    else:
        base_method = "mos" if method == "mos_constrained" else method
        work["value"] = frame[METHOD_COLUMNS[base_method]].to_numpy(dtype=float)
        if method == "mos_constrained":
            mask = work.target.isin(NON_NEGATIVE_TARGETS)
            work.loc[mask, "value"] = work.loc[mask, "value"].clip(lower=0.0)
    wide = work.pivot(index=keys, columns="target", values="value").reset_index()
    missing = set(TARGETS) - set(wide.columns)
    if missing:
        raise ValueError(f"Missing targets in wide historical input: {sorted(missing)}")
    return wide


def _saturation_vapour_pressure(temperature_c: pd.Series | np.ndarray) -> pd.Series | np.ndarray:
    return 0.6108 * np.exp((17.27 * temperature_c) / (temperature_c + 237.3))


def _daily_et0(wide: pd.DataFrame) -> pd.DataFrame:
    """Aggregate four preceding six-hour intervals into a complete local day.

    `ssr` and `str` are six-hour energy accumulations (J m-2); their interval
    sums are used as net radiation.  Temperatures, dew point and vector wind
    are instantaneous valid-time fields and are averaged after deriving wind
    speed.  Partial first/last local days are excluded instead of silently
    treating two or three values as a day.
    """

    data = wide.copy()
    local_time = data["valid_time"] + pd.Timedelta(hours=TIMEZONE_OFFSET_HOURS)
    data["local_day"] = local_time.dt.floor("D")
    data["wind10"] = np.hypot(data["10u"], data["10v"])
    keys = ["issue_time", "latitude", "longitude", "local_day"]
    counts = data.groupby(keys, observed=True).size().rename("interval_count")
    complete_keys = counts[counts == 4].index
    grouped = data.groupby(keys, observed=True)
    daily = grouped.agg(
        lead_start_hours=("lead_time_hours", "min"),
        lead_end_hours=("lead_time_hours", "max"),
        tmean_k=("2t", "mean"),
        tmin_k=("2t", "min"),
        tmax_k=("2t", "max"),
        dew_k=("2d", "mean"),
        wind10_m_s=("wind10", "mean"),
        rn_j_m2=("ssr", "sum"),
        rl_j_m2=("str", "sum"),
        interval_count=("2t", "size"),
    ).loc[complete_keys].reset_index()
    daily["tmean_c"] = daily.tmean_k - 273.15
    daily["tmin_c"] = daily.tmin_k - 273.15
    daily["tmax_c"] = daily.tmax_k - 273.15
    daily["dew_c"] = daily.dew_k - 273.15
    daily["u2_m_s"] = daily.wind10_m_s * WIND_10M_TO_2M
    daily["es_kpa"] = (_saturation_vapour_pressure(daily.tmin_c) + _saturation_vapour_pressure(daily.tmax_c)) / 2.0
    daily["ea_kpa"] = _saturation_vapour_pressure(daily.dew_c)
    daily["delta_kpa_per_c"] = 4098.0 * _saturation_vapour_pressure(daily.tmean_c) / np.square(daily.tmean_c + 237.3)
    daily["rn_mj_m2_day"] = (daily.rn_j_m2 + daily.rl_j_m2) / 1_000_000.0
    numerator = (
        0.408 * daily.delta_kpa_per_c * daily.rn_mj_m2_day
        + GAMMA_KPA_PER_C * (900.0 / (daily.tmean_c + 273.0)) * daily.u2_m_s * (daily.es_kpa - daily.ea_kpa)
    )
    denominator = daily.delta_kpa_per_c + GAMMA_KPA_PER_C * (1.0 + 0.34 * daily.u2_m_s)
    daily["et0_unclipped_mm_day"] = numerator / denominator
    daily["et0_mm_day"] = daily.et0_unclipped_mm_day.clip(lower=0.0)
    daily["season"] = pd.Categorical(
        daily.local_day.dt.month.map(SEASONS), categories=["DJF", "MAM", "JJA", "SON"], ordered=True
    )
    return daily


def _joined_daily(frame: pd.DataFrame, bad_ssr_leads: set[int]) -> pd.DataFrame:
    daily = {method: _daily_et0(_method_wide(frame, method)) for method in (*METHODS, "era5")}
    # Every complete local day contains two of the alternating SSR lead bins
    # where P1 found MOS worse than RAW.  Isolating their impact therefore
    # requires a component substitution, not merely grouping days as "bad".
    # These are attribution diagnostics, never forecast products.
    raw_wide = _method_wide(frame, "raw_tigge")
    era5_wide = _method_wide(frame, "era5")
    mos_wide = _method_wide(frame, "mos_constrained")
    bad_mask = mos_wide.lead_time_hours.isin(bad_ssr_leads)
    for label, donor in (("mos_constrained_raw_ssr_bad_bins_counterfactual", raw_wide), ("mos_constrained_era5_ssr_bad_bins_counterfactual", era5_wide)):
        hybrid = mos_wide.copy()
        hybrid.loc[bad_mask, "ssr"] = donor.loc[bad_mask, "ssr"].to_numpy()
        daily[label] = _daily_et0(hybrid)
    keys = ["issue_time", "latitude", "longitude", "local_day"]
    reference = daily.pop("era5")[keys + ["et0_mm_day"]].rename(columns={"et0_mm_day": "era5_et0_mm_day"})
    for method, values in daily.items():
        rename = {
            "et0_mm_day": f"{method}_et0_mm_day",
            "rn_mj_m2_day": f"{method}_rn_mj_m2_day",
            "lead_start_hours": f"{method}_lead_start_hours",
            "lead_end_hours": f"{method}_lead_end_hours",
            "season": f"{method}_season",
        }
        reference = reference.merge(values[keys + list(rename)].rename(columns=rename), on=keys, how="inner", validate="one_to_one")
    reference["lead_start_hours"] = reference.raw_tigge_lead_start_hours.astype(int)
    reference["lead_end_hours"] = reference.raw_tigge_lead_end_hours.astype(int)
    reference["season"] = reference.raw_tigge_season
    return reference


def _metrics(prediction: np.ndarray, reference: np.ndarray) -> dict[str, float | int]:
    finite = np.isfinite(prediction) & np.isfinite(reference)
    prediction, reference = prediction[finite], reference[finite]
    if not len(prediction):
        return {"n": 0, "mae_mm_day": np.nan, "rmse_mm_day": np.nan, "bias_mm_day": np.nan}
    error = prediction - reference
    return {
        "n": int(len(prediction)),
        "mae_mm_day": float(np.mean(np.abs(error))),
        "rmse_mm_day": float(np.sqrt(np.mean(np.square(error)))),
        "bias_mm_day": float(np.mean(error)),
    }


def _et0_records(daily: pd.DataFrame) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    groupings: list[tuple[str, str | None]] = [
        ("overall", None), ("daily_lead_start_hours", "lead_start_hours"), ("valid_time_season", "season")
    ]
    for grouping, column in groupings:
        groups = [("ALL", daily)] if column is None else [(str(name), part) for name, part in daily.groupby(column, observed=True, sort=True)]
        for group_value, part in groups:
            raw = _metrics(part.raw_tigge_et0_mm_day.to_numpy(), part.era5_et0_mm_day.to_numpy())
            for method in METHODS:
                values = _metrics(part[f"{method}_et0_mm_day"].to_numpy(), part.era5_et0_mm_day.to_numpy())
                records.append({
                    "experiment": "historical_tigge_era5_2023_only",
                    "metric_type": "daily_fao56_pm_standard_pressure_sensitivity",
                    "grouping": grouping,
                    "group_value": group_value,
                    "method": method,
                    **values,
                    "rmse_skill_vs_raw": 0.0 if method == "raw_tigge" else 1.0 - (values["rmse_mm_day"] / raw["rmse_mm_day"]),
                    "source": SOURCE_SCOPE,
                    "sample_definition": "complete four 6-hour intervals in Asia/Ho_Chi_Minh local day; 18 historical grid points",
                    "formula": ET0_FORMULA,
                    "pressure_assumption": "101.3 kPa fixed because frozen predictions retain no surface pressure/elevation",
                    "interpretation_limit": "paired forcing comparison only; ERA5-derived ET0 is not field measurement or irrigation requirement",
                })
    # Counterfactual records quantify the sensitivity to exactly the thirty
    # problematic SSR lead bins reported by P1.  The ERA5-donor result is an
    # upper-bound attribution diagnostic, not something a forecast system can
    # know at issue time; the RAW-donor result is the deployable comparison.
    raw = _metrics(daily.raw_tigge_et0_mm_day.to_numpy(), daily.era5_et0_mm_day.to_numpy())
    for method in ("mos_constrained", "mos_constrained_raw_ssr_bad_bins_counterfactual", "mos_constrained_era5_ssr_bad_bins_counterfactual"):
        values = _metrics(daily[f"{method}_et0_mm_day"].to_numpy(), daily.era5_et0_mm_day.to_numpy())
        records.append({
            "experiment": "historical_tigge_era5_2023_only",
            "metric_type": "ssr_bad_lead_counterfactual_attribution",
            "grouping": "all_complete_local_days",
            "group_value": "30 alternating SSR MOS-worse lead bins",
            "method": method,
            **values,
            "rmse_skill_vs_raw": 1.0 - (values["rmse_mm_day"] / raw["rmse_mm_day"]),
            "source": SOURCE_SCOPE,
            "sample_definition": "91,980 complete local forecast days; each contains two P1 SSR MOS-worse bins",
            "formula": ET0_FORMULA,
            "pressure_assumption": "101.3 kPa fixed because frozen predictions retain no surface pressure/elevation",
            "interpretation_limit": "Counterfactual attribution only. ERA5-SSR donor uses future reference and is not operational; RAW-SSR donor is a baseline sensitivity check.",
        })
    return records


def _contingency(predicted: np.ndarray, observed: np.ndarray) -> dict[str, float | int]:
    hits = int(np.count_nonzero(predicted & observed))
    misses = int(np.count_nonzero(~predicted & observed))
    false_alarms = int(np.count_nonzero(predicted & ~observed))
    correct_negatives = int(np.count_nonzero(~predicted & ~observed))
    return {
        "n": int(len(predicted)), "hits": hits, "misses": misses, "false_alarms": false_alarms, "correct_negatives": correct_negatives,
        "pod": hits / (hits + misses) if hits + misses else np.nan,
        "far": false_alarms / (hits + false_alarms) if hits + false_alarms else np.nan,
        "csi": hits / (hits + misses + false_alarms) if hits + misses + false_alarms else np.nan,
    }


def _risk_records(frame: pd.DataFrame) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    configs = [
        ("rain_presence_for_review", "tp", lambda values: values >= RAIN_PRESENCE_THRESHOLD_KG_M2_6H,
         "0.1 kg m-2 per 6 h P1 meteorological presence threshold", "non_crop_weather_signal",
         "Weather signal only; not a crop-damage or automatic irrigation-deferral threshold."),
        ("lettuce_temperature_reference_above_25c", "2t", lambda values: values - 273.15 > 25.0,
         "Published V2 fact 85b479d7-f81d-4b75-a2ac-69784551ba6e: lettuce grows well at 15-25 C", "CROP_GENERAL_reference_comparison",
         "Outside-reference comparison only; source does not establish an age-specific stress threshold."),
        ("upland_water_spinach_temperature_reference_outside_25_30c", "2t", lambda values: (values - 273.15 < 25.0) | (values - 273.15 > 30.0),
         "Published V2 fact 63d02b2b-ab86-4362-a08b-7e1e52159d5e: 25-30 C suitable growth context", "CROP_GENERAL_reference_comparison",
         "Outside-reference comparison only; source does not establish damage, age-specific stress, or an action threshold."),
    ]
    for name, target, event, threshold, scope, limitation in configs:
        target_frame = frame.loc[frame.target == target]
        observed = event(target_frame.era5_value.to_numpy(dtype=float))
        for method in METHODS:
            predicted = event(_values(frame, target, method))
            records.append({
                "experiment": "historical_tigge_era5_2023_only",
                "event_name": name,
                "target": target,
                "method": method,
                **_contingency(predicted, observed),
                "threshold_or_source": threshold,
                "scope": scope,
                "source": SOURCE_SCOPE,
                "temporal_basis": "six-hour interval; accumulated preceding interval for tp, valid-time instantaneous field for 2t",
                "metrics_definition": "POD=hits/(hits+misses); FAR=false_alarms/(hits+false_alarms); CSI=hits/(hits+misses+false_alarms)",
                "interpretation_limit": limitation,
            })
    for event_name, reason in (
        ("wind_crop_risk", "No published V2 crop-specific wind threshold/action; 10 m wind cannot establish canopy exposure."),
        ("soil_water_or_irrigation_need", "No root-zone soil moisture, irrigation, effective rainfall, soil texture, or approved age/stage Kc assignment."),
        ("rain_based_irrigation_deferral", "Rain-presence skill is reported above, but no source-supported crop/stage/soil rule permits automatic deferral."),
    ):
        records.append({
            "experiment": "historical_tigge_era5_2023_only", "event_name": event_name, "target": "NOT_EVALUATED", "method": "NOT_EVALUATED",
            "n": 0, "hits": "", "misses": "", "false_alarms": "", "correct_negatives": "", "pod": "", "far": "", "csi": "",
            "threshold_or_source": "No valid published threshold", "scope": "NOT_EVALUATED", "source": SOURCE_SCOPE,
            "temporal_basis": "", "metrics_definition": "", "interpretation_limit": reason,
        })
    return records


def _scenario_records() -> list[dict[str, object]]:
    """Logical use cases tied only to the 14 actually published V2 facts."""

    cases = [
        ("cai_xanh", 7, "No observed stage supplied", "AGE_SPECIFIC experimental transplant timing at DAS 7", "e25c5bd7-525d-4817-bac8-5785cbea8ade", "Do not turn the experimental transplant protocol into a weather or irrigation rule.", "PARTIAL"),
        ("cai_xanh", 12, "No observed stage supplied", "Rain forecast / seasonal context", "b27ece63-2da1-43f8-86e5-f7374997c5ad", "General rainy-season protection context can be cited only if season/field conditions are established; no rainfall amount or age-specific action.", "PARTIAL"),
        ("cai_xanh", 25, "No observed stage supplied", "Temperature, wind, water-demand query", "", "No published age-specific weather threshold, Kc, soil-water or wind evidence supports a recommendation.", "NOT_EVALUATED"),
        ("xa_lach", 5, "No observed stage supplied", "2 m temperature above/below 15-25 C reference", "85b479d7-f81d-4b75-a2ac-69784551ba6e", "Report as CROP_GENERAL reference comparison only; not stress by age.", "PARTIAL"),
        ("xa_lach", 15, "No stage inferred from age", "Rain forecast and root-zone moisture question", "05ca95c5-fbf4-462a-b444-6e5dcb28c7eb;09dd608f-ba3b-477d-af0d-a9ecd4f74cf5", "Rainy-season protection and soil-moisture context may be cited; forecast RH/rain cannot infer field capacity or flooding.", "PARTIAL"),
        ("xa_lach", 30, "Stage may be used only if observed: TWO_TO_THREE_TRUE_LEAVES / POST_TRANSPLANT_ESTABLISHMENT", "Post-transplant moisture query", "420b1aeb-43f2-4068-a908-78b369e8b65c", "Only if stage is observed; statement says daily adequate moisture but gives no volume or soil threshold.", "PARTIAL"),
        ("rau_muong", 10, "No observed stage supplied", "Temperature within/outside 25-30 C source context", "63d02b2b-ab86-4362-a08b-7e1e52159d5e", "CROP_GENERAL reference comparison only; no age-specific stress or irrigation inference.", "PARTIAL"),
        ("rau_muong", 20, "Do not infer FOUR_TO_FIVE_LEAVES", "Rain/wind/light or drainage query", "403e341d-f52d-4d41-b308-aa4d5238aa5c", "Raised-bed rainy-season context can be cited conditionally; no numeric rain/wind threshold or stage mapping.", "PARTIAL"),
        ("rau_muong", 30, "FOUR_TO_FIVE_LEAVES only if directly observed", "Water-demand / thinning query", "0ebfc471-d58a-4f1d-a096-74cbf227315d;c37ab38b-9d14-49ca-9cca-1f5a862ba036", "Use stage fact only with observed leaves; upland-water context provides no rate, interval or soil condition.", "PARTIAL"),
    ]
    return [{
        "scenario_id": f"P2-{index:02d}", "crop_id": crop, "age_days": age, "weather_input_type": weather,
        "stage_handling": stage, "published_v2_fact_ids": ids, "permitted_conclusion": conclusion,
        "prohibited_conclusion": "No automatic ETc/irrigation volume, no age-specific stress band, no inferred stage, and no field-effect claim.",
        "evaluation_status": status, "data_basis": "Published V2 facts and historical weather-evaluation scope; no farm labels or soil observations.",
    } for index, (crop, age, stage, weather, ids, conclusion, status) in enumerate(cases, start=1)]


def _write(path: Path, records: list[dict[str, object]]) -> None:
    if not records:
        raise ValueError(f"No output rows for {path}")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def evaluate(predictions: Path, output_dir: Path, p1_by_lead: Path) -> dict[str, object]:
    output_dir.mkdir(parents=True, exist_ok=True)
    frame = pd.read_parquet(predictions)
    required = {"target", "issue_time", "lead_time_hours", "latitude", "longitude", "era5_value", "Raw TIGGE", "HGB operational"}
    if missing := required - set(frame.columns):
        raise ValueError(f"Test predictions lack columns: {sorted(missing)}")
    frame = frame.copy()
    frame["issue_time"] = pd.to_datetime(frame.issue_time, utc=True)
    frame["valid_time"] = frame.issue_time + pd.to_timedelta(frame.lead_time_hours, unit="h")
    if set(frame.target.unique()) != set(TARGETS) or frame.duplicated(["target", "issue_time", "lead_time_hours", "latitude", "longitude"]).any():
        raise ValueError("Historical input does not have the expected unique seven-target identity.")
    if frame.issue_time.min().year != 2023 or frame.issue_time.max().year != 2023:
        raise ValueError("P2 only accepts the frozen 2023 historical test predictions.")
    p1 = pd.read_csv(p1_by_lead)
    bad_ssr_leads = set(p1.loc[(p1.target == "ssr") & (p1.method == "mos_constrained") & (p1.rmse_skill_vs_raw < 0), "group_value"].astype(int))
    daily = _joined_daily(frame, bad_ssr_leads)
    et0_records = _et0_records(daily)
    risk_records = _risk_records(frame)
    scenarios = _scenario_records()
    _write(output_dir / "P2_et0_comparison.csv", et0_records)
    _write(output_dir / "P2_risk_event_metrics.csv", risk_records)
    _write(output_dir / "P2_crop_scenarios.csv", scenarios)
    overall = next(row for row in et0_records if row["grouping"] == "overall" and row["method"] == "mos_constrained")
    return {"historical_rows": len(frame), "daily_samples": len(daily), "bad_ssr_lead_bins": len(bad_ssr_leads), "mos_constrained_et0_rmse_skill": overall["rmse_skill_vs_raw"], "output_dir": str(output_dir)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate paired FAO-56 ET0 sensitivity and agricultural-use boundaries on frozen P1 data.")
    parser.add_argument("--predictions", type=Path, default=Path("artifacts/weather/research/test_predictions.parquet"))
    parser.add_argument("--p1-by-lead", type=Path, default=Path("docs/weather/mos_validation/P1_skill_by_lead.csv"))
    parser.add_argument("--output-dir", type=Path, default=Path("docs/agro_weather"))
    arguments = parser.parse_args()
    print(json.dumps(evaluate(arguments.predictions, arguments.output_dir, arguments.p1_by_lead), sort_keys=True))


if __name__ == "__main__":
    main()

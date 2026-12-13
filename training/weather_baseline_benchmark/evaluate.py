"""Paired metrics, precipitation contingencies, uncertainty, plots and CSV report."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .data import fingerprint, now, write_json
from .features import KEYS, UNITS

METHODS = ("RAW", "BIAS", "RIDGE", "HGB")


def continuous(reference, prediction) -> dict:
    error = np.asarray(prediction, dtype=float) - np.asarray(reference, dtype=float)
    if len(error) == 0 or not np.isfinite(error).all():
        raise ValueError("Metrics need finite paired samples")
    return {"n": len(error), "mae": float(np.abs(error).mean()),
            "rmse": float(np.sqrt(np.square(error).mean())), "bias": float(error.mean())}


def ratio_skill(value: float, baseline: float) -> float:
    return 1 - value / baseline if baseline else np.nan


def events(reference, prediction, threshold: float) -> dict:
    observed, forecast = np.asarray(reference) >= threshold, np.asarray(prediction) >= threshold
    h, m = int(np.sum(observed & forecast)), int(np.sum(observed & ~forecast))
    f, c = int(np.sum(~observed & forecast)), int(np.sum(~observed & ~forecast))
    n = h + m + f + c
    random = (h + m) * (h + f) / n if n else np.nan
    def div(a, b):
        return a / b if b else np.nan
    return {"n": n, "hits": h, "misses": m, "false_alarms": f, "correct_negatives": c,
            "observed_events": h + m, "pod": div(h, h + m), "far": div(f, h + f),
            "csi": div(h, h + m + f), "ets": div(h - random, h + m + f - random)}


def validate_predictions(frame: pd.DataFrame, manifest: dict) -> None:
    needed = [*KEYS, "valid_time_utc", "tigge_value", "era5_value", *METHODS]
    if set(needed) - set(frame) or frame.empty or frame[needed].isna().any().any():
        raise ValueError("Incomplete prediction columns or missing values")
    if frame.duplicated(KEYS).any():
        raise ValueError("Duplicate prediction identities")
    if set(frame.target) != set(manifest["config"]["targets"]):
        raise ValueError("Prediction file must contain all seven targets")
    if not np.isfinite(frame[["tigge_value", "era5_value", *METHODS]].to_numpy(float)).all():
        raise ValueError("Prediction has nonfinite values; pairwise row dropping is forbidden")
    if not np.array_equal(frame.RAW.to_numpy(), frame.tigge_value.to_numpy()):
        raise ValueError("RAW was changed")
    start, end = map(pd.Timestamp, manifest["split"]["test"])
    issue = pd.to_datetime(frame.run_time_utc, utc=True)
    if not (issue.ge(start) & issue.lt(end)).all():
        raise ValueError("Predictions outside historical evaluation window")
    valid = pd.to_datetime(frame.valid_time_utc, utc=True)
    if not valid.eq(issue + pd.to_timedelta(frame.lead_time_hours, unit="h")).all():
        raise ValueError("Misaligned prediction valid times")
    digest = hashlib.sha256(pd.util.hash_pandas_object(frame[KEYS], index=False).to_numpy(np.uint64).tobytes()).hexdigest()
    if digest != manifest["evaluation_cohort_sha256"]:
        raise ValueError("Evaluation cohort differs from manifest")
    for target, group in frame.groupby("target", observed=True):
        if len(group) != manifest["rows_by_target"][target]["test"]:
            raise ValueError("Prediction row count differs from manifest")


def block_bootstrap(frame: pd.DataFrame, config: dict) -> list[dict]:
    """Paired 30-day issue-block resampling; preserve all lead/grid errors."""
    rng = np.random.default_rng(config["seed"])
    issue = pd.to_datetime(frame.run_time_utc, utc=True)
    block = ((issue - issue.min()).dt.total_seconds() // (86400 * config["bootstrap_block_days"])).astype(int)
    n = frame.groupby(block).size().to_numpy(float)
    error = {method: np.square(frame[method].to_numpy(float) - frame.era5_value.to_numpy(float)) for method in METHODS}
    sums = {method: pd.Series(values, index=frame.index).groupby(block).sum().to_numpy() for method, values in error.items()}
    if len(n) < 2:
        return [{"baseline": method, "blocks": len(n), "repeats": 0, "delta_rmse_hgb_minus_baseline":
                 np.sqrt(error["HGB"].mean()) - np.sqrt(error[method].mean()), "ci_low": np.nan, "ci_high": np.nan}
                for method in METHODS[:-1]]
    draws = rng.integers(0, len(n), size=(config["bootstrap_repeats"], len(n)))
    sampled_n = n[draws].sum(axis=1)
    hgb = np.sqrt(sums["HGB"][draws].sum(axis=1) / sampled_n)
    rows = []
    for method in METHODS[:-1]:
        delta = hgb - np.sqrt(sums[method][draws].sum(axis=1) / sampled_n)
        rows.append({"baseline": method, "blocks": len(n), "repeats": len(draws),
                     "delta_rmse_hgb_minus_baseline": float(np.sqrt(error["HGB"].mean()) - np.sqrt(error[method].mean())),
                     "ci_low": float(np.quantile(delta, .025)), "ci_high": float(np.quantile(delta, .975))})
    return rows


def et0_comparison(frame: pd.DataFrame, output: Path) -> dict:
    # Reuse the existing P2 FAO-56 standard-pressure sensitivity implementation.
    from pipelines.weather.agro_weather_evaluation import _daily_et0
    keys = ["run_time_utc", "lead_time_hours", "latitude", "longitude", "valid_time_utc"]
    join = ["issue_time", "latitude", "longitude", "local_day"]
    daily = {}
    forcing_targets = ["2t", "2d", "10u", "10v", "ssr", "str"]
    for method in (*METHODS, "era5_value"):
        wide = frame.loc[frame.target.isin(forcing_targets)].pivot(index=keys, columns="target", values=method).reset_index()
        missing = wide[forcing_targets].isna().any(axis=1)
        if missing.any():
            raise ValueError("Different target cohorts in ET0 forcing")
        wide = wide.rename(columns={"run_time_utc": "issue_time", "valid_time_utc": "valid_time"})
        result = _daily_et0(wide)
        daily[method] = result[join + ["et0_mm_day"]].rename(columns={"et0_mm_day": method})
    merged = daily["era5_value"]
    for method in METHODS:
        merged = merged.merge(daily[method], on=join, how="inner", validate="one_to_one")
    merged.to_parquet(output / "et0_daily_predictions.parquet", index=False)
    records = []
    if not merged.empty:
        raw = continuous(merged.era5_value, merged.RAW)
        for method in METHODS:
            metrics = continuous(merged.era5_value, merged[method])
            records.append({"method": method, **metrics, "unit": "mm/day",
                            "rmse_skill_vs_raw": ratio_skill(metrics["rmse"], raw["rmse"]),
                            "reference": "ERA5-derived FAO56 sensitivity; not field measurements"})
    pd.DataFrame(records, columns=["method", "n", "mae", "rmse", "bias", "unit", "rmse_skill_vs_raw", "reference"]).to_csv(output / "et0_metrics.csv", index=False)
    return {"status": "CALCULATED" if records else "NO_COMPLETE_DAYS", "paired_days": len(merged),
            "method": "Existing P2 _daily_et0: FAO56 PM, P=101.3kPa, G=0, same formula for all methods",
            "limitations": "Coarse six-hour end-time samples grouped into local days; radiation intervals can straddle midnight; sampled Tmin/Tmax and standard pressure. ERA5-derived sensitivity, not measured farm ET0. No ETc or irrigation volume."}


def plots(output: Path, targets: list[str], smoke: bool) -> None:
    metrics = pd.read_csv(output / "metrics_by_target.csv")
    lead = pd.read_csv(output / "metrics_by_target_and_lead.csv")
    rain = pd.read_csv(output / "precipitation_events.csv")
    label = "SMOKE — KHÔNG DÙNG LÀM KẾT QUẢ KHÓA LUẬN" if smoke else "Historical development test 2023 — not blind"
    chart_units = {"2t": "K", "2d": "K", "10u": "m/s", "10v": "m/s", "tp": "mm/6h", "ssr": "J/m²/6h", "str": "J/m²/6h"}
    fig, axes = plt.subplots(2, 4, figsize=(16, 8))
    for ax, target in zip(axes.flat, targets):
        part = metrics.loc[metrics.target.eq(target)].set_index("method").loc[list(METHODS)]
        ax.bar(METHODS, part.rmse, color=["#6b7280", "#e6a23c", "#3182bd", "#238b45"])
        ax.set_title(f"{target} | n={int(part.n.iloc[0]):,}")
        ax.set_ylabel(f"RMSE ({chart_units[target]})")
        ax.tick_params(axis="x", rotation=20)
    axes.flat[-1].axis("off")
    fig.suptitle(label)
    fig.tight_layout()
    fig.savefig(output / "baseline_comparison.png", dpi=150)
    plt.close(fig)
    fig, axes = plt.subplots(2, 4, figsize=(16, 8))
    for ax, target in zip(axes.flat, targets):
        for method in METHODS:
            part = lead.loc[lead.target.eq(target) & lead.method.eq(method)]
            ax.plot(part.lead_time_hours, part.rmse, label=method)
        ax.set_title(target)
        ax.set_xlabel("Lead (h)")
        ax.set_ylabel(f"RMSE ({chart_units[target]})")
    axes.flat[-1].axis("off")
    axes.flat[0].legend()
    fig.suptitle(label)
    fig.tight_layout()
    fig.savefig(output / "lead_time_comparison.png", dpi=150)
    plt.close(fig)
    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    for ax, metric in zip(axes.flat, ("pod", "far", "csi", "ets")):
        for method in METHODS:
            part = rain.loc[rain.method.eq(method)]
            ax.plot(part.threshold_mm_6h, part[metric], marker="o", label=method)
        ax.set_title(metric.upper())
        ax.set_xlabel("Rain threshold (mm/6h)")
        ax.grid(alpha=.2)
    axes.flat[0].legend()
    fig.suptitle(label)
    fig.tight_layout()
    fig.savefig(output / "precipitation_events.png", dpi=150)
    plt.close(fig)


def markdown_table(frame: pd.DataFrame) -> str:
    # No optional tabulate dependency in the Kaggle package.
    headers = list(map(str, frame.columns))
    rows = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for values in frame.itertuples(index=False, name=None):
        rows.append("| " + " | ".join(f"{v:.6g}" if isinstance(v, (float, np.floating)) else str(v).replace("|", "/") for v in values) + " |")
    return "\n".join(rows)


def report(output: Path, manifest: dict) -> None:
    # All numerical result tables and conclusions below are derived from CSV.
    inventory = pd.read_csv(output / "dataset_inventory.csv")
    metrics = pd.read_csv(output / "metrics_by_target.csv")
    events_table = pd.read_csv(output / "precipitation_events.csv")
    uncertainty = pd.read_csv(output / "paired_uncertainty.csv")
    et0 = pd.read_csv(output / "et0_metrics.csv")
    table = metrics.pivot(index=["target", "unit", "n"], columns="method", values="rmse").reset_index()
    wins = []
    for target, group in metrics.groupby("target"):
        by_method = group.set_index("method")
        if all(by_method.loc["HGB", "rmse"] < by_method.loc[method, "rmse"] for method in ("BIAS", "RIDGE")):
            wins.append(target)
    smoke = manifest["profile"] == "smoke"
    conclusion = ("Smoke chỉ xác nhận đường chạy và định dạng artifact. Không kiểm định giả thuyết và không dùng các số dưới đây làm kết quả khoa học."
                  if smoke else f"Trên cùng mẫu test lịch sử, HGB có RMSE thấp hơn cả Bias và Ridge ở {len(wins)}/7 target: {', '.join(wins) or 'không có'}. Đây là kết quả mô tả trên tập đã được xem, chưa chứng minh khả năng khái quát độc lập. Các target không vượt baseline được giữ nguyên trong bảng.")
    hgb_events = events_table.loc[events_table.method.eq("HGB")].set_index("threshold_mm_6h")
    raw_events = events_table.loc[events_table.method.eq("RAW")].set_index("threshold_mm_6h")
    worse = [str(t) for t in hgb_events.index if hgb_events.loc[t, "csi"] < raw_events.loc[t, "csi"] or hgb_events.loc[t, "ets"] < raw_events.loc[t, "ets"]]
    parameters = [{"target": target, "method": method, "parameters": json.dumps(params, ensure_ascii=False, sort_keys=True)}
                  for target, methods in manifest["selected_parameters"].items() for method, params in methods.items()]
    text = f"""# Đối chứng hiệu chỉnh ECMWF TIGGE — {manifest['profile']}

**Trạng thái: {manifest['status']}**  
Tạo UTC: {now()} · seed {manifest['seed']} · cohort `{manifest['cohort_sha256']}`.

## 1. Câu hỏi và giả thuyết

HGB học sai lệch phi tuyến có vượt RAW, Mean Bias Correction và Ridge trên cùng cặp TIGGE–ERA5 hay không? Giả thuyết cần dữ liệu full để đánh giá; không mặc định HGB thắng.

## 2. Dữ liệu và chia tập

{manifest['source']}. Train 2018–2021; validation từ 16/01/2022 đến hết 2022; test lịch sử từ 16/01/2023 đến hết 2023. Issue time quyết định split; embargo 360 giờ sau cuối train/validation, valid time không chồng nhau. Dữ liệu sau 2023 được kiểm kê nhưng không fit hoặc chọn trong benchmark này.

{markdown_table(inventory.loc[inventory.split.ne('excluded'), ['target','split','rows','issues','grids','absent_grid_lead_pairs','issue_min','issue_max']])}

Source gaps được kê trong dataset_manifest. Các cặp thiếu đã bị lọc trong Gold được báo riêng, không điền 0. Mẫu đánh giá của bốn phương pháp giống hệt nhau trên từng target; số mẫu thực dùng ở các bảng kết quả. Hash từng partition, phiên bản thư viện và hash code nằm trong manifest/checksums.

## 3. Thuật toán, đặc trưng và tham số

RAW giữ dự báo gốc. Bias học trung bình ERA5−RAW trên train, chọn global/theo lead bằng validation. Ridge dùng StandardScaler fit train và hồi quy residual; HGB dùng cùng danh sách 27 predictor NWP/lịch/vị trí, không có ERA5 hoặc residual trong X. Cả hai chuẩn hóa đích bằng độ lệch chuẩn residual train. HGB tắt early stopping để không tạo random validation nội bộ. Pilot cap được ghi trong locked_selection; full fit lại trên toàn train, giữ nguyên cấu hình đã khóa.

{markdown_table(pd.DataFrame(parameters))}

Tất cả phương pháp hiệu chỉnh dùng chung ràng buộc tp/ssr không âm. RAW không bị sửa. Không có identity fallback theo điểm test, không ghép target thắng sau test thành model vận hành. V14: {manifest['v14_assessment']['reason']}.

## 4. Độ đo

Sai số e=forecast−ERA5; MAE=mean(abs(e)); RMSE=sqrt(mean(e²)); Bias=mean(e); skill=1−metric_method/metric_RAW. RMSE/MAE càng nhỏ càng tốt; skill dương là cải thiện. Nhiệt độ đánh giá ở K (sai số bằng °C), gió m/s, mưa mm/6h, bức xạ J/m²/6h; str giữ dấu.

Mưa tại 0,1/1/5/10 mm/6h: H=hit, M=miss, F=false alarm, C=correct negative. POD=H/(H+M), FAR=F/(H+F), CSI=H/(H+M+F), ETS=(H−Hr)/(H+M+F−Hr), Hr=(H+M)(H+F)/N. Mẫu số 0 trả thiếu, không báo thành điểm hoàn hảo. Không có nhánh xác suất nên không báo Brier/calibration.

## 5. Kết quả bảy biến — RMSE

{markdown_table(table)}

MAE, Bias, MAE skill và RMSE skill đầy đủ: metrics_by_target.csv. Đây là RMSE theo đơn vị riêng từng target; không cộng RMSE bức xạ với nhiệt độ.

![So sánh](baseline_comparison.png)

## 6. Theo lead time

metrics_by_target_and_lead.csv lưu cùng mẫu theo từng lead 6–360 h; không bỏ lead có skill âm.

![Theo lead](lead_time_comparison.png)

## 7. Sự kiện mưa

{markdown_table(events_table[['method','threshold_mm_6h','n','hits','misses','false_alarms','correct_negatives','pod','far','csi','ets']])}

Ngưỡng HGB có CSI hoặc ETS kém RAW: {', '.join(worse) or 'không thấy trong các giá trị xác định'}. Phải đọc cả FAR/POD và số sự kiện; không suy chất lượng sự kiện chỉ từ RMSE. Pilot chọn amount bằng RMSE, không tối ưu riêng CSI/ETS. Ngưỡng cố định trước khi mở test, không phải ngưỡng tưới.

![Sự kiện mưa](precipitation_events.png)

## 8. HGB có vượt baseline đơn giản không?

{conclusion}

## 9. Độ bất định và giới hạn

Bootstrap ghép cặp theo block issue {manifest['config']['bootstrap_block_days']} ngày, giữ nguyên các lead/grid trong block; {manifest['config']['bootstrap_repeats']} lần, CI percentile 95%. Delta RMSE=HGB−baseline; âm là HGB tốt hơn. CI thiếu khi có dưới hai block. Không coi các grid/lead là quan sát độc lập, không dùng CI để chọn lại model trên test; chưa hiệu chỉnh so sánh nhiều target và block bootstrap không giải quyết mọi phụ thuộc khí tượng.

{markdown_table(uncertainty)}

Test 2023 đã được xem trong quá trình phát triển/P1/P2, nên là historical development test, không phải blind independent test. Missing months, thay đổi hệ thống ECMWF theo thời gian, một năm kiểm tra và reference ERA5 hạn chế suy rộng. Thống kê scaler, residual scale và bias chỉ fit train; validation chỉ chọn trong lưới đã khai báo. Benchmark không chứng minh skill Open Data IFS vận hành, lợi ích ngoài đồng hoặc vượt nghiên cứu khác dùng cohort khác.

### ET0 dẫn xuất

{manifest['et0']['limitations']}

{markdown_table(et0)}

## 10. Kết luận và sử dụng trong khóa luận

{conclusion}

Chỉ dùng metrics full có manifest Kaggle và checksum đạt để báo kết quả thực nghiệm mới; inventory hiện có là bằng chứng dữ liệu thật. Smoke/pilot, kết quả P1/P2 và V14 không được đổi nhãn thành kết quả full mới. Model vận hành không được thay thế hoặc promote bởi benchmark.
"""
    (output / "experiment_summary.md").write_text(text, encoding="utf-8")


def evaluate(output: Path) -> None:
    manifest = json.loads((output / "experiment_manifest.json").read_text(encoding="utf-8"))
    frame = pd.read_parquet(output / "predictions_test.parquet")
    validate_predictions(frame, manifest)
    records, lead_records, event_records, event_lead_records, uncertainty = [], [], [], [], []
    for target, group in frame.groupby("target", observed=True):
        for lead, part in [(None, group), *list(group.groupby("lead_time_hours", observed=True))]:
            raw = continuous(part.era5_value, part.RAW)
            for method in METHODS:
                result = continuous(part.era5_value, part[method])
                row = {"target": target, "method": method, "unit": UNITS[target], **result,
                       "rmse_skill_vs_raw": ratio_skill(result["rmse"], raw["rmse"]),
                       "mae_skill_vs_raw": ratio_skill(result["mae"], raw["mae"])}
                if lead is None:
                    records.append(row)
                else:
                    lead_records.append({"lead_time_hours": lead, **row})
                if target == "tp":
                    for threshold in manifest["config"]["event_thresholds_mm_6h"]:
                        event = {"method": method, "threshold_mm_6h": threshold, **events(part.era5_value, part[method], threshold)}
                        (event_records if lead is None else event_lead_records).append(event if lead is None else {"lead_time_hours": lead, **event})
        uncertainty.extend({"target": target, **row} for row in block_bootstrap(group, manifest["config"]))
    for name, rows in (("metrics_by_target.csv", records), ("metrics_by_target_and_lead.csv", lead_records),
                       ("precipitation_events.csv", event_records), ("precipitation_events_by_lead.csv", event_lead_records),
                       ("paired_uncertainty.csv", uncertainty)):
        pd.DataFrame(rows).to_csv(output / name, index=False)
    manifest["et0"] = et0_comparison(frame, output)
    manifest["evaluated_utc"] = now()
    write_json(output / "experiment_manifest.json", manifest)
    plots(output, manifest["config"]["targets"], manifest["profile"] == "smoke")
    report(output, manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args()
    evaluate(args.run_dir)
    from .package import seal, verify
    seal(args.run_dir)
    verify(args.run_dir)


if __name__ == "__main__":
    main()

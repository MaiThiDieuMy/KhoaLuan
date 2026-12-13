# P5 — Bảng kết quả thực nghiệm, provenance và biểu đồ

## Bổ sung hậu P5 — ECMWF Open Data so với ERA5/ERA5T

Nguồn máy sinh:
[`OPEN_DATA_MOS_VS_ERA5_metrics_by_target.csv`](../weather/mos_validation/OPEN_DATA_MOS_VS_ERA5_metrics_by_target.csv).
Mẫu gồm năm issue cuối tháng 10/2026, 18 grid, lead 6–186 giờ và `n=2.430`
cặp cho mỗi target. Skill là `1 − RMSE_V14/RMSE_RAW`; không gộp với tập
TIGGE–ERA5 2023.

| Target | Unit | RAW RMSE | V14 RMSE | V14 MAE | V14 Bias | RMSE skill |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `10u` | m s⁻¹ | 1,0352 | 0,6867 | 0,5156 | −0,0347 | +33,66% |
| `10v` | m s⁻¹ | 1,2622 | 0,9084 | 0,6857 | −0,2114 | +28,03% |
| `2d` | K | 1,1079 | 0,7719 | 0,5887 | −0,0273 | +30,33% |
| `2t` | K | 1,7754 | 0,8165 | 0,6112 | +0,0293 | +54,01% |
| `ssr` | J m⁻²/6 h | 1.082.271 | 643.762 | 374.986 | +122.523 | +40,52% |
| `str` | J m⁻²/6 h | 261.763 | 221.082 | 179.957 | +13.094 | +15,54% |
| `tp` | mm/6 h | 1,8447 | 1,3129 | 0,7585 | +0,0442 | +28,83% |

Đây là bằng chứng chuyển miền vận hành thật nhưng giới hạn theo thời kỳ và
horizon. Bảng event đi kèm phải được đọc cùng kết quả: V14 không có hit nào
trong 55 event ERA5 ≥5 mm/6 h, nên continuous skill không đủ để mở cổng quyết
định mưa lớn hay hoãn tưới tự động.

## A. Forecast skill lịch sử

Provenance chung: `artifacts/weather/research/test_predictions.parquet`; TIGGE ECMWF control và ERA5 đã ghép; test issue 2023-01-01 đến 2023-12-31; valid time đến 2024-01-15; 18 grid × 60 lead × 365 issue/ngày × 7 target. Không dùng kết quả này cho Open Data IFS.

| Target / unit | n | RAW MAE | RAW RMSE | RAW bias | MOS MAE | MOS RMSE | MOS bias | Constrained RMSE | Invalid RAW/MOS/constrained |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 10u / m s⁻¹ | 394.200 | 1,084 | 1,533 | +0,125 | 0,888 | 1,246 | +0,095 | 1,246 | 0/0/0 |
| 10v / m s⁻¹ | 394.200 | 1,192 | 1,796 | −0,129 | 1,016 | 1,506 | +0,035 | 1,506 | 0/0/0 |
| 2d / K | 394.200 | 0,966 | 1,336 | −0,365 | 0,839 | 1,141 | −0,114 | 1,141 | 0/0/0 |
| 2t / K | 394.200 | 1,331 | 1,741 | −0,839 | 0,864 | 1,160 | +0,001 | 1,160 | 0/0/0 |
| ssr / J m⁻² 6 h⁻¹ | 394.200 | 693.022 | 1.381.346 | +93.686 | 647.840 | 1.194.414 | −12.102 | 1.192.740 | 2.462/55.545/0 |
| str / J m⁻² 6 h⁻¹ | 394.200 | 239.841 | 316.741 | +87.135 | 180.003 | 236.858 | +14.202 | 236.858 | 0/0/0 |
| tp / kg m⁻² 6 h⁻¹ | 394.200 | 1,545 | 4,015 | +0,439 | 1,255 | 2,709 | +0,192 | 2,700 | 7.962/27.817/0 |

Source: [`P1_skill_summary.csv`](../weather/mos_validation/P1_skill_summary.csv). Constraint applies only to final `ssr`/`tp` values, after unchanged MOS prediction.

### Skill theo lead và mùa

Mỗi target có 60 lead bin (6–360 h), mỗi bin `n=6.570`; bốn mùa valid-time gồm DJF/MAM/JJA/SON. Bảng dưới là min/max RMSE skill của `mos_constrained` trong CSV, không phải min/max confidence interval.

| Target | Lead skill min–max | Lead bin không dương | Seasonal skill min–max | Diễn giải |
| --- | ---: | ---: | ---: | --- |
| 10u | +12,59% đến +26,26% | 0/60 | +14,94% đến +23,88% | Dương ở mọi lead/mùa. |
| 10v | +10,72% đến +19,68% | 0/60 | +11,33% đến +20,74% | Dương ở mọi lead/mùa. |
| 2d | +7,71% đến +29,06% | 0/60 | +8,22% đến +23,43% | Dương ở mọi lead/mùa. |
| 2t | +24,27% đến +51,18% | 0/60 | +23,79% đến +39,64% | Dương ở mọi lead/mùa. |
| ssr | −264.873,31% đến +18,83% | 30/60 | +10,86% đến +16,89% | Raw RMSE gần 0 tại night/transition làm skill ratio cực âm; phải báo lead caveat. |
| str | +17,14% đến +30,70% | 0/60 | +20,74% đến +27,63% | Dương ở mọi lead/mùa. |
| tp | +11,40% đến +45,56% | 0/60 | +26,66% đến +37,48% | Amount RMSE skill dương; event CSI vẫn giảm. |

Source: [`P1_skill_by_lead.csv`](../weather/mos_validation/P1_skill_by_lead.csv), [`P1_skill_by_season.csv`](../weather/mos_validation/P1_skill_by_season.csv). Giá trị `ssr` cực âm không phải lỗi gõ: đây là 1 − RMSE MOS/RMSE RAW khi mẫu RAW error rất nhỏ; báo cáo P1 giải thích đây là lý do phải xem raw RMSE cùng skill ratio.

### Hình A1–A3

![A1. RMSE skill theo target.](../weather/mos_validation/P1_rmse_skill_by_target.png)

*A1 — Dùng cùng 394.200 identity/target; positive skill nghĩa RMSE thấp hơn RAW.*

![A2. TP RMSE theo lead.](../weather/mos_validation/P1_tp_rmse_by_lead.png)

*A2 — Lỗi amount theo lead không thay thế event verification.*

![A3. RMSE skill theo mùa valid time.](../weather/mos_validation/P1_seasonal_rmse_skill.png)

*A3 — Mùa gắn valid time; không suy ra seasonal skill vận hành Open Data.*

## B. Mưa/event verification

| Event/threshold | Method | n | POD | FAR | CSI | ETS | Frequency bias | Ý nghĩa |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `tp≥0,1 kg m⁻²/6 h` | RAW | 394.200 | 0,778 | 0,229 | 0,632 | 0,308 | 1,009 | Meteorological baseline. |
| cùng event | MOS | 394.200 | 0,953 | 0,381 | 0,601 | 0,106 | 1,538 | POD cao hơn, false alarm cao hơn. |
| cùng event | MOS constrained | 394.200 | 0,953 | 0,381 | 0,601 | 0,106 | 1,538 | Constraint không đổi classification. |
| Lettuce `2t>25°C` general reference | RAW/MOS | 394.200 | 0,794/0,924 | 0,029/0,070 | 0,776/0,864 | — | — | Reference comparison only. |
| Rau muống cạn `2t` ngoài 25–30°C general reference | RAW/MOS | 394.200 | 0,884/0,857 | 0,245/0,138 | 0,687/0,753 | — | — | Reference comparison only. |

Source: [`P1_precipitation_metrics.csv`](../weather/mos_validation/P1_precipitation_metrics.csv), [`P2_risk_event_metrics.csv`](../agro_weather/P2_risk_event_metrics.csv). Dấu “—” là metric không được tính/không phải metric mà CSV P2 công bố.

## C. ET0 sensitivity

| Method | n | MAE | RMSE | Bias | RMSE skill | Formula / reference |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| RAW TIGGE | 91.980 | 0,686 | 0,944 | +0,066 | 0,00% | Daily FAO-56 PM, ERA5-derived ET0 comparison. |
| MOS | 91.980 | 0,584 | 0,792 | −0,005 | +16,07% | Cùng identity/formula. |
| MOS constrained | 91.980 | 0,583 | 0,792 | +0,008 | +16,14% | Cùng identity/formula. |

Đơn vị: mm ngày⁻¹. Áp suất 101,3 kPa; `G=0`; ngày địa phương chỉ giữ khi có bốn interval sáu giờ đầy đủ. Source: [`P2_et0_comparison.csv`](../agro_weather/P2_et0_comparison.csv). Đây không phải ET0 đo thực địa, ETc, hay volume tưới.

## D. RAG và end-to-end

| Domain | Metric / case | Count / value | Label/evidence quality | Diễn giải được phép |
| --- | --- | --- | --- | --- |
| Retrieval | Recall@1/@3/@4 | 0,444/0,889/1,000 | 9 fact-ID labels provisional | Ranking signal, không phải agronomic correctness. |
| Retrieval | MRR | 0,676 | 9 provisional labels | Không suy ra answer quality. |
| Retrieval | no-gold unavailable | 1/5 = 0,20 | 5 safety probes | Không suy ra 4 case kia đủ evidence. |
| Ledger/runtime | V2 published facts / Qdrant points | 14 / 14 | PostgreSQL + Qdrant read-only | V2 release nhỏ, source-bound. |
| P4 live | Cải xanh irrigation | unavailable; 0 actions | topic gate trace | Correct fail-closed behavior. |
| P4 live | Xà lách heat / rau muống rain | 2 answered; both 0 actions | 2 real Gemini traces | Không có expert correctness label. |
| P4 A/B/C | matched cohort | 0 | no retained A/B/C outputs | `NOT_EVALUATED`. |

Sources: [`P3_retrieval_metrics.csv`](../rag_evaluation/P3_retrieval_metrics.csv), [`P4_end_to_end_results.csv`](../system_evaluation/P4_end_to_end_results.csv), [`P4_latency_and_failure_metrics.csv`](../system_evaluation/P4_latency_and_failure_metrics.csv).

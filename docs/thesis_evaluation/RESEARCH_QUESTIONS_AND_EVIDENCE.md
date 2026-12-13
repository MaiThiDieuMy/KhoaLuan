# P5 — Câu hỏi nghiên cứu, giả thuyết và ma trận bằng chứng

> **Cập nhật hậu P5 — 14/11/2026:** ma trận gốc được viết trước thí nghiệm
> Open Data–ERA5/ERA5T. Các dòng “không có paired Open Data reference” bên dưới
> chỉ phản ánh thời điểm 03/11 và được thay thế bởi bảng cập nhật sau.

## RQ1 bổ sung — chuyển miền sang ECMWF Open Data

| Thành phần | Nội dung đã kiểm chứng | Bằng chứng / trạng thái |
| --- | --- | --- |
| Câu hỏi | V14 huấn luyện từ TIGGE có giảm lỗi trên ECMWF Open Data đang vận hành không? | Có phép so sánh paired RAW/V14/ERA5 cho đủ 7 targets. |
| Data | 5 issue cuối tháng 10/2026; 18 grid; lead 6–186 h; `n=2.430`/target. | `OPEN_DATA_MOS_VS_ERA5_metrics_by_target.csv`; chưa phủ 192–360 h hay mùa khác. |
| Kết quả continuous | RMSE skill V14 so với RAW: `10u` 33,66%; `10v` 28,03%; `2d` 30,33%; `2t` 54,01%; `ssr` 40,52%; `str` 15,54%; `tp` 28,83%. | **PASS trong cohort có giới hạn** cho cả 7 targets. |
| Kết quả event mưa | Có gain tại 0,1 và 1 mm/6 h; bỏ lỡ 55/55 event ≥5 mm/6 h. | **FAIL cho full rain-decision**; không tự động hoãn tưới/cảnh báo mưa lớn. |
| Trạng thái release | V14 phục vụ correction liên tục; rain probability chỉ advisory. | `LIMITED_OPERATIONAL_ACTIVE`, không phải full unrestricted release. |
| Không suy ra được | Skill quanh năm, lead 192–360 h, station/farm accuracy, lượng tưới hay hiệu quả canh tác. | Cần cohort prospective đa mùa; MLOps chỉ bổ sung evidence, không thay kết quả hiện tại. |

## RQ1 — MOS forecast skill

| Thành phần | Nội dung đã kiểm chứng | Bằng chứng / trạng thái |
| --- | --- | --- |
| Câu hỏi | MOS có giảm lỗi forecast so với RAW ECMWF không? | P1 trả lời cho historical TIGGE `ecmf/cf`–ERA5 2023; addendum trả lời riêng cho cohort Open Data nhỏ. |
| Giả thuyết khả kiểm | Trên các identity test cố định, RMSE MOS constrained thấp hơn RAW cho từng target. | Có thể tái lập từ P1 artifact. |
| Data | 2.759.400 rows; 7 targets × 394.200; issue dates 2023; 18 grid; lead 6–360 h. | `artifacts/weather/research/test_predictions.parquet`, SHA-256 trong P1. |
| Baseline / intervention | `raw_tigge` / `mos`, `mos_constrained`. | Cùng row identity; no retraining. |
| Metrics | MAE, RMSE, Bias, RMSE skill; `tp` POD/FAR/CSI/frequency bias/ETS. | `P1_skill_*.csv`, `P1_precipitation_metrics.csv`. |
| Kết quả | RMSE constrained thấp hơn RAW cả 7 target; `ssr` xấu ở 30/60 lead bins; `tp` CSI/ETS thấp hơn RAW. | **PASS có điều kiện lịch sử**. |
| Không suy ra được từ P1 | Skill Open Data IFS, station/farm accuracy, economic value. | Open Data không suy từ P1; phép ghép hậu P5 là evidence riêng và vẫn thiếu station/farm truth. |

## RQ2 — ET0 và thông tin nông học

| Thành phần | Nội dung đã kiểm chứng | Bằng chứng / trạng thái |
| --- | --- | --- |
| Câu hỏi | Cải thiện meteorological forcing có giảm lỗi ET0 suy dẫn và nhận diện điều kiện được nguồn hỗ trợ? | Không phải crop outcome trial. |
| Giả thuyết khả kiểm | Trên cùng ngày/identity lịch sử, ET0 từ constrained MOS gần ERA5-derived ET0 hơn RAW. | Có thể tái lập. |
| Data | 91.980 complete local forecast-days từ P1 frozen test; `2t,2d,10u,10v,ssr,str`. | `P2_et0_comparison.csv`. |
| Baseline / intervention | RAW TIGGE forcing / MOS constrained forcing. | ERA5 forcing là comparison reference. |
| Formula | FAO-56 daily PM, `G=0`, 101,3 kPa standardized; 4 interval sáu giờ/ngày. | P2 source/formula field. |
| Metrics | ET0 MAE/RMSE/Bias/skill theo lead/mùa; POD/FAR/CSI for rain and two general temperature-reference conditions. | P2 CSV. |
| Kết quả | ET0 RMSE 0,944→0,792 mm d⁻¹ (+16,14% constrained skill); rain POD tốt hơn nhưng FAR/CSI kém; lettuce/water-spinach general-reference CSI tốt hơn. | **PARTIAL**: historical forcing result, không phải irrigation result. |
| Không suy ra được | Field ET0, ETc/Kc by DAS, soil water, irrigation volume, yield/disease benefit, Open Data farm-decision performance. | Thiếu farm/expert outcome và input; weather skill không tự chuyển thành irrigation skill. |

## RQ3 — Evidence-bounded RAG/advisory

| Thành phần | Nội dung đã kiểm chứng | Bằng chứng / trạng thái |
| --- | --- | --- |
| Câu hỏi | RAG có giúp hệ thống dùng evidence đúng scope và tránh advice unsupported? | Không hỏi “RAG có tốt hơn Gemini” nếu không có baseline. |
| Giả thuyết khả kiểm | V2 chỉ retrieves facts `PUBLISHED`/active, crop/system/basis compatible; missing/rejected evidence fail closed/no V1 fallback. | Có trace/test/rule. |
| Data | 11 sources; 46 evidence (14 PUBLISHED/3 REJECTED/29 REVIEW_REQUIRED); 35 facts (14/3/18); 14 Qdrant V2 points. | PostgreSQL/Qdrant inventory P4. |
| Labels | 14 Vietnamese P3 questions; expected facts for 9 rows are `provisional_programmatic`; 5 safety probes. | `P3_question_dataset.csv`. |
| Metrics | Recall@k, precision@k, MRR; scope/status/no-V1 checks; live actions/citations/timeout traces. | P3/P4 CSVs. |
| Kết quả | Recall@4=1,0 on 9 provisional labels; P4 topic gate blocks incorrect rain→fertilizer/irrigation use; P4 two general-evidence answers retained 0 actions. | **PARTIAL technical evidence**. |
| Không suy ra được | Human factual correctness, agronomic safety, field utility, RAG-vs-Gemini improvement. | No expert labels, valid A/B/C, or outcomes. |

## Chuỗi logic không được đảo ngược

```text
TIGGE–ERA5 historical skill
  -> ET0 sensitivity under same historical forcing
  -> transparent weather/reference context
  -> separate paired Open Data–ERA5/ERA5T cohort (5 issues, limited scope)
  -/-> all-season/full-15-day/station skill
  -/-> ETc / irrigation volume
  -/-> crop yield or farmer benefit

published fact + topic/scope match
  -> citation-eligible contextual statement
  -/-> agronomic action without direct action evidence
  -/-> RAG better than no-RAG without matched A/B/C
```

## Quy tắc trích dẫn kết quả

- Kèm “TIGGE–ERA5 lịch sử 2023” với mọi con số P1/P2.
- Kèm `provisional_programmatic` với metric retrieval P3.
- Gọi P4 là “evidence kiểm thử/runtime”, không gọi là outcome nông học.
- Với `CROP_GENERAL`, ghi “so sánh điều kiện tham khảo chung”, không ghi “ngưỡng stress theo tuổi”.

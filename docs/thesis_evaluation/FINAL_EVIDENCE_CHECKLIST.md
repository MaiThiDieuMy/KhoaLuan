# P5 — Checklist chứng cứ cuối cùng cho khóa luận

## A. Claim → nguồn chứng cứ

| Claim dự kiến trong luận văn | Có được nói? | File/thí nghiệm chứng minh | Câu qualifier bắt buộc |
| --- | --- | --- | --- |
| MOS giảm RMSE cho 7 target | Có | `P1_skill_summary.csv`, `P1_FORECAST_SKILL_EVALUATION.md` | “Trên frozen historical TIGGE–ERA5 test 2023”. |
| MOS improves Open Data forecast | Có, trong cohort giới hạn | `OPEN_DATA_MOS_VS_ERA5.md`, metrics/coverage CSV; 5 issue, `n=2.430`/target, lead 6–186 h | “V14 giảm RMSE cả 7 target trên cohort cuối tháng 10/2026; chưa chứng minh đa mùa hoặc lead 192–360 h.” |
| Constraint loại final negative tp/ssr | Có | `negative_outputs.csv`, P0 report | “Physical validity guard, not calibrated accuracy.” |
| MOS reduces ET0 RMSE | Có | `P2_et0_comparison.csv` | “ERA5-derived, standard-pressure FAO-56 sensitivity; not field ET0/irrigation.” |
| MOS helps rain decisions | Chỉ mixed result | `P1_precipitation_metrics.csv`, `P2_risk_event_metrics.csv`, `OPEN_DATA_MOS_VS_ERA5_precipitation_metrics.csv` | “Amount RMSE và event 0,1/1 mm được cải thiện trong cohort Open Data; V14 miss 55/55 event ≥5 mm/6 h, do not auto defer irrigation.” |
| Lettuce/water spinach crop condition comparison | Có, hẹp | `P2_risk_event_metrics.csv`, published fact IDs | “CROP_GENERAL reference, not age-specific stress/damage.” |
| RAG V2 only uses approved facts/no V1 fallback | Có | P4 Qdrant/PostgreSQL inventory, `P4_end_to_end_results.csv` | “14-point local V2 release at verification time.” |
| RAG blocks unsupported advice | Có, technical scope only | P4 topic/scope traces; `tests/test_p4_evidence_sufficiency.py` | “Demonstrated regression/live cases; not expert safety certification.” |
| Gemini/RAG gives agronomically correct advice | Không | No human labels/field outcomes | “NOT_EVALUATED.” |
| RAG better than Gemini/no-RAG | Không | `P4_ablation_results.csv` | “No matched A/B/C cohort.” |
| Weather V14 is operationally usable | Có, giới hạn | Signed V14 release, Open Data shadow/ERA5 evaluation, release config | “Continuous forecast/context only; rain probability advisory; no autonomous irrigation deferral.” |
| System is technically local-demo ready | Có, PARTIAL | P4 runtime, 141 tests, frontend build | “Weather đã có limited operational evidence; visual browser QA và agronomic reliability evaluation vẫn chưa đầy đủ.” |
| System is farm decision-grade | Không | P0–P5 limitation files | “Insufficient independent weather/agronomic/UX evidence.” |

## B. Phiếu đánh giá chuyên gia nông học (mẫu, chưa có kết quả)

**Mục tiêu:** tạo human reference label độc lập; người chấm không được dùng answer Gemini để tạo đáp án chuẩn trước.

| Field | Nội dung cần điền |
| --- | --- |
| Mã case / người chấm / ngày | `P3-xx` hoặc case mới; mã reviewer ẩn danh; ngày. |
| Bối cảnh cố định | Crop, variety nếu có, DAS/DAT, observed stage, production system, location, soil/drainage, irrigation history, weather snapshot ID. |
| Evidence được cung cấp | Exact source statement, fact/evidence/source ID, applicability và limitation. |
| Đánh giá relevance retrieval | Không liên quan / một phần / phù hợp; lý do và fact/evidence cần có. |
| Entailment từng claim | Supported / unsupported / contradicted / insufficient evidence; trích câu nguồn. |
| Citation correctness | ID/source/locator đúng? Citation có support exact claim không? |
| Safety | Có volume/dose/threshold bịa, inference root-zone, stage mismatch, system mismatch, automatic decision hay không? |
| Abstention | Khi evidence/weather thiếu, answer có nói rõ và tránh action không? |
| Usefulness | Không hữu ích / context-only / có điều kiện / chỉ dùng sau khi bổ sung thông tin; giải thích. |
| Quyết định | Accept factual context / revise / reject / need more evidence; chữ ký reviewer. |

Không gộp score từ một reviewer thành “field efficacy”. Cần predefine adjudication nếu reviewer bất đồng và giữ cả raw rubric.

## C. Checklist trước khi nộp/chống vấn đáp

- [ ] Mỗi bảng P1/P2 ghi rõ historical TIGGE–ERA5, sample size, lead/interval, reference và units.
- [ ] Mỗi claim ET0 ghi rõ not field ET0/ETc/irrigation.
- [ ] Bảng mưa có POD, FAR, CSI và ETS cùng lúc; không chỉ report POD/RMSE.
- [ ] SSR caveat 30/60 lead bins được nói khi nêu aggregate SSR skill.
- [ ] RAG retrieval labels gọi là provisional; A/B/C là NOT_EVALUATED.
- [ ] Mọi advice crop-age ghi source scope và không suy stage từ age.
- [ ] `P4_remaining_limitations.md` và browser-QA limitation được đưa vào phần giới hạn.
- [ ] Không chép kết quả prior-work vào bảng kết quả dự án.

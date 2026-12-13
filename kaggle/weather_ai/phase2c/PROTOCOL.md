# Phase 2C — Rainfall Decision Policy & Probability Calibration

Ngày khóa: **22/11/2026, Asia/Saigon**. ID **phase2c_kaggle_v1_20261122**.
Dataset **era5_surface_6h_v1_20261121**. Trạng thái **PROPOSED / PREPARED_FOR_KAGGLE**;
chưa có số liệu Phase2C. Không refit classifier, không sửa Phase2/2B, không input đất,
không tải thêm weather data và không ảnh hưởng MOS V14/Agricultural RAG.

## Câu hỏi, kiểm soát và phạm vi

RQ1 cumulative-max có giảm detection? RQ2 calibration đổi Brier/reliability/sharpness
và quyết định thế nào? RQ3 independent/nested/cost scenarios đổi POD/FAR/CSI ra sao?
RQ4 ranking còn phân biệt ≥5/10mm/6h không? RQ5 hạn chế đến từ ranking, calibration,
rarity hay decision rule? Tất cả là giả thuyết; không kết luận trước Kaggle.

Frozen Phase2 B0/daily/B1/R0 và Phase2B R1/R2/R3, probabilities trước/sau calibration,
model weights/feature schema, old cutoffs/calibrators/projection, references/cohort
được pin theo original manifests. Registry mới ở
`reports/weather_ai/baselines/phase2c_frozen_v1_20261122/baseline_registry.json`.
Input package chứa toàn bộ hai imported experiments và dependency source, không
phụ thuộc một đường dẫn còn lại ở notebook Phase2B hoặc source tải từ mạng.

Chỉ so contract thích hợp: R0/R2/R3 là point mm/6h; R1/Cvariants là exceedance
probabilities; Pvariants là boolean decisions, không giả coi point là calibrated
probability. Frozen amount metrics được giữ như đối chứng, không chạy lại Phase2B
để chọn winner. Cùng origin+valid+lead+grid+threshold; rain interval `(valid−6h,valid]`.
18 grid latitude-major6×3,6h leads6..360h, all targets/reference masks đã hợp lệ.

## Validation chronology và leakage

Frozen trees được fit train origin<2024; tuning Jan16–Mar31/2024 như Phase2B.
Model/normalization không đổi. Dùng raw validation probabilities ngoài tree-training,
không dùng in-sample train probability để fit calibrator.

| Role Phase2C | Origins UTC | Sử dụng |
|---|---|---|
| Calibration fit | [2024-04-16,2024-07-01) | Reuse đúng40.000 calibration case keys Phase2B |
| Calibration selection | [2024-07-16,2024-10-01) | Chọn coherent probability variant bằng macro Brier ratio |
| Policy selection | [2024-10-16,2025-01-01) | Chọn cutoff riêng từng threshold, không fit calibrator |

Purge360h giữa các role; kiểm `last_origin+360 < next_origin+6`, giữ toàn grid/lead
ở cùng role. Calibration case keys phải map chính xác canonical origin_index và
nằm trong calibration-fit role. Không random row split, không tune bằng test.
Full-validation metrics gồm các role đã fit/chọn nên không là independent holdout.
Calendar seasons của roles khác nhau, ảnh hưởng generalization phải được công bố.

Historical test `[2025-01-16,2026-07-01)` đã xem ở Phase2/2B, chỉ exploratory;
không gọi là blind test. Prospective confirmation **NOT_AVAILABLE**. Evaluation
trên train_diagnostic chỉ512 frozen origins, không phải toàn training archive.

## Calibration candidates và support

- C0 raw frozen probabilities, C1 frozen Phase2B final probability.
- C2 global positive-slope sigmoid; C3 global isotonic.
- C4 project raw **trước** khi fit/apply global sigmoid, không ép project sau.
- C5 sigmoid rồi project; C6 isotonic rồi project.
- C7 sigmoid theo bốn lead groups rồi project; C8 raw rồi project, không calibration.
- C_selected chọn một global coherent variant trong C1/C5/C6/C7/C8; không trộn
  per-threshold winners gây crossing. Criterion: mean của bốn BS/BS_frozen_B1
  trên calibration-selection role, weights1/4; không tối ưu Accuracy/F1.

Sigmoid dùng clipped logit, slope>0 và regularized NLL1e-4 như trusted Phase2B;
isotonic dùng PAVA trên unique score, gộp tie bằng original counts, piecewise
linear interpolation và clip ngoài endpoints. Không class weighting/oversampling.
Định trước minimum100positive và100negative **cases**, không phải100trận độc lập.
Thiếu support → fit **NOT_AVAILABLE** với N/events/reason; global identity fallback,
horizon fallback global sigmoid. Giữ cả failed và unavailable fits trong registry.
Fitting28 calibrator jobs; không âm thầm bỏ horizon trial hoặc label hiếm.
Global candidates và horizon variants cùng dùng original calibration sample;
không xem fitted calibration score là out-of-sample quality.

Probability coherence: p10≤p5≤p1≤p0.1. Equal-weight L2 antitonic projection từ
trusted Phase2B implementation là một consistency operator, không tự chứng minh
calibration/Brier cải thiện theo mọi event. Raw/sigmoid/isotonic có thể crossing,
lưu riêng trước/sau; chỉ coherent candidates đủ điều kiện C_selected.

## P0–P4 policies và đối chứng nhân quả giới hạn

| Policy | Probability | Quy tắc |
|---|---|---|
| P0 | C1 frozen | Original locked Phase2B cumulative-max cutoffs |
| P1_replay | C1 frozen | Original decision-validation best cutoffs **trước** cumulative-max; không chọn lại |
| P0_reselected | C1 frozen | Cumulative-max của cutoffs chọn ở policy role mới |
| P1_frozen | C1 frozen | Independent best CSI cutoff, policy role mới |
| P1_selected | C_selected | Independent best CSI cutoff, cùng policy role |
| P3_frozen/selected | Corresponding probability | Upward OR closure của P1 decisions |
| P2_frozen/selected_i | Corresponding probability | Fixed hypothetical cost scenario_i |
| P4 | Raw/frozen/selected | Ranking, cutoff sweeps và support diagnostics; không là deployment policy |

P1_replay–P0 cô lập old rule trên **cùng** weights/probabilities và **cùng original
validation optima**. P1_frozen–P0_reselected cô lập rule với role mới. Chênh
P1_selected–P1_frozen đổi probability, không quy tất cả vào cutoff. Original
Phase2B decision-validation Jul16–Dec31 được dùng chỉ cho frozen replay; không
dùng original optima để chọn calibration mới. P0/P1_replay cũng vẫn là research
comparisons trên historical viewed test.

P1 cutoff grid cố định trong config; maximize CSI với tie chọn cutoff cao hơn.
Thiếu ≥100positive/negative → selection NOT_AVAILABLE, cutoff0.5 fallback có lý do;
không thay sau khi đọc test. Lưu mọi grid score và actual counts.
P3: `d_j = OR_{k>=j}(p_k >= c_k)`; event severity thresholds tăng theo j. Đảm bảo
decision nesting bằng closure, không yêu cầu equal/nondecreasing probability
cutoffs. Giữ nguyên cảnh báo event cao hơn, có thể thêm lower-event alerts/false
alarms. Report before/after nesting violations, alert inflation và detection.

P2 scenarios C_FA:C_miss =1:1,1:5,1:10,1:20, các giá trị **giả định không đơn vị**
để phân tích tradeoff, không là chi phí nông học, tiền hoặc ground truth chuyên gia.
Bayes threshold C_FA/(C_FA+C_miss) giả định calibrated probabilities và loss binary
tương ứng; không bảo đảm tối ưu khi miscalibrated. Không chọn cost scenario bằng test.

## Metric và rare-event diagnostics

Mỗi threshold0.1/1/5/10mm/6h và mỗi6h lead: full contingency, POD/Recall, FAR,
Precision, CSI, ETS, alert/event frequency, N/support. Denominator0 → numeric
blank và NOT_AVAILABLE/reason. Giảm FAR khi POD mất nhiều là tradeoff, không tự
gọi improvement. Amount baselines giữ MAE/RMSE/Bias, `e=forecast−reference`.

Brier=mean((p−I(y≥q))²); BSS=1−BS/BS_frozen_B1_probability; ECE10equal-width
bins, sharpness20bins không dùng reference labels. Calibration bins lưu N/events,
empty bins unavailable. Đánh giá per lead/group và month/season/hour/grid khi có
support. Calendar DJF/MAM/JJA/SON không đại diện khí hậu địa phương mặc định.

ROC-AUC tính từ mọi distinct-score tie group; AP (`PR_AUC_AP`) là
ΣΔrecall×precision, **không** trapezoidal PR area. Cả hai unavailable nếu thiếu hai
lớp; AP no-skill=event frequency. PR/ROC PNG chỉ lấy deterministically101 recall/FPR
coordinates để giảm artifact size; numerical AUC/AP dùng full sorted scores,
không từ đường hiển thị đã downsample. Raw/frozen/selected có ranking từng lead.
≥5/10 có probability distributions theo positive/negative, missed reference
amount/probability, support/alerts và maximum CSI trên **validation grid**.
Test cutoff curves là diagnostics, không xuất/test-optimize max-CSI winner.

## Uncertainty và giới hạn thống kê

Paired origin/time blocks30day,60day sensitivity,1.000 replicates cho Brier và
contingency contrasts. Mỗi origin giữ toàn18grid/all leads của group, không IID
row bootstrap. Báo origins/N/positive cases/blocks/valid replicates và nominal95%CI.
Ranking AP/ROC có paired clustered CI200replicates cho raw vs selected ở≥5/10,
leads6–24h; ngoài phạm vi đó CI **NOT_AVAILABLE** do compute budget đã định trước.
Không event declustering nên independent storms/effective IID N **NOT_AVAILABLE**.
Multiple comparisons chưa correction: chỉ exploratory nominal CIs, không
confirmatory significance hoặc diễn giải trường hợp CI0 là no-effect proof.

Không kết luận decision rule là nguyên nhân chính nếu ranking kém; cũng không
suy upper-air850/500 hoặc TCN là giải pháp đã chứng minh khi chưa có ablation.
Seed20261122; không multi-seed/generalization/operational claims.

## Runtime, reporting và export

Local chỉ freeze/hash/schema/copy/notebook/lightweight tests và future saved-weight/
policy smoke. Kaggle fit calibration, chọn variant/cutoffs, score, bootstrap,
ablation,12 nhóm PNG≥300DPI, reports và reproduction. Không refit classifier.
Không tạo learning curves giả: calibration trial status/optimization/support thay
cho iterative tree curves chưa có. Errors giữ failed_run/checkpoint/failed trial;
incomplete không được import như completed. Có MAX_NEW_FITS để chia session,
không bỏ thí nghiệm/threshold/lead cho kịp ngân sách.

Phase2B14 PNG được **render version mới riêng** từ original CSV và trusted old
renderer; wrapper chỉ wrap title/tăng height, không sửa dữ liệu hoặc original
PNG. Lưu CSV hashes, renderer/wrapper hashes và title-bounds QA. Phase2C PNG có
title/model/dataset/split/unit/caption/CSV/script, automated title bounds. Independent
visual QA sau download vẫn ghi NOT_AVAILABLE cho tới khi thật sự xem; checksum
reproduction không đồng nghĩa layout hoàn hảo.

Export self-contained frozen4classifier weights, source feature/adapter hashes,
calibrator knots/slopes, policy schema/version, units/interval/thresholds,
raw probabilities/decisions/refs/cohort, original-model references, trials/logs,
source/config/environment snapshot và manifest. Fixture tách **numerical saved
weight raw probabilities** và **exact saved-policy replay trên stored probabilities**;
không suy thành operational end-to-end availability. Importer dùng trusted local
code, không thực thi downloaded Python/pickle, bắt buộc ZIP sidecar/checksum,
fail closed trên mismatch. Không thay production release.

**GO Kaggle execution** khi local input/tests PASS. Phase2C numerical results
**NOT_AVAILABLE** trước run. **NO-GO** complete/promote/operational rainfall/15day
claim chỉ vì fixture PASS. GO/NO-GO Phase3 phải đọc ranking/policy/calendar/grid
evidence và khóa protocol mới; chưa train TCN tại Phase2C.

References: [SciPy1.15 isotonic regression](https://docs.scipy.org/doc/scipy-1.15.3/reference/generated/scipy.optimize.isotonic_regression.html),
[Average precision](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.average_precision_score.html),
[calibration](https://scikit-learn.org/stable/modules/calibration.html).

## Full roadmap — must preserve

Phase0 Data Audit completed; Phase1 ERA5 State Dataset completed; Phase2 ML Baseline
completed; Phase2B Rainfall & SSR completed; **Phase2C Decision Policy & Calibration
current (preparation)**; Phase3 Surface TCN planned; Phase4 Multi-level Forecasting
& Aurora feasibility planned; Phase5 MOS/Residual Correction of AI forecast planned;
Phase6 Probabilistic Forecasting P10/P50/P90, uncertainty, CRPS planned;
Phase7 Full ECMWF RAW/MOS V14/AI benchmark planned; Phase8 Operational initial state,
MLOps and self-host planned. MOS V14 unchanged. Phase2C event calibration does not
replace Phase6. No future phase renamed/merged/completed silently.

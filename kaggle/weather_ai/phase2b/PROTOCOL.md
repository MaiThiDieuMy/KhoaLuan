# Phase 2B — Rainfall Occurrence, Conditional Amount and Physical Output Validity

Ngày khóa thiết kế: **22/11/2026, Asia/Saigon**. Experiment ID
`phase2b_kaggle_v1_20261122`; dataset `era5_surface_6h_v1_20261121`.
**PROPOSED** cho các thí nghiệm chưa chạy; implementation chuẩn bị cho Kaggle,
không đồng nghĩa đã có skill. Tuân thủ `docs/weather/WEATHER_AI_RESEARCH_REPORTING.md`.

## Câu hỏi và bằng chứng đầu vào

- RQ1: occurrence + conditional amount có cải thiện detection và amount errors so R0 không?
- RQ2: threshold-specific classifier có cải thiện POD/CSI/ETS/Brier ở 0.1/1/5/10 mm/6h không?
- RQ3: surface-only features có thể thiếu thông tin về vận chuyển ẩm/cấu trúc thẳng đứng.
  **PROPOSED hypothesis**, không phải causal finding. Không có ERA5 upper-air đã
  xác minh nên không thể định lượng lợi ích 850/500 hoặc gán nguyên nhân suy giảm skill.
- RQ4: SSR âm có liên quan unconstrained objective/support và calendar cycle không?
  Nonnegative learning có thay đổi MAE/RMSE/Bias so raw và clamp như thế nào?

**VERIFIED từ artifact Phase 2:** 56 successful fits; test chung 2.124 origins,
18 grid, 60 leads, timestep 6h. LightGBM rainfall short-lead MAE tốt hơn B1 6,89%,
nhưng ở threshold10 chỉ 1 hit /4.069 positive cases; không phải 4.069 trận độc lập.
SSR có 129.719/2.293.920 negative forecasts. Frozen baseline registry khóa 625
original artifacts, code, models, predictions, reference và cohort. Không sửa
Phase 2 predictions/metrics hoặc calibrate lại rồi gọi là cùng model version.

## Trạng thái khí tượng và physical contract

Input: own-grid historical 7 channels 2t/2d/10u/10v/tp/ssr/str, L4 fixed trước run,
18 grid 0.25° đã audit; tọa độ, unit và feature order kế thừa trusted Phase 2 code.
Không TIGGE forecast, Gold future features, MOS output hay thông tin đất.
Không regrid, fill gap, dùng centered statistics hoặc normalization từ test.
L4 là thiết kế nghiên cứu mới, dựa trên Phase 2 validation-selected tp/ssr heads;
không tuyên bố được chọn tối ưu bằng Phase 2 test.

SSR là **surface net solar radiation, paramId176**, J m⁻² trên interval `(t−6h,t]`,
được Phase 1 cộng đủ sáu hourly intervals. Không nhầm với downward radiation
hoặc instantaneous W/m². Đổi sang MJ/m² chỉ nội bộ fit, không đổi output unit.
Nonnegative SSR support phải được kiểm trên train/tuning trước fit; nếu nhãn âm,
**fail closed**, không clip nhãn hay tự cho rằng đó là lỗi. S0 raw vẫn giữ nguyên.
STR có dấu và nằm ngoài mọi SSR constraint.

Tài liệu gốc: [ECMWF ERA5 documentation](https://confluence.ecmwf.int/spaces/CKB/pages/76414402/ERA5%2Bdata%2Bdocumentation),
[ECMWF GRIB encoding](https://confluence.ecmwf.int/spaces/CKB/pages/212446622/Parameters%2BGRIB%2Bencoding%2Bdetails).
Unit/support cụ thể phải dựa canonical schema và input hashes, không suy từ tên biến.

## Split và khóa lựa chọn

Train origin <2024-01-01; validation [2024-01-16,2025-01-01);
historical exploratory test [2025-01-16,2026-07-01), UTC. H60=360h, cùng cohort
với Phase 2. Train diagnostic chỉ 512 frozen origins, không phải toàn train.
Forecast origin giữ toàn bộ grid/lead trong một split; không random row split.
History đã quan trắc từ split trước được phép; cross-split labels không chồng.

| Validation role | Origin UTC | Chức năng |
|---|---|---|
| Tuning | [2024-01-16,2024-04-01) | Early stopping và chọn 2 trial/head |
| Calibration | [2024-04-16,2024-07-01) | Sigmoid parameters, không fit tree |
| Decision | [2024-07-16,2025-01-01) | Probability cutoff, không fit tree/calibrator |

Purge 360h giữa các role, kiểm timestamp label thực; không chỉ đổi tên tập.
Các role khác calendar season, là giới hạn. Calibration có tối đa40.000 cases
lấy mẫu uniform không replacement từ các origins của role; lưu case keys/seed.
Decision dùng toàn bộ eligible origins của role, không random row holdout.
Train tái dùng đúng180.000 frozen Phase 2 cases. Không oversample/class-weight;
conditional gamma chỉ dùng y≥0.1, phải xuất population và event support thực.
Hai trials/head, seed20261122, CPU4, max160rounds, patience20; tổng22 fits.

`protocol_lock.json` khóa config/code/baseline trước fit; `selection_lock.json`
khóa mọi trial/calibration/cutoff trước test forecasts. B1/R0 là frozen models;
candidates có ít early-stop validation support hơn Phase 2, phải công bố,
không nói tuning budget hoàn toàn tương đương. Không chọn global winner bằng test.
Test cũ đã xem nên mọi kết quả là **EXPERIMENTAL exploratory historical**.
Prospective confirmatory skill **NOT_AVAILABLE**.
Full-validation metrics bao gồm cả các role đã dùng tuning/calibration/decision;
không gọi full validation là holdout độc lập sau calibration. B1 frozen fit từ
unique valid states trước2024, B2/R2 train labels theo origin có thể vào embargo;
matched-support/median-climatology challenger chưa chạy, không tự tuyên bố vượt
mọi climatology estimator.

## Rainfall challengers

| Model | Target/loss | Output và selection |
|---|---|---|
| R0 | Frozen Phase 2 L2 rainfall regression | Point mm/6h, không sửa |
| R1 | Bốn nhãn I(y≥q), binary logloss | Exceedance probability; trial chọn tuning logloss |
| R2 amount | y conditional on y≥0.1, gamma log-link, tuning conditional MAE | Positive conditional mean; expected point = P(y≥0.1)×mean |
| R3 | Unconditional quantile losses, α=.1/.5/.9/.95 | Four quantiles; trial chọn tuning pinball; median point riêng |

Conditional gamma là mô hình conditional **mean với loss gamma**, chưa có
dispersion parameter được ước lượng để xác định full distribution. R2 giả định
dry/trace component <0.1 là0 trong point expectation, phải đánh giá bias hệ quả.
Không gọi R2 amount là xác suất, cũng không lấy lượng mưa trung bình rồi gắn nhãn
probability. R2 event-probability head chính là R1; không tính hai lần thành hai
detectors độc lập. R3 sparse quantiles không đủ cho full CRPS: **NOT_AVAILABLE**.
Không nội suy tails hoặc dựng Gaussian ensemble để điền metric còn thiếu.

Calibration: positive-slope sigmoid trên clipped logits của **calibration role**,
regularized NLL, không class balancing. Single-class role → identity fallback
kèm NOT_AVAILABLE/reason/counts. Không tăng probability accuracy bằng đổi prevalence.
Independent threshold probabilities có thể crossing; dùng equal-weight isotonic
L2 projection (PAVA-equivalent) để p(.1)≥p(1)≥p(5)≥p(10), lưu raw/sigmoid/projected
arrays riêng. Reporting đánh giá cả thay đổi Brier và crossing rates, không mặc
định projection cải thiện calibration. Quantiles lưu raw và sorted nonnegative
rearrangement; ties/atom-zero ảnh hưởng nominal coverage, không gọi là lỗi tính toán.

Decision cutoff grid cố định trong config, chọn CSI tối đa trên **decision role**,
tie chọn cutoff cao nhất. Cumulative-max các cutoffs đảm bảo không giảm theo q;
đây là consistency rule trước run, có thể hy sinh CSI từng ngưỡng. Report cutoff
trước/sau qua threshold_trials và selection lock; chấm đồng thời POD/FAR/ETS,
precision/recall, support, Brier/ECE. Không chọn bằng Accuracy hoặc F1 đơn lẻ.
Decision rule không ảnh hưởng continuous amount forecast của R2.

## SSR challengers

| Model | Định nghĩa |
|---|---|
| S0 | Frozen raw Phase 2 SSR |
| S1_clamp | max(S0,0), đối chứng riêng, không sửa S0 |
| S2 | L2 trên sqrt(y/1e6), output raw²×1e6; nonnegative support, estimator khác conditional mean |
| S3 | Tweedie log-link trên y/1e6, variance power1.5; zero labels được phép |

Trials chọn tuning native-unit MAE. Không clamp STR. Kiểm SSR negative count/rate,
magnitude conditional mean/total/min, reference negative support và MAE/RMSE/Bias
theo từng lead, UTC hour, grid, calendar month và season. Không lấy negative rate0
làm bằng chứng skill tăng. Dùng frozen S0 làm paired baseline; S1 có thể tự giảm
absolute error khi reference≥0, nên cần phân biệt projection property với learning.

## Metric, uncertainty và ablation

e=forecast−reference; Bias dương overforecast. MAE/RMSE/Bias cùng target unit.
POD=h/(h+m); FAR=f/(h+f); precision=h/(h+f); recall=POD; CSI=h/(h+m+f);
ETS=(h−hr)/(h+m+f−hr), hr=(h+m)(h+f)/N.
Brier=mean((p−I(y≥q))²); BSS=1−BS/BS_frozen_B1_probability.
ECE=Σbin (Nbin/N)|mean(p)−event_frequency| với10 equal-width bins cố định,
là descriptive bin-dependent metric, không phải proof of perfect calibration.
Undefined denominator → numeric blank + status/reason, không zero-fill.
Quantile pinball và coverage tách unit; CRPS chưa có full distribution → unavailable.

Score mọi6h lead và nhóm6–24h /30–72h /78–168h /174–360h. Pooled H1/4/12/28/60
Brier khác terminal-lead Brier. Chấm amount theo reference intensity bins
[0,.1),[.1,1),[1,5),[5,10),[10,∞), calendar month/season và từng grid.
Calendar DJF/MAM/JJA/SON không tự đại diện mùa địa phương.

Paired bootstrap theo origins trong non-overlapping30day calendar blocks,
60day sensitivity; mỗi origin giữ toàn grid/lead;1.000 replicates, seed cố định,
nominal95%CI và counts/blocks/events/valid replicates. Không iid bootstrap từng
row/grid, không gọi nominalCI là confirmatory significance chưa điều chỉnh
multiple comparisons. Số independent storms/effective iid sample size chưa có
event declustering nên **NOT_AVAILABLE**, không gán Ncases là effectiveN.

Ablation: raw→sigmoid→coherent probabilities; frozen R0→R2; R0→R3 median;
raw SSR→clamp/sqrt/Tweedie. Cùng cohort/reference; tách fit-budget limitations.
Giữ mọi non-improvement và failed trial. Không tự tuyên bố có0 failed attempts
trước khi có registry/log của run.

## Reproducibility, export và gate

Kaggle sinh methods/results/config/environment/metric dictionary, raw arrays,
case keys, every trial/config/curve, selected self-contained weights, library
versions, calibration parameters, feature/preprocessing/unit/probability contract,
validation smoke fixture,14 PNG (12 scientific families + learning curves/HPO)300DPI từ CSV/caption/index,
metric/figure byte reproduction và manifests. Expected inference fixture chỉ
tạo bằng actual saved weights, không số minh họa. Report gate không tự promote.

Local chỉ checksum/schema/copy/notebook/unit tests và saved-weight smoke sau
download; không train, full evaluate, bootstrap hoặc render hàng loạt PNG.
Run mới dùng ID/upload version mới. Checkpoint code/config mismatch → fail closed.
Lỗi giữ failed_run.json/checkpoint; incomplete package không được import như completed.

**GO chạy Kaggle** sau local packaging/tests/input verification đạt.
**NOT_AVAILABLE:** Phase 2B numerical results tới khi Kaggle chạy.
**NO-GO:** operational, replace MOS V14/RAG, heavy-rain alerts hoặc 15-day skill
claim khi chưa có bằng chứng ngoài mẫu và state-feed verification.

Primary implementation references:
[LightGBM4.6 parameters](https://lightgbm.readthedocs.io/en/v4.6.0/Parameters.html),
[calibration/disjoint fitting](https://scikit-learn.org/stable/modules/calibration.html).

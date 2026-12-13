# Phase5A.1 — chronological OOF generation protocol v1

Ngày 22/11/2026, Asia/Saigon. Experiment `phase5a1_oof_v1_20261122`.
**PREPARED_FOR_KAGGLE**: chưa có OOF fit, inference, metric hay scientific PNG.
Không fit bias/correction M1/M2/M3 trong phase này. Phase5B giữ BLOCKED cho tới
Phase5A.2 nghiệm thu độc lập. Completion offline không phải operational approval.

## Frozen sources và reconstruction

Dataset `era5_surface_6h_v1_20261121`, manifest SHA256
`7a6a0d3665bea211d0a7ea0d784153a7d1da9df64b6a79580a0c567f338f68ad`.
Giữ nguyên toàn bộ10 payload/hash, raw không đi kèm. Surface channels
2t/2d/10u/10v/tp/ssr/str, units K/K/m s-1/m s-1/mm6h/Jm-2 six-hour/Jm-2 six-hour.
Lưới chính xác6latitude×3longitude, lat-major18cells. Instant first4; các biến
tích lũy là tổng đủ6hour intervals `(valid−6h,valid]`, không deaccum lại, không
fill/zero qua gap. Input luôn kết thúc tại origin; labels tách khỏi inference.

Phase2 feature family được dựng lại đúng lag0..L−1, own-grid seven variables,
trailing mean/min/max/population std, exact grid, lead/log1p lead và calendar
origin/valid sincos. Valid calendar là known-at-origin, không phải future weather.
LGB standardized target L2 loss, native MAE early stopping, tp floor như gốc.
TCN tái sử dụng source `training/weather_ai_phase3/model.py` đã khóa, own-grid
causal convolutions/LayerNorm theo từng time, direct shared lead decoder;
physical tp/SSR softplus, STR signed. Không thêm Td≤T projection; chỉ chẩn đoán.
TCN Huber đã prespec, không thử loss trên outer. Final model weights được copy
**provenance-only**, không load để khởi tạo prefix replicas hoặc chọn checkpoint.

Model family, candidate histories và loss có prior từ nghiên cứu đã xem. Đây
không phải blind historical model discovery. **Prefix-safe** chỉ áp dụng actual
fit/scaler/inner selection trong protocol đã công bố. Không dùng winner/checkpoint
2024 như mô hình đã được chọn trước2020. OOF weights có version mới, không khẳng
định byte-identical với frozen final B2/TCN. Frozen development diagnostics khác
cohort/training history nên không xếp hạng trực tiếp; lý do NOT_AVAILABLE được lưu.

## Gate chronology trước fitting

Không đổi index/fold để tăng support. Package dùng byte-identical
`proposed_fold_origin_indices.parquet` từ Phase5A v4; registry/hash khóa mọi role.

| Fold | Inner fit last origin | Inner tune origins | Outer refit last origin | Outer predict | Origins |
|---|---|---|---|---|---:|
| OOF_2020 | 2019-06-30 18Z | 2019-07-16 .. 2019-12-31 18Z | 2019-12-31 18Z | 2020-01-16 .. 2020-12-31 18Z | 1404 |
| OOF_2021 | 2020-06-30 18Z | 2020-07-16 .. 2020-12-31 18Z | 2020-12-31 18Z | 2021-01-16 .. 2021-12-31 18Z | 1400 |
| OOF_2022 | 2021-06-30 18Z | 2021-07-16 .. 2021-12-31 18Z | 2021-12-31 18Z | 2022-01-16 .. 2022-12-31 18Z | 1400 |
| OOF_2023 | 2022-06-30 18Z | 2022-07-16 .. 2022-12-31 18Z | 2022-12-31 18Z | 2023-01-16 .. 2023-12-31 18Z | 1400 |

Total5604 origins,60leads×7targets×18grid =42,366,240 values mỗi model;
không coi chúng IID. Inner fit từ các valid canonical train windows sẵn có,
không nối gap2014→2018. Outer refit là toàn prefix trướcJan1 gồm cả inner tune
sau khi chọn cấu hình; fixed rounds/epoch được chọn trước outer predictions.
Max training/tuning label endpoint = last origin+360h, phải ≤first prediction
origin. Với accumulation, intervals của nhãn outer bắt đầu tại outer origin;
không chỉ so first target endpoint. History đã quan trắc được phép overlap.
Inner fit/tune và refit/outer có360h origin embargo, kiểm bằng timestamps thực.

Scalers fit unique train-X states, ddof0, constant scale1. LGB theo L4/L28 riêng;
TCN dùng scalerL28 chung candidate L8/L28, như contract normalization family gốc
nhưng chỉ trong fold-role prefix. Inner scaler không nhìn inner tune; final
refit scaler fit outer_refit. Không đọc global Phase1 normalization để fit/infer.
Lưu exact state indices/hash, cohort hash, max state hour/version/means/scales.
Mọi actual data source là ERA5 final, available_at lịch sử NOT_AVAILABLE;
receipt chronology không biến nó thành operational replay.

## Selection, budget và progressive stages

LGB: hai history candidates L4/L28, cùng preset31leaves/depth8/lambda_l2=5;
sample180k train/40k tune cases uniform without replacement, same keys cho các
target/candidate. Native MAE trên inner tune chọn từng target, tie smallerL;
earlystop20, cap160rounds; prefix refit theo selected fixed rounds.
14inner+7refit heads/fold, tổng84scientific heads. Không tune outer errors.

TCN: L8/L28 width32, dilations1/2/4, kernel3, decoder64, dropout.1, scaled Huber
delta1, AdamW lr.001/wd.0001, full prefix origins/allleads/grid, batch32,
cap30epochs, inner patience5. Chọn mean native MAE/inner train scale trên full
inner tune, tie smallerL. Refit3fixed seeds20261122/23/24 đúng selected epoch,
không earlystop trên outer. 2inner+3refit/fold,20fits, tối đa600epochs. Seed
mean = float64 arithmetic mean, castfloat32; không là atmospheric distribution.

Stage0 verify package/hash/config/software/CUDA probe/RAM≥8GiB/disk≥10GiB sau
install+input; budget estimate không phải peak đã đo. Stage1 LGB2t/tp smoke
512fit/128tune rows,3rounds, engineering-only. Stage2 fullLGB và receipt gate.
Stage3 fullTCN chỉ khi LGB tất cả fold PASS. Stage4 consolidate identities,
coverage, labels, scalers, seed mean; stage5 metrics/CI/report/render;
stage6 deterministic recomputation/render replay và ZIP.

Budget6hours/session, configurable **session slices** MAX_NEW_FITS/EPOCHS không
giảm total scientific scope. Checkpoint mỗi head/epoch, model+optimizer NPZ,
atomic commit, source/input/config/device fingerprint. Reset RNG bằng seed+epoch
ở mỗi epoch để resume reproducible. Pause exit75 và checkpoint, không status
complete; exception giữ traceback/current-job marker. Không đổi config để resume.
T4 recommended; CPU được chọn tường minh, không fallback sau CUDA failure.
No binary source builds: Python3.10–3.13 pinned wheels, isolated venv, Agg/wrapt.
Actual sampled processRSS/filesystem use và GPU allocator peak nếu có; không gọi
sampled maximum là true global peak. No scope reduction khi thiếu resources.

## Prediction identity, acceptance và reporting

Parquet mỗi fold/model, fully explicit experiment/run/fold/replica/family,
origin/model_train_cutoff/valid_time/lead/target/lat/lon/interval,
forecast/reference/units/valid_mask, dataset/scaler/checkpoint/cohort hashes.
Model_train_cutoff là max fitted label endpoint; source receipt lưu training
role và selection endpoint riêng. B2 có7head hashes; seed mean hash là hash
ordered constituent checkpoint hashes và lưu cả receipts. Parquet references
luôn canonical exact float64; forecastsfloat32. No duplicates/partial masks/
gaps/unknown intervals; fail closed nếu thiếu keys. All3seed outputs được giữ.
NPY checkpoints/intermediates đủ để tái tạo Parquet/metrics; schema nằm trong code.

Metrics MAE/RMSE/Bias (forecast−reference), residual distribution/mean/median
(reference−forecast), rain intensity bins, POD/FAR/CSI/ETS tại .1/1/5/10mm6h,
physical ranges/support và Td>T, fold/month/calendar season/grid/lead stability,
parameter/tree counts, training curves/times/resources. Persistence/DailyPersistence
là past-only baseline comparators trên same cohort, lưu arrays; không là residual
models. TCN vs B2 paired loss delta, calendar block30/60day,2000replicates, nominal
95% CI, all grid/leads trong origin được giữ cùng block; raw bootstrap replicates
lưu. Không tuning bằng CI/outer error; không chuyển MAE CI thành event significance.
Multi-seed std chỉ mô tả optimization. Không probabilities/CRPS giả.

10PNG>=300DPI đúng figure families được yêu cầu, CSV nguồn/hash/caption/split/
dataset/version/units. Layout được code dùng constrained_layout; format/hash
không thay full-size visual QA. Reproduction regenerates metricCSV từ numeric
intermediates và PNG từ CSV tại Kaggle; byte equality là same-runtime replay,
không là độc lập retraining hoặc chứng minh lịch sử chưa xem outer outcomes.

Local importer không execute downloaded Python/pickle; safe ZIP/SHA/sidecar,
trusted locally sealed sources/config, exact Parquet identity/reference/receipts,
seed mean/scaler subset và tiny saved-weight fixtures4folds×4models =120,960values.
Không local full skill recomputation/training/render. Receipt chỉ nghiệm thu
technical import, **Phase5A.2 phải audit độc lập** trước Phase5B. Mọi correction
skill, operational availability/prospective confirmation hiện NOT_AVAILABLE.
MOSV14 generation lineage vẫn BLOCKED, CDS pilot PAUSED_WAITING_FOR_CDS, không
poll/download/resume, không chạm production/RAG hoặc dùng soil inputs.

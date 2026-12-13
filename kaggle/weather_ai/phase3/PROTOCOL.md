# Phase 3 — Multivariate causal TCN protocol

Ngày khóa **22/11/2026, Asia/Saigon**. Experiment **phase3_kaggle_v1_20261122**,
dataset **era5_surface_6h_v1_20261121**. **PROPOSED / PREPARED_FOR_KAGGLE**;
numerical forecast results **NOT_AVAILABLE** tại preparation. Phase3 chỉ chạy
smoke/training/full evaluation/bootstrap/scientific rendering trên Kaggle.
Local chuẩn bị/hash/test fixture nhỏ và sau này kiểm saved-weight inference.
Không tải weather/pretrained weights, không đổi MOS V14/RAG/raw/Gold/soil.

## A. Context, hypotheses và freeze

Đã đọc Phase0 plan/feasibility, Phase1 schema/report/manifest/loader, accepted
Phase2/2B/2C contracts, reviews, model metadata, definitions và nguồn artifact.
`pipeline.freeze` xác minh tất cả **625+252+277=1.154** original manifest files,
10 canonical payload hashes và loader/window checks, rồi chọn compact bundle có
provenance. Không suy biến/tensor tồn tại từ tên thư mục. Registry khóa archive
SHA256, original manifests/receipts, cohort keys, bytes thực, scaler, schema và
production guard. Payload không copy mọi trial cũ; original manifest đầy đủ là
audit metadata, subset dependency mapping có từng source path/hash rõ ràng.

RQ1 TCN so B0/B0D/B1/B2 theo MAE/RMSE? RQ2 skill6..360h? RQ3 L4/8/28?
RQ4 rain extremes/detection? RQ5 seeds/month/season/grid stability? RQ6 compute
và complexity so loss? Tất cả là câu hỏi, không kết luận TCN tốt hơn trước chạy.
Tách point loss, rain decisions, probability skill và operational feasibility.

## B. Dataset and temporal contract

X `[B,L,7,6,3]`, Y `[B,60,7,6,3]`, L4/8/28; đánh giá H1/4/12/28/60 bằng prefix
cùng60-step output, không fit15 mô hình độc lập. Channels `2t,2d,10u,10v,tp,ssr,str`;
units K,K,m/s,m/s,mm/6h,J/m2/6h,J/m2/6h. Latitude giảm14.75..13.5, longitude
108.75/109/109.25; latitude-major18grid, đúng0.25°. Không regrid, impute, nối gap.
Instant first4; ba accum là đủ6 hourly intervals `(valid−6h,valid]` từ Phase1;
không cộng lại, không dùng cumulative counters. QC0 tất cả history/labels.

Common cohort giao mọi L/H: fulltrain9274, train_diagnostic512, validation1404,
test2124origins. Giữ cả18grid/60leads cùng origin trong một split. Canonical
reference được đối chiếu **toàn bộ giá trị** với frozen Phase2 refs theo batch.
Train origin<2024; val[2024-01-16,2025-01-01); test[2025-01-16,2026-07-01), UTC;
embargo360h, future label intervals giữa split disjoint. History đã quan trắc
từ split trước được phép. Input kết thúcorigin; context tương lai chỉ là lịch,
lead và tọa độ tính được trước, không observation/future ERA5/TIGGE/MOS/Gold.
Historical test đã xem ở các phase trước là exploratory, không blind/confirmatory.

Mean/scale dùng **đúng Phase1 L28_H60**, fit unique train X states only, share
giữa mọi L/trial để không confound history bằng scaler khác. Freeze recompute
state-index union và mean/std trên train X, không Y/validation/test. Canonical
giữ float64 physical; model nhận float32 sau materialize. Y loss/metrics dùng
physical units, scale chỉ loss. available_at thực null; retrospective ERA5-final
perfect-initial-condition, không là replay thông tin đã sẵn sàng lúc origin.

## C. Architecture, objectives, physical support

Model `own_grid_causal_tcn_v1`: weights shared qua18grid nhưng mỗi grid chỉ nhận
7-variable history chính nó, thêm4 past calendar sin/cos. Internal `[B*18,11,L]`.
Không spatial encoder, không chứng minh advection/spatial dynamics. Decoder nhận
last causal encoder state, fixed normalized lat/lon, lead/loglead và4 known valid
calendar features; shared MLP xuất7 targets trực tiếp cho60leads. Không recurrent
teacher forcing/recursive rollout. Nhãn không được đưa vào encoder hoặc decoder.

Residual blocks: hai Conv1d kernel3, dilation1/2/4, left zero-padding
`(kernel−1)*d` mỗi convolution, residual1×1 khi đổi width, ReLU/dropout0.1.
LayerNorm across channels riêng từng time; không BatchNorm/GroupNorm across
time. Receptive field `1+2*(k−1)*sum(d)`=29steps; effective history min(L,RF).
RF challenger dilation1/2=13steps. Local tests mutate future prefix và impulse
gradient để kiểm causal padding, normalization, RF và own-grid isolation.

Physical output first4/STR affine train mean/scale; tp/SSR dùng
`softplus(raw)*train_scale`, cho support không âm. STR có dấu, không clamp.
Không sửa nhãn; không coi constraint là đã giải quyết rain extremes hoặc physics
toàn diện (vd dewpoint<=temperature, energy budget). Output giữ units/schema.

Base loss mean per-channel scaled squared error, equal weights1/7 cố định trước.
Challenger scaled Huber delta1 và scaled MSE với tpweight2; denominator là tổng
weights. Đây là loss strategies đề xuất, không tự nhận optimal cho mọi biến.
Selection dùng **cùng** metric mean seven validation MAE/train_scale, không so
trực tiếp giá trị objective MSE/Huber khác nhau. Không RMSE chung trộn units.

## D. Progressive Kaggle fit and resource policy

Handoff v3 khóa resource preflight trong `config.json`: >=4 GiB available RAM,
>=10 GiB free working disk **sau setup**, thay gate 14 GiB của handoff v1/v2.
`pipeline.storage_estimate` tính từ frozen registry, tensor shapes và model bytes;
khoảng 5,57 GiB cho tensor/copy/ZIP là **PROPOSED estimate**, chưa gồm overhead
và retry archives, không phải measured peak/hard bound. Policy, estimate và actual
preflight measurements được lưu trong provenance. Đây là thay đổi engineering
trước training; trials/seeds/L/H/split/selection và phần dưới giữ nguyên.

1. Engineering smoke:16train origins đầu,2epochs, không validation/test, excluded
   scientific tables và comparisons. Không đưa smoke loss thành forecast skill.
2. Ten base seed20261122 fits: width32/64 × L4/8/28; L28width32 RF13;
   L28width16 RF29; L28width32 Huber; L28width32 rainweight2. Khóa config trước.
3. AdamW lr.001/weight_decay1e−4; batch32origins, full9274train mỗi epoch,
   max30epochs, patience5, improvement1e−5. Clip gradnorm1, log preclip norms,
   near-zero steps, zero-gradient tensor fraction, finite loss/gradient, RSS/GPU
   peak memory, actual seconds, fullval và512train diagnostic native/scaled MAE.
4. Chọn 1 architecture bằng fullvalidation scaledMAE, lexicaltrial_id tie.
   Thêm seeds20261123/24 của architecture đó, cùng recipe/patience và validation
   checkpoint selection; không chọn best seed bằng test. Tổng **12scientific fits**.
5. Khóa mọi weights/registry/trial selection trước test. Predict tất cả10base
   trial+2seed repeats, và fixed3seed arithmetic mean như **point forecast**.
   TCN không có probabilistic head; không gán seed spread thành uncertainty đã
   calibrated. Test chỉ dự báo sau lock; deterministic metric replay không tuning.

TCN full origins×all leads qua nhiềuepochs có data exposure khác LightGBM180k
sampled cases. So forecast cùng cohort là hợp lệ nhưng không là compute-matched
architecture-only causal evidence; report actual exposure/time/parameters. Không
âm thầm cắt trial/L/seed/lead để kịp session. GPU optional, auto phát hiện NVIDIA
trước khi chọn isolated torch2.9.1 CPU/cu126 profile; final CUDA import/forward
phải PASS. Không silent CPU fallback sau CUDA failure hoặc đổi device khi resume.
Torch/cuDNN/TF32/AMP/determinism logs riêng từng session. Không cam kết bitwise
training reproducibility giữa CPU/GPU hoặc khác version.

Epoch boundary checkpoint: một directory rename commit weights+AdamW optimizer
state+curve/progress hash. NPZ/JSON, không pickle. Seed/order/dropout theo
seed+epoch; exact state resumed trên cùng library/device fingerprint. Partial
epoch không được coi committed; giữ failure/uncommitted artifacts làm evidence.
MAX_NEW_EPOCHS chỉ chia session, không giảm scope. Download timestamped checkpoint
đính kèm session mới cùng input/profile. Abrupt session kill có thể mất uncommitted
epoch; không tự nhận log đầy đủ mọi lịch sử failure. Failed-run markers giữ trong
failures registry; recovered run phải đủ12fits và toàn bộ downstream checks.

## E. Benchmarks and statistics

B0 Persistence, B0D Daily, B1 train-only climatology, B2 selectedLightGBM dùng
frozen native outputs. Rain R0 chính B2.tp; R2point expectation, R3median và
R1final probabilities cùng5Phase2C boolean policies. Chấm point threshold decisions
và probability policies tách `forecast_type`; không lấy point amount làm probability.
Frozen R1/Phase2C Brier là context; TCN Brier/CRPS NOT_AVAILABLE. RAW/MOS chung
cohort và adapter Phase7 chưa thực hiện, không tuyên bố TCN vượt chúng.

Continuous MAE/RMSE/Bias, `e=p−y`; positiveBias=overforecast. Skill=1−lossTCN/loss
baseline, từng MAE/RMSE, từng target/unit/lead6..360h và fourgroups 6–24h/day2–3/
day4–7/day8–15. Hprefix1/4/12/28/60 riêng. Error distribution train-scale-fixed
bins và tails, valid-timemonth/calendarseason, exactgridcoords, trace first/last
testorigins grid0 predetermined. B0/B1/B2/TCN traces, không chọn best-looking case.

Rain thresholds .1/1/5/10mm/6h: all contingency/support/denominators/POD/FAR/CSI/ETS,
FAR khác probability of false detection. Intensity bins reference[0,.1,1,5,10,∞),
MAE/RMSE/Bias/underpredictioncounts; missing bin/denominator giữNA+reason, không0.
Không suy giảmMAE là mưa lớn tốt hơn; softplus support không là detector calibration.

Paired timeblock bootstrap1000rep, fixed seed,30/60day blocks, origin giữ cảgrid/
lead. Selected3seeds vàpointmean so4baselines; matchedbase-trial ablations so
L28w32, rainpoint decisions selectedseeds/mean soamountbaselines. CI95%nominal,
no multiplicity correction, historicaltestexploratory. Xuất absolutedifference,
relativeimprovement, counts/blocks/events/replicates, kể cả negative/undefined.
Không coi row/grid/window làiid. Mean/std(ddof1) across3seeds và seed-wise paired
differences; descriptive3seeds chưa chứng minh robustness tổng quát.

Runtime: actual epochseconds, trainableparametercount, NPZweightsbytes. Kaggle
single-origin và32-originbatch CPU/actualGPU benchmarks warmups3/repeats20,
preprocess+transfer+forward+CPUreturn, excludes diskload. ExistingLightGBMadapter
bao gồm disk/tree loading phải ghi scope riêng, không suy như cached-forward.
Thêm arm **B2_cached** preload cùng frozen trees, tái dùng features cùng L và kiểm
khớp saved forecasts trước timing; CPU1/32origins cùng validationfixture vớiTCN,
loại diskload ở cảhai. Giữ cảarmadaptercũ để công bố costscope và khả năng tái dùng.
Hardware/environment thật trong manifest; localperformance và operationalSLA
NOT_AVAILABLE. Complexityvsvalidationloss và bootstrap pairedskill được báo riêng.

## F. Reports, figures, export and acceptance

All18figurefamilies chạy Kaggle từ actualCSV >=300DPI: architecture/tensor design
schematics (label rõ), comparabletrain/val,epoch/gradient,errors,leadskill/bias,
trace,residual,rain/extremes,L/RF/capacity/loss,3seedvariation,pairedCI,
costskill,monthlystability,exactgridscatter. Caption/unit/split/cohort/version/
sourceCSV/script/automatedtitlebounds trong figure_index/QA. Sau download cần
independentvisualQA; byteidenticalreplay không chứng minh toàn bộ bố cục đẹp.
Không có số liệu thìNOT_AVAILABLE+reason, khôngfakecurves/metrics/plots.

Results giữ mọifit/failedtrial/curve, rawpointarrays [origin,60,7,18], origins,
canonical/QC/lineage/scaler/window/sourcehashes, baselinecontext, code/config/env,
NPZmodel/optimizerstates, selectedregistry, unit/grid/intervalinferencecontract,
singlevalidationoriginfixture từngmodel, metadata/manifests. Self-contained result
giữ canonical và compactfrozenbundle để tái tạo metric mà không training.
Không execute downloadedPython/pickle. Trustedlocalimport bắt buộc originalZIP
sidecar, hashallfiles, trustedsourcematch, exactscope12fits, modelshape/unit,
baseline/cohort pins, metriccoverage, figureprovenance và lightweightCPUfixture
normalizedtolerance1e−4 (rtol1e−4). Chấp nhận chỉverifiedresearch, khôngpromote.

Kaggle aggregate và render hai lần từ same saved predictions/CSV rồi hashcompare;
latency measuredonce, không giả byteidenticalhardwaretiming. Tái lập metric/PNG
không là independentlyretrain. Testlog, failuremarkers, completionguards lưu đủ.

**GO preparation → Kaggle** khi hashes/tests PASS. Phase3 numerical results và
completion NOT_AVAILABLE trước actualKagglerun. Phase4 NO-GOtraining khi thiếu
compatible850/500data; GOfeasibilityplanningconditional. Phase5 researchprotocol
conditional on actualvalidation/testevidence, không tự trainresidual. Operational
NO-GO: thiếu available_at/initialstate/delivery/prospective/fullbenchmark. Model
selfhostkhông tự cung cấp atmosphericstate; H60không chứng minh15dayskill.

Nguồn kỹ thuật chính thức: [PyTorch2.9 reproducibility](https://docs.pytorch.org/docs/2.9/notes/randomness.html),
[Conv1d](https://docs.pytorch.org/docs/2.9/generated/torch.nn.Conv1d.html),
[pinned wheel profiles](https://pytorch.org/get-started/previous-versions/).
Các nguồn này hướng dẫn implementation, không là evidence skill của repository.

## Full roadmap

Phase0 Data Audit COMPLETED; Phase1 ERA5SurfaceDataset COMPLETED; Phase2MLBaselines
COMPLETED; Phase2BRainfall&SSRResearch COMPLETED; Phase2CDecisionPolicy&Calibration
COMPLETED; Phase3SurfaceTCN CURRENT/PREPAREFORKAGGLE. Phase4Multi-levelERA5850/500,
spatialforecasting,Aurorapretrained/adaptation PLANNEDconditionalcompatibledata;
Phase5MOS/Bias/ResidualCorrectionforindependentAIforecast PLANNEDonlyretain
validation/test-supportedimprovements; Phase6FullProbabilisticP10/P50/P90,
rainoccurrence/amount,calibration,Brier/CRPS/coverage,uncertainty PLANNED;
Phase7fullbenchmarkPersistence/Climatology/LightGBM/TCN/multilevel/AI+MOS/ECMWFRAW/
MOSV14 PLANNED; Phase8operationalinitialstate/ERA5Tverification/MLOps/registry/
retraining/selfhostAPI PLANNED. MOSV14/RAGunchanged; futurephasesnotmerged/dropped.

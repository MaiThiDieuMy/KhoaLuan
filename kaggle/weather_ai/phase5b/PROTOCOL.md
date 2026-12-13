# Phase5B — locked correction protocol v2

Ngày 23/11/2026, Asia/Saigon. Experiment `phase5b_correction_v2_20261123`, handoff v2.
**PREPARED_FOR_KAGGLE**, chưa fit correction, evaluate/bootstrap/render local.
Kế thừa Phase5A v4 và nghiệm thu `phase5a2_acceptance_v1_20261123`.
Config, source snapshot và input manifest là hợp đồng thực thi. Run độc lập dùng
ID mới; resume giữ cùng input/source/config/RUN_ID. Không đổi protocol bằng test.

## Bằng chứng và cohort

Accepted `phase5a1_oof_v1_20261122_run01`: 20partitions/211.831.200rows,
5.604origins; mỗi fold có B2, TCN seed20261122/23/24 và TCN mean.
Chỉ B2_OOF và TCN_mean là correction input: 84.732.480target-values,42.366.240
mỗi base. Ba seeds là optimization replicates, không thêm independent observations
hoặc tạo probabilistic ensemble. Không tái train base models.

Mỗi correction arm giữ toàn bộ18grid×7channels×60leads của cùng origin. Input
forecast arrays giữ byte identity; Parquet211Mrows không được copy thêm vào input
hoặc load thành DataFrame. Chuỗi canonical là exact prefix slice kết thúc ở last
2023label; không mang historical final validation/test forecasts. Manifest lưu
hash source canonical và boundaries, source OOF receipts và model metadata.
Identity được factorize bằng origin_hour.npy, lead1..60, channels và fixed grid;
valid=origin+lead×6h. 2t/2d/10u/10v instantaneous; tp/SSR/STR trên(valid−6h,valid].
Units: K,K,m s-1,m s-1,mm/6h,J m-2/6h,J m-2/6h. Mỗi role lưu reference một lần,
giữ float64 chính xác canonical; predictions lưu float32 như base OOF, không
làm tròn reference để khớp model. Derived schema ghi đúng prefix shape và lineage.
Any gap/mask/nonfinite/missing/duplicate/contract failure aborts, không impute/drop.

## Chronology và nguồn thông tin

Fit OOF2020–2021:2.804origins/701origin-days. Selection2022:1.400/350.
Locked retrospective audit2023:1.400/350. Purge dùng maxlabel=lastorigin+360h;
maxlabel trước phải strictly<nextorigin. Dữ liệu đã audit có gap366h giữa origins,
nhãn cuối cách origin sau6h. History đã quan trắc có thể trùng, labels không trùng.
2023base-errors đã đọc; không gọi blind holdout. Không refit correction trên2022
sau selection ở run này. Không dùng diagnostics final2024 hoặc test2025–26 để fit.

Input independent AI chỉ own base forecast tại lead, history ERA5 lag0..162h,
trailing28 mean/min/max/std, exact lat/lon, known origin/valid UTC calendar và lead.
Biết valid calendar không đồng nghĩa biết future state. Cấm observed future ERA5,
target_error/residual như feature, Gold feature_*, TIGGE/ECMWF future forecasts,
MOS output, centered smoothing, future issue/scaler và soil. Residual label=y−p.
FinalERA5 history là perfect-initial-condition retrospective; actual available_at
NOT_AVAILABLE, không phải operational replay. Frozen family prior đã được xem
trong các nghiên cứu trước; actual correction fitting/selection phải prefix-safe.

## Arms, fitting và support

- M0: B2/TCN_mean frozen. Daily Persistence lặp bốn trạng thái6h gần nhất theo
  valid UTC hour. Climatology fit unique complete canonical states valid strictly
  trước01/01 outerfoldyear, month/hour/grid mean, min20states; fallback hour/grid
  rồi grid. Đây là prefix-refitted baseline, nguồn history tăng theo năm; không
  coi nó có cùng training exposure với correction fixed2020–21. Lưu prefix counts.
- M1_mean và M1_median: per-target constant mean/median của fit residual, riêng
  từng base. Dùng full fit cohort, không dùng selection/audit để fit statistics.
- M2: mean residual theo target/lead-group/calendar-quarter/validUTC-hour, không
  thêm grid groups. Nhóm>=120distinct origins VÀ>=60origin-days. Root target mean;
  eligible children shrink w=n_days/(n_days+60) về parent. Parent chain:
  target+lead+hour → target+lead → target → identity0. Sparse node dùng parent,
  không fit tiny cells. Support tính trước grid repetition. Các quarterly bins
  không được gọi mùa khí hậu Bình Định. Exact hierarchy/smoothing giữ Phase5A v4.
- M3_l1/M3_l2: LightGBM predicts native-unit residual, p_corrected=p+rhat. Hai
  objectives regression_l1/regression_l2; leaves15,minleaf200,maxbin127,lr.05,
  lambda_l2=5,threads4,seed20261123,cap160,earlystop20 trên selection L1.
  28fits tổng,<=4480rounds; luôn chạy cả hai candidates cho2bases×7targets.
  Không điều kiện hóa việc chạy M3 vào gains của M1/M2. Uniform without replacement
  180kfit/40kselection cases, cùng identities cho mọi target/base/candidate; lưu
  case_id/origin/lead/grid/inclusion probability/population. Simple arms dùng
  full fit cohort, khác compute/sample exposure phải được công bố. Tree features
  và residual dùng native units, không feature scaler. Selection scales là std
  của fit-only reference, ddof0, zero→1, lưu riêng; không future fold scaler.
- M4: projection riêng cho mọi M0/M1mean/M1median/M2/M3l1/M3l2: Td=min(Td,T),
  T giữ nguyên; tp/SSR=max(p,0); STR signed giữ nguyên. Lưu unprojected và projected.
  Đây là support ablation, không gọi dynamics mới; không sửa frozen source outputs.

## Selection khóa trước audit

Stage2/3 chỉ fit/selection metrics và predictions. Stage4 generate M4 trên hai
roles này, khóa `selection_lock.json` trước nhãn thuộc audit-origin2023.
Selection-origin cuối2022 có labeltail tới15/01/2023; đó vẫn là selection labels,
đã purge khỏi audit bắt đầu16/01/2023. Không diễn giải origin-year thành việc cấm
mọi timestamp nhãn trong calendar2023. Audit2023 cũng có labeltail01/2024,
chỉ dùng audit, không phải final-model validation2024 hoặc correction fit.
Primary là mean7target(MAE/std_fit_reference) trên FULL selection cohort. Không
trộn native-unit losses trực tiếp. Rain guard loại candidates Pareto-dominated
trên tpMAE, tpRMSE và negative meanCSI ở0.1/1/5/10mm/6h; trong survivors dùng
primary rồi fixed config arm order để tie break. Không chọn rain chỉ bằng MAE.
Đây là statistical research policy, không bịa ngưỡng nông học hoặc warning utility.
M3 objective chọn giữa l1/l2, rồi correction family selector giữa M0/M1/M2/selected
M3 và M4 tương ứng. Other objective/M4 vẫn giữ như ablation, không bỏ số liệu.
Tất cả arms vẫn được chấm2023; audit không được đổi winner/cutoff/hyperparameters.

## Evaluation và registered hypotheses

RQ1 mean/median offset có giảm bias/loss ngoài năm fit không? RQ2 M2 có hơn M1?
RQ3 M3 có hơn simpler arms dưới budget cố định? RQ4 M4 sửa support với đánh đổi
loss nào? RQ5 amount gains có đi kèm event gains không? RQ6 gains có nhất quán
theo lead, origin-month, calendar season và grid không? Mỗi câu có thể không cải thiện.

MAE/RMSE/Bias với e=p−y; bias dương=overforecast. Skill=1−loss_model/loss_baseline;
mẫu số0→numeric blank/NOT_AVAILABLE. Same exact cohort/reference/unit/interval,
separate fit/selection/audit. Theo target,từng lead,6–24h/day2–3/day4–7/day8–15,
origin-month,calendarDJF/MAM/JJA/SON,18grid. Rain observed bins[0,.1),[.1,1),
[1,5),[5,10),>=10; contingency H/M/F/C,POD,FAR,CSI,ETS ở0.1/1/5/10mm/6h.
Undefined FAR không đổi thành0. Counts là correlated cases, không số trận mưa iid.

Paired moving calendar-origin blocks30/60days,2000replicates,seed20261123+stable
comparison-key hash,nominal95%CI. Mọi grid/lead của origin đi cùng; calendar gaps
giữ qua daily count/sums. Resample count/abs/square/error sums, RMSE recompute từ
sums. Event bootstrap từ H/M/F/C perorigin; undefined replicates ghi count. Lưu
NPZ replicates và CSV index; không bootstrap iid hàng. CI exploratory, chưa điều
chỉnh multiplicity; không infer equality từ CI chứa0 hoặc gọi confirmatory skill.
So mọi arm với own M0,DailyPersistence,Climatology; thêm ablation M2−M1mean,
M3−M2,M4−parent. Báo cả losses regressions và non-improvements.

RAW+offset NOT_AVAILABLE do matched development lineage chưa accepted; không thay
processed RAW. MOSV14 BLOCKED generation receipt. R1/Phase2C final outputs không
có compatible chronological OOF2020–23 nên Brier/reliability comparator NOT_AVAILABLE.
Không pseudo-Brier/CRPS từ point forecasts; quantile coverage/pinball cũng unavailable
khi không có matching quantile output. Không mượn score cũ khác cohort.

Transfer prefix corrections→frozen final B2/TCN là MAJOR/NOT_AVAILABLE. Run này
không có final2024 payload; diagnostics2024 cần protocol/experiment riêng, chỉ
exploratory, không thêm vào correction selection. Prospective và independent
observation confirmation cần riêng. Không claim transfer hoặc operational15day.

## Stages, resume và resources

0preflight →1two-origin smoke →2full simple arms →3fixed28M3heads →4projection,
selection lock,audit →5metrics/bootstrap/13PNG/reproduction →export. Stage2/3 lưu
full predictions cho fit/selection; scientific tables được sinh đồng bộ Stage5.
Lightweight Stage1 statistics cách ly, không dùng làm full fitted models.

CPU4threads,availableRAM>=8GiB,sessioncap6h. NPY mmap,origin chunks16,feature rows8192,
không load211MrowParquet. Disk threshold tính từ measured input NPY và26float32
arrays+1float64reference, mỗi array5604×60×7×18,metadata/bootstrap1GiB,ZIP upper
bound,checkpoint2GiB,safety1GiB.
Đây là budget estimate, không đo true peak; worker in measured RAM/free disk sau
install/materialization, stop nếu thiếu. Không Torch/CUDA cài thêm; CPU mode.
Resource samples10s lưu processRSS/availableRAM/free disk, không gọi sampled max
là true instantaneous hardware peak. Pause75 hoặc failure không được gọi complete.
Atomic perhead model/curve/receipt; stages committed/hashchecked; checkpoint giữ
committed predictions/models/sampling, bỏ `.partial`. Resume cùng input/code/run.
Sealed rerun chỉ verify/skip; package có thể export lại mà không fit.

## Reproducibility và gate

Giữ code/config/input hashes,environment/seeds,models/receipts,curves,raw predictions,
shared reference/identity,sampling,M2support,selectionlock,metrics,missing metrics,
non-improvements/failures,bootstrap replicates,>=300DPI PNG/sourceCSV/captions.
Kaggle replay saved predictions→tables/PNG,không refit; raw bootstrap arrays so
numerically,CSV/PNG byte-identical. Không suy same-runtime replay là independent
retraining. Local importer chỉ trusted source,hash/identity/reference/finite/
projection checks và small saved-model fixture; không execute downloaded Python/
pickle hoặc full local metrics/render. Receipt sau Windows cleanup PASS.

**GO conditional Kaggle execution** sau accepted OOF/hash/chronology/support/feature
checks,localtests,inputZIP verification và runtimepreflight/smoke PASS.
Preparation không là scientific completion. **NO-GO production/operation**.
Không thay MOSV14/RAG, không resume CDS, không soil, không weather downloads.

Handoff v2 supersedes unpublished preparation v1: remeasure RAM/disk before any committed-stage skip on every session, reserve remaining outputs plus full export ZIP; no scientific fit was run in v1. Preserve v1 immutable archive/report as history.

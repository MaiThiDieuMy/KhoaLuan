# Phase 4A — phương pháp và thiết kế đã ghi nhận

Ngày 22/11/2026, Asia/Saigon. Đây là **data readiness/design**, không training.
Config thực dùng: `configs/weather_ai_phase4a.json`. Mọi kết luận dự báo của
Phase 2–3 chỉ là bằng chứng **EXPERIMENTAL** của experiment gốc. Phase 4A
không chấm lại forecast skill, không tải weather data/weights, không đổi raw,
Gold, release MOS V14 hoặc Agricultural RAG. Không đọc/lưu `.env`.

## 1. Câu hỏi và mức bằng chứng

- RQ1: thông tin ERA5 pressure-level khác biệt có ích ngoài surface không?
- RQ2: 850,500 và kết hợp cải thiện biến/lead nào?
- RQ3: spatial context ngoài18điểm có ích không?
- RQ4: input có đáp ứng **Aurora 0.25° Pretrained** không?
- RQ5: có analysis gần thời gian thực, không dùng future forecast, để khởi tạo không?
- RQ6: ERA5→analysis nguồn khác tạo distribution shift như thế nào?

RQ1–3 là **PROPOSED hypotheses**, không kết luận tác dụng nhân quả của upper-air
từ lỗi mưa Phase3. `VERIFIED` phải ghi rõ local bytes/metadata hay tài liệu nhà
cung cấp. `NOT_AVAILABLE` tách confirmed local absence, chưa kiểm payload,
không có actual available_at, và không áp dụng. `EXPERIMENTAL` không là operational GO.

## 2. Kiểm toán nhẹ nhưng có kiểm chứng

Đọc context Phase0–3, config/registry/contracts/receipts; lưu path,size,SHA256,
source snapshot. Không sửa experiment cũ. Quét lại GRIB/NetCDF của workspace
kể cả ignored files, loại code/dependency directories được liệt kê rõ. Hash từng
raw file và đối chiếu inventory Phase0. Chỉ tái dùng metadata/full-scan counts khi
bytes/SHA khớp; không suy biến từ tên file. File mới/đổi phải đọc metadata hoặc
ghi `NOT_AVAILABLE` và đóng gate. Ba NetCDF fixtures SciPy đã audit không là ERA5.

Đọc trực tiếp một số GRIB headers bằng ecCodes ở nhiều source/level/grid encoding,
giới hạn64messages/file; ghi giới hạn này. Đây là spot check, không gán nó là
full-scan mới. Full historical coverage/gaps/duplicate counts kế thừa audit gốc
chỉ khi input hashes khớp. Không load pickle cache. Processed discovery kiểm
Parquet schemas trực tiếp; byte identity của canonical payloads được kiểm bằng
manifest/schema. Không gán kiểm footer thành kiểm SHA256 mọi processed table.
Không tuyên bố object storage, ngoài workspace hoặc unregistered tensors đã được audit.

Đọc canonical timeline/QC/window indices, không fit. Dedupe counts theo origin,
không coi ZIP copy, grid hay overlapping leads là mẫu độc lập. Tính exact union
history và future-label support của cohort frozen; không nối qua gap. Coverage
upper-air=0 chỉ khi absence đã được xác nhận trong corpus kiểm; lỗi đọc là unknown.

## 3. Hợp đồng acquisition — PROPOSED, không thực thi

Nguồn: [CDS ERA5 pressure levels](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-pressure-levels?tab=overview),
[download form](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-pressure-levels?tab=download),
[ERA5 documentation](https://confluence.ecmwf.int/spaces/CKB/pages/76414402/ERA5+data+documentation),
[CDS API access](https://cds.climate.copernicus.eu/how-to-api).

`reanalysis-era5-pressure-levels`, product `reanalysis`; **t,q,u,v,z tại cả850
và500 hPa**, không thay bộ biến giữa tầng. Nhịp00/06/12/18Z, regular0.25°,
latitude giảm, longitude tăng, level order `[850,500]` khai báo và reorder rõ,
UTC calendar. `t:K`, `q:kg kg-1`, `u/v:m s-1`, `z:m2 s-2`, instantaneous tại
valid_time, không cộng/trừ theo6h. `q` không phải RH hay total-column water.
ERA5 pressure `z` là geopotential; nếu một analysis nguồn khác có `gh/HGT:gpm`,
chuyển `z=g0*gh`, `g0=9.80665 m s-2`, không dùng geometric height thay thế.
Đọc unit và paramId thật trước chuyển đổi; giữ bản gốc và phép biến đổi.

Auxiliary **sp:Pa** từ ERA5 single levels ở cùng valid/grid để kiểm below-ground:
`p_hPa*100 > sp` thì field ở dưới mặt đất, dù GRIB hữu hạn. Không dùng MSLP
thaysp, không coi giá trị extrapolate là quan trắc tầng thật. Không tự clip hoặc
áp một khoảng q/outlier tùy ý; flag missing/nonfinite/packing error, report extrema,
phân tích giá trị âm nhỏ và kiểm packing tolerance thực trong pilot.

Pilot: một tuần tháng01/2018 trong train, D0,28times, cả10upper fields+sp. Mục
đích decoding/unit/coordinates/terrain/QC/alignment, **không đủ train/evaluate**.
Full: envelope2014-01-01..2026-07-31; daily6h có một timestamp00Z đầu ngoài
canonical bắt đầu06Z. Counts request và counts align phải tách riêng. Có thể tối
ưu acquisition theo union X sau pilot, nhưng báo request batching và coverage
thay đổi; không dùng chỉ riêng test làm acquisition ưu tiên. Future upper-air
labels không bắt buộc cho task surface-output chính, chỉ bắt buộc nếu sau này
mở auxiliary/joint atmospheric prediction với protocol khác.

Raw GRIB immutable trong **dataset version mới** thuộc research; không overwrite
raw hiện hành. Processed dự kiến float32 hoặc float64 theo pilot precision check,
QC:uint8, lineage:uint32/uint64 có giới hạn ID rõ. Dùng NetCDF/Zarr chunk theo
time/level/variable/domain; không tạo mọi tensor X/Y trùng lặp. Mỗi record lưu
source/product/version/expver, valid_time, reference_time, available_at=null cho
historical final, retrieval_at_utc, units, level, grid fingerprint, message offsets,
raw SHA256, interval và mask. Retrieval time hiện nay không là historical available_at.

Batch theo tháng/domain và nhóm pressure/instant surface/accum riêng. GRIB monthly
request upper-air khoảng1240fields ở31ngày, không hứa provider chấp nhận mọi job;
đọc current limits trước khi tải, chia nhỏ theo ngày khi cần. Request key là SHA256
canonical JSON; store request/status/task_id/retry/bytes/hash, `.partial` rồi atomic
rename sau CRC/message-count/QC. Retry tối đa5 lần với backoff được log, không
silent skip tháng; resume chỉ khi checksum và expected coverage khớp. Không commit raw.

Expanded surface phải giữ7field contract:4instant ở6h, `tp,ssr,str` từ **đủ6
interval hourly** `(t-6h,t]`, kể cả edge giờ/ngày/tháng trước nếu cần. Không
zero-fill missing, forward-fill, hoặc cộng nhầm cumulative cycles. `tp m→mm`
×1000; net radiation J/m2 giữ theo6h (W/m2 chỉ chia21600s); STR signed.
Khác product phải đọc start/end/stepType, không lấy instantaneous GFS flux làm
ERA5 integrated net radiation. MSLP và static tensors dành cho Aurora là scope
khác, không ngầm có trong10upper fields. Core không dùng soil predictors.

## 4. Miền và boundary — PROPOSED

D0:18center points hiện tại, N14.75/W108.75/S13.5/E109.25. Đây là hộp tâm lưới,
không là polygon tỉnh. D1: N19/W104/S9/E114,41×41; buffer cả lục địa và biển
quanh miền đích. D2: N25/W100/S5/E120,81×81, chỉ sensitivity/cost, không default.
Các bounds là giả thuyết thiết kế, không bằng chứng tối ưu khí tượng. Mở rộng có
thể cung cấp context của hệ thống tiến vào miền, vẫn không có global dynamics
hoặc boundary forcing tương lai. Không lấy NWP future làm lateral boundary.

Lưới cùng0.25° và tọa độ đích phải là exact subset; kiểm trục/duplicate/units
trước index, không round để giả khớp. Regrid chỉ khi cần và khóa phương pháp bằng
train/pilot: bilinear cho instantaneous scalar/vector sau kiểm wind rotation,
conservative area remap cho lượng tích lũy, nearest cho categorical/masks;
không tái định nghĩa net/downward radiation. Giữ18target cells trên D0, không
thay nhãn hiện có bằng surface tải lại hoặc lấp gaps Phase1.

Spatial challenger đề xuất4conv3×3,dilation1/2/4/8,width32,RF31cells (halo15
cells=3.75°) mỗi chiều, rồi crop latent18target cells, temporal TCN giữRF29.
D1 đủ halo này quanh mọi target; D0 phải padding. D2 rộng hơn RF không tự đưa
thêm thông tin tới output: không train D2 mặc định với cùng local RF rồi gọi đó
là khai thác toàn miền. Global/multiscale encoder là nhánh capacity khác cần
control riêng, không đổi đồng thời miền/tầng/kiến trúc rồi quy kết một yếu tố.

850 hPa có thể dưới địa hình trong miền lớn. Không yêu cầu tất cả pixel miền
rộng có850 hợp lệ rồi vô tình loại mọi origin. Core D0 dùng cohort intersection
có đủ required history fields; expanded pilot phải khóa structural terrain masks,
missing-data policy và masked spatial encoder trước training. Zero sentinel trong
feature slot bị mask (nếu thiết kế được duyệt) không là zero observation; raw và
canonical giữ missing. Missing download không được ngụy trang thành terrain mask.
S0/M3 spatial ở cùng domain dùng cùng mask/encoder; báo rejection theo từng lý do.

## 5. Aurora — nhánh có điều kiện, hiện NO-GO

Đối chiếu riêng [AuroraPretrained](https://microsoft.github.io/aurora/models.html),
[batch contract](https://microsoft.github.io/aurora/batch.html),
[model code](https://github.com/microsoft/aurora/blob/main/aurora/model/aurora.py),
[HF checkpoint revision](https://huggingface.co/microsoft/aurora/tree/0be7e57c685dac86b78c4a19a3ab149d13c6a3dd),
[implementation license](https://github.com/microsoft/aurora/blob/main/LICENSE.txt),
[fine-tuning](https://microsoft.github.io/aurora/finetuning.html).

Ma trận generated `aurora_feasibility.csv` ghi3/4surface local,0/65 atmospheric
variable×level và thiếu3static compatible tensors. Standard pretrained input
4surface+5atmospheric×13levels, history2states cách6h, global recommended721×1440;
shape surface[B,2,H,W],atmos[B,2,13,H,W],static[H,W]. Unnormalised physical units,
latitude descending, longitude ascending `[0,360)`, levels exact order. Interface
có khả năng biến thiên shape/levels không chứng minh crop6×3 hay2levels có skill.

Base output cùng bộ4surface/5atmospheric; chỉ2t/10u/10v trùng7targets hiện tại.
Không tạo rain/2d/SSR/STR metrics bằng zero hoặc đồng nhất net với downward flux.
Hai-tầng TCN data không hoàn thành13tầng Aurora. `slt` là soil type; core không
dùng soil inputs và chưa cấp phép acquisition/sử dụng soil static cho nhánh riêng;
không tự bỏ/zero static đó để gọi checkpoint standard-compatible.
HRES fine-tuned0.25° là **T0**, không đồng nghĩa analysis, theo
[official caveats](https://microsoft.github.io/aurora/beware.html).

Checkpoint remote listing khoảng5.03decimalGB có revision; không tải/load weights.
Local weight identity và code git commit pin **NOT_AVAILABLE**; API commit không
truy cập được phải lưu thất bại, không tự chế SHA. Source tool-text snapshots có
hash, không phải full raw-code commit verification. HF card/implementation ghiMIT;
upstream ERA5/static licenses riêng, phải giữ attribution. Fine-tuning example
đã thửA10080GB, không phải minimum được đo cho dự án. Global input tensor floor
không là GPU peak; T4 Phase3 không chứng minh Aurora chạy được.60rollout6h không
là15-day skill. Adaptation cần đúng data/domain/code/checkpoint và resource pilot
được giao riêng, không triển khai ở4A.

## 6. Initial state song song Phase8

[NOAA NCO GFS/GDAS products](https://www.nco.ncep.noaa.gov/pmb/products/gfs/)
tách ANL và FH000. Official analysis inventories có TMP/SPFH/UGRD/VGRD/HGT
tại850/500; HGT:gpm cần đổi geopotential, SPFH mới làq. PRMSL:Pa là MSLP,
không phải surface pressure. Không giả `f000` là analysis chỉ vì lead0; phải
kiểm product/GRIB generating process, dataType, valid/reference/step, mỗi field.
Chu kỳ00/06/12/18 và0.25° là mô tả sản phẩm; exact available_at/latency trên
máy dự án chưa đo. Catalogue không chứng minh mọi file ở server cụ thể truy cập
được. Các directory attempts lỗi tool là unknown-access, không là missing product.
NOAA public-use statement không là SLA hoặc quyền bảo đảm cho third-party content:
[NWS disclaimer](https://www.weather.gov/disclaimer).

[ECMWF analysis schedule](https://confluence.ecmwf.int/spaces/DAC/pages/394237130/Pre-Schedule+Delivery)
liệt kê `od:oper:an`, step0scheduled00cycle05:40Z (và mỗi6h), tức340phút từ
valid cycle; đây là schedule/documentation, không là measured delivery của dự án.
Không dùng forecastOpenData để khẳng định được analysis. Quyền MARS/dissemination,
exact fields và phí/credentials analysis của tài khoản dự án **NOT_AVAILABLE**.
[Open Data](https://www.ecmwf.int/en/forecasts/datasets/open-data) là rolling
forecast subset, khoảng12runs; không tự gán quyền analysis hoặc đủL28history.

[ERA5/ERA5T](https://confluence.ecmwf.int/spaces/CKB/pages/76414402/ERA5+data+documentation)
phù hợp training/delayed reference, ERA5T khoảng5ngày trễ, final2–3tháng có thể
sửa. Không phải current state, không đồng nhất observation window với availability.
Không có nguồn nào được xác nhận cung cấp ngay7surface intervals+10upper fields
cho cảL28 trước cutoff. Analysis instantaneous không tự cấp past tp/SSR/STR6h.
Cần observed/reconstructed flux/rain đúng contract hoặc retrain input-subset
ablation riêng; không thế bằng future forecast flux rồi gọi độc lập.

L28 instant history trải162h, first accumulation kéo support thêm6h. Rolling
archive ngắn cần persisted warm cache/legitimate historical analysis source;
không tự cold-start bằng forward-fill. Log mỗi cycle: issued_at nếu có,
first_seen_at_utc,last_modified/ETag,complete_download_at,validated_at,available_at
(toàn biến/tầng/domain/history hợp lệ),raw SHA/version và poll interval. Không
đổi Last-Modified thành actual first availability. Khi bắt đầu polling muộn,
first_seen chỉ là upper bound của release time; báo interval censoring.

Operational origin state t0 và service cutoff tr khác nhau; bắt buộc available_at
≤tr, lag=tr−t0 và effective lead=valid_time−tr. Luôn báo requested vs effective
lead. GDAS/GFS/IFS→ERA5 shift: assimilation/model/terrain/vertical/grid/packing,
diurnal bias, moisture và accumulation source. Kiểm paired overlap nhiều mùa,
unit/grid/QC, bias/variance/tails và init-ablation cùng frozenmodel, không fit
correction bằng test. No state→abstain hoặc stale forecast có tuổi/validity rõ;
không chèn MOS/V14future vào input. ProductionMOS vẫn tách và giữ nguyên.

## 7. Phase4B protocol — PROPOSED/PENDING DATA, chưa train

M0: frozen Phase3 fixed3seed mean, chỉ score lại subset matching. M1:surface+850;
M2:surface+500; M3:surface+850+500. Cả hai tầng dùngcùng5vars vàunit. Primary
task Xpast→Ysurface7targets, direct60steps; không dự báo upper-air hoặc tự
rollout atmospheric state. Nếu cần joint upper-airY phải version/protocol mới.

Để có causal contrast, thêm **S0_matched** retrain surface control trên đúng
joint train cohort, cùng17continuous input slots và10upper masks, cùngwidth32/
TCN/decoder/loss/seed/budget; inactive slots bị mask chứ không giả số đo0.
M1/M2/M3 giữ đúng channel slots/parameter count. M0 frozen đã fit cohort cũ,
không là capacity/data-exposure-matched control của kiến trúc mới. Chuẩn hóa
unique common train-X cho từng variable×level; Yscales chỉ train, không full-data.

Tách spatial2×2: S0_spatial_D0/M3_spatial_D0/S0_spatial_D1/M3_spatial_D1, cùng
spatial encoder/RF/params và target18points; M4 là expanded multilevel arm.
So level effect trong mỗi domain và domain effect trong mỗi variable set.
So với own-grid TCN chỉ là model-system contrast vì đổi kiến trúc.
M5Aurora tách cohort/contract/targets phù hợp; không gộp vào7-target rank nếu
thiếu outputs. Core4arms×3seeds vàspatial4arms×3seeds=**24proposedfits**;
frozen baselines không fit, Aurora không nằm trong24. D2 không tự thêm trials.

L28primary; H1/4/12/28/60prefix cùng60output,6h. L4/L8 chỉ future separate
history ablation nếu được giao. Khóa origin splits UTC: train<2024-01-01;
validation[2024-01-16,2025-01-01); test[2025-01-16,2026-07-01),purge360h.
All18grid của origin cùngsplit; check label interval nonoverlap, history đã
quan trắc từsplittrước được phép. Frozen origins9274/1404/2124 là upper bounds,
không hứa upper-air sẽgiữ đủ; exact common intersection/masks/hash phải freeze
trước fit. Tất cả arms score cùngcohort; report original/native/intersection
counts và rejection theo gap/belowground/unit/availability; không chọn cohort
bằng lỗi forecast hay event severity. Surface gaps cũ không được lấp ngầm.

Seeds20261122/23/24,max30epochs,AdamWlr.001,weight_decay.0001,Huber nhưPhase3,
patience5/min_delta1e-5,clip1; batch32effective, microbatch8×accum4 cho **mọi**
newarm. Memory smoke/precision phải kiểm Kaggle trước khi freeze protocol;
AMP/determinism pinned, không silent budget reduction. Thời gian/resource budget
chưa đo, không gán Phase3peak205MB thành upper-air/spatial peak.
Chọnarchitecture bằngfullvalidation meanMAE/train_scale; tất cảseeds giữ lại,
fixed3seedmean, không best-seedtest. Lưutrials/failedattempts/learningcurves,
weights/optimizer/normalizers, source+config+dataset hashes, predictions và keys.

Benchmark Persistence/DailyPersistence/Climatology/LightGBM2/SurfaceTCN3;
Phase2Bamount/Phase2Cprobability-policy chỉ đúngtask, giữ outputs frozen.
MAE/RMSE/Bias/skill theo7vars,60leads,groups6–24/30–72/78–168/174–360h và360h;
rain0.1/1/5/10mm/6h đầy đủPOD/FAR/CSI/ETS và denominator/status, intensity bins,
month/UTC hour/calendarseason/grid, stability/multi-seed và cost. Nominal paired
origin-block CI1000rep30/60days, không iidgrid/lead; multiple comparisons phải
ghi exploratory hoặc predeclare correction. Forecast probability metrics chỉ
khi có probabilistic output thật; không gọi seedmean là calibrateddistribution.
RAW/MOSV14 chungcohort dànhPhase7, không tuyên bố vượt chúng tại4A/4B khi chưachấm.

Confirmatory prospective: lock protocol, code, source cutoff và finalweights
trước origin đầu tiên được ghi; giữ12tháng kế tiếp chưaxem để phủcalendarseasons,
đợireferenceđến hạn. Không đặt lại start sau khi xemloss; reporting cadence,
missingdelivery/latency vàstoppingpolicy đượcpreregister. Historicaltest2025–26
đã xem chỉ exploratory; refitrolling phải dùngtrainprefix vàbaselinechếđộ tương ứng.

## 8. Ước lượng, báo cáo và gate

`cost_estimates.csv`: T×G×channels×bytes cho denseprocessed; packedGRIB giảđịnh
12–24bits/value+128–512byte/message, không làbáo giá hoặc kíchthướcđãtải.
Expanded budget gồm10upper+4surfaceinstant+sp+3hourlyaccum, processed18channels.
Transfer=8×bytes/(Mbps×1e6), không gồmqueue/retry/protocol overhead. QC+lineage
vàtemporary ZIP/copy dựtrùriêng; mọiassumption đượckhóa config. Invoice, pricing,
queue/delivery vàGPUtime/peak chưađo→NOT_AVAILABLE, khôngđiền0. Inputtensorbytes
làlowerbound, không fullVRAM. Khôngmaterialize mọiwindows nếu state/indexđủ.

Xuất6PNG>=300DPI từCSVmetadata hoặc bảngestimateghiPROPOSED; không tạoforecast
predictions/learningcurves/metrics mới. `build`, `verify`, `render` lưu source
snapshots, config/environment/seedpolicy/commands/input/outputSHA, failures và
reconciliation tests. Figuremetadata dataset/split/modelNOT_AVAILABLE/caption/units
đầy đủ; independent visualQAghiđúngphạmvi, khônggánchecksumkhớpthànhlayoutđạt.

GO thiết kế/acquisition **pilot có điều kiện**, chưa cấp phép thực thi download;
fullacquisition chỉ sau pilot+quota/license/batching/storage gate. NO-GO Phase4B
training chođến khi dataset+cohort+normalization+mask+protocol+hardware PASS.
NO-GO Aurora execution/adaptationvàoperationalrelease hiện tại. Phase5/6/7/8
vẫnPLANNED; không tự hoàn thành các phase sau vì đã audit.

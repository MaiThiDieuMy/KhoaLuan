# Kiểm toán, khắc phục và kiểm định Weather System

**Ngày kiểm toán:** 2026-11-05  
**Phạm vi:** Weather MOS, hợp đồng dữ liệu ECMWF Open Data/ERA5, ET0/ETc và đường đi runtime.  
**Không thuộc phạm vi:** RAG, Gemini, UI ngoài việc làm rõ nhãn của panel Weather.  
**Bảo toàn:** không train lại, không thay artifact/release hoạt động, không migration, không xóa forecast hay dữ liệu RAG.

## A. Tóm tắt điều hành

Đã xác nhận được lỗi dữ liệu có thể tái hiện: khi adapter lấy hiệu của hai
trường tích lũy Open Data, một số khoảng sáu giờ `tp` và `ssr` âm dù các message
GRIB gốc không thiếu dữ liệu. Ví dụ GRIB IFS 2026-10-23 12Z tại 13,75 N,
108,75 E có `ssr(0--24 h)=19.562.497,029967308 J m-2` và
`ssr(0--30 h)=19.529.729,287459373 J m-2`; hiệu là
`-32.767,742508 J m-2`. Hai message đều có `numberOfMissing=0`. Đây là sai số
do hiệu của trường tích lũy/packing ở cận zero, không phải bằng chứng cho bức
xạ âm vật lý hay missing-value bị đổi thành zero.

Đã bổ sung guard trước inference, kiểm tra khoảng thời gian, guard phản hồi cho
hàng lịch sử, test hồi quy và metric vận hành. Không thể tuyên bố release đã
được kiểm định lại: container đang chạy chưa được rebuild từ mã sửa đổi và bộ
source/feature huấn luyện joint-model hiện không có trong repository. Không
tạo candidate model hay thay release.

Kết quả Open Data--ERA5 giữ nguyên là bằng chứng **legacy trước source guard**:
trên 5 issue blocks cuối tháng 10, 2.430 cặp/target ở leads 6--186 h, RMSE MOS
thấp hơn RAW theo aggregate cho bảy target. Tuy nhiên nhánh mưa không an toàn
cho quyết định: ở ngưỡng khí tượng 0,1 mm/6 h, MOS gọi mưa 2.428/2.430 khoảng
trong khi ERA5 có 1.611, FAR 0,337 và ETS 0,002. Do đó hệ thống **chưa sẵn sàng
cho khuyến nghị/hoãn tưới tự động**; chỉ phù hợp local demo/research có cảnh báo
giới hạn và provenance rõ ràng.

## B. Luồng hệ thống và hợp đồng dữ liệu đã kiểm tra

```text
ECMWF Open Data GRIB (oper/fc, IFS control)
  -> ecmwf_grib.py: đọc metadata, interval accumulated 6 h, grid/units
  -> import_forecast.py: contract + source guard -> joint MOS model
  -> physical output guard + PostgreSQL ForecastValue / quality_flags
  -> /api/weather/overview -> Weather Context / UI

ERA5/ERA5T (đối chiếu, không thay forecast)
  -> open_data_era5_evaluation.py: ghép exact grid/valid-time/lead/interval
  -> metrics RAW, MOS, constrained MOS và rain-event metrics
```

Contract hiện hành có bảy target: `10u`, `10v`, `2d`, `2t`, `tp`, `ssr`, `str`.
`tp` là m, `ssr`/`str` là J m-2 trong GRIB nguồn rồi được chuẩn hóa theo contract;
`tp` và `ssr` là non-negative accumulated targets, còn `str` được phép có dấu.
Adapter chỉ nhận accumulated interval đúng 6 giờ, kết thúc đúng `valid_time`;
target tức thời phải có `start_time == end_time == valid_time`.

Kiểm tra GRIB trực tiếp xác nhận `tp`, `ssr`, `str` có `stepType=accum`,
`startStep=0`, `endStep` theo lead, `typeOfStatisticalProcessing=1`, không có
bitmap/missing ở các message đã lấy mẫu. Quy ước accumulation phải luôn được
diễn giải theo sản phẩm: tài liệu ECMWF/Copernicus nêu rõ accumulation của ERA5
hourly là khoảng kết thúc ở thời điểm hợp lệ và quy ước forecast/reanalysis
không được trộn lẫn. Xem [ECMWF conversion table](https://confluence.ecmwf.int/spaces/CKB/pages/197702790/Conversion%2Btable%2Bfor%2Baccumulated%2Bvariables%2Btotal%2Bprecipitation%2Bfluxes).

## C. Phát hiện, nguyên nhân gốc và trạng thái khắc phục

| ID | Mức độ | Phát hiện và bằng chứng | Khắc phục / kiểm chứng | Trạng thái |
| --- | --- | --- | --- | --- |
| W-01 | High | Có 15 `tp` và 47 `ssr` RAW âm trong 52.920 hàng export; cohort 5 run có lần lượt 13 và 21 hàng âm. GRIB mẫu không missing; hiệu cumulative làm lộ quantization ở zero. | `constrain_source_accumulation` và `apply_source_physical_constraints` clamp chỉ `tp`/`ssr` âm trước model, giữ cờ/lý do. Unit tests cover `-0,244140625`, signed `str`, NaN và metadata. | **FIXED_AND_VERIFIED** ở source + regression test; cần deployment để áp dụng cho import mới. |
| W-02 | High | Import trước đây không fail-closed cho message missing/non-finite và có thể nhận interval sai ở nguồn tabular. | Adapter từ chối `numberOfMissing>0`/non-finite; importer validate exact interval, source guard trước inference. | **FIXED_AND_VERIFIED** ở source + regression test. |
| W-03 | Medium | Hàng đã lưu trước guard vẫn có RAW `tp`/`ssr` âm, có thể xuất hiện trong API. | Context chỉ clamp response legacy về zero và gắn `legacy_response_non_negative_source_clamp`; không sửa DB/historical metrics. | **FIXED_AND_VERIFIED** ở source + regression test; container hiện hành chưa rebuild. |
| W-04 | High | Direct Open Data rain skill xấu: MOS mưa gần như mọi interval khô. Correction dương median 0,557 mm ở ERA5-dry intervals. | Không sửa model theo một cohort; ghi diagnostics, block rain-action gate. | **INVESTIGATED_NOT_RESOLVED**: cần nhiều issue date/mùa và source training để xác định domain shift hay calibration/model defect. |
| W-05 | Medium | `ssr` MOS vẫn kém RAW ở 7 leads (12,18,24,30,96,168,186 h); lead 186 N=18, RAW gần zero. | Giữ output guard, báo metrics theo lead; không cherry-pick metric. | **INVESTIGATED_NOT_RESOLVED**. |
| W-06 | Critical | Artifact/model spec và checksum hợp lệ, inference sign/additivity đã smoke-test; nhưng training code/data joint-model, feature snapshots và proof purge không còn. Archive/notebook còn lại dùng cấu trúc/params khác. | Không retrain, không claim leakage-free; ghi inventory và provenance gap. | **BLOCKED_BY_EVIDENCE**. |
| W-07 | Medium | Monitoring chưa phân biệt source clamp với output clamp hoặc correction drift. | Thêm 4 gauges: mean correction, source/output constraints, invalid legacy non-negative sources. | **FIXED_AND_VERIFIED** ở mã/compile; **chưa live** đến khi rebuild có phê duyệt. |
| W-08 | Medium | Panel 6-hour MOS có thể bị hiểu là hourly forecast. | Nhãn UI làm rõ “MOS nội bộ (mỗi 6 giờ)”; hourly Open-Meteo là nguồn riêng. | **FIXED_AND_VERIFIED** bằng frontend build; chưa deployment. |

## D. Audit công thức và đơn vị

### D.1 Accumulation, grid và thời gian

Evaluator chỉ ghép forecast/reference khi khớp target, latitude, longitude,
`valid_time`, lead và six-hour interval. Không nội suy thời gian để lấp reference
thiếu. `tp` quy đổi thành mm/6 h trong metric event; `ssr`/`str` giữ J m-2/6 h.
Không dùng ERA5-Land hoặc forecast khác làm proxy ERA5 trong đánh giá này.

Kết quả GRIB mẫu xác nhận issue/valid/step metadata cần cho phép hiệu
`accum(0--t) - accum(0--t-6)`. Điều này chỉ đúng khi hai message chung start
step/cycle và khoảng trước đủ 6 h; validation mới buộc điều kiện đó. `str` là
net thermal radiation có dấu nên không được zero-clamp.

### D.1a Bổ sung remediation packing-aware (2026-11-05)

Guard source ban đầu chỉ xử lý dấu âm. Điều đó chưa đủ: FAQ ecCodes của ECMWF
xác nhận hai cumulative field được packed độc lập có thể tạo cả interval âm nhỏ
và interval dương nhỏ giả khi lấy hiệu. Code hiện lấy `packingType`,
`bitsPerValue`, `packingError`, `numberOfMissing`, data/validity time và step
metadata trên từng message. Với hiệu `current - previous`, cận sai số là
`packingError_current + packingError_previous` sau khi đổi đơn vị chuẩn.

Phân loại đã cài đặt cho `tp`/`ssr` là `valid_positive`, `exact_robust_zero`,
`zero_ambiguous_due_to_packing`, `near_zero_ambiguous_due_to_packing`,
`negative_consistent_with_packing`; giá trị nằm trong cận ambiguity được xử lý
zero, vẫn giữ raw/provenance. Giá trị `< -bound` là
`GribAdapterError`, không clamp. Missing/non-finite, mismatch interval/grid,
hoặc thiếu `packingError` cũng fail-closed. `str` nhận
`signed_interval_valid` và không đổi dấu.

GRIB Open Data run 2026-11-02 00Z được đọc trực tiếp: `tp`, `ssr`, `str` có
`stepType=accum`, `startStep=0`, `numberOfMissing=0`, `packingType=grid_ccsds`.
Ở lead 6 h, packing error lần lượt là `3,0517578125e-05 m`,
`16384 J m-2`, `4096,25 J m-2`; ở lead 42 h là
`0,0001220703125 m`, `32768 J m-2`, `16385 J m-2`. `forecastReferenceTime`
không được GRIB này expose; `dataDate/dataTime` và `validityDate/Time` được
adapter kiểm tra qua `run_time + endStep`, không giả lập key thiếu.

Đối chiếu negative `tp=-0,1220703125 kg m-2` ở lead 42 h: packing error của
messages 0--36/0--42 h là `0,00006103515625` và `0,0001220703125 m`; sau đổi
sang kg m-2, bound hiệu là `0,18310546875 kg m-2`. Điểm âm này vì vậy thuộc
`negative_consistent_with_packing`, không phải precipitation âm lớn. Không có
kết luận tương tự nào được áp cho giá trị âm vượt bound.

Trong `quality_flags`, mỗi accumulated row mới giữ cumulative current/previous,
raw de-accumulated, processed value, QC class, packing bound/error/type/bits và
source constraint reason. Tabular import có negative `tp`/`ssr` bị từ chối vì
không có cặp packing errors chứng minh đó là noise. Đây là sửa source code/test;
chưa áp dụng cho rows/container runtime cũ và không rewrite historical data.

### D.2 ET0, ETc và giới hạn nông học

P2/Open Data evaluator tính sensitivity ET0 chuẩn FAO-56 từ weather forcing
cùng giả định áp suất 101,3 kPa và complete local day. FAO-56 dùng Penman--
Monteith daily, với soil heat flux xấp xỉ zero ở bước ngày và conversion gió
10 m sang 2 m; công thức và assumptions được đối chiếu với [FAO-56 Reference
Manual](https://www.fao.org/fileadmin/user_upload/faowater/docs/ReferenceManualETo.pdf).

ETc chỉ có nghĩa là `ETc = Kc × ETo` khi có Kc/giai đoạn/canh tác hợp lệ; nó
không tự sinh lượng tưới. [FAO-56](https://www.fao.org/4/X0490E/X0490E00.htm)
và công thức ETc trong [tài liệu FAO](https://www.fao.org/4/X0490E/x0490e0a.htm)
đều đòi hỏi crop/soil/water context. Vì chưa có soil water, mưa hiệu dụng,
root-zone và Kc/giai đoạn đã xác minh cho từng case, không tính irrigation
volume/ETc như kết quả thực địa.

## E. Kiểm tra model, training và leakage

Release đang được cấu hình là `weather-correction-2026-10-17`: 7 target,
15 feature weather, 30 input columns với joint target-category model;
`HistGradientBoostingRegressor` trong runtime là scikit-learn 1.6.1,
`learning_rate=0,05`, `max_iter=500`, `max_leaf_nodes=31`,
`min_samples_leaf=250`, `l2_regularization=20`, `random_state=42`.

Smoke fixture 10 rows cho output finite, correction không triệt tiêu và sai số
additivity tối đa `1,1e-16`: `corrected = raw + predicted_correction`, với
correction là `model.predict × target_scale`. Artifact/schema/checksum pass.

Manifest historical ghi 15.422.400 rows cho 67 partition tháng 2018--2023;
thiếu 2018-11/12, 2019-02/12 và 2022-05. Spec release khai train 10.024.560,
validation 2.411.640, test 2.759.400 và purge 360 h; frozen test prediction
có đúng 2.759.400 rows. Tuy nhiên không còn code joint-model + frozen feature
data để tái tạo split, xác minh purge thực thi hoặc train candidate công bằng.
Không dùng test predictions để train lại vì sẽ làm rò rỉ evaluation.

### E.1 Reproducible candidate-training handover (2026-11-05)

Inventory thực tế tìm thấy Gold rows tại
`data/training/tigge_era5_correction/`: 67 monthly `training_rows.parquet`,
15.422.400 rows, khoảng 542 MB. Một partition 2018-01 xác nhận đúng 15
`feature_*`, temporal/grid keys, `tigge_value`, `era5_value`, `target_error`
và bảy targets; raw TIGGE/ERA5/canonical files còn có trên local. Frozen
`artifacts/weather/research/test_predictions.parquet` (157 MB) vẫn tách biệt
và package mới cấm dùng nó làm label train.

`training/kaggle_weather/` chuẩn bị candidate-only pipeline: schema/units and
float32 correction-parity validation, split theo issue time (train trước
2022-01-01; validation 2022-01-16--2022-12-31; test
2023-01-16--2023-12-31), embargo 360 h, manifest/checksum/smoke export,
two-stage `tp` model, validation-only isotonic calibration and threshold
selection, event/amount evaluator, notebook Kaggle và candidate verifier.
Không có full training/candidate artifact/release change local. Trạng thái bàn
giao: **NEEDS_USER_KAGGLE_RUN**.

### E.2 Điều chỉnh coverage bắt buộc 2018-01..2026-06 (2026-11-06)

Yêu cầu thực nghiệm được sửa thành Gold coverage 2018-01 đến hết 2026-06, thay
vì ngầm coi manifest 2018--2023 là complete. Kiểm kê hiện tại có 67 partitions
đến 2023-12; thiếu năm tháng trong historical range (`2018-11`, `2018-12`,
`2019-02`, `2019-12`, `2022-05`) và toàn bộ 30 tháng `2024-01..2026-06`: tổng
**35** Gold partitions. Raw TIGGE/ERA5 directories thực tế đã có cho phần lớn
2024--2026-06, nhưng chưa được canonicalize/materialize; `2019-02` không có
local TIGGE raw directory và `2018-12` chỉ có một TIGGE file, cần source audit
trước khi coi là complete. Open Data 2026 lưu trong repository chỉ là cohort
vận hành ít runs, không phải TIGGE historical source và không được thay thế
tháng thiếu; ERA5 đơn lẻ hoặc frozen predictions cũng không phải training rows.

`prepare_data.py` nay export `missing_partition_plan.json` và notebook Kaggle
gọi `--require-complete`: nó fail trước train nếu chưa có đúng monthly Gold
Parquet được xây từ matching TIGGE forecast + ERA5 reference. Split mới là
train trước 2024, validation 2024-01-16..2024-12-31, test
2025-01-16..2026-06-30, với embargo 360 h. Trạng thái hiện tại là
**BLOCKED_MISSING_GOLD_PARTITIONS**, chưa phải `NEEDS_USER_KAGGLE_RUN`.

Bản package mở rộng tiếp theo huấn luyện đủ bảy targets: sáu model correction
riêng (`2t`, `2d`, `10u`, `10v`, `ssr`, `str`) so sánh hai HGB configurations
và chọn per-target chỉ từ validation RMSE; `tp` vẫn là two-stage occurrence +
conditional amount. Evaluator tạo MAE/RMSE/Bias theo target/lead/month, SSR
daylight-versus-zero-reference, rain event/reliability/amount metrics; verifier
yêu cầu đúng bảy targets, exact feature order, checksum/version, constraints
`tp/ssr >= 0` và `2d <= 2t`. Những model này chỉ là code chuẩn bị cho Kaggle,
không phải kết quả thực nghiệm hay candidate release.

### E.3 Gold materialization correction (2026-11-06)

The requested training domain is **2018-01 through 2026-06**, not the former
2018--2023 Gold snapshot. `prepare_data.py` now inventories source availability
separately from Gold completeness. Its actual inventory finds 35 missing Gold
months: 33 have the minimum local raw TIGGE/ERA5 file groups and are only
*candidates* for materialization; `2018-12` has one TIGGE file and requires a
source audit; `2019-02` has no local TIGGE file and requires reacquisition.

Direct materialization later confirmed a third source gap: the local
`2019-12` partition has surface and 850-hPa data for 2019-12, but its only
500-hPa file actually contains issue times from 2022-05. It is rejected rather
than relabelled or substituted. The usable Kaggle cohort therefore declares
the three gaps `2018-12`, `2019-02`, `2019-12` in its manifest.

`training/kaggle_weather/materialize_gold.py` is the active
raw-GRIB-to-Gold path. It writes only previously absent partitions, refuses
overwrite, includes the following ERA5 calendar month for 360-hour valid-time
coverage, and fails closed on issue/valid time, grid, predictor, units,
six-hour reference or packing-aware accumulation QC errors. Individual
forecast/grid samples with invalid non-packing-negative `tp`/`ssr`, or a
missing predictor at an exact run/lead, are excluded across all seven targets
and counted rather than imputed. A 2024-01 check found a `tp` interval of
`-0.0015821456909179688` below its reported packing bound
`-5.960464477539062e-07`; a direct study-grid scan subsequently found a
worst 2024-01 `tp` interval of `-0.015258729457855225 kg m^-2`. These values
are orders of magnitude below the applicable packing bound, so they are
source-data invalidity rather than packing ambiguity; neither was clipped or
converted to zero.

The final local inventory contains **99 Gold monthly partitions, 22,689,758
rows and 912,460,687 source bytes**, spanning 2018-01 through 2026-06 with the
three named whole-month source gaps above. The Kaggle Gold archive contains 99
Parquet entries plus `dataset_manifest.json` and `config.yaml`; its status is
`USABLE_WITH_KNOWN_SOURCE_GAPS` and SHA-256 is
`91C293333B042F5D11DBFEA91653765101888DB7B68549963A9ACC27CFB160D9`.
`package_for_kaggle.py` refuses any undeclared gap. No model was trained or
promoted locally; handover status is **NEEDS_USER_KAGGLE_RUN**.

## F. Kết quả kiểm định thực nghiệm hiện có

Lệnh tái sinh read-only đã chạy:

```powershell
python pipelines/weather/open_data_era5_evaluation.py `
  --forecast-csv data/weather/open_data_validation/open_data_forecasts.csv `
  --era5-grib data/weather/era5/open_data_validation/era5_open_data_instantaneous_202610.grib `
  --arco-reference-csv data/weather/era5/open_data_validation/era5_arco_hourly_accumulations_202610.csv `
  --as-of 2026-11-05T23:59:59Z `
  --output-dir docs/weather/mos_validation
```

Kết quả: 52.920 forecast rows, 17.010 matched target-pairs, bảy target, bảy
runs trong inventory nhưng matched cohort là năm issue blocks có coverage đúng;
leads 6--186 h. Không có reference 192--360 h. Chi tiết tái lập nằm trong
`docs/weather/mos_validation/OPEN_DATA_MOS_VS_ERA5_*.csv`.

| Target | N | RAW RMSE | MOS RMSE | RMSE skill MOS | Kết luận cohort legacy |
| --- | ---: | ---: | ---: | ---: | --- |
| `10u` (m s-1) | 2.430 | 1,035 | 0,767 | +25,90% | cải thiện aggregate |
| `10v` (m s-1) | 2.430 | 1,262 | 1,000 | +20,79% | cải thiện aggregate |
| `2d` (K) | 2.430 | 1,108 | 0,871 | +21,42% | cải thiện aggregate |
| `2t` (K) | 2.430 | 1,775 | 0,972 | +45,25% | cải thiện aggregate |
| `tp` (mm/6 h) | 2.430 | 1,809 | 1,422 | +21,42% | continuous gain, event reliability fail |
| `ssr` (J m-2/6 h) | 2.430 | 1.082.309 | 905.352 | +16,35% | 7 lead regressions |
| `str` (J m-2/6 h) | 2.430 | 261.763 | 251.693 | +3,85% | 7 lead regressions |

Các con số trên không đánh giá import đã patch: forecast rows được lưu trước
source guard. Chúng được giữ nguyên để provenance không bị thay đổi. Phải
import/replay có kiểm soát sau khi deploy guard và ghép ERA5 cohort mới trước
khi dùng các số này để xét release.

Historical TIGGE--ERA5 2023 frozen test predictions cũng có RMSE MOS thấp hơn
RAW ở bảy target (ví dụ `tp`: 4,015 -> 2,709 mm/6 h), nhưng đó là `ecmf/cf`
TIGGE, không phải bằng chứng thay thế cho Open Data `oper/fc`.

## G. RCA mưa, SSR và physical constraints

### G.1 Mưa

Ở ngưỡng phân tích 0,1 mm/6 h: ERA5 1.611/2.430 rainy; RAW 1.560;
MOS 2.428. RAW có 1.344 hits, 267 misses, 216 false alarms, POD 0,834,
FAR 0,138, CSI 0,736, ETS 0,391. MOS có 1.611 hits, 0 misses, 817 false
alarms, POD 1,000, FAR 0,337, CSI 0,664, ETS 0,002. Constrained MOS giống MOS
vì `tp` MOS cohort không âm.

Ở 1 mm, MOS tăng POD 0,563 -> 0,887 và CSI 0,444 -> 0,539, nhưng FAR tăng
0,323 -> 0,421. Các ngưỡng 5 và 10 mm không có hits nên không chứng minh được
heavy-rain skill. Mười lead bins `tp` MOS kém RAW là 6--48 h, 60 h và 72 h;
các bin 6--24 h chỉ có 90 point/bin và RAW RMSE 0,089--0,174 mm, MOS
0,573--0,693 mm với bias dương 0,539--0,650 mm. Pattern ủng hộ positive offset
trên cohort, nhưng 5 issue blocks/ít mùa không cho phép kết luận cơ chế nội tại
của model thay vì product-domain shift hoặc regime thời tiết.

### G.2 SSR/constraints

`ssr` MOS kém RAW tại 12, 18, 24, 30, 96, 168, 186 h. Output constraint đưa
119 output `ssr` MOS âm về zero trong legacy cohort, giảm MAE 1.508 J m-2 và
RMSE 54 J m-2, song không giải quyết lead 186 (N=18, raw gần zero). Source
guard mới giải quyết một lỗi khác: `ssr` RAW âm từ interval differencing;
không được diễn giải source clip là calibration hay RMSE improvement.

## H. Runtime, observability và E2E

Read-only HTTP check thực tế gọi:

```text
GET /api/weather/overview?latitude=13.77&longitude=109.22&
start=2026-11-05T00:00:00Z&end=2026-11-08T00:00:00Z&hours=72
```

trả `200`: MOS complete, 84 values, source `ecmwf_open_data_ifs_control`,
release `weather-correction-2026-10-17`; hourly Open-Meteo có 72 records.
Response không có corrected `tp`/`ssr` âm. Đây xác nhận đường runtime hiện hữu,
không phải xác nhận code patch mới vì backend image chưa rebuild.

Metric code mới (sau deployment) cần theo dõi từng target: mean correction,
source constraints, output constraints, và invalid legacy raw count. Alert đề
nghị: source/output constraint khác 0 phải có log/review; sustained correction
drift là trigger thu thập reference/đánh giá, không tự retrain hoặc promote.

## I. Regression tests và build

Đã chạy:

```text
python -m pytest -q tests/test_weather_physical_constraints.py
  tests/test_weather_context.py tests/test_weather_contract.py
  tests/test_weather_skill_evaluation.py tests/test_agro_weather_evaluation.py
  tests/test_open_data_era5_evaluation.py tests/test_hourly_weather.py
=> 34 passed, 1 skipped

python -m pytest -q tests/test_weather_physical_constraints.py
  tests/test_weather_context.py tests/test_weather_contract.py
  tests/test_open_data_era5_evaluation.py tests/test_monitoring_config.py
=> 21 passed, 1 skipped

frontend: npm.cmd run build => PASS
```

Chỉ còn warning SQLAlchemy deprecation có sẵn và Vite chunk >500 kB; không che
lấp failure kiểm toán. Bộ test source guard bao gồm reject interval 5 h,
non-finite, preserve `str` signed, source quality flags và legacy API behavior.

## J. Gate quyết định

| Gate | Điều kiện | Trạng thái | Bằng chứng/quyết định |
| --- | --- | --- | --- |
| A -- source/contract | interval, units, invalid values an toàn | **PARTIAL** | code/tests pass; chưa deploy và historical rows không rewrite. |
| B -- physical/ET0 | non-negative/signed semantics; ET0 scope rõ | **PARTIAL** | guards pass; ET0 chỉ forcing sensitivity, không farm ET0/ETc. |
| C -- training/reproducibility | split/purge/candidate tái tạo | **BLOCKED_BY_EVIDENCE** | thiếu joint training code/features; không retrain. |
| D -- rain decision quality | event skill đủ cho action | **FAIL** | 0,1 mm FAR 0,337, ETS 0,002; không tự hoãn tưới. |
| E -- operational forecast verification | đủ runs/seasons/15 ngày | **PARTIAL** | 7/7 targets nhưng only 5 matched issues, 6--186 h. |
| F -- agricultural relevance | ET0/ETc/irrigation có evidence | **PARTIAL** | FAO calculation checked; thiếu soil/root-zone/Kc validated/outcomes. |
| G -- E2E/observability | runtime mới + metrics/UI deployed | **PARTIAL** | existing endpoint and build pass; patched image/monitoring chưa deployment. |
| H -- release readiness | tất cả safety/evidence gates đạt | **NOT_READY** | giữ release hiện hành, không promote. |

## K. Việc cần làm tiếp theo, theo thứ tự an toàn

1. Phê duyệt build/deploy riêng cho source guard, interval validation, context
   flags, gauges và UI label; không đổi artifact/release.
2. Replay một cohort Open Data **mới** từ object đã lưu dưới mã đã deploy, giữ
   raw/provenance, rồi ghép ERA5 đúng time/grid/interval để phân biệt fix input
   validity với skill model. Không sửa historical CSV hiện có.
3. Khôi phục hoặc chứng minh unavailable của joint training code, feature
   schema/snapshots, split manifest và purge implementation. Chỉ sau đó mới
   train candidate tách train/validation/test theo thời gian và đánh giá độc
   lập; không ghi đè release.
4. Tích lũy nhiều issue dates/mùa, final ERA5 và leads 192--360 h; bootstrap
   theo issue/event block. Với mưa, đánh giá calibration/discrimination trên
   cohort độc lập trước mọi action-oriented advisory.
5. Muốn chuyển sang khuyến nghị nông học cần thêm soil moisture, effective
   rainfall, root depth/Kc theo stage có nguồn và nhãn/đánh giá thực địa. Không
   suy ra lượng tưới từ ET0 forecast một mình.

## L. Kết luận

**MOS có cải thiện continuous forecast skill không?** Trong cohort Open
Data--ERA5 legacy nhỏ, aggregate RMSE giảm ở 7/7 target, nhưng chỉ mô tả 5
issue blocks, 6--186 h và không xác nhận bản source-guard đã deploy.

**MOS có phân biệt mưa tốt không?** Không đủ bằng chứng. Nó tăng POD nhưng tạo
false alarms ở ngưỡng 0,1 mm và ETS gần zero; cần cải tiến/điều tra riêng nhánh
mưa, nhưng không sửa model bằng cohort này.

**Có dùng cho cảnh báo/tưới được không?** Có thể hiển thị như forecast nghiên
cứu có provenance và limitations; chưa có căn cứ dùng MOS mưa để tự động cảnh
báo hành động, hoãn tưới hay đưa lượng nước. Không có candidate/release mới
được tạo hoặc promote trong audit này.

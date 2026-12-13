# Kiểm định trực tiếp MOS trên ECMWF Open Data IFS và ERA5

## Addendum 2026-11-11 — V14 shadow trên Open Data–ERA5

V14 đã được load bằng đúng `scikit-learn==1.6.1`, kiểm tra checksum và chạy
read-only shadow trên 37.800 dòng của năm issue Open Data đã lưu. Runtime tái tạo
đúng 59 feature của nhánh occurrence; 18/18 ô lưới phải có mặt ở mọi issue/lead,
nếu thiếu runner dừng thay vì tính spatial context trên miền bị cắt. Không forecast
nào được ghi vào PostgreSQL, không đổi release và V12 vẫn là release active giới
hạn.

ERA5/ERA5T hiện có ghép được **17.010 target-pairs**, tương ứng 2.430 cặp cho mỗi
target và 31 lead bins từ 6 đến 186 giờ. Leads 192–360 giờ chưa có reference trong
cohort này. Sáu nhánh không phải mưa của V14 bằng V12 đến sai số số học; nhánh
`tp` có kết quả sau:

| Target | N | RAW RMSE | V12 RMSE | V14 RMSE | V14 skill so với RAW | V14 so với V12 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `tp` (mm/6 h) | 2.430 | 1,8447 | 1,3279 | 1,3129 | +28,83% | +1,13% |

V14 `tp` MAE là 0,7585 mm/6 h, bias +0,0442 mm/6 h. Issue-block bootstrap 10.000
lần cho chênh RMSE `RAW − V14` là 0,5319, khoảng mô tả 95% 0,3839–0,6767;
leave-one-issue-out 0,4604–0,5731. Chỉ có năm issue blocks gần nhau nên đây là
độ bất định mô tả, không phải khoảng tin cậy cho vận hành theo mùa. V14 amount
kém RAW ở 3/31 lead bins: 12, 24 và 60 giờ, giảm từ 6 bad bins của V12.

Evaluator nay chấm trực tiếp các event heads mà runtime xuất ra, tách khỏi phép
đặt threshold lên lượng mưa liên tục:

| Ngưỡng khí tượng | Method | Hits | Misses | False alarms | POD | FAR | CSI | ETS |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0,1 mm/6 h | RAW / V12 active head | 1.041 | 570 | 88 | 0,646 | 0,078 | 0,613 | 0,308 |
| 0,1 mm/6 h | V14 direct head | 1.335 | 276 | 101 | 0,829 | 0,070 | 0,780 | 0,504 |
| 1 mm/6 h | RAW / V12 active head | 493 | 382 | 235 | 0,563 | 0,323 | 0,444 | 0,272 |
| 1 mm/6 h | V14 direct head | 522 | 353 | 234 | 0,597 | 0,310 | 0,471 | 0,299 |
| 5 mm/6 h | RAW / V12 active head | 0 | 55 | 102 | 0 | 1 | 0 | −0,015 |
| 5 mm/6 h | V14 direct head | 0 | 55 | 18 | 0 | 1 | 0 | −0,006 |
| 10 mm/6 h | RAW / V12 active head | 0 | 0 | 13 | — | 1 | 0 | 0 |
| 10 mm/6 h | V14 direct head | 0 | 0 | 0 | — | — | — | — |

V14 cải thiện rõ event discrimination tại 0,1 và 1 mm trên cả cohort; CSI 0,1 mm
theo từng issue nằm trong 0,749–0,805 và CSI 1 mm trong 0,449–0,500. Nhưng cả
V14 lẫn RAW đều **bỏ lỡ toàn bộ 55 sự kiện ERA5 ≥5 mm/6 h**. Việc V14 giảm false
alarms 5 mm từ 102 xuống 18 không bù được POD bằng 0. Không có event ERA5 ≥10 mm
nên ngưỡng đó vẫn `NOT_EVALUATED`, không được coi zero false alarm là skill.

Chẩn đoán probability xác nhận đây không chỉ là threshold hơi cao: tại 5 mm,
V14 có Brier 0,0254, Brier skill so với climatology **−0,1487**, AP 0,0271; xác
suất trung bình trên 55 observed events chỉ 0,0276, còn thấp hơn 0,0348 trên
non-events. Xác suất lớn nhất của một observed event là 0,2028, dưới decision
threshold 0,25, nên không event nào được bắt trúng. Ngược lại, 0,1 mm có Brier
skill 0,5729/AP 0,9739 và 1 mm có 0,2653/0,7222. Như vậy V14 học được rain
occurrence nhẹ/vừa trong cohort nhưng ranking của head 5 mm không chuyển được từ
TIGGE lịch sử sang cohort Open Data cuối tháng 10. Không được hạ threshold hậu
nghiệm trên chính năm issue này rồi gọi là sửa model; cần cohort Open Data–ERA5T
độc lập, nhiều mùa và đủ heavy events để tái thiết kế/hiệu chỉnh nhánh này.

Kết luận so sánh model: **V14 tốt hơn V12 trên bằng chứng hiện có**. Sáu target
khác không đổi, `tp` amount tốt hơn và event heads 0,1/1 mm tốt hơn; tại 5 mm cả
hai có POD=0 nhưng V14 giảm false alarms. Vì vậy ngày 11/11 V14 được đưa vào
`LIMITED_OPERATIONAL_ACTIVE`, còn V12 là rollback release. Cổng **full rain
decision vẫn BLOCKED** vì chưa nhận diện được mưa ≥5 mm, chỉ có năm issue cuối
tháng 10 và không phủ 15 ngày. V14 không được tự động hoãn tưới/cảnh báo mưa lớn;
probabilities chỉ là advisory/audit. Các artifact tái lập nằm
tại `data/weather/candidate_artifacts/full_20261111_v14/open_data_shadow_vs_v12/`,
trong đó file `era5_evaluation/OPEN_DATA_MOS_VS_ERA5_direct_event_head_metrics.csv`
giữ metrics overall, từng lead và từng issue. Signed runtime là
`weather-mos-v14-c9269f2b7d46`; smoke trong image `scikit-learn==1.6.1` PASS
2.000 dòng/7 targets, API báo đúng release V14. Regression toàn repository sau
thay đổi runtime/evaluator: **219 passed, 1 skipped**.

## Addendum 2026-11-09 — kích hoạt V12 có giới hạn

Theo phê duyệt trực tiếp của operator, signed release
`weather-mos-v12-72cfbbc2488f` được kích hoạt cho forecast mới ở chế độ
**LIMITED_OPERATIONAL_ACTIVE**. Việc kích hoạt không thay đổi các metrics hoặc
giới hạn bằng chứng trong báo cáo này: V12 cung cấp correction cho đủ bảy target,
nhưng signed `event_decision_route` vẫn là `raw`, probability heads chỉ được lưu
để audit/tham khảo và `automatic_irrigation_deferral=false`. Release cũ
`weather-correction-2026-10-17` cùng các `ForecastRun` cũ được giữ nguyên để
rollback và so sánh ghép cặp. Trạng thái này không phải xác nhận rain-event skill
theo mùa; các cổng còn thiếu vẫn áp dụng trước khi cho phép hành động mưa tự động.

## Addendum 2026-11-09 — mở rộng cohort tích lũy và sửa lỗi đánh giá partial-reference

Kiểm kê trực tiếp PostgreSQL sau báo cáo ngày 05/11 cho thấy hệ thống không còn
chỉ có bảy run: hiện có **15 run thật** `ecmwf_open_data_ifs_control` từ
23/10 đến 08/11/2026, mỗi run 7.560 giá trị, tổng cộng **113.400** giá trị của
bảy target. Bộ lịch sử 2018–06/2026 là TIGGE–ERA5, không phải Open Data
`oper/fc`: local Gold có **99 monthly partitions, 22.689.758 rows**, thiếu ba
source-month `2018-12`, `2019-02`, `2019-12`. [ECMWF Open Data](https://www.ecmwf.int/en/forecasts/datasets/open-data)
miễn phí là rolling archive 12 run gần nhất; vì vậy các run vận hành chỉ tồn tại
khi collector của dự án đã lưu chúng, không thể gọi 2018–2026 là Open Data chỉ
vì TIGGE có cùng họ mô hình.

Google ARCO ERA5T truy cập ngày 09/11 công bố `valid_time_stop_era5t=2026-11-03`.
Adapter đã đọc 287 giờ × 18 grid × 3 target = **15.498 hourly reference values**.
Ghép đúng sáu giờ tạo **4.320 forecast–ERA5T pairs cho mỗi target** `tp`, `ssr`,
`str` (12.960 target-pairs). Những valid time sau 03/11 giữ `missing`; evaluator
không nội suy và không thay bằng zero. Bốn biến tức thời chưa được mở rộng trong
lượt này vì không có reference tức thời mới cùng cohort; kết quả cũ của chúng
không bị ghi đè.

| Target | N | RAW RMSE | active MOS RMSE | RMSE skill | RAW bias | MOS bias |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `tp` (mm/6 h) | 4.320 | 2,1868 | 1,7855 | +18,35% | +0,2376 | +0,6169 |
| `ssr` (J m⁻²/6 h) | 4.320 | 1.271.667 | 1.145.871 | +9,89% | +480.767 | +404.238 |
| `str` (J m⁻²/6 h) | 4.320 | 304.143 | 274.454 | +9,76% | +78.203 | +21.401 |

Continuous `tp` RMSE cải thiện nhưng occurrence/discrimination chưa đạt mức dùng
cho quyết định tưới:

| Ngưỡng khí tượng | Method | POD | FAR | CSI | ETS | False alarms |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 0,1 mm/6 h | RAW | 0,868 | 0,162 | 0,743 | 0,324 | 508 |
| 0,1 mm/6 h | active MOS | 1,000 | 0,301 | 0,698 | 0,00084 | 1.301 |
| 1 mm/6 h | RAW | 0,624 | 0,381 | 0,450 | 0,244 | 622 |
| 1 mm/6 h | active MOS | 0,919 | 0,480 | 0,497 | 0,216 | 1.375 |
| 5 mm/6 h | RAW | 0,095 | 0,932 | 0,041 | 0,015 | 245 |
| 5 mm/6 h | active MOS | 0,042 | 0,936 | 0,026 | 0,008 | 117 |
| 10 mm/6 h | RAW | 0 | 1 | 0 | −0,0013 | 27 |
| 10 mm/6 h | active MOS | 0 | 1 | 0 | −0,00036 | 2 |

Active MOS `tp` kém RAW tại lead 36, 42, 48, 60, 72 và 282 giờ; lead 282 chỉ có
18 pairs nên không được diễn giải như regression ổn định. Kết quả này củng cố
việc **không dùng active MOS rain occurrence để tự động hoãn tưới**. Candidate
V12 và release active cũ là hai output khác nhau. Tại thời điểm chạy cohort này
V12 chưa được promotion; addendum đầu báo cáo ghi nhận activation có giới hạn sau đó.

Lượt chạy này cũng tái hiện lỗi evaluator: reference cho ba biến tích lũy đã có
trước bốn biến tức thời làm ET0 ép mọi identity phải đủ bảy target và dừng toàn
bộ metrics. Evaluator nay chỉ tính ET0 trên identity đủ bảy target; metrics hợp
lệ của từng target vẫn chạy, không impute trường thiếu. Regression test mới và
các test liên quan PASS `16/16`. CSV máy sinh nằm tại
`data/weather/open_data_validation/evaluation_20261109/` và không phải artifact
được commit.

Ngày chạy: 2026-11-05 UTC  
Trạng thái: **PARTIAL — 7/7 target đã có phép ghép forecast–ERA5 thật; chưa đủ mẫu độc lập theo mùa để xác nhận skill vận hành dài hạn.**

## Addendum 2026-11-08 — candidate V12 trên Open Data thật

Candidate V12 từ `weather_full_artifacts (1).zip` đã được kiểm tra checksum,
load bằng đúng `scikit-learn 1.6.1`, rồi chạy inference lại từ **năm GRIB Open
Data gốc trong MinIO**. Không dùng output model cũ làm giả output V12. Năm GRIB
tạo 37.800 forecast rows = 5 issue × 18 grid × 60 lead × 7 target. Sau khi ghép
exact ERA5/ERA5T, mỗi target có 2.430 pairs tại 31 lead 6–186 giờ; tổng cộng
17.010 target-pairs. Leads 192–360 giờ và hai November runs vẫn chưa có reference
trong cohort đóng băng này.

Parser precision-aware hiện tại làm thay đổi một số interval tích lũy so với
RAW đã persist trước patch: `tp` có mean absolute delta 0,0706 mm/6 h, tối đa
0,4883; `ssr` có mean absolute delta 1.438 J m⁻²/6 h, tối đa 262.144 J m⁻².
Các biến còn lại khớp đến sai số số học. Vì vậy V12 được chấm với RAW tái parse
cùng source-QC, không trộn source input cũ và mới. Bảng provenance nằm tại
`data/weather/candidate_artifacts/full_20261108_v12/open_data_candidate_predictions/source_qc_delta_vs_persisted.csv`.

### Continuous forecast

| Target | N | RAW RMSE | V12 RMSE | V12 RMSE skill vs RAW | V12 RMSE skill vs operational output cũ | Bad lead bins vs RAW |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `10u` | 2.430 | 1,035 | 0,687 | +33,66% | +10,47% | 0 |
| `10v` | 2.430 | 1,262 | 0,908 | +28,03% | +9,15% | 6, 12, 18, 24, 36 h |
| `2d` | 2.430 | 1,108 | 0,772 | +30,33% | +11,34% | 24, 36, 48, 60 h |
| `2t` | 2.430 | 1,775 | 0,817 | +54,01% | +15,99% | 0 |
| `tp` | 2.430 | 1,845 | 1,328 | +28,02% | +6,59% | 6, 12, 18, 24, 36, 60 h |
| `ssr` | 2.430 | 1.082.271 | 643.762 | +40,52% | +28,89% | 12, 18, 24, 168 h |
| `str` | 2.430 | 261.763 | 221.082 | +15,54% | +12,16% | 0 |

`V12 vs operational output cũ` so sánh forecast outputs trên cùng 2.430 ERA5
pairs. Với `tp/ssr`, source-QC đầu vào đã thay đổi như mô tả trên nên không được
diễn giải toàn bộ chênh lệch là do model architecture. Issue-block bootstrap
10.000 lần giữ RMSE reduction V12-vs-RAW dương cho cả bảy target trong cohort,
nhưng chỉ có năm issue blocks tương quan nên khoảng này chỉ mang tính mô tả.

### Mưa: amount threshold khác event-decision route

| Threshold | Method | Hits | Misses | False alarms | POD | FAR | CSI | ETS |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0,1 mm | RAW | 1.041 | 570 | 88 | 0,646 | 0,078 | 0,613 | 0,308 |
| 0,1 mm | V12 deterministic amount | 1.436 | 175 | 137 | 0,891 | 0,087 | 0,822 | 0,558 |
| 1 mm | RAW | 493 | 382 | 235 | 0,563 | 0,323 | 0,444 | 0,272 |
| 1 mm | V12 deterministic amount | 600 | 275 | 305 | 0,686 | 0,337 | 0,508 | 0,321 |
| 5 mm | RAW | 0 | 55 | 102 | 0 | 1 | 0 | −0,015 |
| 5 mm | V12 deterministic amount | 0 | 55 | 31 | 0 | 1 | 0 | −0,008 |
| 10 mm | RAW | 0 | 0 | 13 | — | 1 | 0 | 0 |
| 10 mm | V12 deterministic amount | 0 | 0 | 0 | — | — | — | — |

V12 đã bỏ positive-offset gần như phổ quát của operational model cũ và cải
thiện amount-based discrimination ở 0,1/1 mm trong cohort. Tuy nhiên artifact
V12 chọn `event_decision_route=raw`; vì vậy event decisions chính thức của bốn
heads bằng RAW, không phải bảng deterministic-amount phía trên. Probability
heads có Brier/AP lần lượt: 0,124/0,967 tại 0,1 mm; 0,165/0,683 tại 1 mm;
0,0266/0,027 tại 5 mm; ngưỡng 10 mm không có observed event. Không có hits 5 mm
và không có event 10 mm nên heavy-rain skill vẫn **NOT_EVALUATED**.

### Kết luận V12 đúng phạm vi

- V12 đã được test trực tiếp trên Open Data–ERA5 đủ 7/7 target, không còn là
  candidate chỉ có historical test.
- Continuous RMSE aggregate tốt hơn RAW và output operational cũ trên cohort
  năm issue cuối tháng 10; đồng thời vẫn còn bad-lead regressions ở `10v`, `2d`,
  `tp`, `ssr`.
- Evidence mưa 0,1/1 mm tốt hơn rõ ở deterministic amount; route event chính
  thức giữ RAW để tránh regression. Heavy rain 5/10 mm chưa được kiểm định.
- ET0 standard-pressure sensitivity có 558 paired days: RAW RMSE 0,779 và V12
  0,470 mm/day (+39,66%). Đây không phải farm ET0, ETc hay lượng tưới.
- Trạng thái bằng chứng vẫn **PARTIAL**. V12 hiện active có giới hạn nhưng năm issue cùng một đợt,
  một mùa và thiếu lead 192–360 không đủ cho claim vận hành dài hạn hoặc tư vấn
  tưới tự động. Cần tiếp tục lưu nhiều issue dates/mùa và ERA5 final trước release.

CSV máy sinh của addendum nằm trong
`data/weather/candidate_artifacts/full_20261108_v12/open_data_evaluation/`; artifact
historical cùng các so sánh operational/V11 nằm trong thư mục cha tương ứng.

### Runtime candidate, shadow mode và cổng phát hành

V12 đã được đóng gói thành runtime candidate bất biến
`weather-mos-v12-72cfbbc2488f`. Manifest ký SHA-256 toàn bộ model, calibrator,
`candidate_spec.json`, hai bảng chọn route/lead, smoke fixture và adapter tại
`data/weather/candidate_artifacts/runtime_releases/weather-mos-v12-72cfbbc2488f/release_manifest.json`.
Smoke inference thật trong Python 3.13 / scikit-learn 1.6.1 trả 2.000 dòng hữu
hạn và đủ 7 target. Output có đủ contract `predicted_error`, `corrected_value`,
`applied_correction`, `correction_enabled`; khi đi qua physical guard của import
pipeline không còn `tp`/`ssr` âm. Cấu hình candidate độc lập nằm tại
`configs/weather_candidate_release.json`; cấu hình production
Tại thời điểm shadow, `configs/weather_model_release.json` còn là
`weather-correction-2026-10-17`; addendum đầu báo cáo ghi nhận lần activation sau đó.

Shadow runner đã chạy lại cả 37.800 dòng của năm issue runs trên RAW, production
MOS và V12. Đây chỉ là so sánh bất đồng khi chưa gắn reference, không được gọi là
accuracy. Runner đồng thời xuất đúng contract của evaluator ERA5. Khi đưa CSV đó
vào evaluator với ERA5 CDS + ARCO hiện có, kết quả ghép lại **17.010/17.010**
target-pairs và metrics V12 khớp addendum phía trên đến sai số số học tối đa
`7,3e-12` (các RMSE khác biệt không quá `2,3e-16`). Điều này xác nhận adapter
runtime tái tạo đúng phép inference đã dùng trong thí nghiệm, không phải một
implementation gần giống.

Các output máy sinh:

- `data/weather/candidate_artifacts/full_20261108_v12/shadow_vs_active/shadow_predictions.parquet`;
- `data/weather/candidate_artifacts/full_20261108_v12/shadow_vs_active/shadow_summary.csv`;
- `data/weather/candidate_artifacts/full_20261108_v12/shadow_vs_active/candidate_evaluator_forecasts.csv`;
- `data/weather/candidate_artifacts/full_20261108_v12/shadow_vs_active/era5_evaluation/`.

Để tích lũy cohort tương lai, chạy `candidate_shadow` trên GRIB Open Data đã lưu,
sau đó đưa `candidate_evaluator_forecasts.csv` vào
`open_data_era5_evaluation.py` khi ERA5/ERA5T xuất hiện. Hai lệnh đều chỉ đọc
forecast/model và không ghi PostgreSQL, không tải lại Open Data, không đổi release.
Chỉ được đề xuất promote sau khi có thêm nhiều tháng/mùa, lead 192–360 giờ và đủ
sự kiện mưa lớn theo các ngưỡng đã khai báo trước. Hiện trạng runtime là
**LIMITED_OPERATIONAL_ACTIVE**; sử dụng rain-event cho hành động tự động vẫn bị chặn.

## Kết luận ngắn

Đã chấm thực nghiệm cả bảy target của MOS trên đúng forecast ECMWF Open Data IFS-control đã lưu. Reference của `10u`, `10v`, `2d`, `2t` là ERA5 GRIB từ CDS; reference của `tp`, `ssr`, `str` là **Google ARCO ERA5/ERA5T** công khai, đã kiểm tra lưới/thời gian độc lập với file CDS. Mỗi target có **2.430** pairs: 18 ô lưới × valid times có reference từ năm run issue 23–25/10/2026. Không tải lại Open Data forecast, không retrain và không thay release.

MOS giảm RMSE tổng thể cho cả bảy target: `10u` 25,90%, `10v` 20,79%, `2d` 21,42%, `2t` 45,25%, `tp` 21,42%, `ssr` 16,35%, `str` 3,85%. Đây **không** là claim skill vận hành ổn định: chỉ năm issue time gần nhau, 18 grid points, cuối tháng 10 và nhiều forecast cùng dùng một ERA5 valid time.

Mưa cho kết luận ngược với RMSE: MOS nâng POD 0,834 → 1,000 nhưng false alarms **216 → 817**, FAR 0,138 → 0,336, CSI 0,736 → 0,664 và ETS 0,391 → 0,002. `ssr` có bảy lead regressions; lead 186 h đặc biệt không ổn định vì RAW RMSE gần 0.

## V15 conditional-hurdle follow-up — 12/11/2026

V15 was evaluated without changing the active release. Its Kaggle artifact is
stored at `data/weather/candidate_artifacts/full_20261112_v15/`; all six signed
model/calibration checksums pass and a pinned `scikit-learn==1.6.1` runtime
completed a 37,800-row shadow across the same five Open Data issues. V14 and
V15 were then scored using the same forecast rows and the same expanded
ERA5/ERA5T reference snapshot.

Coverage is still insufficient for a 15-day or seasonal operational claim:
instantaneous targets have 2,430 pairs, accumulated targets have 3,870 pairs,
all from five correlated late-October issues. The extra accumulation reference
extends some leads but does not add independent forecast issues or seasons.

| Threshold (mm/6 h) | V14 CSI / ETS | V15 CSI / ETS | V14 → V15 false alarms | Result |
|---:|---:|---:|---:|---|
| 0.1 | 0.76017 / 0.37764 | 0.75735 / 0.37682 | 437 → 426 | Slightly lower event score; AP slightly higher |
| 1 | 0.44581 / 0.24833 | 0.46817 / 0.25349 | 577 → 719 | Better CSI/ETS and Brier skill, with more false alarms |
| 5 | 0 / −0.00436 | 0 / −0.00646 | 19 → 30 | Both miss all 145 events; V15 is worse |
| 10 | 0 / 0 | 0 / 0 | 0 → 0 | Only five events; both miss all five |

For continuous `tp`, V15 RMSE is 1.57509 versus 1.57424 mm/6 h for V14
(0.054% worse), while V15 MAE is 0.97223 versus 0.97358 (0.139% better).
The historical frozen cohort is more favorable to V15, particularly at 10 mm,
but it also has tiny no-regression failures against V14 at 5-mm CSI and
deterministic `tp`. The Open Data cohort confirms that the central 5-mm
operational discrimination problem is not solved. Current release decision:
**V15 BLOCKED; keep V14 limited active; no automatic irrigation deferral.**

Machine evidence:

- `data/weather/candidate_artifacts/full_20261112_v15/evaluation_vs_v14/`
- `data/weather/candidate_artifacts/full_20261112_v15/open_data_shadow_vs_v14/era5_evaluation/`
- `data/weather/candidate_artifacts/full_20261112_v15/open_data_shadow_vs_v14/v14_era5_evaluation_same_reference/`

## V17 LightGBM challenger follow-up — 14/11/2026

V17 was evaluated without changing the active release. All six signed payload
checksums match. The pinned shadow runtime loaded `scikit-learn==1.6.1` and
`lightgbm==4.6.0`; it produced 37,800 rows for the same five Open Data issues,
with a complete 18-cell grid at every issue/lead. The unchanged ERA5/ERA5T
reference yielded 21,330 exact pairs: 2,430 per instantaneous target and 3,870
per accumulated target.

| Target | V14 RMSE | V17 RMSE | V17 RMSE skill vs V14 |
|---|---:|---:|---:|
| `10u` | 0.686739 | 0.676970 | +1.42% |
| `10v` | 0.908415 | 0.853117 | +6.09% |
| `2d` | 0.771903 | 0.760673 | +1.45% |
| `2t` | 0.816503 | 0.820783 | −0.52% |
| `ssr` | 900624.61 | 900624.61 | 0.00% |
| `str` | 259630.44 | 260387.20 | −0.29% |
| `tp` | 1.574243 | 1.575093 | −0.054% |
| FAO-56 ET0 sensitivity | 0.470112 | 0.476098 | −1.27% |

The V17 rain branch selected by validation is the same conditional-HGB family
as V15, not a LightGBM occurrence model. At 0.1 mm its CSI/ETS are
`0.75735/0.37682` versus V14 `0.76017/0.37764`. At 1 mm they improve to
`0.46817/0.25349` versus `0.44581/0.24833`. At 5 mm, V17 and V14 both miss all
145 events; V17 raises false alarms from 19 to 30 and worsens ETS from
`−0.00436` to `−0.00646`. Both miss all five 10-mm events. Thus V17 improves
some continuous fields and 1-mm discrimination, but does not solve the
operational heavy-rain failure.

This same-reference result agrees with the frozen gate that V17 is a mixed,
not uniformly better, candidate. Five correlated late-October issues are too
few for seasonal stability claims. **V17 remains BLOCKED; V14 remains limited
active; rain probabilities remain advisory-only and cannot automatically defer
irrigation.**

Machine evidence:

- `data/weather/candidate_artifacts/full_20261114_v17/evaluation_vs_v14/`
- `data/weather/candidate_artifacts/full_20261114_v17/open_data_shadow_vs_v14/era5_evaluation/`

## Scope và coverage

PostgreSQL có bảy run thật `ecmwf_open_data_ifs_control`, mỗi run 7.560 values = 18 grid × 60 lead × 7 target, tổng 52.920 RAW/MOS values. Fixture `verification_simulated_inference_example` bị loại; export forecast là `SELECT` chỉ đọc.

| Issue UTC | Run ID | Pairs/target ghép được | Ghi chú |
| --- | --- | ---: | --- |
| 2026-10-23 00:00 | `eb74e8d4-2ff1-459d-8309-bf90a527c076` | 558 | lead 6–186 h |
| 2026-10-23 12:00 | `ba1ec15a-b11b-4519-bfd8-cddb0c84e643` | 522 | lead 6–174 h |
| 2026-10-24 00:00 | `fa463f7e-f323-4ae7-9447-224e2ada6ce5` | 486 | lead 6–162 h |
| 2026-10-24 12:00 | `e11fed8c-72f3-43fa-8c4e-59c4e2bb3b6e` | 450 | lead 6–150 h |
| 2026-10-25 00:00 | `c6bf3d4e-a24c-4a14-93f1-87c88698e953` | 414 | lead 6–138 h |
| 2026-11-01 12:00 | `b2d95511-14bc-41d2-8884-9f18ae134908` | 0 | ngoài coverage reference |
| 2026-11-02 00:00 | `2e4f4244-19c3-45e0-813f-fc3bfedd8996` | 0 | ngoài coverage reference |

Tại `as-of=2026-11-05T23:59:59Z`, mỗi target có 2.430 `MATCHED` và 2.736 reference-missing rows. Không có nội suy hoặc dùng zero thay missing.

## Nguồn ERA5, adapter và provenance

| Hạng mục | Kết quả thực tế | Trạng thái | Bằng chứng |
| --- | --- | --- | --- |
| Google Earth Engine | Máy không có Earth Engine API/credentials; không khởi tạo đăng nhập mới. | BLOCKED | Không đọc qua EE API. Catalog công bố coverage đến 30/10/2026 07:00 UTC. |
| Google ARCO | Đọc ẩn danh thành công store `gs://gcp-public-data-arco-era5/ar/full_37-1h-0p25deg-chunk-1.zarr-v3`. | PASS | Metadata: `valid_time_stop=2026-06-30`, `valid_time_stop_era5t=2026-10-30`, `last_updated=2026-11-05T03:38:36Z`. |
| Ba accumulated fields | `tp` m, `ssr`/`str` J m⁻², đúng short name và Zarr chunk `[1,721,1440]`. | PASS | Adapter fail-closed khi sai unit, field hoặc layout. |
| Grid/time | 18/18 coordinates có đúng trên grid 0,25°; chỉ giờ nguyên UTC, không nearest-neighbour/nội suy. | PASS | Trục giờ thực được giải mã từ epoch 1900. |
| Mapping với CDS | `2t` ARCO so với ERA5 CDS tại 2026-10-23 06:00 UTC: 18/18 điểm, max absolute delta **0,000061 K**. | PASS | Kiểm tra trước khi dùng accumulation. |
| Hourly accumulation | Đọc 191 giờ × 18 grid × 3 target = 10.314 giá trị; evaluator chỉ cộng sáu hourly values trong `(interval_start, interval_end]`. | PASS | Compact CSV và provenance JSON nằm trong `data/weather/era5/` (Git ignored). |

ARCO là Zarr, không phải GRIB, nên adapter không giả metadata `paramId`/`stepType`. Các hourly values được xử lý là interval kết thúc tại `valid_time`, phù hợp [ERA5 data documentation](https://confluence.ecmwf.int/pages/viewpage.action?pageId=212448915). ARCO công bố bản chuyển đổi GRIB-to-Zarr và metadata ERA5T; xem [ARCO ERA5](https://github.com/google-research/arco-era5) và [Earth Engine catalog](https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_HOURLY).

CDS accumulation request nhỏ `9d6d22cf-362a-43c2-95da-a1429d5133ff` vẫn `accepted`, chưa `started`/`finished` lúc kiểm tra cuối. Không tạo request CDS trùng; ARCO ERA5T đã đủ để chấm cohort tháng 10.

## Phương pháp tái lập

1. Ghép biến tức thời theo exact `target`, `valid_time`, latitude, longitude.
2. Ghép `tp`, `ssr`, `str` chỉ khi đủ sáu hourly values trong `(start,end]`; `tp` đổi m → kg m⁻² bằng ×1.000.
3. Chấm RAW, MOS không ràng buộc và `mos_constrained` trên cùng pairs. Constraint chỉ là `max(MOS,0)` với `tp`/`ssr`; `str` giữ signed.
4. Tính MAE, RMSE, Bias, skill `1 − RMSE_method/RMSE_RAW`; event mưa dùng trước bốn ngưỡng khí tượng 0,1; 1; 5; 10 kg m⁻²/6 h và POD/FAR/CSI/ETS. Các ngưỡng này không phải ngưỡng hoãn tưới hay gây hại cây trồng.

```powershell
python pipelines/weather/open_data_era5_evaluation.py `
  --forecast-csv data/weather/open_data_validation/open_data_forecasts.csv `
  --era5-grib data/weather/era5/open_data_validation/era5_open_data_instantaneous_202610.grib `
  --extract-arco-hourly-accumulations `
  --era5-dir data/weather/era5/open_data_validation `
  --arco-reference-csv data/weather/era5/open_data_validation/era5_arco_hourly_accumulations_202610.csv `
  --as-of 2026-11-05T23:59:59Z `
  --output-dir docs/weather/mos_validation
```

## Metrics thực nghiệm

| Target | N | RAW RMSE | MOS RMSE | RAW bias | MOS bias | RMSE skill | Constrained RMSE | Kết quả |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `10u` (m s⁻¹) | 2.430 | 1,035 | 0,767 | 0,104 | 0,014 | +25,90% | 0,767 | evaluated |
| `10v` (m s⁻¹) | 2.430 | 1,262 | 1,000 | 0,091 | 0,032 | +20,79% | 1,000 | 3 bad leads |
| `2d` (K) | 2.430 | 1,108 | 0,871 | −0,608 | −0,177 | +21,42% | 0,871 | 3 bad leads |
| `2t` (K) | 2.430 | 1,775 | 0,972 | −1,040 | −0,022 | +45,25% | 0,972 | evaluated |
| `tp` (kg m⁻²/6 h) | 2.430 | 1,809 | 1,422 | 0,139 | 0,559 | +21,42% | 1,422 | event skill worse |
| `ssr` (J m⁻²/6 h) | 2.430 | 1.082.309 | 905.352 | 438.061 | 354.005 | +16,35% | 905.298 | 7 bad leads |
| `str` (J m⁻²/6 h) | 2.430 | 261.763 | 251.693 | 45.610 | 14.904 | +3,85% | 251.693 | 7 bad leads |

CSV máy sinh: [metrics theo target](OPEN_DATA_MOS_VS_ERA5_metrics_by_target.csv), [theo lead](OPEN_DATA_MOS_VS_ERA5_metrics_by_lead.csv), [coverage](OPEN_DATA_MOS_VS_ERA5_match_coverage.csv), [rain events](OPEN_DATA_MOS_VS_ERA5_precipitation_metrics.csv).

### Mưa, SSR và constraint

| Method | Hits | Misses | False alarms | POD | FAR | CSI | ETS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| RAW | 1.344 | 267 | 216 | 0,834 | 0,138 | 0,736 | 0,391 |
| MOS | 1.611 | 0 | 817 | 1,000 | 0,336 | 0,664 | 0,002 |
| constrained MOS | 1.611 | 0 | 817 | 1,000 | 0,336 | 0,664 | 0,002 |

`tp` kém RAW theo RMSE ở leads 6, 12, 18, 24, 30, 36, 42, 48, 60, 72 h. `ssr` kém ở 12, 18, 24, 30, 96, 168, 186 h; ở lead 186, N=18 và RAW RMSE 0,257 J m⁻² trong điều kiện gần không bức xạ, còn MOS RMSE 63.298 J m⁻². Vì mẫu số gần 0, skill −245.824% không phải estimate ổn định. `str` kém ở 6, 12, 18, 30, 120, 162, 174 h.

Constraint đưa 119 `ssr` MOS âm về 0, giảm MAE 1.508 J m⁻² và RMSE 54 J m⁻², nhưng lead 186 vẫn xấu (constrained skill −226.087%). `tp` MOS không âm trong cohort nên constraint không đổi `tp` metrics/event scores. Đây là kiểm tra valid-value, không phải calibration mới.

### Phân tích mưa mở rộng

Tại ngưỡng 0,1 mm/6 h, ERA5 có 1.611/2.430 khoảng mưa; RAW có 1.560 và MOS có **2.428**. Trên 819 khoảng ERA5 khô, RAW vẫn dưới ngưỡng ở 603 khoảng, còn MOS chỉ dưới ngưỡng ở 2 khoảng. Đây là nguồn trực tiếp của 817 false alarms: không phải do constraint vì `tp` MOS không âm và constrained MOS giống MOS.

| Distribution (kg m⁻²/6 h) | ERA5 | RAW | MOS | MOS − RAW |
| --- | ---: | ---: | ---: | ---: |
| Mean, tất cả pairs | 1,014 | 1,153 | 1,573 | +0,419 |
| Median, tất cả pairs | 0,610 | 0,488 | 1,153 | +0,573 |
| P95, tất cả pairs | 3,546 | 4,883 | 3,886 | +1,080 |
| Mean khi ERA5 khô (<0,1) | 0,014 | 0,085 | 0,628 | +0,543 |
| Median khi ERA5 khô | 0,001 | 0,000 | 0,581 | +0,557 |
| MOS <0,1 khi ERA5 khô | 819/819 | 603/819 | 2/819 | 2/819 correction <0,1 |

MOS biểu hiện một correction dương gần như phổ quát trên các khoảng ERA5 khô. Điều này là bằng chứng output-level cho positive-offset/calibration mismatch trong nhánh mưa Open Data, nhưng chưa chứng minh nguyên nhân nội tại của model: cohort chỉ có năm issue blocks, không có thí nghiệm can thiệp hay feature-level labels riêng cho từng output.

| Threshold (mm/6 h) | Method | Hits | Misses | False alarms | POD | FAR | CSI | ETS |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0,1 | RAW | 1.344 | 267 | 216 | 0,834 | 0,138 | 0,736 | 0,391 |
| 0,1 | MOS | 1.611 | 0 | 817 | 1,000 | 0,336 | 0,664 | 0,002 |
| 1 | RAW | 493 | 382 | 235 | 0,563 | 0,323 | 0,444 | 0,272 |
| 1 | MOS | 776 | 99 | 565 | 0,887 | 0,421 | 0,539 | 0,306 |
| 5 | RAW | 0 | 55 | 102 | 0,000 | 1,000 | 0,000 | −0,015 |
| 5 | MOS | 0 | 55 | 46 | 0,000 | 1,000 | 0,000 | −0,010 |
| 10 | RAW | 0 | 0 | 13 | — | 1,000 | 0,000 | 0,000 |
| 10 | MOS | 0 | 0 | 1 | — | 1,000 | 0,000 | 0,000 |

Ở 5 và 10 mm không có hits trong cohort, nên không thể suy ra skill heavy-rain. Tại 1 mm MOS tăng POD và CSI nhưng FAR cũng tăng. Vì kết luận đổi theo threshold, hệ thống chưa có cơ sở coi MOS là bộ phân biệt sự kiện mưa đáng tin cậy cho cảnh báo hoặc tư vấn tưới.

Mười bin `tp` MOS kém RAW theo RMSE là 6–48 h liên tục, cùng 60 và 72 h. Các bin 6–48 đều chỉ N=90 (năm issue-valid combinations × 18 grid); bin 12 và 18 không có event ERA5 ≥0,1 nhưng MOS báo mưa ở 90 và 88 points. RAW RMSE 6–24 h chỉ 0,089–0,174 mm trong khi MOS 0,573–0,693 mm, với bias MOS +0,539 đến +0,650 mm. Đây là pattern nhất quán với offset dương, không chỉ một outlier; tuy vậy không thể phân biệt dứt khoát model defect với product-domain shift/đợt thời tiết ít mưa khi chưa có nhiều issue date và mùa.

### Uncertainty, coverage và ET0 dẫn xuất

Bootstrap ghép theo `run_id` (10.000 resamples, seed 20261105) giữ cả grid và valid-time correlation trong mỗi issue. Năm block là quá ít cho CI suy luận; các khoảng dưới đây chỉ mô tả độ nhạy trong cohort, không phải confidence interval dân số.

| Target | MOS RMSE reduction vs RAW | Bootstrap 2,5–97,5% (RMSE reduction) | Leave-one-issue-out range | Diễn giải |
| --- | ---: | ---: | ---: | --- |
| `10u` | 0,268 m s⁻¹ | 0,232–0,301 | 0,259–0,286 | descriptive only |
| `10v` | 0,262 m s⁻¹ | 0,235–0,289 | 0,248–0,273 | descriptive only |
| `2d` | 0,237 K | 0,206–0,268 | 0,221–0,249 | descriptive only |
| `2t` | 0,803 K | 0,768–0,837 | 0,791–0,821 | descriptive only |
| `tp` | 0,388 mm/6 h | 0,272–0,487 | 0,344–0,419 | descriptive only; event score conflicts |
| `ssr` | 176.957 J m⁻²/6 h | 150.881–198.969 | 168.432–186.379 | descriptive only; bad leads remain |
| `str` | 10.070 J m⁻²/6 h | 3.148–18.281 | 7.135–12.666 | descriptive only |

Coverage exists only at leads **6–186 h**. Leads 6–138 have five issues available, 144–150 four, 156–162 three, 168–174 two, and 180–186 one. There is no matched reference for **192–360 h**. Thus this is not a complete 15-day forecast verification; `OPEN_DATA_MOS_VS_ERA5_match_coverage.csv` retains the exact per-target/per-lead missing reason.

The complete paired six-hour intervals also permit a P2-identical FAO-56 daily standard-pressure sensitivity. It yields 558 complete local forecast-days from five issues: RAW RMSE 0,779 mm/day; MOS 0,740 (skill +5,03%); constrained MOS 0,741 (+4,96%). This is a forecast-forcing calculation with fixed 101,3 kPa, not farm ET0, ETc, soil-water balance, irrigation amount, or agricultural-effect validation. Five complete-day issue blocks are too few for useful ET0 inference; the rows are retained in the existing target metrics CSV with status `DESCRIPTIVE_ONLY_TOO_FEW_COMPLETE_DAY_ISSUE_BLOCKS`.

## Đối chiếu P1 và giới hạn

TIGGE–ERA5 2023 P1 có skill aggregate dương cho cả bảy target, nhưng không là thí nghiệm kiểm soát với kết quả này: forecast product, mùa/thời kỳ, cohort và trạng thái ERA5 khác nhau. Open Data cohort tái hiện aggregate improvement, đồng thời có false alarms mưa và SSR lead regressions trong chính dữ liệu vận hành.

Kết luận đúng phạm vi:

1. **Đủ 7/7 target** trên 2.430 pairs/target, tức 17.010 target-pairs chứ không phải 17.010 cases độc lập. MOS cải thiện continuous RMSE trong cohort này, và issue-block bootstrap cho cùng cohort giữ RMSE reduction dương; do chỉ có năm block, đây chưa phải kết luận population-level.
2. MOS **không chứng minh khả năng phân biệt mưa đáng tin cậy** ở 0,1 mm: forecast mưa 2.428/2.430, FAR tăng mạnh và ETS gần 0. Tại 1 mm CSI tăng nhưng FAR vẫn tăng; 5–10 mm không có hits nên không đánh giá được heavy-rain skill.
3. Bằng chứng ủng hộ điều tra/cải tiến riêng nhánh mưa là offset dương trên ERA5-dry intervals, 10 bin RMSE regression và event false alarms. Không sửa model trong nhiệm vụ này vì output-only cohort không xác định được cơ chế hay phương án sửa an toàn.
4. MOS hiện chỉ có thể dùng như continuous forecast nghiên cứu có giới hạn 6–186 h; không đủ cơ sở để dùng MOS mưa làm cảnh báo hành động hay tự động tư vấn/hoãn tưới. ET0 sensitivity Open Data cũng chỉ là 558 paired standard-pressure days, không phải ET0 ruộng, ETc hay lượng tưới.
5. Còn thiếu two November runs, 192–360 h, nhiều mùa, nhiều issue date và ERA5 final. Cần tiếp tục lưu RAW/MOS theo issue time, ghép ERA5/ERA5T khi phát hành và dùng block/bootstrap theo issue date trước bất kỳ claim vận hành hay tưới tiêu nào.

## Regression check

`python -m pytest -q tests/test_open_data_era5_evaluation.py tests/test_weather_physical_constraints.py` → **7 passed** (một SQLAlchemy deprecation warning có sẵn). Test kiểm tra contract ARCO, CSV interval/unit, và issue-block bootstrap; evaluator fail-closed khi thiếu target/hour/grid/unit.

## Addendum kiểm toán source validity (2026-11-05)

Kiểm toán mã nguồn và GRIB gốc sau khi tạo bảng trên phát hiện cohort persisted
có các source interval âm: toàn bộ export 52.920 rows có 15 `tp` và 47 `ssr`
RAW âm; trong five-issue matched cohort, số tương ứng là 13 và 21. Chúng xuất
hiện khi lấy hiệu hai trường cumulative IFS hợp lệ, không phải message GRIB bị
missing: các message mẫu có `numberOfMissing=0`, `stepType=accum` và shared
start step. Ví dụ `ssr(0--24 h) - ssr(0--30 h)` tại một grid point là
`-32.767,742508 J m-2` ở cận zero.

Importer/adapter hiện đã được sửa để reject missing/non-finite, enforce exact
six-hour interval, và clamp source negative chỉ cho `tp`/`ssr` trước inference;
`str` signed không bị clamp. Sửa đổi này có regression tests nhưng chưa nằm
trong container runtime đang chạy. Vì vậy mọi metric trong tài liệu/CSV này là
**legacy, pre-source-guard**, được giữ nguyên cho reproducibility và không phải
chứng minh skill của một release mới. Không có artifact được train/promote trong
kiểm toán. Xem
[Weather System Full Audit and Remediation](../WEATHER_SYSTEM_FULL_AUDIT_AND_REMEDIATION.md)
cho root cause, gate và quy trình re-evaluate cohort sau deployment.

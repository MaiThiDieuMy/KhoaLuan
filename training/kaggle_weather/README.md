# Kaggle Weather MOS training

Gói này huấn luyện **candidate** cho đủ bảy biến `2t`, `2d`, `10u`, `10v`,
`tp`, `ssr`, `str`. Nó không sửa model/release đang hoạt động và không tự
promote artifact sau khi Kaggle chạy xong.

## Hai Kaggle Dataset: tạo một lần, không tạo lại

Nếu chưa có thì tạo đúng hai Kaggle Dataset ở chế độ Private. Nếu chúng đã tồn
tại, **không tạo Dataset mới**:

1. `tigge-era5-gold`: dữ liệu bất biến. Upload Gold ZIP đúng một lần; các lần
   sửa code không upload lại file gần 1 GB này.
2. `kaggle-weather-package`: giữ nguyên tên/slug. Khi code thay đổi, vào trang
   Dataset hiện có, chọn **New Version**, thay file code cũ bằng code ZIP mới và
   ghi version note. Mỗi version chỉ để đúng một code ZIP, không để ZIP cũ và
   mới cùng lúc.

Code package hiện hành là `weather_mos_candidate_code_v18.zip`. V18 giữ nguyên
Gold Dataset 2018–06/2026 và mọi mốc split. Đây là thí nghiệm rain-only có kiểm
soát: sáu model `10u/10v/2d/2t/ssr/str` và positive-rain amount bị khóa đúng
theo lựa chọn V14; pilot chỉ so sánh các occurrence strategy. Challenger mới
học một phân phối năm lớp `khô / 0,1–1 / 1–5 / 5–10 / >=10 mm/6h`, đồng thời
nhìn ngữ cảnh lân cận native grid thay vì chỉ thống kê toàn miền. Gold Dataset
và Notebook hiện có vẫn giữ nguyên; chỉ tạo **một New Version** cho Dataset
code, không upload lại Gold.

V14 đang là release vận hành giới hạn; xác suất mưa chỉ advisory và không được
tự động hoãn tưới. V15 đã train và đã được chấm trên frozen historical cùng
năm Open Data issues; kết quả là `BLOCKED`, không được promote và không thay
V14. Không upload lại Gold hoặc chạy lại V15 trên cùng test để tiếp tục chọn
model. Phần kết quả và đường dẫn evidence nằm trong mục V15 bên dưới.

V17 đã train xong và cũng bị cổng no-regression chặn. LightGBM được validation
chọn cho năm trong sáu target không mưa, nhưng nhánh mưa cuối cùng vẫn chọn
conditional HGB/HGB quantile. Frozen test và shadow Open Data cùng cho kết quả
hỗn hợp, nên V17 không thay V14; chi tiết nằm trong mục kết quả V17 bên dưới.

### V18 thay gì và vì sao

| Thành phần | V14/V15/V17 | V18 rain-only challenger | Cổng quyết định |
|---|---|---|---|
| Sáu biến không mưa | V14 HGB đang limited-active; V17 thay family làm vài target regress | Khóa đúng lựa chọn V14, không re-select ở pilot | Full vẫn fit lại để tạo artifact nhưng phải khớp contract V14; không được dùng chúng để “bù điểm” cho mưa |
| Mưa occurrence | Bốn binary heads hoặc chuỗi conditional; Open Data vẫn bỏ sót toàn bộ event 5/10 mm trong cohort hiện có | Một classifier năm lớp dùng chung tín hiệu giữa các mức mưa; xác suất exceedance là tổng xác suất lớp nên nested chính xác | Family chọn bằng Brier skill có trọng số ngưỡng khóa trước; AP/CSI/ETS chỉ báo cáo/kiểm tra sau |
| Ngữ cảnh không gian | Point predictors + mean/max toàn 18-cell domain | Thêm local native-grid count/mean/max/std/wet fractions và local `tcw/q850/tcc` | Training/runtime parity bắt buộc; không dùng ERA5 hay future issue làm feature |
| Mất cân bằng | Fixed/focal-inspired weights từng head | So sánh uniform với effective-number weighting; uniform vẫn là baseline | Reweighting bị loại nếu xác suất calibration/Brier kém |
| Amount | V14 `hgb_amount_quantile_70` | Khóa nguyên V14 | Quy kết thay đổi event skill cho occurrence design, không thay hai cơ chế cùng lúc |

Cơ sở phương pháp không phải suy đoán cá nhân: mô hình phân phối có các mức
mưa dựa trên hướng probabilistic categorical precipitation của Vigaud et al.
(2021, DOI `10.1175/MWR-D-20-0096.1`); local context dựa trên kết quả spatial
post-processing của Li et al. (2022, DOI `10.1016/j.jhydrol.2021.127301`);
effective-number weighting là challenger từ Cui et al. (2019, DOI
`10.1109/CVPR.2019.00949`). Dự án không mượn skill của các paper: V18 chỉ được
chấp nhận nếu CSV validation, frozen development test và prospective Open
Data–ERA5 shadow cùng qua gate.

### V17 thay gì so với V14–V16

| Thành phần | Trước V17 | V17 candidate | Cổng quyết định |
|---|---|---|---|
| Gold/split | 22.689.758 dòng; train 2018–2023, validation 2024, test 16/01/2025–30/06/2026; embargo 360 h | Giữ nguyên tuyệt đối | Không tạo hoặc upload lại Gold; pilot không đọc test |
| Sáu target không mưa | HGB residual correction | Thêm LightGBM L2 và Huber regularized; fit/chọn riêng từng target | Validation RMSE chọn family; RMSE/MAE/Bias và wind/RH/net-radiation coupled gates bảo vệ kết quả |
| `tp` amount | HGB log1p/quantile/Poisson | Thêm LightGBM Gamma và Tweedie có tail weights trong positive-amount hurdle | Objective cố định dùng RMSE, MAE và CSI 1/5/10 mm; không cho extreme gain che continuous regression |
| Occurrence | Separate/conditional HGB và V16 focal-inspired HGB | Thêm LightGBM binary và LightGBM focal-inspired two-pass | Brier skill/AP validation; test và Open Data báo POD/FAR/CSI/ETS/reliability tại 0,1/1/5/10 mm |
| Release | V14 limited active; V15 blocked; V16 không chạy | V17 đã train/evaluate và `BLOCKED` | Không promote từ Kaggle; same-reference Open Data shadow và fixed gates đều đã chạy, nhưng V17 không qua no-regression |

V17 kết hợp kết quả gần bài toán nhất từ Zhang & Ye (2021), Hieta & Partio
(2025), Wang et al. (2023) và giả thuyết weighted Tweedie trong preprint Iwase
& Takenawa (2026). Các paper chỉ hỗ trợ lựa chọn challenger/loss; số cải thiện
của paper không phải kết quả dự án. Nếu pilot không chọn LightGBM hoặc full/Open
Data không thắng V14, V14 tiếp tục là champion. Không chỉnh ngưỡng theo test sau
khi thấy kết quả.

## Quy tắc bắt buộc khi tăng version

Từ V11, mỗi code ZIP phải mang một `version_change` contract trong
`config.yaml`; contract này cũng được chép nguyên vẹn vào
`package_manifest.json`, `candidate_spec.json` và được Notebook in ra **trước
khi train**. Script đóng gói từ chối tạo ZIP nếu thiếu một trong các nội dung:

- version trước và mục tiêu thay đổi;
- component/model trước đây và component/model thay thế;
- bài báo hỗ trợ, DOI/URL và đúng phạm vi kết luận mà bài báo hỗ trợ;
- metric kỳ vọng cải thiện;
- metric phải được bảo vệ, không được phép suy giảm;
- kết quả thực tế: `PENDING`, `ACCEPTED`, `REJECTED` hoặc `NOT_EVALUATED`.

Bài báo chỉ tạo cơ sở cho giả thuyết thiết kế; nó **không chứng minh** model của
dự án tốt hơn. Chỉ CSV/evaluation trên cùng cohort mới được điền vào cột kết
quả thực tế. Nếu chưa train hoặc chưa có prospective Open Data--ERA5 thì phải
giữ `PENDING`/`NOT_EVALUATED`.

### V11 thay gì so với V10

| Thành phần | V10 | V11 | Cơ sở khoa học | Metric cần cải thiện/kiểm tra | Trạng thái thực tế |
|---|---|---|---|---|---|
| Xác suất mưa | Một head `P(tp>=0.1)`; các ngưỡng lớn phụ thuộc amount xác định | Bốn HGB exceedance heads tại 0,1/1/5/10 mm/6h, calibrate riêng | Wilks (2009), DOI `10.1002/met.134`; Brier (1950), DOI `10.1175/1520-0493(1950)078<0001:VOFEIT>2.0.CO;2`; Saito & Rehmsmeier (2015), DOI `10.1371/journal.pone.0118432` | Brier skill, AP, CSI, ETS, POD, FAR theo từng ngưỡng | Full đã chạy; cải thiện xác suất nhưng decision gate tổng còn `BLOCKED` |
| Coherence | Chưa có đủ bốn xác suất để kiểm tra | Ép `P0.1 >= P1 >= P5 >= P10`; decisions lồng nhau | Wilks (2009) | 0 vi phạm đơn điệu và 0 vi phạm nesting; đây không phải tuyên bố tăng RMSE/CSI | Đã implement, chờ full verification |
| Độ bất định | Chủ yếu metrics gộp | Metrics theo lead/tháng và bootstrap theo forecast issue | Hamill (1999), DOI `10.1175/1520-0434(1999)014<0155:HTFENP>2.0.CO;2` | Báo N và khoảng bootstrap; không tạo skill mới chỉ vì đổi cách thống kê | Đã implement và chạy full |
| `10u/10v/2d/2t/ssr/str` | Các HGB branch đã qua gate V10 | Không đổi model/feature/constraint | Thiết kế ablation nội bộ, không phải claim từ paper | RMSE/MAE/Bias và derived-field gates phải khớp V10 trong tolerance | Cả sáu PASS so với RAW và operational MOS |

Contract đầy đủ, gồm cả `protected_metrics`, nằm trong `config.yaml`; bảng trên
chỉ là bản đọc nhanh. Sau Kaggle full, không được đổi `PENDING` thành `ACCEPTED`
nếu chưa có bảng so sánh máy sinh và cổng prospective tương ứng.

### V12 thay gì so với V11

| Thành phần | V11 | V12 | Cơ sở | Metric bắt buộc | Trạng thái |
|---|---|---|---|---|---|
| Threshold decision | Chọn trên 01/10--15/11/2024 | Chọn trên validation 2024 trừ Jul--Sep dùng calibrate | Chẩn đoán theo mùa và nguyên tắc cùng-cohort của Hamill (1999) | CSI, ETS, POD, FAR và frequency bias ở 0,1/1/5/10 mm | Full đã chạy; event use bị giới hạn |
| Event route | Chỉ dùng calibrated head | Validation chọn `RAW` hoặc `head OR RAW`; route chỉ hợp lệ nếu CSI và ETS không kém RAW ở cả bốn ngưỡng | Cổng no-regression cố định trước test; Wilks (2009) cho coherence, Hamill (1999) cho so sánh forecasts | 0 threshold regression trên validation; 0 nesting violation | V12 limited active dùng route RAW |
| Lượng mưa theo lead | Một amount route toàn cục; tổng thể tốt nhưng RMSE kém RAW ở 18/42/66/90 giờ | Validation chọn riêng theo lead một blend cố định giữa candidate và RAW trong tập `{0; 0,25; 0,5; 0,75; 1}`; chỉ nhận khi cả RMSE và MAE không kém RAW | Kiểm định forecast theo lead của ECMWF; post-processing phụ thuộc lead/mùa của Vannitsem et al. (2021) | RMSE và MAE amount không kém RAW ở từng lead validation; aggregate amount skill không giảm | Full đã chạy; aggregate amount PASS |
| Sáu target liên tục | HGB V11 | Không đổi | Ablation có kiểm soát | Không giảm RMSE/MAE/Bias và derived-field skill | Giữ nguyên theo thiết kế |

### V13 thay gì so với V12

| Thành phần | V12 | V13 | Cơ sở | Metric bắt buộc | Trạng thái |
|---|---|---|---|---|---|
| Occurrence mưa | Bốn HGB heads độc lập | So sánh nguyên strategy HGB với shared-threshold logistic SGD regularized | Messner et al. (2014), DOI `10.1175/MWR-D-13-00271.1` | Brier skill, AP, CSI, ETS, POD, FAR, frequency bias tại 0,1/1/5/10 mm | Full đã chạy; HGB cũ thắng pilot |
| Lượng dương | HGB regressors | HGB baseline + Gamma GLM log-link challenger trong hurdle model | Baran & Nemoda (2016), DOI `10.1002/env.2391`; dự án không gọi Gamma GLM này là ensemble EMOS | RMSE/MAE/Bias cùng mẫu, theo lead/mùa | Full đã chạy; Gamma không được chọn |
| Event route | Có thể dùng RAW hoặc `head OR RAW` | Chỉ learned calibrated head; fail gate thì block release | Fail-closed release và cùng-cohort verification | Không che model yếu bằng fallback; 0 vi phạm nesting | Full đã chạy; V13 `BLOCKED` |
| Sáu target liên tục | Đã PASS aggregate | Không đổi model/features/constraints | Ablation có kiểm soát | Phải tái lập V12 trong tolerance | Giữ nguyên theo thiết kế |

Shared logistic được fit theo batch và không nhân bản Gold bốn lần trong RAM.
Các xác suất vẫn được chiếu để bảo đảm `P0.1 >= P1 >= P5 >= P10`. Đây là
hypothesis có căn cứ, không phải kết luận tốt hơn trước khi có full metrics.

#### Kết quả V13 full ngày 10/11/2026

Artifact V13 dùng 2.268.728 train, 374.996 validation và 565.548 test rows cho
mỗi target. Pilot **không chọn** model mới: `separate_hgb_heads` đạt objective
0,33329, cao hơn shared-logistic L2 0,28707/0,28642; amount tiếp tục chọn
`hgb_amount_quantile_70`, không chọn Gamma GLM. Vì vậy continuous predictions
của đủ bảy target và bốn probability heads khớp V12 đến tolerance số học.

Calibrated event head của V13 tốt hơn RAW rõ ràng tại 0,1 và 1 mm/6h. Tại
5 mm, ETS tốt hơn RAW nhưng CSI bootstrap còn cắt 0. Tại 10 mm, CSI/ETS lần
lượt 0,1621/0,1513, thấp hơn RAW 0,1838/0,1702; issue-cluster bootstrap của
chênh lệch đều có cận trên dưới 0. Kết luận `BLOCKED`: không promote V13 và
không dùng head này để tự động hoãn tưới. Kết quả máy sinh nằm tại
`data/weather/candidate_artifacts/full_20261110_v13/evaluation_vs_v12/`.

### V14 thay gì so với V13

| Thành phần | V13 | V14 | Cơ sở | Metric bắt buộc |
|---|---|---|---|---|
| Rain occurrence inputs | Một ô lưới, một interval | Thêm previous/current/next forecast interval và domain mean/max/std/rank/wet fraction, moisture/cloud context | Li et al. (2022), DOI `10.1016/j.jhydrol.2021.127301`; Hewson & Pillosu (2021), DOI `10.1038/s43247-021-00185-9` | Brier/AP validation; CSI/ETS/POD/FAR test tại 0,1/1/5/10 mm |
| Heavy-event model | HGB pointwise | Context HGB, thêm candidates 63 leaves và threshold-specific weights | Zhang & Ye (2021), DOI `10.1175/JHM-D-21-0096.1` | 5/10-mm CSI/ETS không kém RAW/V13, issue-bootstrap hỗ trợ |
| Các branch khác | V13/V12 | Không đổi | Controlled ablation | Predictions phải khớp V13 trong tolerance |

Context chỉ lấy từ forecast fields đã tồn tại tại issue time. `previous/next`
là các interval dự báo lân cận trong cùng issue, không phải quan trắc tương lai.
Feature được tạo trước pilot cap để sampling không phá chuỗi lead/grid.

#### Kết quả V14 full ngày 11/11/2026

ZIP người dùng trả về có SHA-256
`955DDDF787C00994748975A4AF0AF27957656170F32C65917FE5A756901F02D3`;
mọi checksum artifact bên trong đều khớp. V14 dùng cùng split với V13:
2.268.728 train, 374.996 validation và 565.548 test rows cho mỗi target,
tổng cộng 3.958.836 test predictions thuộc 529 issue times. Pilot chọn
`hgb_occurrence_context_heavy_weighted` tại 1 mm; ba ngưỡng còn lại chọn các
HGB head không dùng fallback RAW. Sáu branch `10u`, `10v`, `2d`, `2t`, `ssr`,
`str` và ba coupled fields khớp V13; chúng vẫn tốt hơn RAW và không bị xem là
regression chỉ vì bằng baseline.

| Ngưỡng (mm/6 h) | RAW CSI/ETS | V13 CSI/ETS | V14 CSI/ETS | Kết quả V14 |
|---:|---:|---:|---:|---|
| 0,1 | 0,5988 / 0,3245 | 0,6302 / 0,3708 | 0,6365 / 0,3747 | PASS RAW và V13 |
| 1 | 0,4042 / 0,2795 | 0,4341 / 0,3161 | 0,4353 / 0,3211 | PASS điểm; CSI bootstrap so với V13 còn cắt 0 |
| 5 | 0,2519 / 0,2181 | 0,2594 / 0,2286 | 0,2736 / 0,2396 | PASS RAW và V13 |
| 10 | 0,1838 / 0,1702 | 0,1621 / 0,1513 | 0,1722 / 0,1610 | Tốt hơn V13 nhưng FAIL RAW |

Ở 10 mm, V14 tăng CSI 0,0101 và ETS 0,0096 so với V13; issue-cluster
bootstrap 95% của hai chênh lệch lần lượt là `[0,0058; 0,0144]` và
`[0,0053; 0,0139]`. Tuy nhiên point estimate vẫn thấp hơn RAW; khoảng bootstrap
so với RAW cắt 0 nên chưa chứng minh regression có hệ thống, nhưng cổng
no-regression cố định vẫn FAIL. `tp` amount giảm RMSE 0,037% và MAE 0,282% so
với V13; chỉ MAE có khoảng bootstrap dương hoàn toàn, nên cải thiện RMSE chưa
chắc chắn. V14 vì vậy là **cải tiến có bằng chứng so với V13 nhưng vẫn
`BLOCKED`**, không promote và không được dùng để tự động hoãn tưới.

Evaluator sau lần này đọc trực tiếp decision heads của artifact baseline thay
vì suy lại sự kiện từ amount, đồng thời coi kết quả bằng baseline là
no-regression. Evidence máy sinh nằm tại
`data/weather/candidate_artifacts/full_20261111_v14/evaluation_vs_v13/`.
Regression repository sau khi sửa evaluator đạt `215 passed, 1 skipped`.
Test 2025--2026 đã được dùng nhiều lần cho V10--V14; không tiếp tục chọn V15
theo chính cohort này. Bước hợp lệ tiếp theo là dùng validation để chọn V15,
sau đó shadow trên Open Data mới và ghép ERA5T khi reference chín; V14 limited
tiếp tục là active release trong toàn bộ quá trình.

### V15 thay gì so với V14

| Thành phần | V14 | V15 candidate | Cơ sở | Tiêu chí quyết định |
|---|---|---|---|---|
| Occurrence 0,1/1/5/10 mm | Bốn classifier không điều kiện, mỗi classifier thấy toàn bộ mẫu khô | Thêm strategy hurdle phân cấp; các head 1/5/10 mm chỉ fit trên mẫu đạt ngưỡng cha | Scheuerer & Hamill (2015), DOI `10.1175/MWR-D-14-00169.1`; Baran & Nemoda (2016), DOI `10.1002/env.2391` | Brier skill, AP và reliability của từng ngưỡng; CSI/ETS/POD/FAR trên frozen test và prospective cohort |
| Mất cân bằng mưa lớn | Positive weights 2×/4× nhưng Open Data 5 mm vẫn xếp hạng ngược | So sánh ba HGB conditional candidates; strategy objective khóa trước đặt trọng số 0,15/0,20/0,30/0,35 cho 0,1/1/5/10 mm | Lin et al. (2017), arXiv `1708.02002`, chỉ hỗ trợ nguyên lý xử lý class imbalance; V15 không tự nhận là focal loss | Không được cải thiện 5/10 mm bằng cách làm giảm 0,1/1 mm; mọi metric được báo riêng |
| Calibration/coherence | Isotonic theo ngưỡng và projection đơn điệu | Giữ nguyên calibration block; tích xác suất đã nested, projection vẫn là guard | Wilks (2009), DOI `10.1002/met.134` | `P0.1 >= P1 >= P5 >= P10`, zero nesting violation |
| Sáu biến và lượng mưa | V14 | Giữ nguyên hoàn toàn | Controlled ablation | Predictions phải khớp V14 trong tolerance |

Đây là thí nghiệm có giả thuyết khoa học, không phải lời hứa V15 sẽ tốt hơn.
Pilot chỉ được chọn strategy bằng validation. Historical test 2025–2026 chỉ là
development benchmark vì đã được xem ở các vòng trước. Promotion còn bắt buộc
shadow trên các issue Open Data mới, với ERA5T chín và bootstrap theo issue.

#### Kết quả V15 full và Open Data shadow ngày 12/11/2026

Artifact nhận từ Kaggle có SHA-256
`DD030AD3BEAD377FEA392C2263EC52B01597EFC186464C907FFCCCF776419D17`;
sáu checksum model/calibrator đều khớp. Pilot chọn
`conditional_hgb_tail_weighted` với objective validation `0,30519`, cao hơn
`separate_hgb_heads` kiểu V14 (`0,29464`). Sáu target không phải mưa và ba đại
lượng dẫn xuất khớp V14 trên 565.548 hàng/target.

| Ngưỡng (mm/6 h) | V14 CSI/ETS | V15 CSI/ETS | Bootstrap V15−V14 | Kết luận lịch sử |
|---:|---:|---:|---|---|
| 0,1 | 0,63646 / 0,37471 | 0,63745 / 0,37601 | Cả hai khoảng 95% dương | Cải thiện nhỏ có hệ thống |
| 1 | 0,43531 / 0,32112 | 0,44224 / 0,32545 | Cả hai khoảng 95% dương | Cải thiện |
| 5 | 0,27358 / 0,23964 | 0,27357 / 0,24346 | Cả hai khoảng cắt 0 | Không phân biệt được; strict CSI gate FAIL 0,0000087 |
| 10 | 0,17215 / 0,16095 | 0,18634 / 0,17483 | Cả hai khoảng 95% dương | Cải thiện và vượt RAW theo point estimate |

`tp` amount V15 kém V14 `0,0088%` RMSE và `0,0410%` MAE. Khoảng bootstrap
RMSE cắt 0; khoảng MAE hoàn toàn âm. Vì gate đã khóa yêu cầu không regression
ở mọi target và ngưỡng, historical acceptance là **BLOCKED**.

Runtime `scikit-learn==1.6.1` đã load artifact và chạy đủ 37.800 hàng của năm
Open Data issues, không thay release. Khi chấm V14/V15 trên cùng reference
ERA5/ERA5T mở rộng, accumulated targets có 3.870 pairs và instantaneous targets
có 2.430 pairs. V15 tăng CSI 1 mm từ `0,44581` lên `0,46817`, nhưng CSI 0,1 mm
giảm nhẹ từ `0,76017` xuống `0,75735`. Tại 5 mm, cả hai model bỏ sót toàn bộ
145 events; V15 tạo 30 false alarms so với 19 của V14, Brier skill giảm từ
`−0,0184` xuống `−0,0561`. Chỉ có năm events 10 mm và cả hai model đều không
hit event nào. Vì vậy conditional hurdle cải thiện historical tail nhưng chưa
khắc phục domain shift Open Data ở 5 mm. V15 không được promote; V14 tiếp tục
active limited và rain decision vẫn advisory-only.

Evidence máy sinh nằm tại
`data/weather/candidate_artifacts/full_20261112_v15/evaluation_vs_v14/` và
`data/weather/candidate_artifacts/full_20261112_v15/open_data_shadow_vs_v14/`.

#### Kết quả V17 full và Open Data shadow ngày 14/11/2026

ZIP trả về có SHA-256
`33B8F0782001C9BC6E5B6EDF26EC8D899C11D0B40880428ED465A5FF0EDBFCD1`;
cả sáu checksum model/calibrator đều khớp. Artifact khai báo
`scikit-learn==1.6.1`, `lightgbm==4.6.0`; verifier Kaggle đã chạy thành công,
còn local `scikit-learn==1.7.2` bị chặn đúng thiết kế. Runtime shadow dùng môi
trường pin 1.6.1 và LightGBM 4.6.0 thay vì bỏ qua version gate.

Pilot chọn LightGBM cho `10u`, `10v`, `2d`, `2t`, `str`; `ssr` giữ
`hgb_low_lr`. Nhánh mưa không chọn challenger mới: occurrence cuối cùng là
`conditional_hgb_tail_weighted`, amount là `hgb_amount_quantile_70`. Vì vậy
V17 kiểm tra được giả thuyết model family cho các target liên tục, nhưng không
thể được mô tả là một LightGBM rain model.

| Target/đại lượng | Skill RMSE V17 so với V14 trên frozen test | Kết quả gate |
|---|---:|---|
| `10u` | −0,2368% | FAIL; MAE tăng 0,9516% nhưng RMSE đuôi xấu hơn |
| `10v` | +0,0164% | PASS |
| `2d` | +0,0567% | PASS |
| `2t` | +0,1086% | PASS; bootstrap issue 95% dương |
| `ssr` | 0,0000% | PASS, giữ nguyên HGB |
| `str` | +0,0190% | PASS, khoảng bootstrap cắt 0 |
| `tp` | −0,0088% | FAIL; MAE cũng kém 0,0410% |
| wind speed / RH / net radiation | +2,0390% / +0,3232% / −0,0242% | net radiation FAIL |

Rain head cải thiện V14 CSI/ETS có ý nghĩa theo issue-bootstrap ở 0,1; 1 và
10 mm/6 h. Tại 5 mm, CSI thấp hơn `0,0000087`, ETS cao hơn, và cả hai khoảng
bootstrap cắt 0; strict no-regression vẫn FAIL. Toàn bộ frozen acceptance là
**BLOCKED**.

Shadow production-parity chạy 37.800 hàng, năm issues, đủ 18 grid và 60 lead.
ERA5/ERA5T ghép được 21.330 pairs: 2.430/target cho bốn trường tức thời và
3.870/target cho ba trường tích lũy. So với V14 trên cùng reference, V17 cải
thiện RMSE `10u/10v/2d` lần lượt `1,42%/6,09%/1,45%`, giữ nguyên `ssr`, nhưng
kém `2t/str/tp` `0,52%/0,29%/0,054%`; ET0 dẫn xuất kém `1,27%`. Nhánh mưa tăng
CSI 1 mm từ `0,4458` lên `0,4682`, nhưng CSI 0,1 mm giảm `0,7602 → 0,7573`, bỏ
sót toàn bộ 145 events 5 mm và tạo 30 false alarms thay vì 19. Cả hai model bỏ
sót cả năm events 10 mm. Năm issues tương quan cùng cuối tháng 10 chỉ là bằng
chứng mô tả, không đủ kết luận ổn định theo mùa.

Quyết định: **V17 BLOCKED; V14 tiếp tục limited active; không tự động hoãn
tưới**. Không tạo V18 bằng cách chọn lại model/threshold sau khi đã xem test này.
Evidence máy sinh nằm tại
`data/weather/candidate_artifacts/full_20261114_v17/evaluation_vs_v14/` và
`data/weather/candidate_artifacts/full_20261114_v17/open_data_shadow_vs_v14/`.

Kết quả V11 trên 565.548 mẫu/target cho thấy cả bảy continuous targets tốt hơn
RAW và operational MOS. V11 vẫn bị block vì decision head 5/10 mm thiếu sự
kiện: frequency bias lần lượt 0,624 và 0,455; bootstrap cho thấy CSI 10 mm kém
RAW rõ ràng. Dù `tp` tốt hơn ở mức aggregate, RMSE còn kém RAW tại các lead
18/42/66/90 giờ. Đây là bằng chứng chọn phạm vi sửa V12, không phải bằng chứng
V12 đã tốt hơn. Test 2025--2026 đã được xem và chỉ còn là development benchmark.

#### Rà soát toàn bộ trước khi đóng V12

| Khối được quét | Bằng chứng V11 | Quyết định V12 | Mục đích/điều kiện nghiệm thu |
|---|---|---|---|
| Gold và split | 22.689.758 dòng, split theo issue time, embargo 360 giờ | Giữ nguyên | Không trộn valid time và không upload lại Gold |
| Feature contract | 26 predictors thống nhất giữa train và artifact | Giữ nguyên | Tránh thay đồng thời dữ liệu, feature và model làm mất khả năng quy kết |
| `10u`, `10v` | Cả component và wind-speed RMSE/MAE PASS | Giữ HGB, calibration/physical contract | Candidate mới phải tái lập skill và không làm xấu wind speed |
| `2t`, `2d` | Component và relative-humidity gate PASS sau coupled calibration | Giữ HGB và `2d <= 2t` | Candidate mới phải tái lập component/RH skill; không tối ưu riêng một biến |
| `ssr`, `str` | Component, net-radiation và full-night SSR gate PASS | Giữ HGB và astronomical-night guard | Báo riêng lead/month xấu; không sửa model theo test stratum |
| `tp` amount | Aggregate PASS nhưng RMSE kém RAW tại 18/42/66/90 giờ | Thêm validation-selected blend candidate/RAW theo lead | Cả RMSE và MAE validation của từng lead không được kém RAW |
| `tp` probability/event | Brier/AP hữu ích nhưng 5/10 mm bị underforecast trên development benchmark | Mở rộng tháng chọn threshold và thêm route no-regression | CSI+ETS không kém RAW ở đủ bốn ngưỡng trên validation; nesting bằng 0 |
| Physical constraints | `tp/ssr >= 0`, `2d <= 2t`, `str` signed, full-night SSR | Giữ nguyên và verify lại khi load artifact | Ràng buộc vật lý không được gọi là bằng chứng tăng accuracy |
| Evaluation | Metrics target/lead/month/derived field và bootstrap theo issue đã có | Thêm bảng quyết định event route và amount weight | Mọi con số có CSV, N, cohort, version và baseline tương ứng |
| Runtime/artifact | Artifact V11 sinh bởi sklearn 1.6.1; local 1.7.2 bị chặn load | Pin train và pipeline ở 1.6.1; verifier fail-closed | Không bỏ qua version mismatch hoặc tự promote candidate |

V12 tái sử dụng các tháng validation ngoài Jul--Sep cho guard đa mùa sau khi
chúng đã tham gia một số bước lựa chọn trước đó. Vì vậy đây là lựa chọn tuần tự
trong validation, không phải một validation cohort hoàn toàn độc lập. Cách làm
này không đụng test để chọn weight/route, nhưng vẫn bắt buộc đánh giá prospective
Open Data--ERA5/ERA5T trước khi có claim release độc lập.

Gold ZIP hiện có:

- 99 monthly Parquet;
- 22.689.758 dòng;
- 2018-01 đến hết 2026-06;
- ba source gap đã biết: `2018-12`, `2019-02`, `2019-12`;
- SHA-256:
  `91C293333B042F5D11DBFEA91653765101888DB7B68549963A9ACC27CFB160D9`.

Không upload GRIB, ERA5 đơn lẻ hoặc frozen test predictions để thay Gold.

## Pipeline ba cổng

Notebook không train mù toàn bộ dữ liệu ngay lần đầu:

| Stage | Dữ liệu tối đa | Mục đích | Có đọc test? |
|---|---:|---|---|
| `smoke` | 10.000 dòng/target/split | Kiểm tra code, schema, model, output | Có, chỉ wiring; metrics không có giá trị khoa học |
| `pilot` | 250.000 dòng/target/split | Chọn hyperparameter trên validation | Không |
| `full` | Toàn bộ train | Fit cấu hình thắng và đánh giá cuối | Có, đúng một lần |

`full` bắt buộc nhận `training_selection.json` do `pilot` sinh. Cách này vừa
tránh một grid search rất lớn trên 22,7 triệu dòng, vừa ngăn việc thử nhiều
model trên test rồi chọn kết quả đẹp nhất.

## Chia train/validation/test

Chia theo forecast **issue time**, không random theo dòng:

| Split | Issue-time window | Dòng | Tỷ lệ |
|---|---|---:|---:|
| Train | trước 2024-01-01 UTC | 15.881.096 | 69,992% |
| Embargo | 01–15/01/2024 | thuộc tổng purge | |
| Validation | 16/01–31/12/2024 | 2.624.972 | 11,569% |
| Embargo | 01–15/01/2025 | thuộc tổng purge | |
| Test | 16/01/2025–30/06/2026 | 3.958.836 | 17,448% |
| Tổng purge | hai khoảng 15 ngày | 224.854 | 0,991% |

Embargo 360 giờ bảo đảm valid time của forecast 15 ngày không chồng giữa hai
tập. 99,009% Gold rows nằm trong train/validation/test. Phần purge không bị
mất do lỗi code; nó được loại có chủ đích để chống temporal leakage.

Test không được dùng để “học hết”. Nếu cho model học test thì không còn dữ liệu
độc lập để trả lời model có tổng quát hóa hay không. Chỉ sau khi candidate được
nghiệm thu mới được thiết kế một final refit riêng, đồng thời phải dành một
future holdout mới; bước đó không thuộc gói candidate này.

### Các khối validation không chồng nhau

- 16/01–30/06/2024: chọn từng threshold-occurrence head và amount candidate;
- 01/07–30/09/2024: isotonic probability calibration;
- V12 chọn probability threshold/event route trên các tháng validation ngoài
  01/07–30/09/2024; block Jul--Sep chỉ dùng probability calibration;
- 16/11–31/12/2024: chọn amount-calibration blend theo objective cố định gồm
  RMSE ratio và CSI tại 5/10 mm mỗi 6 giờ;
- V12 dùng cùng tập validation đa mùa của decision route để chọn amount/RAW
  blend riêng theo lead. Test không tham gia chọn weight; mọi lead phải có đủ
  dữ liệu validation và phải qua đồng thời cổng RMSE + MAE no-regression.

Continuous candidates được chọn trên 16/01–31/08/2024. Khối 01/09–31/10/2024
fit linear correction candidate riêng cho cả sáu biến; khối 01/11–31/12/2024
chưa dùng để fit và chỉ chấp nhận calibration nếu cả RMSE lẫn MAE cùng tốt hơn
identity. Sau đó ba gate liên biến kiểm tra tốc độ gió từ `10u/10v`, RH từ
`2t/2d`, và bức xạ ròng từ `ssr/str`; nếu một calibration làm xấu đại lượng
dẫn xuất, chỉ component calibration gây hại bị loại. Không block nào được dùng
lại để chọn cây HGB.

Như vậy cùng một hàng không vừa calibrate xác suất vừa chọn threshold. Một phần
validation dùng cho model selection hoặc amount tuning cũng tham gia event-route
selection để có đủ mùa; vì vậy kết quả cuối vẫn cần prospective cohort độc lập.
Test 2025–2026 không được dùng để chọn threshold/route V12.

## Đầu vào và xử lý

`materialize_gold.py` đã thực hiện trước Kaggle:

- ghép TIGGE–ERA5 theo issue, valid time, lead và grid;
- de-accumulate `tp`, `ssr`, `str` đúng interval 6 giờ;
- packing-error-aware QC, không biến missing thành 0;
- đổi ERA5 `tp` từ m sang `kg m-2`/mm;
- tạo correction target `ERA5 - TIGGE`;
- loại sample hỏng đồng nhất trên bảy targets, có provenance.

`prepare_data.py` kiểm tra lại schema, finite values, temporal equation,
correction equation, checksum và coverage. `features.py` bổ sung đặc trưng chu
kỳ tháng, day-of-year, giờ issue và vị trí Mặt Trời cho toàn khoảng tích lũy 6
giờ. `ssr` được đặt đúng 0 chỉ khi cả sáu hourly midpoints đều dưới đường chân
trời; khoảng có bình minh/hoàng hôn không bị xóa. Các feature chỉ dùng issue,
valid time và tọa độ, không dùng ERA5 label nên không gây leakage.

Không standardize vì toàn bộ candidate là tree-based
`HistGradientBoosting`; scaling không thay đổi phép chia nhánh của loại model
này. Nếu sau này thử linear/neural model, preprocessing phải nằm trong một
pipeline riêng và được fit chỉ trên train.

## Hyperparameter đang được pilot so sánh

Sáu continuous targets dùng ba cấu hình HGB:

| Candidate | Learning rate | Iterations | Leaves | Min leaf | L2 |
|---|---:|---:|---:|---:|---:|
| `hgb_low_lr` | 0,03 | 650 | 31 | 250 | 20 |
| `hgb_balanced` | 0,05 | 450 | 31 | 300 | 25 |
| `hgb_shallow_regularized` | 0,08 | 300 | 15 | 400 | 30 |

Mỗi target được chọn riêng theo validation RMSE; MAE và Bias vẫn được ghi để
không che lỗi hệ thống. Đây là bounded search phù hợp tài nguyên, không phải
tuyên bố đã thử mọi thuật toán.

Nhánh `tp` gồm amount hurdle và các event heads:

1. bốn classifier dự báo riêng `ERA5 tp >= 0,1/1/5/10 mm/6h`; mỗi head được
   pilot chọn bằng Brier skill + average precision để không che class imbalance;
2. isotonic calibration riêng trên validation block và projection bảo đảm
   `P(>=0,1) >= P(>=1) >= P(>=5) >= P(>=10)`;
3. pilot so sánh squared-error trên `log1p`, quantile-0.70 trên `log1p` và
   Poisson loss trên lượng mưa mm gốc; mỗi loại có thể dùng uniform hoặc
   fixed-threshold tail weights;
4. decision threshold cho từng head chọn theo objective khóa trước gồm CSI, ETS
   và phạt `|log(frequency bias)|`; quyết định cuối được ép lồng nhau;
5. isotonic amount calibration được trộn với output gốc theo blend chỉ được
   chọn trên block validation cuối;
6. cùng block cuối chọn giữa hard occurrence gate và hurdle mean
   `P(wet) × E(amount|wet)`, có/không blend 25% RAW, bằng objective RMSE/MAE và
   CSI 1/5/10 mm;
7. test báo continuous amount metrics và POD/FAR/CSI/ETS/frequency bias tại
   0,1/1/5/10 mm/6h.

Feature V10--V13 gồm valid-hour, tốc độ gió 10 m/850 hPa, dew-point depression,
RH, net radiation, `log1p(tp/tcw)` và raw-rain indicators. Chúng chỉ được tính
từ forecast predictors; không dùng ERA5 label. Calibration liên biến duyệt tối
đa bốn tổ hợp identity/accepted cho mỗi cặp `10u/10v`, `2t/2d`, `ssr/str`, chỉ
giữ tổ hợp không làm xấu cả component lẫn đại lượng dẫn xuất trên check block.

Không chọn ngưỡng mưa hậu nghiệm chỉ vì số đẹp và không diễn giải các ngưỡng
khí tượng này thành ngưỡng tưới/cây trồng.

## Sử dụng Kaggle cụ thể

### Khi hai Dataset và Notebook đã tồn tại

1. Không đụng tới `tigge-era5-gold`.
2. Mở Dataset `kaggle-weather-package` hiện tại → **New Version**. Bỏ code ZIP
   cũ và upload duy nhất `weather_mos_candidate_code_v18.zip`. Không tạo Dataset
   mới và không upload lại Gold. Version note gợi ý:
   `V18 ordered rain distribution; V14 non-rain branches frozen`.
3. Mở Notebook hiện tại → **Edit** → panel **Input**. Chọn
   `kaggle-weather-package` version mới nhất. Nếu Notebook vẫn mount version cũ,
   remove riêng input code rồi Add Input lại cùng Dataset. Không remove Gold.
   Sau khi đổi Input, chọn **Stop Session** một lần để xóa cache source cũ trong
   `/kaggle/working`, rồi mở lại Notebook. Cell inspect phải in
   `CANDIDATE VERSION: v18 CONFIG SCHEMA: 3`; khác giá trị này thì dừng, không
   train nhầm code cache cũ.
4. Không cần import một Notebook mới. Trong Notebook hiện có, copy đè đúng hai
   code cell `stage-config` và `run-stage` từ
   `training/kaggle_weather/weather_mos_training.ipynb` local. Hai cell V18 đặt
   `RUN_STAGE='all'` và điều phối ba stage; các cell resolve input/inventory còn
   lại giữ nguyên. Bước này chỉ sửa Notebook, không upload lại Gold.
5. Chọn CPU; không cần GPU. Giữ `RUN_STAGE = 'all'`, chọn **Run All đúng một
   lần**. Notebook tự dừng nếu smoke lỗi; nếu PASS, nó chạy tiếp pilot rồi full
   trong cùng session và tái sử dụng phần Gold đã giải nén/kiểm kê.
6. Khi hoàn tất, tải `weather_full_artifacts.zip`. Hai ZIP smoke/pilot chỉ cần
   tải khi muốn truy vết lỗi; không phải input cho full trong cùng session.
7. Không dùng smoke/pilot metrics trong khóa luận. Chỉ full test metrics mới là
   kết quả holdout candidate, nhưng vẫn chưa tự động đủ điều kiện promote.

## Nghiệm thu full artifact trên local

Full artifact phải được so với cả RAW và model đang hoạt động trên **cùng**
issue time, lead, grid và ERA5 reference. Không so trực tiếp candidate
2025--2026 với bảng test model cũ năm 2023. `evaluate.py` nhận baseline qua
`--existing-mos-predictions`, yêu cầu baseline phủ đủ cohort của cả bảy target,
và sinh:

- `all_target_model_comparison.csv`: MAE/RMSE/Bias cho RAW, candidate và
  existing MOS ở đủ bảy biến;
- `continuous_metrics.csv`: so sánh theo lead/tháng, gồm existing MOS;
- `derived_field_metrics.csv`: tốc độ gió, RH và bức xạ ròng trên cùng cohort;
- `paired_bootstrap_by_issue.csv`: khoảng bất định ghép cặp, resample theo
  forecast issue thay vì coi hàng lưới/lead là độc lập;
- `stratified_regression_details.csv` và `stratified_regression_summary.csv`:
  kiểm kê regression theo lead và tháng cho đủ bảy biến;
- `rain_event_metrics.csv`: POD/FAR/CSI/ETS tại các ngưỡng cố định;
- `rain_event_by_lead.csv`, `rain_event_by_month.csv`: cùng event metrics theo
  lead và mùa/tháng, sử dụng threshold-head decision khi artifact V11 có sẵn;
- `rain_event_bootstrap_by_issue.csv`: khoảng 95% của chênh lệch CSI/ETS khi
  resample theo forecast issue, không giả định các hàng grid/lead độc lập;
- `candidate_acceptance.json`: cổng no-regression cho từng target, ba đại
  lượng dẫn xuất, mưa và `ssr` ban đêm thiên văn.

Các CSV trên luôn có hình đi kèm cho đủ bảy target: skill tổng hợp, skill theo
lead, heatmap theo tháng, ba đại lượng dẫn xuất và khoảng bootstrap theo issue.
Mưa có thêm `rain_event_csi_by_lead.png` và reliability cho đủ bốn ngưỡng.
Pilot cũng sinh hình so sánh toàn bộ candidate trên validation; full sinh hình
calibration/threshold/blend trước khi mở test. Xem công thức, nguồn học thuật và
phần quyết định kỹ thuật tại [METHODOLOGY_AND_METRICS.md](METHODOLOGY_AND_METRICS.md).

Artifact V10 full ngày 2026-11-07 đã được xác minh checksum, smoke inference
bằng đúng scikit-learn 1.6.1 và đánh giá trên 3.958.836 dòng test (565.548 dòng
cho mỗi target). Baseline existing MOS dùng đúng cùng cohort. Trạng thái máy là
`BLOCKED`, không register/promote; kết quả nằm tại
`data/weather/candidate_artifacts/full_v10_20261107/evaluation_with_previous/`.

- Cả `10u`, `10v`, `2d`, `2t`, `ssr`, `str`, `tp` đều giảm đồng thời RMSE và
  MAE so với RAW và existing MOS. RMSE/MAE skill so với existing MOS lần lượt
  là 4,69%/5,72%; 2,05%/3,38%; 2,22%/4,32%; 9,47%/10,11%; 5,42%/9,43%;
  3,99%/4,83%; và 3,99%/5,94%.
- Bootstrap ghép theo 529 forecast issue cho RMSE skill tổng hợp so với
  existing MOS có cận 2,5% lớn hơn 0 ở cả bảy biến. Ba đại lượng dẫn xuất
  tốc độ gió, RH và bức xạ ròng cũng giảm cả RMSE lẫn MAE.
- Guard thiên văn SSR ban đêm PASS với RMSE candidate xấp xỉ 0.
- Gate sự kiện mưa PASS ở 1 và 5 mm/6 h nhưng FAIL ở 0,1 và 10 mm/6 h. Tại
  0,1 mm, CSI tăng nhẹ so với RAW (0,605 so với 0,599) nhưng ETS giảm mạnh
  (0,212 so với 0,324), frequency bias 1,551 và có 170.452 false alarms. Tại
  10 mm, CSI/ETS là 0,156/0,149 so với RAW 0,184/0,170; POD 0,188 và frequency
  bias 0,388, cho thấy bỏ sót nhiều sự kiện nặng.
- RMSE `tp` còn regression lớn hơn 5% tại lead 18, 42, 66 và 90 giờ so với cả
  RAW lẫn existing MOS. `2d` đã PASS tổng hợp nhưng tháng 1 vẫn regression
  cục bộ so với existing MOS.

V10 vì vậy đã sửa đúng hai lỗi tổng hợp của V9 (`2d` và MAE `tp`) và cải thiện
đủ nhiệt độ, gió, bức xạ lẫn mưa, nhưng chưa đạt cổng sự kiện mưa. V11 xử lý
đúng blocker đó bằng event heads riêng được chọn/calibrate hoàn toàn trên các
validation block, không chọn lại route hay nới gate trên test đã mở. Chỉ cần
cập nhật **code Dataset** bằng ZIP V11; không upload lại Gold. Dù kết quả V11
trên development benchmark tốt hay xấu, release vẫn cần cohort Open
Data–ERA5/ERA5T tương lai độc lập vì test 2025–2026 đã tham gia chẩn đoán V9/V10.

Gold được upload dưới dạng ZIP nên lần chạy đầu của một Kaggle session có thể
mất vài phút để giải nén 912 MB và kiểm kê 99 Parquet. Notebook lưu phần giải
nén và validated inventory dưới `/kaggle/working`; khi đổi `smoke → pilot →
full` trong cùng session, các cell phải in `REUSE EXTRACTED` và `REUSE
VALIDATED INVENTORY` thay vì làm lại. Kaggle Python 3.13 dùng các binary package
có sẵn và notebook ghi version thực tế; không chạy lock Python 3.10 có
`pyarrow==17.0.0`, vì bản đó thiếu cp313 wheel và sẽ thất bại khi pip cố build
từ source. Nếu import `.ipynb` trên giao diện Kaggle bị treo, có thể mở một
Python notebook hiện có và copy ba code cell từ file local; không cần cập nhật
Gold hay tạo Notebook khác.

### Chỉ khi chưa từng tạo trên Kaggle

Tạo hai private Dataset theo đúng slug ở trên, import Notebook một lần và Add
Input hai Dataset. Từ lần thứ hai trở đi quay lại quy trình **New Version**, không
tạo thêm Dataset hoặc Notebook.

Nếu Kaggle session đã restart trước full, upload `training_selection.json` như
một input nhỏ và đổi `PILOT_SELECTION_INPUT` trong notebook đến file đó.

## Trách nhiệm từng file

- `config.yaml`: data contract, split, profiles và toàn bộ hyperparameter.
- `features.py`: validation, temporal split, cyclic features, rain labels.
- `materialize_gold.py`: raw TIGGE/ERA5 → Gold monthly Parquet.
- `prepare_data.py`: inventory, checksum, schema/QC và smoke rows.
- `train.py`: smoke/pilot/full, model selection, fit và artifact.
- `evaluate.py`: RAW/candidate/existing-MOS metrics cho đủ bảy target, lead,
  month, rain event và cổng nghiệm thu no-regression. Khi baseline là candidate
  artifact, evaluator dùng decision heads đã lưu thay vì ngưỡng hóa amount;
  equality của branch giữ nguyên được tính đúng là no-regression.
- `verify_artifact.py`: checksum, feature contract, inference và physical guards.
- `package_for_kaggle.py`: tạo code/Gold ZIP write-once.
- `weather_mos_training.ipynb`: giao diện chạy ba stage trên Kaggle.
- `METHODOLOGY_AND_METRICS.md`: nguồn phương pháp, công thức metric, giới hạn
  diễn giải và danh mục hình/CSV dùng cho báo cáo.

## Tạo code ZIP mới

Archive là write-once; dùng tên phiên bản mới thay vì ghi đè file cũ:

```powershell
python training/kaggle_weather/package_for_kaggle.py `
  --mode code `
  --output data/training/kaggle_upload/weather_mos_candidate_code_v18.zip
```

Sau khi tải full artifact về local:

```powershell
python training/kaggle_weather/verify_artifact.py `
  --artifact-dir data/weather/candidate_artifacts/<kaggle-run-id> `
  --smoke-data data/weather/candidate_artifacts/<kaggle-run-id>/smoke_training_rows.parquet
```

`VERIFIED_CANDIDATE_NOT_REGISTERED` chỉ xác nhận artifact hợp lệ; không phải
quyết định release.

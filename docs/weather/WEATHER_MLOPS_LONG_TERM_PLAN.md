# Kế hoạch Weather MLOps dài hạn

Ngày chốt chính sách: 08/11/2026  
Phạm vi: ECMWF Open Data IFS, ERA5T/ERA5, MOS cho Bình Định cũ / khu vực nghiên cứu hiện thuộc Gia Lai  
Trạng thái cập nhật 14/11/2026: **policy và luồng thu forecast/ERA5T đã được triển khai; production vẫn dùng champion hiện tại cho đến khi candidate qua cổng.**

Phần đã chạy trong repository:

- `weather-scheduler` thu IFS 00/12 UTC, lưu component + combined GRIB theo
  content hash, manifest bất biến và forecast values trong PostgreSQL.
- `weather-mlops` là process riêng, có PostgreSQL advisory lease và ledger
  `weather_mlops_runs`; CDS chậm không chặn đường phục vụ forecast.
- Run đủ 20 issue-days được ghép ERA5T theo exact valid time/grid/interval,
  sau đó lưu reference/CSV metrics/manifest vào MinIO.
- Monitoring cộng gộp MAE, RMSE, Bias, RMSE skill, Brier, CSI, ETS theo lead,
  mùa và cửa sổ 30/90/365 ngày; rain-event count giữ riêng các ngưỡng
  0,1/1/5/10 mm mỗi 6 giờ.
- Gate 90/365 ngày chỉ trả trạng thái đủ điều kiện mở thí nghiệm. Code không tự
  train, không tự promote và không thay active release.

Phần chưa được tuyên bố hoàn tất: chưa có issue V14 nào đủ 20 ngày ở lần chạy
đầu, vì vậy chưa có ERA5T label-complete cohort mới; ERA5 final reconciliation,
cold-storage lifecycle và candidate training vẫn phải chờ dữ liệu/đúng lịch.

Smoke vận hành ngày 14/11/2026: scheduler tải Open Data thật, giữ immutable
manifest SHA-256 `dcbebc7eaa98...`, và reprocess chính GRIB đã lưu (không tải lại)
thành run `2026-11-13 00Z` gồm 7.560 values, 7 targets, 18 grids, lead 6–360 h.
MLOps ledger đã tạo một monitoring snapshot và một eligibility snapshot; trạng
thái đúng là `COLLECTING_LABEL_COMPLETE_OPEN_DATA`, 0/90 ngày, không training,
không promotion.

## 1. MLOps thực sự làm gì?

MLOps không phải chỉ lưu model và cũng không đồng nghĩa với “train lại mỗi ngày”.
Nó quản lý một vòng đời có thể truy vết:

```text
Forecast mới
  -> lưu raw bất biến
  -> kiểm tra schema/packing/grid
  -> chạy champion + challenger shadow
  -> chờ ERA5T xuất hiện
  -> ghép nhãn và theo dõi skill
  -> tạo dataset snapshot có checksum
  -> train/recalibrate candidate khi đủ điều kiện
  -> đánh giá leakage-safe
  -> đăng ký MLflow
  -> shadow/canary
  -> người vận hành approve champion
  -> giám sát và rollback
```

MLflow đảm nhiệm experiment lineage, metrics, artifact, version, tag và alias
`challenger`/`shadow`/`champion`/`rollback`. Scheduler/orchestrator mới là thành
phần chạy thu thập, tạo nhãn, train và đánh giá. Worker inference chỉ tải release
đã pin bằng ID + checksum; nó không được tự lấy “latest model”. Theo tài liệu
chính thức, MLflow Model Registry cung cấp lineage, versioning, alias, tag và
quản trị vòng đời model, chứ không tự quyết định lúc nào nên huấn luyện hay promote
([MLflow Model Registry](https://mlflow.org/docs/latest/model-registry/),
[registry workflow](https://mlflow.org/docs/latest/ml/model-registry/workflow/)).

## 2. Hiện trạng và kiến trúc đích

| Khối | Hiện trạng thực tế | Kiến trúc đích |
|---|---|---|
| Forecast | Scheduler lấy IFS 00/12 UTC, lưu GRIB vào MinIO trước khi parse | Giữ nguyên; bổ sung lifecycle hot/cold và kiểm kê completeness mỗi run |
| Phạm vi | Hình chữ nhật 18 điểm 0,25°, bao phủ đủ 16 ô giao ranh giới tỉnh và 2 ô đệm | Registry 16 ô là scope khoa học; 18 ô là scope acquisition cố định |
| Serving | PostgreSQL giữ 7.560 giá trị mỗi run | PostgreSQL phục vụ recent data; metadata giữ lâu dài; dữ liệu cũ archive Parquet |
| Reference | ERA5/ERA5T cohort cũ đã kiểm định thủ công; delayed worker đã chạy nhưng chưa có issue V14 đủ 20 ngày | Daily ERA5T label backfill đã triển khai; ERA5-final reconciliation còn chờ lịch |
| Training | Gold TIGGE–ERA5 và Kaggle pipeline tái lập được | Dataset snapshot định danh; Open Data và TIGGE là hai strata, không trộn âm thầm |
| Registry | MLflow đang nhập được release legacy | Registry theo component, alias rõ, candidate V12 và các đời sau dùng signed manifest |
| Deployment | Champion local bất biến; V12 shadow | Champion/challenger song song; promote thủ công; rollback giữ nguyên model trước |
| Monitoring | Immutable metrics/ledger/eligibility đã triển khai; cohort V14 hiện có 0 label-complete issue | Tích lũy forecast skill thật sau khi nhãn trưởng thành; drift theo 30/90/365 ngày |

Policy máy đọc nằm tại `configs/weather_mlops_policy.yaml`. Nó không thay
`configs/weather_model_release.json` và không tự bật candidate.

## 3. Dữ liệu hằng ngày lấy ở đâu?

### 3.1 Forecast vận hành

- Nguồn: ECMWF Open Data IFS control `oper/fc`, lưới 0,25°.
- Chu kỳ dự án: 00 và 12 UTC, 60 lead từ 6 đến 360 giờ.
- Mỗi run sau crop: `18 grid × 60 lead × 7 target = 7.560` forecast values.
- Raw global GRIB phải được lưu vào MinIO trước khi parse vì nguồn Open Data chỉ
  giữ rolling 12 runs, khoảng 2–3 ngày. Nếu scheduler bỏ lỡ và không lưu, về sau
  không thể tái tạo cohort miễn phí từ portal đó. Đây là quy tắc do
  [ECMWF Open Data](https://www.ecmwf.int/en/forecasts/datasets/open-data) công bố.
- TIGGE có độ trễ 48 giờ và dùng cho lịch sử/provenance, không thay Open Data vận
  hành ([ECMWF TIGGE FAQ](https://confluence.ecmwf.int/spaces/TIGGE/pages/40797492/FAQ)).

Hiện Open Data client trả global messages rồi adapter mới crop 18 điểm. Vì vậy
mở rộng thêm vài tỉnh không làm request nhỏ đi đáng kể; tác động chính nằm ở số
điểm canonical, DB và phạm vi model cần kiểm định lại.

### 3.2 Nhãn kiểm định

- ERA5T: phát hành hằng ngày, chậm khoảng 5 ngày và là bản preliminary đã quality
  assured nhưng chưa final.
- ERA5 final: chậm khoảng 2–3 tháng và có thể thay một phần ERA5T.
- Nguồn chính thức: [ERA5T daily latency](https://www.ecmwf.int/en/about/media-centre/news/2026/era5t-reanalysis-data)
  và [ERA5T dataset](https://www.ecmwf.int/en/forecasts/dataset/era5t-era5-initial-release-data).

Một run có horizon 15 ngày chỉ đủ nhãn toàn bộ sau khoảng `15 + 5 = 20 ngày`.
Do đó dữ liệu được quản lý bằng bốn trạng thái:

1. `FORECAST_ONLY` — mới có forecast, tuyệt đối không train.
2. `PARTIAL_ERA5T` — một phần valid times có nhãn, chỉ dùng monitoring tương ứng.
3. `COMPLETE_ERA5T` — đủ 7 target/60 lead/18 grid; được vào candidate snapshot.
4. `RECONCILED_ERA5_FINAL` — đã so ERA5 final và ghi mọi revision; dùng cho
   benchmark/khóa luận dài hạn.

## 4. Có lấy đủ toàn Bình Định không?

Có, theo scope lưới hiện hành:

- Registry polygon có 16 ô 0,25° giao với ranh giới Bình Định cũ.
- Contract acquisition là `N=14,75; W=108,75; S=13,50; E=109,25`, tạo 18 tâm lưới.
- Cả 16 ô registry đều nằm trong 18 điểm; hai điểm còn lại là buffer hình chữ nhật.
- `covered_by_current_audit_box` trong GeoJSON là cờ audit lịch sử, không phải
  phép kiểm tra vận hành. Test contract phải tính trực tiếp từ tọa độ để tránh
  dùng cờ cũ.

Mô hình chỉ được tuyên bố cho scope này. Nếu mở rộng ra toàn Gia Lai hiện tại,
Nam Trung Bộ hoặc Việt Nam, phải tạo `region_id`, dataset snapshot và đánh giá
spatial holdout mới; không chỉ đổi bounding box rồi dùng claim cũ.

## 5. Lưu dữ liệu như thế nào?

### 5.1 Phân tầng

| Tầng | Nội dung | Nơi lưu | Retention |
|---|---|---|---|
| Raw hot | GRIB global gốc, checksum, request metadata | MinIO | 90 ngày |
| Raw cold | Bản sao GRIB bất biến | S3/NAS độc lập | 7 năm |
| Study-area source | Message/giá trị 18 điểm cùng provenance raw | MinIO + Parquet | lâu dài |
| Canonical Gold | Feature + ERA5T/ERA5 + QC | Parquet partitioned | lâu dài |
| Serving | Runs, jobs, recent forecast values | PostgreSQL | values hot 400 ngày; metadata lâu dài |
| Experiments | Params, metrics, figures, model packages | MLflow + MinIO | lâu dài |

Observed GRIB hiện khoảng 0,44 GB/run. Hai runs/ngày tương đương khoảng 0,88
GB/ngày, 26,4 GB/tháng và 321 GB/năm. Hot 90 ngày cần xấp xỉ 79 GB. Không được
xóa local raw cho tới khi cold copy có checksum và restore drill thành công. Nếu
chưa cấu hình cold storage thì policy là **không xóa**.

Quy mô bảng sau crop vẫn vừa phải: khoảng 5.518.800 `forecast_values`/năm
(`7.560 × 730 runs`), 788.400 identity issue-grid-lead/năm nếu lưu wide Parquet,
và khoảng 1.103.760 ERA5 hourly target-grid values/năm. Vì vậy nút thắt dung lượng
là raw global GRIB, không phải canonical Gold. PostgreSQL có thể phục vụ 400 ngày
hot; dữ liệu nghiên cứu lâu dài nằm ở Parquet/object storage thay vì biến DB API
thành data lake.

Canonical Parquet phải partition theo `source/issue_year/issue_month/issue_cycle`,
không theo target thành hàng nghìn file nhỏ. Mỗi dataset snapshot có immutable
manifest gồm source/model cycle, grid, feature schema, maturity, time range, row
count, known gaps và SHA-256.

## 6. Train, retrain hay fine-tune?

### 6.1 Model hiện tại

V12 dùng `sklearn HistGradientBoosting`. Họ model này không có `partial_fit`, nên
không có fine-tune an toàn theo nghĩa incremental learning. Cách đúng là:

- tạo snapshot dữ liệu versioned;
- full retrain từ đầu với seed/dependencies cố định;
- so sánh challenger với champion trên cùng holdout;
- không overwrite model cũ.

Fine-tune chỉ được áp dụng nếu sau này thử model có hỗ trợ incremental training,
và chính phương pháp fine-tune phải thắng ablation riêng. Không gọi việc fit lại
HGB trên dữ liệu mới là fine-tune.

### 6.2 Không train hằng ngày

Train hằng ngày hiện không hợp lý vì:

- nhãn ERA5T chưa có cho forecast vừa sinh;
- full horizon cần khoảng 20 ngày mới complete;
- hai issue một ngày dùng nhiều valid times giống nhau, không phải các mẫu độc lập;
- retrain liên tục làm tăng multiple-testing và dễ chọn model theo nhiễu ngắn hạn.

Lịch đúng:

| Tác vụ | Lịch |
|---|---|
| Thu forecast | 00/12 UTC mỗi ngày |
| Backfill ERA5T | hằng ngày |
| Reconcile ERA5 final | hằng tháng |
| Data quality | mỗi run + báo cáo ngày |
| Skill monitoring | hằng tuần sau khi nhãn trưởng thành |
| Kiểm tra đủ điều kiện retrain | hằng tháng |
| Train candidate định kỳ | mỗi quý, chỉ khi trigger đạt |
| Train khẩn | khi ECMWF đổi cycle/product/schema/packing/unit |

### 6.3 Khi nào đủ dữ liệu?

- Sau 90 ngày nhãn complete (`>=180` issue runs): được thử recalibration hoặc
  candidate nghiên cứu; chưa được claim đủ mùa.
- Sau 365 ngày nhãn complete (`>=730` runs, đủ 12 tháng): được xây candidate
  Open-Data-specific đầu tiên.
- Candidate production phải có prospective test ít nhất 90 ngày/180 runs chưa
  dùng chọn model, ba rolling-origin folds và purge 360 giờ.
- Claim ổn định theo mùa mạnh hơn nên dùng 18–24 tháng: ít nhất 12 tháng train,
  3–6 tháng validation và 3–6 tháng prospective test.

Sau model Open-Data-specific đầu tiên, retrain định kỳ chỉ chạy khi có ít nhất
180 complete runs/90 ngày mới hoặc source contract thay đổi hoặc skill suy giảm
bền vững. Daily check có thể mở investigation nhưng không tự promote.

## 7. TIGGE và Open Data được dùng ra sao?

Không trộn hai nguồn như thể cùng distribution:

1. TIGGE–ERA5 2018–2026 là bootstrap/historical experiment.
2. Open Data–ERA5T/ERA5 là operational domain.
3. Dataset luôn có `source_product`, IFS cycle, resolution, packing/schema version.
4. Mỗi candidate pooled phải có ablation: TIGGE-only, OpenData-only, pooled và
   pooled có source indicator/weight.
5. Kết luận Open Data chỉ lấy từ Open Data holdout.

Trong năm đầu, V12 có thể tiếp tục làm challenger. Khi Open Data tích lũy đủ một
năm, thử hai nhánh: full refit OpenData-only và pooled/domain-aware. Chọn bằng
holdout, không chọn theo sở thích mô hình.

## 8. Cổng đánh giá và phát hành

### 8.1 Continuous

- MAE, RMSE, Bias và RMSE skill cho đủ 7 target.
- Theo target, lead, tháng, issue cycle, grid cell.
- Bootstrap theo issue-day block, không bootstrap từng row độc lập.
- RMSE aggregate phải tốt hơn champion; MAE không regress; coupled wind speed,
  RH và net radiation không regress.
- Lead nào kém vật chất quá 2% thì route riêng lead đó về champion/RAW thay vì
  che bằng aggregate.

### 8.2 Mưa

- Continuous amount và event 0,1/1/5/10 mm/6h là hai bài toán khác nhau.
- Brier/AP cho probability; POD/FAR/CSI/ETS/frequency bias cho event.
- Một threshold phải có ít nhất 100 observed events trong holdout để được dùng
  làm release metric. Nếu thiếu: `NOT_EVALUATED`, giữ event route champion/RAW.
- Không chọn threshold hậu nghiệm và không biến ngưỡng khí tượng thành ngưỡng
  tưới/cây trồng.

### 8.3 Release state

```text
trained -> evaluated -> registered:challenger -> shadow
       -> approved manually -> champion
       -> previous champion becomes rollback
```

Shadow tối thiểu 30 issue-days, nhưng accuracy chỉ được tính khi ERA5T tương ứng
đã trưởng thành. Promote cần manual approval; worker pin release ID/checksum và
image build. Registry alias không được tự làm runtime đổi model giữa một run.

## 9. Monitoring và retraining trigger

Ngay khi ingest:

- đúng 7 target, 60 lead, 18 grid và 7.560 values;
- units, intervals, cycle, packing-QC hợp lệ;
- missing/non-finite làm fail run;
- ingestion success 7 ngày dưới 98% hoặc latest run quá 36 giờ thì alert.

Sau khi có reference:

- cửa sổ 30/90/365 ngày;
- so RAW, champion và challenger;
- theo target/lead/month/cycle/grid;
- nếu RMSE kém RAW/champion trên 5% trong ba lần kiểm tra tuần liên tiếp, mở
  retraining investigation. Đây không phải auto-promote.

Drift feature phải được chẩn đoán là đổi nguồn, đổi mùa hay lỗi parser trước khi
train. Không chữa source bug bằng retrain model.

## 10. Tổ chức repository và môi trường

```text
configs/weather_contract.yaml       source/units/grid contract
configs/weather_mlops_policy.yaml   lifecycle, storage, train/release gates
data/weather/geography/             immutable region registry
pipelines/weather/                  collection, parsing, labels, evaluation, release
training/kaggle_weather/            reproducible training package
artifacts/weather/                  active immutable champion
data/weather/candidate_artifacts/   local ignored challengers/shadow outputs
MLflow + MinIO                      experiment/registry/artifact backend
PostgreSQL                          job, run, serving and lineage metadata
```

Kaggle hiện là compute runner: nhận versioned code + Gold snapshot, trả signed
artifact. Local pipeline kiểm tra rồi import experiment/artifact vào MLflow. Khi
có runner riêng, cùng training command/container có thể chạy trên cloud/CI mà
không đổi data contract. Không bắt notebook phải kết nối trực tiếp MLflow local.

## 11. Lộ trình thực thi

### Trách nhiệm tách biệt

| Vai trò logic | Được làm | Không được tự làm |
|---|---|---|
| Collector | tải, checksum, lưu raw, retry idempotent | train hoặc đổi model |
| Label/Dataset builder | ghép ERA5T/ERA5, QC, snapshot + manifest | dùng forecast chưa đủ maturity |
| Trainer | đọc snapshot bất biến, sinh candidate + metrics | đọc production DB tùy ý hoặc overwrite champion |
| Evaluator | chấm RAW/champion/challenger trên cohort khóa | chọn lại threshold sau khi xem test |
| Registry | lưu lineage, artifact, alias | tự coi registered là approved |
| Release operator | approve, pin checksum, canary, rollback | bỏ qua gate khoa học |

Một người có thể đảm nhiệm nhiều vai trò trong khóa luận, nhưng command, artifact
và quyền thay đổi vẫn phải tách như bảng trên. Đây là cách dự án một người vẫn
có cấu trúc để chuyển thành nhóm hoặc nhiều máy sau này.

### Giai đoạn A — nền tảng hiện tại

- Giữ scheduler 00/12, raw MinIO, PostgreSQL serving.
- Áp dụng policy máy đọc và geography coverage test.
- V12 chạy shadow, production không đổi.
- Mỗi run mới phải có manifest và maturity state.

### Giai đoạn B — tự động hóa nhãn và dataset

- Daily ERA5T label backfill idempotent.
- Final ERA5 reconciliation, không overwrite ERA5T âm thầm.
- Dataset builder xuất monthly Parquet + manifest/checksum.
- Dashboard MLflow/data-quality đọc cùng metadata.

### Giai đoạn C — continuous training

- Monthly eligibility job; quarterly train khi đủ trigger.
- Training container dùng cùng code Kaggle, không notebook-only.
- Log params/metrics/figures/dataset SHA vào MLflow.
- Registry alias challenger/shadow/champion/rollback.

### Giai đoạn D — controlled deployment

- Champion và challenger chạy cùng GRIB trong shadow.
- Reference-delayed evaluation tự cập nhật khi ERA5T đến.
- Approval thủ công, canary và rollback được diễn tập.
- Chỉ sau một năm Open Data mới đánh giá model OpenData-specific đủ mùa.

Không cần thêm database mới ở giai đoạn A/B. PostgreSQL, MinIO và MLflow hiện có
đủ vai trò. Chỉ bổ sung orchestrator chuyên dụng khi pipeline chạy nhiều máy hoặc
số workflow/backfill vượt khả năng scheduler hiện tại; các job phải idempotent
từ đầu để chuyển sang Airflow/Prefect mà không đổi data contract.

## 12. Tích hợp forecast giờ với MOS 6 giờ

Giới hạn 6 giờ của MOS là giới hạn thật của data contract, đặc biệt với `tp`,
`ssr` và `str`. Hệ thống không chia một tổng 6 giờ thành sáu giá trị giờ và
không nội suy để tạo giờ mưa giả. Luồng vận hành dùng hai độ phân giải:

```text
0–72 giờ mặc định (tối đa 168 giờ)
  -> Open-Meteo hourly là nguồn chính để mô tả thời điểm gần
  -> MOS vẫn được giữ để đối chiếu đúng block 6 giờ
sau horizon hourly đến 360 giờ
  -> ECMWF Open Data + MOS là nguồn chính
  -> chỉ được diễn đạt ở độ phân giải 6 giờ, không nêu giờ xảy ra chính xác
```

`GET /api/weather/overview` trả thêm `resolution`. Mỗi segment ghi nguồn chính,
độ phân giải, cách dùng được phép và cách dùng bị cấm. Trong vùng giao nhau, hệ
thống chỉ so sánh khi có đúng sáu interval giờ liên tiếp phủ trọn cùng block MOS:

- `precipitation`: cộng sáu tổng giờ và đổi MOS `tp` sang mm;
- `shortwave_radiation`: đổi sáu trung bình giờ `W/m²` thành năng lượng `J/m²`
  bằng thời lượng thật rồi mới so với `ssr`;
- nhiệt độ và tốc độ gió: so tại đúng valid time cuối block;
- `2d`, `str` và ET0 không có cặp tương đương trực tiếp nên được đánh dấu
  `not_comparable`, không suy diễn.

Chênh lệch trong overlap chỉ là disagreement giữa hai forecast, không phải
verification và không chứng minh nguồn nào đúng. Chat nhận chính resolution
route này: câu hỏi “mấy giờ” chỉ dùng hourly trong segment hợp lệ; phần xa hơn
chỉ nhận MOS 6 giờ.

MLOps coi hourly là một forecast product riêng. Policy yêu cầu lưu snapshot có
provider, tọa độ request/provider, thời gian lấy, timezone, variables và units.
Muốn xây correction model hourly phải có cohort forecast-hourly ghép ERA5 hourly
hoặc quan trắc trạm; không áp MOS train trên block 6 giờ trực tiếp lên hourly.
Runtime routing, exact-block comparison và durable hourly snapshot collection
đã triển khai. Ngày 2026-11-08, phép chạy thật cho cycle `2026-11-08T00:00:00Z`
đã ghi đủ 18/18 ô vào MinIO, không có failure. Mỗi ô có raw JSON nén, canonical
Parquet và provenance/checksum; cycle có immutable manifest và fixed
`weather/hourly/open-meteo/latest.json`. Việc này chứng minh collector/storage
hoạt động, không phải chứng minh skill của forecast hourly.

## 13. Quyết định hiện tại

1. Không tải lại V12; package local đã ký là challenger.
2. Không train hằng ngày.
3. Thu thập hai Open Data runs/ngày cho đủ 18 điểm acquisition.
4. Label bằng ERA5T hằng ngày, reconcile ERA5 final hằng tháng.
5. Candidate nghiên cứu sớm nhất sau 90 complete days; model OpenData-specific
   đủ mùa sớm nhất sau 365 complete days.
6. MLflow quản lý lineage/registry/alias; scheduler chạy job; operator promote.
7. V12 chỉ thành champion sau prospective gates, không phải vì đã upload vào MLflow.

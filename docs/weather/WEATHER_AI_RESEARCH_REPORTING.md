# Quy định báo cáo nghiên cứu Weather AI

Hiệu lực: **22/11/2026, Asia/Saigon**, áp dụng mọi phase Weather AI. Mục tiêu là bằng chứng tái lập phục vụ khóa luận Data Science. Weather MOS V14, Agricultural RAG và giới hạn được giao cho từng phase tiếp tục giữ nguyên. Quy định báo cáo không tự cấp phép training, download, inference hoặc promote.

## Bằng chứng bắt buộc

1. Lưu cấu hình, nguồn dữ liệu, dataset/model/code version, SHA256, tham số, chính sách random seed và môi trường thực thi. Snapshot mã nguồn và config đã dùng; không chỉ ghi tên branch hoặc commit khi workspace có thay đổi. Lưu package versions, Python/OS, command, thời gian UTC và ngày báo cáo Asia/Saigon; không lưu secrets/.env.
2. Ghi số liệu thực tế trước/sau xử lý hoặc training, kèm population, numerator, denominator, đơn vị và provenance. Không dùng dữ liệu minh họa làm kết quả; thiếu khác với zero. Không cộng duplicate, ZIP copy hoặc các grid/lead tương quan thành mẫu độc lập.
3. Xuất CSV metric và so sánh. Mỗi metric có tên, công thức, unit, quy ước dấu, aggregation, cohort, split, biến, horizon và version khi áp dụng. Dùng ô numeric trống cùng `NOT_AVAILABLE` và lý do cho số liệu thiếu, không điền 0.
4. Tạo PNG tối thiểu 300 DPI từ số liệu thật. Có tiêu đề, trục/đơn vị, chú giải hoặc colorbar, split, dataset/model version và caption. Data-only ghi model `NOT_AVAILABLE`. Lưu CSV nguồn của hình, script và caption/index; không chỉnh ảnh thủ công để đổi kết quả.
5. Lưu raw predictions hoặc intermediate đủ để tái tạo bảng/hình. Prediction identity tối thiểu `(experiment, model_version, origin, valid_time, lead, target, lat, lon, interval)` cùng reference, forecast, unit, source/version/cohort và masks. Ensemble thêm member hoặc distribution/quantile contract. Data-only có canonical states/masks/lineage/window indices và input hashes; không tạo prediction giả.
6. Phân tích cơ chế và bằng chứng khiến kết quả tốt/kém hơn baseline. Phân biệt quan sát thực nghiệm với giả thuyết. Khi chưa có forecasting experiment, phân tích coverage, dedupe, gaps, rejection và validation; không thay data retention bằng forecast skill.
7. Đánh giá theo biến, horizon, thời gian/mùa, địa điểm khi dữ liệu cho phép. Calendar DJF/MAM/JJA/SON không tự đại diện mùa khí hậu địa phương. Nêu những chiều chưa thể đánh giá.
8. Phase training phải lưu learning curves, hyperparameter trials gồm thất bại, ablation, uncertainty/significance phù hợp và raw kết quả. Chỉ thử nghiệm và chọn bằng train/validation; test dùng đánh giá sau khi khóa protocol. Không giả tạo learning curves ở phase data-only.
9. So sánh model trên cùng cohort valid, cùng origin/cutoff, grid, target/unit/interval và horizon. Lưu cohort keys/hash và count, thêm coverage riêng của từng model. Thí nghiệm retrospective ERA5 final phải tách operational replay có `available_at` thật. Scaler/climatology chỉ fit train; rolling origin phải refit theo train prefix của fold.
10. Ghi failed trials, errors, missing metrics, non-improvements, hạn chế và đánh đổi. Không gọi thử nghiệm chưa chạy là thất bại hoặc là thành công; lịch sử không được log phải ghi `NOT_AVAILABLE`, không tự kết luận có 0 lần thất bại.
11. CSV/figures phải sinh lại được bằng script được lưu cùng experiment. Run mới dùng experiment ID mới; không ghi đè dataset/release gốc. Kiểm checksum, reconciliation, visual QA, lưu test log và failed run marker khi không hoàn thành.
12. Mọi kết luận dùng các trạng thái dưới đây và có GO/NO-GO cho bước tiếp theo. Không tuyên bố cải thiện, ổn định hoặc đủ vận hành khi chưa có bằng chứng.

## Trạng thái kết luận

| Trạng thái | Nghĩa |
|---|---|
| VERIFIED | Đã kiểm trực tiếp file hoặc thực thi phép kiểm được lưu bằng chứng; không tự đồng nghĩa forecast có skill |
| EXPERIMENTAL | Kết quả hoặc khả năng nghiên cứu trong phạm vi thí nghiệm đã nêu, chưa xác nhận vận hành/khái quát hóa |
| PROPOSED | Thiết kế hoặc việc chưa triển khai/chưa chạy |
| NOT_AVAILABLE | Không có số liệu/bằng chứng, chưa đo, không áp dụng ở phase hiện tại; bắt buộc nêu lý do |

Không sửa ngược kết luận Phase 0 cũ chỉ để đổi nhãn: `MISSING`/`UNKNOWN` của nguồn cũ được giữ nguyên trong input snapshot; báo cáo mới map về `NOT_AVAILABLE` kèm nguyên nhân cụ thể.

## Cấu trúc tối thiểu cuối phase

```text
<experiment>/
  methods_report.md             # Contract, sources, transformation, split, metric/validation protocol
  results_report.md             # Kết quả thật, diễn giải, failures/limits và GO/NO-GO
  config.json                   # Cấu hình thực dùng; seed=null nếu deterministic, có lý do
  environment.json              # Môi trường report run, tách môi trường original run
  experiment_manifest.json      # Input/source/config/code/output SHA256, provenance và trạng thái
  metric_dictionary.csv         # Công thức, unit, aggregation, sign/direction
  processing_metrics.csv        # Data-only: counts/rates trước/sau, mask/gap/validation
  configuration_comparison.csv  # Khi có nhiều cấu hình; ghi cohort khi khác coverage
  model_comparison.csv          # Model metrics thực, hoặc NOT_AVAILABLE có lý do
  limitations.csv               # Missing evidence, failures, non-improvements
  figures/                      # PNG 300 DPI trở lên
  figure_index.csv              # Caption, source table, split/version/unit
  sources/                      # Snapshot code/config, table inputs, test log; không chứa raw GRIB
```

Tên bảng có thể thay theo phase, nhưng vai trò phải rõ. Không cần sao chép canonical tensor lớn nếu manifest khóa path/hash và source lineage; phải giữ chúng để tái tạo. Không commit raw GRIB/NetCDF, generated caches/indexes hoặc báo cáo tạm.

Với training, `processing_metrics.csv` không thay model metrics. Thêm predictions, trial registry, learning curves, ablation và CI paired/block theo protocol trước khi test. `e = forecast − reference`; Bias dương là dự báo cao hơn reference. MAE/RMSE/Bias/CRPS cùng đơn vị target, Brier và skill không đơn vị. Rain contingency chỉ so interval và threshold như nhau; FAR khác probability of false detection. Metric denominator 0 → unavailable cùng counts, không đổi thành zero. Skill `1 − loss_model/loss_baseline`, nêu rõ loss/baseline; CI không dùng bootstrap iid từng grid/lead khi có tương quan.

## Bổ sung Phase 0/1 đã hoàn tất

Module `pipelines/weather/research_reporting.py` tạo gói bổ sung chỉ đọc dữ liệu đã có, không chạy lại acquisition/training, không đổi builder hoặc dataset version cũ. Chạy `build --phase all --run-id <new-id> --report-date YYYY-MM-DD`; ngày báo cáo phải lấy theo client. Dùng `verify` kiểm manifest và `render` tái tạo PNG từ CSV đã khóa. Môi trường report run ngày 22/11/2026 được ghi riêng: không coi nó là môi trường build gốc ngày 21/11. Historical seed/hardware/runtime không được log phải ghi `NOT_AVAILABLE`. Phase 1 lưu được code builder có hash khớp manifest; Phase 0 chỉ có current source snapshot, chưa chứng minh byte code là bản đã chạy audit gốc. Failed report builds giữ marker và `failed_run.json`, không được công bố như experiment thành công.

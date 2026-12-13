# Đối chứng RAW / Bias / Ridge / HGB

**Trạng thái: `NEEDS_USER_KAGGLE_RUN`.** Bộ code riêng đã có inventory và smoke local trên Gold thật; chưa có full Kaggle của benchmark này. Mục tiêu là kiểm tra HGB có vượt baseline đơn giản, chấp nhận kết luận không vượt. Không promote hoặc ghi đè Weather đang vận hành; không ghi PostgreSQL/RAG.

## 1. Dữ liệu đã xác minh

- Gold: `data/training/tigge_era5_correction/year=*/month=*/training_rows.parquet`.
- **99 partition, 22.689.758 dòng**, 01/2018–06/2026, bảy target, cùng 18 grid và 60 lead từ 6 đến 360 h. Ba tháng không có nguồn: 12/2018, 02/2019, 12/2019.
- Từng target: train **1.480.527** dòng/1.371 issue; validation **377.801** dòng/350 issue; test lịch sử **378.000** dòng/350 issue.
- Không có missing trong cột bắt buộc của hàng Gold được giữ. So với tích issue×grid×lead, train thiếu **153** cặp/target, validation thiếu **199** cặp/target. Không nội suy hoặc điền 0.
- Metadata cũ `artifacts/weather/dataset_manifest.json`, `training_summary.json` chỉ mô tả 67 partition. Inventory mới đọc file thực, tính SHA-256 toàn bộ byte. Không lấy số P1 làm kết quả mới.
- ZIP Gold đã có: `data/training/kaggle_upload/weather_mos_gold_2018_2026_06_known_gaps.zip`. Tái sử dụng Dataset Kaggle tương ứng; không tải lại TIGGE/ERA5.
- V14 spec tại `data/weather/candidate_artifacts/full_20261111_v14/candidate_spec.json` khai báo train đến hết 2023, validation 2024. **Loại V14 khỏi so sánh test 2023** vì train chồng test. Inventory lưu spec SHA, split và lý do. Cohort khác cần audit riêng trước khi thêm V14.

Inventory thật tại `reports/weather_baseline_benchmark/inventory/`. Số liệu trên là kiểm kê dữ liệu, chưa phải skill HGB.

Lượt kiểm cuối: 55 tests passed; ZIP code giải nén độc lập đã chạy smoke tại `reports/weather_baseline_benchmark/smoke_final/`, 7.560 prediction/21 model/252 mẫu ET0 ngày, verify 41 file đạt. `gold_zip_verification.json` đối chiếu đủ 99 Parquet trong ZIP Gold cũ với SHA inventory. Notebook code cells đã compile, chưa chạy Kaggle. Các điểm smoke không được dùng làm kết quả nghiên cứu.

## 2. Thiết kế và chống rò rỉ

| Split | Khoảng issue UTC nửa mở | Vai trò |
|---|---|---|
| Train | 01/01/2018 ≤ issue < 01/01/2022 | Fit model, bias, scaler, residual scale |
| Validation | 16/01/2022 ≤ issue < 01/01/2023 | Chọn tham số bằng RMSE |
| Test lịch sử | 16/01/2023 ≤ issue < 01/01/2024 | Đánh giá sau khi khóa cấu hình |

Embargo 360 h sau cuối train/validation; kiểm issue+lead=valid time và valid time không chồng giữa split. Test P1 bắt đầu 01/01/2023; benchmark này bỏ 15 ngày đầu để có embargo rõ ràng. Không so trực tiếp RMSE hai cohort rồi kết luận model thắng.

**2023 đã được xem trong phát triển/P1/P2**: nhãn `HISTORICAL_DEVELOPMENT_TEST_PREVIOUSLY_SEEN_NOT_BLIND`; cần cohort mới cho bằng chứng độc lập. Inventory đọc nhãn để kiểm schema/đối cặp; pilot chỉ nạp train/validation để fit/chấm, không đọc prediction test cũ.

| Phương pháp | Cách học | Cấu hình chọn bằng validation |
|---|---|---|
| RAW | TIGGE gốc | Không fit |
| BIAS | mean(ERA5−RAW) từ train | Global hoặc theo lead |
| RIDGE | residual ERA5−RAW | alpha {0,1; 10; 1.000}, StandardScaler fit train, solver SVD |
| HGB | cùng residual | Hai cấu hình 150/300 iteration trong config; early stopping tắt |

Ridge/HGB dùng cùng **27 predictor**: 15 NWP; lead, latitude, longitude; RAW của target; sin/cos tháng, ngày trong năm, giờ issue và giờ valid. Không có ERA5/target_error hoặc thống kê fit từ validation/test trong X. Cả hai chia residual cho std train rồi nhân ngược khi dự đoán. `ssr/str` giữ J/m²/6h; `tp` Gold là kg/m² tương đương mm nước/6h, không nhân 1.000 lần nữa. `str` và gió giữ dấu.

Corrected methods dùng chung clip tp/ssr ≥0; RAW giữ nguyên. Pilot lấy tối đa 100.000 hàng/target/split bằng hash identity; full fit toàn train với tham số khóa. Không dùng test chọn guard/model hoặc fallback RAW. Đây là bounded search, chưa chứng minh tối ưu toàn cục. Không làm nhánh xác suất mưa nên không báo Brier/calibration.

## 3. Cấu trúc và luồng

```text
Gold → data.py inventory/schema/time/cohort/hash
     → features.py: 27 predictor chung
     → run.py smoke: một issue/split, HGB 5 iteration
     → run.py pilot: chỉ train/validation → locked_selection.json
     → run.py full trên Kaggle: kiểm data/code/config/library lock
          → fit 21 model trên train → mở test → predictions_test.parquet
     → evaluate.py: metric/event/CI/ET0/chart/report từ CSV
     → package.py: catalog/checksums/ZIP/verify
```

| File | Trách nhiệm |
|---|---|
| `__init__.py` | Package độc lập |
| `config.json` | Split, seed, tham số, ngưỡng mưa, bootstrap |
| `v14_reference.json` | Metadata split/hash của spec V14 đã kiểm, mang sang Kaggle để ghi lý do loại |
| `data.py` | Inventory, validate, đọc split, export tùy chọn |
| `features.py` | Allowlist predictor, guard chung |
| `run.py` | Fit/chọn/khóa/inference/model/manifest, chặn pilot/full local |
| `evaluate.py` | Ghép cặp, MAE/RMSE/Bias/skill, event, CI, ET0, chart, report |
| `package.py` | Gói code Kaggle, seal và verify, không unpickle khi audit |
| `requirements.txt` | Pin cho Python 3.10–3.12 |
| `weather_baseline_benchmark.ipynb` | Notebook chạy module thật, không mock |
| `README.md` | Hướng dẫn và giới hạn |
| `../../tests/test_weather_baseline_benchmark.py` | Leakage, metric, lock, dữ liệu lỗi, chặn full local |

Package mang theo hai module P2 hiện có `pipelines/weather/agro_weather_evaluation.py`, `skill_evaluation.py` để gọi lại `_daily_et0`; không sửa hai module đó.

## 4. Chạy local

Tại root repository; local chỉ inventory/smoke. Dùng virtualenv riêng nếu cài requirements, không thay môi trường production. Smoke ghi phiên bản thực; pilot/full yêu cầu đúng pin.

```powershell
python -m training.weather_baseline_benchmark.data --gold-root data/training/tigge_era5_correction --output reports/weather_baseline_benchmark/inventory --v14-spec data/weather/candidate_artifacts/full_20261111_v14/candidate_spec.json
python -m training.weather_baseline_benchmark.run --profile smoke --gold-root data/training/tigge_era5_correction --inventory reports/weather_baseline_benchmark/inventory --output reports/weather_baseline_benchmark/smoke --threads 2
python -m pytest tests/test_weather_baseline_benchmark.py tests/test_kaggle_weather_training.py tests/test_agro_weather_evaluation.py tests/test_weather_skill_evaluation.py -q
python -m training.weather_baseline_benchmark.package build --output data/training/kaggle_upload/weather_baseline_benchmark_code.zip
```

Mỗi run cần output rỗng; dùng tên mới để giữ run cũ. Smoke chọn issue trước khi nạp predictors, khoảng 1.080 hàng/target/split, đủ lead để kiểm ET0; không train toàn Gold local. `data.py --export <thư_mục>` copy các tháng đến 2023 sau audit và kiểm SHA đích. Nếu dùng export, chạy inventory lại trên export; manifest 99 file không dùng cho root 69 file. Dataset Kaggle Gold hiện có không cần export lại.

## 5. Kaggle từng bước

1. Build ZIP code trên; tạo Dataset code chứa `weather_baseline_benchmark_code.zip`, giữ riêng code V18.
2. Thêm Dataset code và Dataset Gold 2018–06/2026 hiện có vào notebook. Gold đã giải nén hoặc còn ZIP đều được bootstrap hỗ trợ.
3. Import `weather_baseline_benchmark.ipynb`. CPU đủ cho sklearn HGB; Python 3.10–3.12. Bật Internet ở bước pip cài pin; dữ liệu không tải từ mạng. Notebook chạy subprocess Python sau pip để tránh module cũ trong kernel.
4. Run All: bootstrap tìm code/Gold, chặn root mơ hồ, tạo RUN_ID UTC mới; inventory → smoke → pilot → full → verify. Không chỉnh tham số sau khi xem test rồi gọi lại cùng test là độc lập.
5. Save Version/Run All để giữ output. Tải ZIP full và SHA qua link cuối notebook/tab Output; giữ URL/version notebook và log làm bằng chứng chạy Kaggle.

Các lệnh thật trong notebook, sau bootstrap đã đặt cwd vào code root và tạo `GOLD`, `OUT`:

```python
import subprocess, sys
def cli(*args):
    subprocess.run([sys.executable, "-m", "training.weather_baseline_benchmark." + args[0], *map(str, args[1:])], check=True)

cli("data", "--gold-root", GOLD, "--output", OUT / "inventory")
cli("run", "--profile", "smoke", "--gold-root", GOLD, "--inventory", OUT / "inventory", "--output", OUT / "smoke", "--threads", 2)
cli("run", "--profile", "pilot", "--gold-root", GOLD, "--inventory", OUT / "inventory", "--output", OUT / "pilot", "--threads", 2)
cli("run", "--profile", "full", "--gold-root", GOLD, "--inventory", OUT / "inventory", "--selection", OUT / "pilot/locked_selection.json", "--output", OUT / "full", "--threads", 2)
cli("package", "verify", "--run-dir", OUT / "full")
```

Không có slug Kaggle giả định. Full từ chối selection smoke, code/config/data đổi sau pilot, library version lệch hoặc chạy ngoài Kaggle. Không có lệnh tự đăng ký/promote model.

## 6. Tải về, kiểm tại local

Tải ZIP full và `experiment_artifacts.zip.sha256` vào `reports/weather_baseline_benchmark/download/`, giữ nguyên ZIP gốc:

```powershell
Get-FileHash reports/weather_baseline_benchmark/download/experiment_artifacts.zip -Algorithm SHA256
Get-Content reports/weather_baseline_benchmark/download/experiment_artifacts.zip.sha256
Expand-Archive -LiteralPath reports/weather_baseline_benchmark/download/experiment_artifacts.zip -DestinationPath reports/weather_baseline_benchmark/kaggle_full
python -m training.weather_baseline_benchmark.package verify --run-dir reports/weather_baseline_benchmark/kaggle_full
```

So SHA hai dòng đầu. Verifier kiểm hash từng file, lock, đủ 7×4 kết quả, số mẫu/identity, RAW giữ nguyên, tính lại continuous/event từ prediction, kiểm model export không load pickle. Khi root còn ZIP, kiểm thêm CRC/member/SHA ZIP. SHA bảo vệ tính toàn vẹn; notebook version/log bổ sung bằng chứng thực thi.

Tái sinh báo cáo từ prediction đã kiểm, không train lại:

```powershell
python -m training.weather_baseline_benchmark.evaluate --run-dir reports/weather_baseline_benchmark/kaggle_full
```

Lệnh này cập nhật report/checksums/ZIP ở thư mục giải nén; giữ ZIP gốc tại download để audit.

## 7. Artifact và cách dùng trong khóa luận

| Artifact | Nội dung |
|---|---|
| `dataset_inventory.csv`, `partition_inventory.csv`, `dataset_manifest.json` | Split, issue/grid, missing/units/source SHA, V14 audit |
| `experiment_manifest.json`, `config.json`, `locked_selection.json` | UTC, nguồn, seed, môi trường, code/hash, params, profile/status |
| `pilot_validation_metrics.csv`, `models/*.joblib` | Candidate validation và 21 model |
| `predictions_test.parquet` | Cùng identity/ERA5 cho bốn phương pháp |
| `metrics_by_target.csv`, `metrics_by_target_and_lead.csv` | 28 kết quả tổng và đủ 60 lead; MAE/RMSE/Bias/skill |
| `precipitation_events.csv`, `precipitation_events_by_lead.csv` | POD/FAR/CSI/ETS và H/M/F/C, đủ 0,1/1/5/10 mm/6h |
| `paired_uncertainty.csv` | CI 95% delta RMSE HGB−RAW/Bias/Ridge, bootstrap block issue 30 ngày |
| `et0_metrics.csv`, `et0_daily_predictions.parquet` | Cùng hàm FAO-56 P2 cho RAW/Bias/Ridge/HGB/ERA5 |
| `baseline_comparison.png`, `lead_time_comparison.png`, `precipitation_events.png` | Chart có nhãn smoke/full |
| `experiment_summary.md` | Báo cáo 10 phần từ CSV, giữ target không vượt baseline |
| `artifact_catalog.csv`, `checksums.json`, `experiment_artifacts.zip`, `.zip.sha256` | Artifact→UTC/source/n/params/seed/library/hash và bundle |

CI để thiếu khi smoke có một block; không giả độ chắc chắn từ số grid/lead. Báo mưa riêng, không kết luận chỉ theo RMSE; model amount chọn bằng RMSE nên có thể kém event metrics.

ET0 là **sensitivity** FAO-56 với áp suất chuẩn 101,3 kPa, G=0; Tmin/Tmax từ mẫu 6 giờ, nhóm local day theo mốc kết thúc, khoảng năng lượng có thể vắt qua nửa đêm. Cùng phép tính cho mọi phương pháp, chỉ giữ nhóm đủ bốn mẫu. Không phải ET0 đo/ET0 tuyệt đối ở ruộng, không suy ETc/lượng tưới; report nêu giới hạn kế thừa P2.

**Dùng ngay:** inventory/checksum, thiết kế, phương pháp, kiểm thử phần mềm. **Chỉ dùng sau full Kaggle:** score/lead/event/CI/ET0 có manifest, checksum và log khớp. Smoke/pilot không chứng minh HGB tốt hơn; historical skill không thành skill Open Data hoặc lợi ích canh tác. P1/P2 giữ nguyên, không chép điểm cũ vào kết quả mới.

## 8. Căn cứ phương pháp

- [scikit-learn 1.6 HGB](https://scikit-learn.org/1.6/modules/generated/sklearn.ensemble.HistGradientBoostingRegressor.html), [Ridge](https://scikit-learn.org/1.6/modules/generated/sklearn.linear_model.Ridge.html): estimator/tham số. Lưới search là lựa chọn kỹ thuật dự án.
- [NOAA/NWS — Hydrologic Forecast Verification](https://www.weather.gov/media/owp/oh/hrl/docs/STEWksp_Training_Hydro_Verification_30Nov06.pdf): continuous/categorical verification.
- [FAO-56 chương 2](https://www.fao.org/4/x0490e/x0490e06.htm): Penman–Monteith. Các giả định coarse sample/pressure được nêu riêng, không gán như dữ liệu đo.

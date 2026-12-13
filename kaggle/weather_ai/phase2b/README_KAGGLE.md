# Weather AI Phase 2B — Kaggle handoff

Trạng thái **PREPARED_FOR_KAGGLE**, chưa có Phase 2B training/metrics. Nghiên cứu
`Rainfall Occurrence, Conditional Amount and Physical Output Validity`.
Experiment ID khóa: **phase2b_kaggle_v1_20261122**. Đọc [PROTOCOL.md](PROTOCOL.md).
Không thay Weather MOS V14, Agricultural RAG hoặc release. Không input đất.

## File và trách nhiệm

| File | Trách nhiệm |
|---|---|
| `pipeline.py` | Acceptance/freeze, input prepare/verify, notebook generation, Kaggle worker/checkpoints, result import/validation |
| `config.json` | 22 fits; seed/budget/loss/calibration/split/threshold/CI khóa trước run |
| `weather_ai_phase2b.ipynb` | Entry point Kaggle; không có execution output giả |
| `PROTOCOL.md` | Phương pháp, baseline, metric, restrictions và gates |
| `training/weather_ai_phase2b/experiment.py` | Pure contracts, Kaggle fit/predict, calibration/selection locks, saved-weight adapter |
| `training/weather_ai_phase2b/evaluation.py` | Kaggle metrics/strata/ablation/CI/14 PNG gồm12 nhóm khoa học + learning curves/HPO, reproduction/export |
| `tests/test_weather_ai_phase2b.py` | Synthetic software fixtures; không là số liệu nghiên cứu |

Kế thừa trusted Phase 2 feature builder, safe ZIP helpers và venv bootstrap;
không sửa các file đã pin của Phase 2. Python3.13 dùng numpy2.2.6/pandas2.2.3;
3.10–3.12 dùng1.26.4/2.1.4; LightGBM4.6.0. Cài binary wheels trong venv riêng,
`wrapt` có trong requirements, child workers đặt MPLBACKEND=Agg trước import.
Không downgrade packages trong notebook kernel.

## Local preparation — đã được phép, không training

```powershell
python kaggle/weather_ai/phase2b/pipeline.py accept
python kaggle/weather_ai/phase2b/pipeline.py notebook
python -m pytest tests/test_weather_ai_phase2b.py tests/test_weather_ai_kaggle.py -q
python kaggle/weather_ai/phase2b/pipeline.py prepare .runtime/weather_ai_kaggle/phase2b_upload_v1_20261122
python kaggle/weather_ai/phase2b/pipeline.py verify-input .runtime/weather_ai_kaggle/phase2b_upload_v1_20261122/payload
```

`accept` tìm **đường dẫn từ dry-run receipt đã review**, kiểm ZIP SHA256
`56d06b5b0552bef7dd8c298648fdb35a8d0426d23a8c987d7b42288437a88799`;
không tìm ZIP khác cùng tên nếu sai/mất. Experiment đã tồn tại không bị ghi đè.
Registry: `reports/weather_ai/baselines/phase2_kaggle_v2_20261122/baseline_registry.json`.
Chỉ chạy accept lại để kiểm frozen hashes, không import đè.

Package chứa canonical Phase1, **toàn bộ frozen Phase2**, registry, context và
trusted source/tests/config; Kaggle không cần đoán nơi lấy baseline. Không chứa
raw GRIB/NetCDF, secrets, pending RAG hoặc soil data. Có `payload/`, ZIP và
checksum sidecar; upload **ZIP hoặc nội dung payload**, không attach cả hai.
Không sửa một payload đã khóa; chuẩn bị version mới nếu source thay đổi.

## Kaggle từng bước

1. Tạo Kaggle Dataset **private** từ
   `.runtime/weather_ai_kaggle/phase2b_upload_v1_20261122/weather_ai_phase2b_input.zip`.
   Chờ Dataset upload hoàn tất. Nếu Kaggle giải nén ZIP, giữ nguyên cây file.
2. Tạo Notebook bằng Import Notebook → `weather_ai_phase2b.ipynb` trong thư mục này.
3. Add Input Dataset vừa tạo. Chỉ attach một phiên bản Phase2B. Không cần attach
   riêng train/evaluate checkpoint Phase2 hoặc download weights khác.
4. Settings: **Accelerator None (CPU)**; **Internet On** để cài pinned wheels;
   không có acquisition dữ liệu thời tiết. RAM/disk preflight phải đủ; package
   chứa baseline lớn, cần vài GiB disk cho input/extraction/output/reproduce.
5. Giữ EXPERIMENT_ID đúng config. `INPUT_PATH=None` tự tìm ZIP hoặc extracted root.
   Khi tìm được nhiều root, đặt chính xác path hiển thị trong Input; không sửa
   hardcoded code-source hashes. `RUN_STAGE='all'`, INSTALL_DEPENDENCIES=True.
6. **Run All**. Cell setup phải báo venv/Agg/import check thành công. Worker verify
   hash mọi input trước fits. Tuning/calibration/decision có purges riêng.
7. Nếu cần chia phiên: MAX_NEW_HEADS=6; sau pause sẽ có checkpoint nhưng chưa
   results. Save Version/download checkpoint. Session mới attach input + checkpoint,
   đặt CHECKPOINT_PATH đúng ZIP, RUN_STAGE='all', MAX_NEW_HEADS=None để tiếp tục.
   Cùng code/config; không xóa failed markers để gọi run thành công.
8. Đợi train/evaluate/reproduction/package hoàn tất. **Save Version → Save & Run All**
   hoặc lưu output của session đã chạy theo UI Kaggle; kiểm trạng thái cuối
   PHASE2B_COMPLETED, không coi riêng checkpoint là kết quả hoàn chỉnh.
9. Download **weather_ai_phase2b_results.zip** và
   **weather_ai_phase2b_results_checksum.json**. Giữ checkpoint nếu muốn backup.
   Không cần tải hàng trăm file lẻ. Xem results_report.md, limitations, failed logs,
   non-improvements, raw prediction contracts và14 PNG (12 nhóm khoa học + learning curves/HPO) trước diễn giải.

## Import sau Kaggle, không retrain

```powershell
python kaggle/weather_ai/phase2b/pipeline.py import "<downloaded-results.zip>" --dry-run
python kaggle/weather_ai/phase2b/pipeline.py import "<downloaded-results.zip>"
```

Importer dùng **trusted local source**, không chạy downloaded `.py`, pickle/joblib.
Kiểm hashes/config/feature/model/cohort/contracts rồi chạy một saved-weight fixture;
không full evaluate/bootstrap local. Output:

- `reports/weather_ai/phase2b/phase2b_kaggle_v1_20261122/`: evidence + receipt.
- `artifacts/weather/research/weather_ai/phase2b/phase2b_kaggle_v1_20261122/`: models only.

ResearchPredictor trong experiment.py nhận history `[4,7,6,3]`, UTC epoch hours,
channel/unit/grid/QC và source `ERA5_final_compatible_6h`. Output rain probability
theo4ngưỡng, R2 mean amount,4quantiles và SSR S2/S3; không STR constraint.
Không đưa adapter vào production API. Candidate weights/calibration/contract đều
trong `models/`, không cần training lại để load.

**GO chuẩn bị/chạy Kaggle** khi tests và input verification PASS.
**NOT_AVAILABLE:** improvement, convergence, calibration quality, Phase2B figure
contents và prospective skill trước khi Kaggle có bằng chứng. **NO-GO promote**.

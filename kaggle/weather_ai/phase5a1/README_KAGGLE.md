# Phase5A.1 — chạy OOF trên Kaggle

**PREPARED_FOR_KAGGLE.** Chưa train base replicas, chưa sinh OOF/metrics/hình.
GO staged Kaggle execution sau preflight/smoke; Phase5B vẫn BLOCKED pending
Phase5A.2 acceptance. Không correction training, production promotion hoặc tải weather.

## Upload và chạy

1. Tạo Kaggle Dataset từ **một file**
   `.runtime/weather_ai_kaggle/phase5a1_upload_v2_20261122/weather_ai_phase5a1_input.zip`.
   Không cần upload repository hoặc các ZIP Phase2/3 cũ.
2. Tạo notebook, **Import Notebook** bằng
   `kaggle/weather_ai/phase5a1/weather_ai_phase5a1.ipynb`.
3. Add Input Dataset vừa tạo. Chọn GPU T4, Internet On cho binary dependencies;
   không cần Kaggle secrets/CDS credentials. Không thêm .env.
4. Chỉ sửa cell cấu hình đầu nếu cần: `INPUT_PATH=None` tự tìm đúng input;
   `RUN_ID` mặc định `phase5a1_oof_v1_20261122_run01`. New independent repeat cần
   RUN_ID mới; resume dùng cùng RUN_ID và checked checkpoint.
5. **Run All từ trên xuống**. Notebook có các cell stage rõ ràng:
   environment/preflight → smoke → LightGBM → TCN → consolidation → evaluate → package.
   Không chèn cell sửa threshold hay đổi code trong workspace.
6. Preflight in RAM/disk thực sau install; cần8GiB RAM/10GiB disk. Không đủ thì
   giữ log, dùng fresh session hoặc protocol revision được ghi rõ. Không bypass.
   Runtime isolated và pinned wheels hỗ trợ Python3.10–3.13, Agg/wrapt tránh lỗi cũ.
7. Khi đầy đủ, tải **2file**: `weather_ai_phase5a1_results.zip` và
   `weather_ai_phase5a1_results_checksum.json` từ `/kaggle/working`.

OOF5604origins:2020=1404;2021/22/23=1400mỗi năm;all7targets×60leads×18grid.
84LGBheads,20TCNfits,≤600epochs là **cap dự kiến**, không cost đã đo. Không có
guarantee Kaggle một session đủ; fixed-scope execution có checkpoint để resume.
T4 recommended, CPU explicit permitted nhưng có thể chạm session cap.

## Pause/resume khi gần hết phiên

Đặt `MAX_NEW_FITS=21` hoặc `MAX_NEW_EPOCHS=30` ở cell đầu nếu muốn giới hạn công
việc mới mỗi invocation. Total scope không bị cắt. Exit75 là planned pause;
cell dừng, in rõ checkpoint path, chưa có kết quả hoàn tất. Download checkpoint
ZIP và checksum của nó; giữ input ZIP cũ. Phiên mới attach input Dataset và
checkpoint Dataset, import cùng notebook, đặt `CHECKPOINT_PATH` tới checkpoint
dưới `/kaggle/input`, **cùng RUN_ID/DEVICE/source/config**, Run All từ đầu.

Head/epoch đã commit được kiểm hash rồi skip; optimizer NPZ và epoch seeding giữ
resume contract. Không thay Torch/device/candidate/fold giữa run. Checkpoints là
training artifacts chưa hoàn tất, không được import thành OOF accepted. Khi báo
failure, đọc printed traceback/current_job/failed markers; không gọi partial là
complete. Hard interrupt có thể để `.partial`; fresh checkpoint restore chỉ giữ
committed state. Không tự xóa models hoặc bỏ trial để ép export. Checkpoint bỏ
các bản sao `oof_raw/*.parquet` và diagnostic baseline arrays có thể tái tạo;
giữ toàn bộ learned forecasts NPY, weights/scalers/optimizer/receipts. Sau restore,
notebook chạy lại consolidation/evaluation để tái tạo chúng; không drop support.

## Local prepare/verify/import

Từ repository root:

```powershell
python kaggle/weather_ai/phase5a1/pipeline.py notebook
python kaggle/weather_ai/phase5a1/pipeline.py prepare
python kaggle/weather_ai/phase5a1/pipeline.py verify-input
python -m pytest tests/test_weather_ai_phase5a1.py -q
python kaggle/weather_ai/phase5a1/pipeline.py import --archive C:/Users/user/Downloads/weather_ai_phase5a1_results.zip --sidecar C:/Users/user/Downloads/weather_ai_phase5a1_results_checksum.json --dry-run
python kaggle/weather_ai/phase5a1/pipeline.py import --archive C:/Users/user/Downloads/weather_ai_phase5a1_results.zip --sidecar C:/Users/user/Downloads/weather_ai_phase5a1_results_checksum.json
```

Prepare immutable, từ chối ghi đè; code/config thay đổi phải handoff revision mới.
Mã source tương ứng được snapshot/seal, không execute downloaded Python/pickle.
Importer kiểm ZIP/manifest/source/config/fold/scaler/checkpoint/OOFkeys/reference,
all seed aggregation, figure CSV/DPI, Kaggle reproduction và tiny saved-weight
fixtures. Import technical không thay Phase5A.2 independent science audit.
Result path `reports/weather_ai/phase5a1/<RUN_ID>/`; preparation report tại
`reports/weather_ai/phase5a1_preparation/phase5a1_oof_v1_20261122_handoff_v2/`.
Handoff v2 tăng kiểm hash canonical/fold và run/dataset identity; không đổi
scientific protocol, candidate, seed, budget hoặc5604origins. Dùng notebook và
input v2 cùng nhau. Internal handoff v1 được giữ archive, không phải bản bàn giao.

## Files và giới hạn

| Source | Responsibility |
|---|---|
| `pipeline.py` | Input/notebook/package, security/integrity, progressive worker/checkpoint, trusted importer |
| `config.json` | Locked fold/candidate/seed/budget/unit/source assumptions |
| `requirements_kaggle.txt` | Binary isolated runtime; CPU/CUDA Torch profile added by notebook |
| `training/weather_ai_oof/experiment.py` | Fold-local data/features/scalers/LGB+TCN selection/refit/inference, OOFParquet, receipts/structural validation/fixture |
| `training/weather_ai_oof/evaluation.py` | Kaggle metrics/diagnostics/time-blockCI/10scientificPNG/report/reproduction |
| `training/weather_ai_phase3/model.py` | Frozen original TCN model-family implementation, unchanged |
| `tests/test_weather_ai_phase5a1.py` | Synthetic chronology/feature/scaler/metric/security/runtime/resume/inference tests |
| `PROTOCOL.md` / `ROADMAP.md` | Scientific interpretation, exact gates and complete roadmap |

Read PROTOCOL trước chạy. Model-family/loss prior đến từ nghiên cứu đã xem, không
blind historical discovery. Fits/scalers/selection phải dùng inner prefix, không
final validation2024 winner. Future ERA5 chỉ labels; không ECMWF/MOS/Gold/soil
inputs. Original datasets/models/results giữ nguyên. CDS paused. MOSV14/RAG không đổi.

# Phase 3 — Surface multivariate TCN, Kaggle-first

**RESULTS_IMPORTED_AND_VERIFIED**, experiment `phase3_kaggle_v1_20261122`, ngày22/11/2026
Asia/Saigon. Actual run: sealed input **v1** và10GiB resource override có log;
không phải handoff v3.1269 original artifacts,12fits,18PNGs,90720fixture values PASS.
Đọc [review](../../../reports/weather_ai/phase3_reviews/phase3_kaggle_v1_20261122/results_interpretation.md).
Các lệnh chuẩn bị bên dưới là lịch sử, không chạy lại/overwrite accepted ID.
[Protocol](PROTOCOL.md) và
[full roadmap](ROADMAP.md) khóa phạm vi. MOS V14, RAG, raw và Gold giữ nguyên.

## Files và luồng

| File/path | Trách nhiệm |
|---|---|
| `pipeline.py` | Freeze nguồn thật, verify/hash/package/notebook, Kaggle worker/checkpoints, trusted local importer |
| `config.json`, `PROTOCOL.md`, `ROADMAP.md` | Locked12fits/seeds/budgets/loss/selection, scientific contract, roadmap0–8 |
| `requirements_kaggle.txt` | Binary-only isolated dependencies; Torch2.9.1 CPU/cu126 profile chọn trong notebook |
| `weather_ai_phase3.ipynb` | Run All; chỉ Kaggle paths, nguyên tắc integrity, logs/checkpoints/export |
| `training/weather_ai_phase3/model.py` | Left-padded causal residual TCN, timewise LayerNorm, physical output, safe NPZ model/inference adapter |
| `training/weather_ai_phase3/experiment.py` | Canonical batches, train-only smoke, epoch resume, validation selection,3seeds, locked predictions/fixtures |
| `training/weather_ai_phase3/evaluation.py` | Same-cohort metrics/ablation/blockCI/3seed/runtime,18figure families, reports/reproduction/export/preparation evidence |
| `tests/test_weather_ai_phase3.py` | Tiny synthetic software causality/RF/QC/NPZ/optimizer/checkpoint/security/shape tests; no local weather training |
| `reports/weather_ai/baselines/phase3_frozen_v1_20261122/` | Registry source mapping/hashes and common train origins |
| `RUNTIME_SUPPORT.md` | Reviewed 10 GiB policy, evidence limits and handoff v3 Run All |
| `.runtime/weather_ai_kaggle/phase3_upload_v3_20261122/` | Current input ZIP + sidecar/postseal check; v1/v2 retained |
| `reports/weather_ai/phase3_preparation/phase3_kaggle_v1_20261122_handoff_v3/` | Current preparation/resource estimate/source/env/tests; v1/v2 retained |
| `reports/weather_ai/phase3/<id>/` | Future immutable imported results; no completed run yet |
| `artifacts/weather/research/weather_ai/phase3/<id>/` | Future research NPZ weights and inference contract; never production |

Luồng: canonical ERA5 states → own-grid temporal encoder → known lead/calendar
decoder → direct60step point forecasts → Kaggle metrics/reports → ZIP+checksum →
trusted local import. Không TIGGE/ECMWFfuture/MOS/Gold/soil predictors. Không spatial
encoder; lat/lon context không biến TCN thành mô hình atmospheric spatial dynamics.
Future labels chỉ dùng loss/verification và kết thúc input tại origin.

## Local preparation — lịch sử bàn giao

```powershell
python kaggle/weather_ai/phase3/pipeline.py freeze
python kaggle/weather_ai/phase3/pipeline.py notebook
python kaggle/weather_ai/phase3/pipeline.py local-tests
python kaggle/weather_ai/phase3/pipeline.py prepare .runtime/weather_ai_kaggle/phase3_upload_v3_20261122
python kaggle/weather_ai/phase3/pipeline.py verify-input .runtime/weather_ai_kaggle/phase3_upload_v3_20261122/payload
python kaggle/weather_ai/phase3/pipeline.py verify-archive .runtime/weather_ai_kaggle/phase3_upload_v3_20261122
python kaggle/weather_ai/phase3/pipeline.py preparation-report reports/weather_ai/phase3_preparation/phase3_kaggle_v1_20261122_handoff_v3
```

Version đã tồn tại từ chối ghi đè. Code/config thay đổi phải tạo upload/report
version mới và regenerate notebook; scientific experiment mới phải ID mới trong
constants/config. Giữ failed/superseded attempts, không xóa để gọi thành công.
Preparation verify thực sự đọc bytes/hashes và reference, không chỉ tin tên file.

Input self-contained gồm canonical10payloadfiles+manifest và **compact frozen
baseline bundle** cùng cohort/model/config/metric provenance; không cần notebook
session cũ. Mọi baseline array có source experiment/path/SHA256. Dataset không
chứa raw GRIB/NetCDF hoặc toàn raw corpus. Không công bố Kaggle Dataset public.

## Kaggle Run All — lịch sử handoff v3

1. Tạo hoặc cập nhật **private Kaggle Dataset** bằng ZIP từ `phase3_upload_v3_20261122`; chờ Ready.
2. Import lại `weather_ai_phase3.ipynb` hiện tại, Add Input đúng một Dataset **v3**,
   bắt đầu session mới và Run All; không chèn code hoặc comment `worker('verify')`.
3. **Internet On** để cài pinned binary packages. GPU optional (ví dụ T4 nếu được
   cấp); CPU được hỗ trợ nhưng chưa đo runtime tại preparation. Notebook `DEVICE='auto'`
   kiểm NVIDIA trước chọn torch2.9.1 CPU/cu126. Có thể chọn `DEVICE='cpu'` rõ ràng.
   Final worker xác minh CUDA và convolution thật; không silent fallback nếu profileGPU lỗi.
   Không giả định driver/device phù hợp cho tới preflight/torchprobe PASS.
4. `INPUT_PATH=None` tự tìm ZIP hoặc extracted dataset root; nếu nhiều version,
   đặt đúng path dưới `/kaggle/input`. Không Windows paths. Giữ experiment/config
   không sửa. `RUN_STAGE='all'`, `MAX_NEW_EPOCHS=None`, `INSTALL_DEPENDENCIES=True`.
5. Run All. Worker cần >=4GiB RAM khả dụng và >=10GiB free working disk **sau**
   dependencies/input install. Dùng isolatedvenv/binaryonly/Agg/wrapt, không downgrade
   kernelNumPy/Pandas. Không download weather/pretrained weights.
   Handoff v3 tắt cache tải mới của pip, in free disk trước/sau và số đo guard.
   Policy 14→10 GiB đã khóa trong config sau storage review; estimate không
   phải peak đã đo. Không cần cell recovery thủ công. Xem [giới hạn](RUNTIME_SUPPORT.md).
6. Progress:2epoch tinytrain-only engineering smoke →10basefits→validationselection
   →2seedrepeats→selectionlock→testpredictions→metrics/bootstrap/18PNGs→reproduction
   →resultpackage. Smoke không phải scientific result. Partial không completion.
7. Nếu cần chia session, `MAX_NEW_EPOCHS=20` chỉ ngân sách **committed epochs** toàn
   lượt. Download checkpoint đang hiện link. Session mới attach cùng input+checkpoint,
   `CHECKPOINT_PATH=Path('/kaggle/input/.../<checkpoint>.zip')`; chọn cùngdevice/runtime,
   `RUN_STAGE='all'`. Có thể tiếp tục ngân sách epoch hoặc None. Không bỏtrial/seed.
8. Checkpoint lưu AdamW/weights/progress/curve ở epoch boundary NPZ/JSON. Same
   device/library fingerprint bắt buộc để resume; abruptkill có thể mất epoch
   đang chạy, partial/failure evidence giữ lại. Stop trước eval khi budgethết là
   plannedpause, không xem đó là successfulfullrun. Runtime lỗi xuất failuremarker
   và timestampedfailedcheckpoint nếu tiến trình còn quyền ghi.
9. Sau thành công, Save Version / Save & Run All. Download cả
   **weather_ai_phase3_results.zip** và **weather_ai_phase3_results_checksum.json**.
   Đọc reports, trial/failure registry, support, non-improvements, multi-seed,
   CI/multiple-testing và costscope. Cần visualQA từng ảnh sau download.

Không sửa ngân sách sau khi xem historicaltest. Không chọn seed/model dựa test.
Train TCN full9274origins/all60leads mỗi epoch khác LightGBM180ksamplebudget cũ;
cùngcohort scores không phải compute-matched causalarchitecturestudy.

## Import và research inference

```powershell
python kaggle/weather_ai/phase3/pipeline.py import "<results.zip>" --checksum "<original-results-checksum.json>" --dry-run
python kaggle/weather_ai/phase3/pipeline.py import "<results.zip>" --checksum "<original-results-checksum.json>"
```

Importer phải dùng trustedlocalcode cùng version. Không execute Python/pickle
tải về, không retrain/full evaluate/render. Bắt buộc originalsidecar, wholemanifest,
code/config/baseline/canonical/cohort/selection/12fits/predictions/metriccoverage/
figureprovenance và savedweights fixture. Mismatch failclosed, không overwriteID.
NPZ weights chỉ tensor, allow_pickle=False; architecture/version đến từ trustedcode.

`ResearchTCNPredictor(package, model_id, device='cpu').predict(...)` nhận đúng L,
7channels/units/grid/QC0/UTC6htimes oldest→origin, source `ERA5_final_compatible_6h`.
Trả `[H,7,6,3]` physical units cho H1/4/12/28/60. Schema, scaler train-only,
model-source hash, weights hash và normalized fixture tolerance đi cùng model.
Không cần train lại để infer. Test CPU local2.3.1 được định nghĩa là lightweight
fixture compatibility, chưa chứng minh tương đương PyTorch2.9.1 Kaggle trên mọicase.
Mọi operational initialstate/source/SLA tiếp tục NOT_AVAILABLE.

**GO** technical completion offline Phase3; actual saved metrics/seed diagnostics
và cost đã có. **NO-GO** promote/operationalrainfall/blanket15dayskill. Mean TCN
giảm MAE21/28 groups so B2 nhưng tp max4,808477mm/6h, SSR MAE kém B2 cả4 groups.
Phase4 training vẫn cần compatibledata; Phase5 chỉ thiết kế protocol riêng nếu
được giao, không tự trainphasekế. Local importer chọn đúng sealed source/config
v1/v2/v3, không execute source tải về; fixture/mmaps được đóng trước Windows cleanup.

## Full Weather roadmap

| Phase | Nội dung | Trạng thái |
|---|---|---|
| Phase 0 | Data Audit | COMPLETED |
| Phase 1 | ERA5 Surface Dataset | COMPLETED |
| Phase 2 | ML Baselines | COMPLETED |
| Phase 2B | Rainfall & SSR Research | COMPLETED |
| Phase 2C | Decision Policy & Calibration | COMPLETED |
| Phase 3 | Surface TCN | COMPLETED — accepted offline research; no operational approval |
| Phase 4 | Multi-level ERA5 850/500, spatial forecasting, Aurora pretrained/adaptation | PLANNED; conditional on compatible data |
| Phase 5 | MOS/Bias/Residual Correction for independent AI forecast | PLANNED; retain only validation/test-supported improvements |
| Phase 6 | Full Probabilistic P10/P50/P90, occurrence/amount, calibration, Brier/CRPS/coverage, uncertainty | PLANNED |
| Phase 7 | Full Persistence/Climatology/LightGBM/TCN/multi-level/AI+MOS/ECMWF RAW/MOS V14 benchmark | PLANNED |
| Phase 8 | Operational initial state, ERA5T verification, MLOps, registry/retraining, self-host API | PLANNED |

MOS V14 production và Agricultural RAG giữ nguyên. Không gộp/xóa phase tương lai;
seed spread hoặc Phase2C event calibration không hoàn tất probabilistic Phase6.

# Chạy Phase 3B trên Kaggle

**RESULTS_IMPORTED_AND_VERIFIED — hoàn tất offline RAW/AI scope.** MOS V14 comparison
vẫn NOT_AVAILABLE vì thiếu generation receipt. Source notebook/config/input v4 giữ
nguyên trạng thái chuẩn bị lịch sử; không sửa ngược scientific artifacts. Phase4A.1
vẫn paused; không gọi CDS, training hoặc thay MOS V14/RAG.

Kết quả và nghiệm thu ngày22/11/2026:
`reports/weather_ai/phase3b_reviews/phase3b_kaggle_v1_20261122/results_interpretation.md`.
Kaggle33tests PASS,13PNG,175original artifacts imported; local không full re-evaluate.
Hướng dẫn dưới đây là quy trình handoff gốc, không yêu cầu chạy lại run đã nghiệm thu.

1. Tạo **private Kaggle Dataset**, upload `weather_ai_phase3b_input.zip` trong
   `.runtime/weather_ai_kaggle/phase3b_upload_v4_20261122/` (**handoff v4**). Không upload cả repository
   hoặc `.env`; ZIP đã được lọc nguồn và khóa checksum.
2. Import notebook `kaggle/weather_ai/phase3b/weather_ai_phase3b.ipynb`.
3. Add Input Dataset vừa tạo; **Internet On**, accelerator **None**.
4. Bấm **Run All** hoặc **Save & Run All**, không cần chèn/sửa cell. Input tự tìm
   theo tên ZIP hoặc manifest phase3B. Dùng phiên mới, tránh output run cũ.
5. Tải **cả hai** `weather_ai_phase3b_results.zip` và
   `weather_ai_phase3b_results_checksum.json`, gửi lại để nghiệm thu.

Notebook cài binary dependencies vào venv riêng, dùng Agg, không downgrade kernel,
không Torch/CUDA. In RAM/disk và dung lượng cần theo payload trước benchmark;
không còn gate14GiB của Phase3. Thiếu tài nguyên sẽ báo rõ và dừng, không giảm
lead/model/cohort. Runtime/error log lưu trong `/kaggle/working/weather_ai_phase3b_runtime_v1`.

MOS historical được giữ riêng nhưng **không chấm thành release V14** vì thiếu receipt
liên kết predictions với exact model/code. RAW deaccumulated khác RAW processed.
Metric/CI/hình chỉ có sau Kaggle; không lấy bảng coverage làm forecasting skill.

## Lệnh local

```powershell
python kaggle/weather_ai/phase3b/pipeline.py local-tests
python kaggle/weather_ai/phase3b/pipeline.py notebook
python kaggle/weather_ai/phase3b/pipeline.py prepare
python kaggle/weather_ai/phase3b/pipeline.py verify
python kaggle/weather_ai/phase3b/pipeline.py import --archive C:/Users/user/Downloads/weather_ai_phase3b_results.zip --checksum C:/Users/user/Downloads/weather_ai_phase3b_results_checksum.json --dry-run
```

Sau dry-run PASS, bỏ `--dry-run` để nhập chính thức vào
`reports/weather_ai/phase3b/phase3b_kaggle_v1_20261122/`. Không chạy full evaluator
local. `pipeline.py` phụ trách adapters, preparation, evaluator, reporting/figures,
notebook, safe importer; `config.json` khóa protocol/seed, `PROTOCOL.md` phương pháp,
`ROADMAP.md` toàn bộ phase, `requirements_kaggle.txt` binary runtime pins,
`tests/test_weather_ai_phase3b.py` small synthetic fixtures/security tests.

Prep report: `reports/weather_ai/phase3b_preparation/phase3b_kaggle_v1_20261122_handoff_v4/`.
Input manifest liệt kê từng file/bytes/SHA256; ZIP sidecar nằm cạnh ZIP. Xem
`preparation_evidence.json`, `cohort_coverage.csv`, `exclusions.csv` để phân biệt
AI toàn cycle, 00Z universe, matched RAW và complete origins.

GO cho benchmark Kaggle sau verify; NO-GO production/operational claims.
Toàn bộ roadmap: [ROADMAP.md](ROADMAP.md), không gộp Phase3B với Phase7.

Handoff v4 sửa test guard: test local tự xóa biến môi trường Kaggle trong fixture,
đồng thời kiểm nhánh chấp nhận Kaggle và từ chối path ngoài `/kaggle/working`.
Guard thật và benchmark protocol giữ nguyên. Lỗi v3 xảy ra trước bước scoring,
không phải thiếu RAM/disk. Import lại notebook và Dataset v4 trong phiên mới;
không sửa tay test hoặc bỏ qua test gate trong workspace v3 đã khóa checksum.


# Full Weather AI roadmap

Completion of offline research is not operational approval.

| Phase | Content | Status |
|---|---|---|
| 0 | Data Audit | COMPLETED |
| 1 | ERA5 Surface Dataset | COMPLETED |
| 2 | ML Baselines | COMPLETED offline |
| 2B | Rainfall & SSR | COMPLETED offline |
| 2C | Rain Policy & Calibration | COMPLETED offline |
| 3 | Surface TCN | COMPLETED offline |
| 3B | Early ECMWF RAW/MOS V14 Benchmark | COMPLETED offline RAW/AI scope; MOS V14 comparison NOT_AVAILABLE |
| 4A | Multi-level Readiness | COMPLETED |
| 4A.1 | ERA5 pressure pilot | PAUSED_WAITING_FOR_CDS |
| 4B | Multi-level Kaggle training | PENDING DATA |
| 4C | Aurora | NO-GO conditional |
| 5 | Independent AI MOS/Bias/Residual Correction | PLANNED |
| 6 | Probabilistic P10/P50/P90, rain occurrence/amount, Brier/CRPS/coverage/calibration | PLANNED |
| 7 | Final Full Benchmark ECMWF RAW/MOS V14/AI | PLANNED |
| 8 | Initial analysis, ERA5T verification, MLOps, retraining, self-host | PLANNED |

Production MOS V14 and Agricultural RAG remain unchanged. Phase3B does not
resume the pilot or replace Phase7. No soil inputs.

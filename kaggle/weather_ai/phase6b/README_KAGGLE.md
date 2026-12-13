# Phase6B — chạy nghiên cứu xác suất mưa trên Kaggle

Trạng thái bàn giao: **PREPARED_FOR_KAGGLE sau khi seal/test đạt**, chưa có kết quả
dự báo mới. Không chạy scientific worker tại local. CPU, Internet ON; không cần
GPU. Dữ liệu ERA5 final, nghiên cứu retrospective 2020–2023, không blind test mới.

## Hai thứ cần đưa lên Kaggle

1. Upload **một private Dataset** từ
   `.runtime/weather_ai_kaggle/phase6b_upload_v1_20261123/weather_ai_phase6b_input.zip`.
   Không dùng input Phase5/Phase6A cũ hoặc upload toàn repository.
2. Import notebook `kaggle/weather_ai/phase6b/weather_ai_phase6b.ipynb`.
   Attach Dataset vừa upload rồi chạy các cell từ trên xuống. Không cần tự chèn
   cell hay tải bootstrap Python riêng. Notebook kiểm đúng phase/handoff/hash.

Để `INPUT_PATH=None` khi chỉ attach một input đúng. Nếu notebook báo nhiều input,
đặt đường dẫn ZIP hoặc thư mục có `dataset_upload_manifest.json` được in ra.
Version thống nhất: **Phase6B handoff v1**, workspace/runtime v1. Experiment
`phase6b_probabilistic_v1_20261123_run01` là ID của run khoa học, khác version data.

## Các stage

`preflight → smoke → fit → predict_development → calibrate → policy →
predict_outer → derived → metrics → bootstrap → report → package`.

- `preflight`: hash, chronology, RAM/disk, import/dependency và tests.
- `smoke`: feature/history/interval/math; phải PASS trước training.
- `fit`: tối đa 72 trial slots, không refit. `MAX_NEW_FITS=18` nếu cần chia phiên;
  `None` để chạy các fits còn lại trong ngân sách session.
- Calibration/policy chỉ dùng role được chỉ định; outer không chọn winner.
- Primary giữ PAVA bốn ngưỡng, calibration `Y>0` chọn riêng; joint-PAVA năm xác
  suất là **diagnostic đã được người dùng chốt**, không thay primary selection.
- `report/package`: lưu raw predictions, fixtures, metrics, CI, PNG300DPI và ZIP.
  Không xem việc có ZIP là đã nghiệm thu hoặc đủ điều kiện vận hành.

## Khi dừng hoặc hết phiên

Lỗi được in trực tiếp và ghi `/kaggle/working/phase6b_<stage>.log`. Exit75 là
**PAUSED**, không complete. Tải `weather_ai_phase6b_checkpoint.zip` và checksum,
attach chúng trong session mới, đặt `CHECKPOINT_PATH` đến ZIP đó rồi giữ nguyên
input, code và **RUN_ID**. Chạy lại các cell theo thứ tự; committed stages/trials
được kiểm hash rồi skip. Uncommitted prediction partition có thể tính lại; không
fit lại trial đã commit. Không hạ folds/leads/grid/event để vượt resource gate.

Resource gate dùng bytes còn lại + export/checkpoint + safety, đo sau install.
RAM cần ít nhất8GiB; runtime/peak thực chưa biết ở local. Không sửa guard hoặc
chạy pip downgrade trong notebook kernel. Runtime binary riêng hỗ trợ Python3.10–3.13,
headless Agg và wrapt; Python3.14 chưa hỗ trợ.

## Tải kết quả

Tải đúng hai file từ `/kaggle/working`:

- `weather_ai_phase6b_results.zip`
- `weather_ai_phase6b_results_checksum.json`

Rerun `worker('package')` với **cùng RUN_ID** để lấy lại export; không đổi RUN_ID
chỉ vì chạy lại cell. Gửi hai file về để trusted local importer kiểm và review độc
lập. Không tự promote, thay MOSV14/RAG, resume CDS, dùng soil hoặc tuyên bố skill15 ngày.

## Lệnh local dành cho bảo trì/tiếp nhận

Giữ nguyên input ZIP/manifest cùng kết quả: canonical tensor và P0 prefix indices
trong input là bằng chứng để dựng lại toàn bộ empirical CDF. Result giữ support
counts/hashes và đường dẫn nguồn, không thay CDF bằng ba quantiles.

```powershell
python -X utf8 kaggle/weather_ai/phase6b/pipeline.py prepare
python -X utf8 kaggle/weather_ai/phase6b/pipeline.py seal
python -X utf8 kaggle/weather_ai/phase6b/pipeline.py verify
python -X utf8 kaggle/weather_ai/phase6b/pipeline.py import --archive <results.zip> --sidecar <checksum.json> --dry-run
# Sau dry-run đạt, bỏ --dry-run để import chính thức; vẫn cần independent review.
```

Không chạy `prepare` lại lên handoff đã tồn tại. Thay scientific config/source
phải tạo version và manifest mới; không sửa frozen Phase6A hoặc các run cũ.

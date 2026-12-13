# Phase5B — chạy correction trên Kaggle

**PREPARED_FOR_KAGGLE**, handoff **v2**, experiment `phase5b_correction_v2_20261123`.
Chưa fit correction hoặc có gains. Dùng CPU; không cần GPU/Torch/CUDA.

**Launcher fix2 — project_audit `np` NameError:** notebook hiện tại cấp NumPy vào
module namespace bằng `runpy.run_module(...,init_globals={"np":__import__("numpy")})`.
Không sửa worker/input ZIP đã seal. Giữ Dataset v2,workspace/RUN_ID và models đã
fit; không restart session. Import/update notebook hiện tại, chạy Environment để
cập nhật hàm worker, chạy lại project_audit rồi report/package. Nếu Run All cùng
workspace, các stage đã commit được verify/skip. Nhãn selectionlock và predictions
đã tạo được giữ; failed attempt vẫn nằm trong failures. Marker compatibility
được lưu vào unsealed run để giữ provenance của bản sửa runtime.

**Bootstrap fix1:** notebook hiện tại gọi `bootstrap.install(...)`. Dataset v2 và
ZIP cũ vẫn dùng nguyên trạng, không upload lại. Nếu đang mở notebook cũ trên
Kaggle, thay đúng dòng `bootstrap.materialize_input(INPUT_PATH,WORKSPACE,verify=False)`
bằng `bootstrap.install(INPUT_PATH,WORKSPACE,verify=False)`, chạy lại cell
environment rồi các cell sau. Hoặc import lại notebook hiện tại và Run All.
Không đổi RUN_ID chỉ để sửa launcher. Actual worker/config/cohort/source hashes
trong input v2 không thay đổi; sửa launcher được ghi riêng trong hotfix receipt.

1. Tạo một Kaggle Dataset từ **một ZIP**:
   `.runtime/weather_ai_kaggle/phase5b_upload_v2_20261123/weather_ai_phase5b_input.zip`.
   Kaggle có thể tự giải nén ZIP thành folder; notebook nhận cả hai dạng.
2. Import notebook `kaggle/weather_ai/phase5b/weather_ai_phase5b.ipynb`.
   Add Input Dataset vừa tạo; không attach input Phase5A.1 hoặc kết quả phase cũ.
3. Chọn **CPU**, Internet On cho pinned binary dependencies. Không thêm secrets/.env.
   Input và notebook đều **Phase5B v2**; không trộn handoff khác phase.
4. Run All từ trên xuống. Cell đầu mặc định `INPUT_PATH=None` tự tìm đúng Dataset,
   `RUN_ID=phase5b_correction_v2_20261123_run01`. Chỉ set INPUT_PATH nếu có nhiều
   Dataset đúng phase. Không chèn cell sửa code/guard/cutoff.
5. Stages: preflight → smoke → M1/M2 → M3 → M4/selectionlock/audit → report → package.
   M3 có28heads bắt buộc; không bỏ do simple arms tốt/kém. Nhãn2023 chỉ audit
   sau lock2022. Nếu cell lỗi, giữ printed traceback/log và checkpoint, không
   chạy nhảy qua hoặc gọi partial là hoàn tất.
6. Khi package xong, tải **hai file** từ `/kaggle/working`:
   `weather_ai_phase5b_results.zip`, `weather_ai_phase5b_results_checksum.json`.
   Checkpoints là dữ liệu resume, không phải result completed.

RAM available>=8GiB. Disk gate in threshold tính từ actual input sizes và output
upper bound sau install/materialization; xem `inputs/resource_plan.json`. Worker
không copy211Mrows vàoRAM. Actual runtime/peak/skill chưa đo; sessioncap6h.

## Pause/resume

Có thể set `MAX_NEW_FITS=7` để commit7M3heads mỗi invocation. Exit75 là planned
pause; tải checkpoint ZIP và sidecar được in. Phiên mới attach cùng input và
checkpoint, import cùng notebook, giữ RUN_ID, set CHECKPOINT_PATH dưới
`/kaggle/input`, Run All. Stage/head đã commit được hashcheck rồi skip. Head chưa
commit có thể chạy lại; không giảm registered scope hoặc đổi params/seed.
Checkpoint yêu cầu đủ disk cho ZIP; nếu thiếu, giữ workspace bằng Save Version
outputs. Không xóa raw/model để vượt gate. Code/source đổi cần handoff revision
mới; không chỉnh vào workspace đã resume.

## Local chuẩn bị và import

```powershell
python kaggle/weather_ai/phase5b/notebook.py
python -m pytest tests/test_weather_ai_phase5b.py -q -p no:cacheprovider
python kaggle/weather_ai/phase5b/pipeline.py prepare
python kaggle/weather_ai/phase5b/pipeline.py verify-input
python kaggle/weather_ai/phase5b/pipeline.py import --archive C:/Users/user/Downloads/weather_ai_phase5b_results.zip --sidecar C:/Users/user/Downloads/weather_ai_phase5b_results_checksum.json --dry-run
python kaggle/weather_ai/phase5b/pipeline.py import --archive C:/Users/user/Downloads/weather_ai_phase5b_results.zip --sidecar C:/Users/user/Downloads/weather_ai_phase5b_results_checksum.json
```

Prepare immutable: không chạy lại để overwrite. Local chỉ packaging/schema/hash/
chronology/software tests, không fit/full evaluation/bootstrap/render. Notebook
generation cần trước prepare để snapshot code/hash nhất quán.

| Source | Trách nhiệm |
|---|---|
| `notebook.py` | Active launcher builder; patches archived v2 notebook and validates actual bootstrap APIs |
| `pipeline.py` | Audit inputs, immutable package/notebook, staged worker/checkpoint/export, trusted importer |
| `config.json` / `PROTOCOL.md` | Candidates/seeds/budget, roles/features, selection/rain tradeoff, metrics và gates khóa trước audit |
| `training/weather_ai_correction/experiment.py` | Past-only features, point correction/M2support, M3 fitting, projection, numeric arrays/receipts |
| `training/weather_ai_correction/evaluation.py` | Selectionlock, matched metrics/ablation, paired calendar blocks, learning curves/PNG/replay/report |
| `tests/test_weather_ai_phase5b.py` | Tiny software regression tests, no actual local correction fit |
| Phase2 `pipeline.py` | Reused safe ZIP/hash and isolated binary runtime bootstrap, giữ nguyên |

Output local preparation: `reports/weather_ai/phase5b_preparation/phase5b_correction_v2_20261123/`.
Output imported run: `reports/weather_ai/phase5b/<RUN_ID>/`.
Phase5A.2 evidence và raw OOF nguyên trạng; MOSV14/RAG không đổi; CDS paused;
không soil. RAW/MOS/probability/quantile incompatible comparators NOT_AVAILABLE,
không mượn metric khác cohort. Transfer sang final weights chưa được chứng minh.
Đọc `PROTOCOL.md` và `roadmap.md` trong preparation bundle trước khi diễn giải.

B?n b?n giao hi?n t?i duy nh?t: **v2**. v1 ch? l? preparation archive n?i b?, ch?a train. v2 ?o l?i t?i nguy?n tr??c khi skip stage ?? commit; kh?ng d?ng resource receipt phi?n c? ?? v??t gate.

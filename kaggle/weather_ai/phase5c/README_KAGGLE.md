# Phase5C — frozen final-model transfer, handoff v2

Đây là thí nghiệm **retrospective/exploratory**, chỉ suy luận correction đã khóa.
Không training, refit hoặc chọn winner mới. Phase5C chưa hoàn tất khi mới đóng gói.

1. Tạo **private Kaggle Dataset** từ đúng ZIP
   `.runtime/weather_ai_kaggle/phase5c_upload_v2_20261123/weather_ai_phase5c_input.zip`.
   Có thể giữ ZIP hoặc để Kaggle giải nén. Không upload cả repository/OOF archive.
2. Import `kaggle/weather_ai/phase5c/weather_ai_phase5c.ipynb` vào Notebook mới.
   Chọn **CPU**, bật **Internet**, Add Input Dataset Phase5C vừa tạo.
3. Chạy **Run All** theo thứ tự. Chỉ cell đầu chứa INPUT_PATH/RUN_ID/checkpoint.
   Notebook tự tìm đúng một input Phase5C v1; nếu có nhiều input thì ghi INPUT_PATH
   tường minh. Chỉ dùng handoff v2 cùng notebook mới; không đổi assertion version.
4. Runtime riêng dùng binary wheels và backend Agg. Không đổi packages kernel.
   Preflight in RAM/disk/reserve và test log; smoke phải PASS mới chạy dự báo.
5. Khi xong, tải **hai file** trong `/kaggle/working`:
   `weather_ai_phase5c_results.zip`, `weather_ai_phase5c_results_checksum.json`.

Stages: preflight → smoke → predict → metrics → bootstrap → shift → report → package.
Mỗi stage commit hashes rồi mới cho stage sau chạy. Rerun stage đã commit sẽ
verify/skip; export dùng **cùng RUN_ID**, không tạo run mới chỉ để tải ZIP.
Nếu thiếu tài nguyên/hết session, giữ checkpoint ZIP và JSON được in, attach vào
phiên mới, điền CHECKPOINT_PATH và giữ nguyên input/RUN_ID. Stage predict tiếp tục
từ origin chunks đã commit. Không giảm lead/grid/cohort/seed hoặc nới tolerance.
Khi lỗi phải giữ log/failure marker; một ZIP checkpoint không là kết quả hoàn tất.

Bindings: B2_selected đúng bảy target-specific heads/scalers (L4/L8/L28);
TCN_ensemble đúng arithmetic mean ba seeds20261122/23/24 từ cache;
Phase5B M3_l1 riêng từng base/target, primary C1=M4(M0+rhat).
`inputs/bindings.json` khóa path/hash/registry/transform. TCN seed cache được kiểm
bitwise; không chạy lại base models để đo latency. 10 streams luôn giữ trên cùng
1404 origins2024 /2124 origins2025–26, 60 leads, 18 grids, 7 targets. Reference
không đi vào 237 features; chỉ own forecast và history ending at origin.

Smoke: hai origin đầu/cuối2024; so 237-feature adapter với Phase5B, genuine frozen
Phase5B fixture, saved-weight reload/repeat, M0 byte identity, M4 invariants.
Fixture tolerance giữ đúng config Phase5B. Kết quả không dùng để chọn model.
Metrics/PNG/paired bootstrap/shift chỉ tạo trên Kaggle từ kết quả thật. Calendar
blocks giữ ngày trống; nominal CI chưa điều chỉnh multiple comparisons. Figure QA
full print size và diễn giải khoa học tiếp tục khi import.

Local preparation/verification (không chạy full worker):

```powershell
python kaggle/weather_ai/phase5c/pipeline.py prepare
python -m pytest -q tests/test_weather_ai_phase5c.py
python kaggle/weather_ai/phase5c/pipeline.py verify
```

Trusted importer khi nhận kết quả, dry-run trước, sau đó official:

```powershell
python kaggle/weather_ai/phase5c/pipeline.py import --archive C:/Users/user/Downloads/weather_ai_phase5c_results.zip --sidecar C:/Users/user/Downloads/weather_ai_phase5c_results_checksum.json
python kaggle/weather_ai/phase5c/pipeline.py import --archive C:/Users/user/Downloads/weather_ai_phase5c_results.zip --sidecar C:/Users/user/Downloads/weather_ai_phase5c_results_checksum.json --official
```

Importer dùng sealed local source làm trust root, safe extract/hash/identity/
projection/cohort/source-CSV-DPI/small saved-weight checks, đóng mmap trước cleanup.
Không execute Python/pickle trong ZIP; không full replay/bootstrap tại local.
Output chính thức: `reports/weather_ai/phase5c/<RUN_ID>/import_receipt.json`.

**NO-GO vận hành** dù kết quả retrospective thuận lợi. ERA5 final chưa có actual
available_at; 2024 selection-exposed, old test đã xem. Không thay MOSV14/RAG,
không resume CDS, không soil. Full roadmap lưu trong preparation và result CSV.

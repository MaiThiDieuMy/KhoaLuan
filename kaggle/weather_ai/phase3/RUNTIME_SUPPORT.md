# Phase 3 — handoff v3, Run All

Ngày 22/11/2026, Asia/Saigon. Experiment `phase3_kaggle_v1_20261122`.
**Đã nghiệm thu RESULTS_IMPORTED_AND_VERIFIED:** actual run dùng handoff v1
với override10GiB được lưu trong artifact; không cần chạy lại v3 để nghiệm thu.
Nội dung hướng dẫn v3 dưới đây giữ làm lịch sử hỗ trợ, không overwrite accepted ID.
Import notebook hiện tại **cùng input v3**, bắt đầu session mới, Internet On và
Run All. Không thêm cell, bỏ guard, sửa source/checksum hoặc dùng đoạn override
thủ công đã gửi trong chat. Dataset Kaggle vẫn private.

## Bằng chứng và thay đổi

- **VERIFIED từ traceback:** các lần trước dừng tại resource guard sau setup.
  **Số đo do người dùng cung cấp**, chưa đo độc lập: pip cache 1209,2 MB,
  328 HTTP files; sau purge còn 11,782 GiB free disk. Vì vậy dọn cache vẫn
  chưa đủ ngưỡng cũ 14 GiB. Không gán RAM đo ở thời điểm khác cho lần lỗi này.
- **VERIFIED từ code/config/shape:** 4040 origins chấm ×60 steps ×7 channels
  ×18 grid ×4 bytes ×13 forecasts; frozen copy dùng tổng bytes của registry;
  epoch tensor estimate dùng 3×largest state-dict bytes×30 epochs×12 fits.
- **PROPOSED estimate:** gấp đôi tổng ba phần trên để dự trù output và ZIP,
  khoảng 5,57 GiB. Không phải disk peak đã đo hoặc hard upper bound;
  chưa gồm headers, optimizer scalar metadata, CSV/PNG/source/logs, ZIP overhead,
  stale outputs và nhiều archive của các retry. `pipeline.storage_estimate`
  tái tính từ registry/config; kết quả lưu trong `resource_budget.json`.
- **Policy v3:** minimum 4 GiB available RAM và **10 GiB free disk sau setup**,
  thay 14 GiB. Config lưu version/lý do; preflight in số đo thật và lưu
  policy/estimate trong provenance của result. Không cam kết mọi run hoàn thành;
  không áp estimate fresh-run cho nhiều checkpoint cũ tích tụ.
- Notebook tắt cache tải mới của pip, tự chạy verify → thí nghiệm → export.
  Không đổi pinned packages, trials, seeds, epochs, L/H, split, cohort hoặc selection.
  Source/config mới được hash trong v3; không sửa run đã khởi tạo từ v1/v2.

## File sử dụng

- Notebook: `kaggle/weather_ai/phase3/weather_ai_phase3.ipynb`.
- ZIP: `.runtime/weather_ai_kaggle/phase3_upload_v3_20261122/weather_ai_phase3_input.zip`.
- Report: `reports/weather_ai/phase3_preparation/phase3_kaggle_v1_20261122_handoff_v3/`.
- Input/report v1 và v2 đã khóa được giữ nguyên để đối chiếu.

**GO** Kaggle run khi input/software checks và actual preflight PASS.
**NOT_AVAILABLE:** peak disk thực và khả năng khái quát sang session/hardware khác.
Kết quả Phase3 đã có ở reports/weather_ai/phase3 và phase3_reviews.
**NO-GO:** tuyên bố operational skill,
thay MOS V14/RAG hoặc gọi Phase 3 hoàn tất chỉ từ software tests.

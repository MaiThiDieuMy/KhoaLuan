# Đề cương phương pháp, thực nghiệm và thảo luận

Nội dung chính tổ chức theo câu hỏi khoa học, thay vì liệt kê tên phase hoặc version nội bộ. Exact experiment IDs, source CSV, hashes và checkpoint binding đặt trong phụ lục provenance và chú thích nguồn. Mọi quantitative result phải dùng số đã lưu.

## Chương Phương pháp

Trình bày vùng nghiên cứu, lưới 18 điểm và ánh xạ historical states sang future states. Giải thích reanalysis, valid time, interval, units và gaps trước khi mô tả windows. Nêu temporal cohort, purge bằng label endpoints và train-only normalization. Tiếp theo trình bày persistence, daily persistence và climatology, rồi lag LightGBM, causal TCN, OOF residual correction và các nhiệm vụ occurrence/amount/quantile/full CDF. Định nghĩa metric và paired calendar blocks cùng giới hạn nominal CI. Tài liệu nền là methods report, metric dictionary, model hyperparameters và research-question matrix.

## Chương Thực nghiệm

Mở đầu bằng coverage, QC và window counts. Trình bày point metrics theo target và lead group, short-lead comparison với daily persistence, sau đó history/feature/seed ablations và cost đúng phạm vi đo. Đưa RAW 00Z matched benchmark, native/processed control và coverage sensitivity thành một phần riêng. Trình bày OOF correction trước final transfer, giữ M0 và projection controls cùng các non-improvements. Với mưa, tách amount errors khỏi event detection, rồi mới trình bày Brier/reliability/discrimination, quantile coverage và full-CDF CRPS. Statistical comparisons phải giữ cùng cohort/fold và nominal CI. Chọn hình gốc từ figure/table index, giữ caption, source CSV và layout caveats.

## Chương Thảo luận

Phân tích tradeoffs MAE/RMSE/extremes, calibration/policy và prefix-to-final shift. Nêu rõ no-alert/all-alert cases, missing metrics, fallback events và failed engineering attempts. Trình bày pi/mu/trace/tail diagnostics như bằng chứng mô tả và giả thuyết, không phải causal proof. Tách data readiness upper-air/Aurora khỏi skill và operational readiness. Thảo luận ERA5 final, independent station reference, prospective confirmation và khác biệt giữa tự host với tự cung cấp initial state. Agricultural implications cần independent decision/citation gold; không suy hiệu quả canh tác từ technical fixtures hoặc tự đặt ngưỡng nông học.

## Phụ lục bằng chứng và công việc tiếp theo

Đặt exact experiment IDs, roles/cohort hashes, source-row references, seeds, environment, configuration, weights binding và manifest ở phụ lục. Kèm exposure registry, failures, unavailable metrics, statistical evidence và complete roadmap. Không coi binary payload chưa tái kiểm là đã có independent full replay. Phân biệt existing tool-display QA với full print-size certification. Kết luận cho phép báo cáo nghiên cứu retrospective, đồng thời giữ các gate chưa đạt cho cảnh báo mưa lớn, vận hành và 15-day skill. Các experiment mới là lựa chọn cần protocol, budget và approval riêng, không phải điều kiện để làm đẹp kết quả khóa luận.

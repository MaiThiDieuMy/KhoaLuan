# Phương pháp nghiên cứu và tổng hợp bằng chứng

Ngày báo cáo: 23/11/2026, Asia/Saigon. **VERIFIED:** phạm vi hiện tại là đọc, đối chiếu và tổng hợp các kết quả đã lưu. Không có huấn luyện, refit, retune, full evaluation, bootstrap hoặc render hình khoa học mới. Những kết quả dự báo được diễn giải là **EXPERIMENTAL**, giới hạn trong thí nghiệm retrospective. Trạng thái **PROPOSED** biểu thị công việc chưa chạy; **NOT_AVAILABLE** biểu thị bằng chứng chưa có hoặc không áp dụng, kèm lý do.

## Thiết kế thực nghiệm

Bài toán ánh xạ lịch sử trạng thái khí quyển sang trạng thái khí tượng tương lai tại 18 điểm lưới của khu vực Bình Định cũ. Khoảng cách thời gian là sáu giờ. Bốn biến tức thời gồm nhiệt độ 2 m, điểm sương 2 m và hai thành phần gió 10 m. Lượng mưa, bức xạ mặt trời thuần và bức xạ nhiệt thuần đại diện cho khoảng `(valid_time−6h, valid_time]`. Input của mô hình độc lập không chứa TIGGE future forecast, MOS hoặc các cột Gold mang thông tin dự báo tương lai.

Nguồn canonical có 18.379 slots, trong đó 13.247 trạng thái đầy đủ và 5.132 slots không đầy đủ. Archive có những đoạn hoàn chỉnh thuộc năm 2014 và chuỗi từ năm 2018 đến năm 2026; không có chuỗi hoàn chỉnh 2015–2017. Windows chỉ được tạo khi đủ history và future targets liên tục, đúng QC. Đại lượng tích lũy sáu giờ chỉ hợp lệ khi có đủ sáu hourly intervals đã xác minh. Không cộng thiếu giờ, fill missing bằng zero hoặc nối qua gap.

Nhiệt độ có đơn vị K, gió có đơn vị m/s, mưa có đơn vị mm/6h và hai đại lượng bức xạ có đơn vị J/m²/6h. STR là đại lượng có dấu. Đổi nhiệt độ từ K sang độ C không thay trị số sai số. Hai thành phần gió không phải metric trực tiếp của tốc độ hoặc hướng gió. Initial state và reference đều dựa trên ERA5 final trong thí nghiệm retrospective; valid time không chứng minh trạng thái đã sẵn có tại thời điểm chạy thực tế.

## Baseline và cấu hình mô hình

Persistence giữ trạng thái cuối, daily persistence lặp lại các khoảng gần nhất tương ứng với pha UTC ngày trước. Climatology chỉ fit trên training prefix của thí nghiệm tương ứng. LightGBM dùng lag, thống kê trailing và calendar đã biết tại origin. Causal TCN được chọn bằng validation trong tập cấu hình đã khóa. Trung bình ba optimization seeds là một point forecast; không được xem như ensemble bất định khí quyển.

Nghiên cứu residual correction luôn giữ M0 làm đối chứng, cùng các phương án mean/median offset, conditional shrinkage, learned residual và physical projection. OOF replicas và frozen final models có checkpoint, training prefix và scaler riêng. Việc adapter chạy được không tự chứng minh correction transfer thành công về mặt thống kê. Cấu hình thực dùng, objective, history, feature order, seed, rounds và checkpoint binding được dẫn trong `model_hyperparameters.csv` và `configuration_and_lineage_index.csv`. Tham số không được log vẫn giữ NOT_AVAILABLE.

Đối với mưa, các nhiệm vụ exceedance probability, P(Y>0), conditional positive mean, unconditional quantiles và full CDF có hợp đồng khác nhau. Các ngưỡng 0,1/1/5/10 mm/6h là ngưỡng kiểm chứng dự báo, không phải tham số quyết định tưới. Full CDF zero-inflated exponential giữ atom `1−pi` tại zero và positive conditional mean `mu`. Bốn exceedance probabilities hoặc ba quantiles không đủ để tính CRPS của một phân phối đầy đủ. Empirical P0 chỉ là đối chứng full CDF khi giữ toàn support và counts.

Calibration fit, calibration selection và policy selection sử dụng các role riêng. Primary selection giữ PAVA bốn ngưỡng và lựa chọn calibration cho P(Y>0) riêng theo protocol đã khóa. Joint-PAVA năm xác suất là diagnostic bổ sung đã được người dùng chấp thuận; nó không thay primary winner hoặc sửa kết quả đã công bố.

## Temporal roles, leakage và exposure

Cohort final L28/H60 gồm 9.274 train origins trước năm 2024, 1.404 validation origins từ 16/01/2024 và 2.124 historical test origins từ 16/01/2025 đến 30/06/2026. Nhãn kéo dài tối đa 360 giờ sau origin. Purge phải kiểm bằng label endpoint thực, không chỉ theo tên năm hoặc fold. Toàn grid và lead của cùng origin nằm trong cùng role. History đã quan trắc có thể overlap nếu được khai báo; nhãn tương lai giữa các role phải tuân thủ điều kiện disjoint. Không random split các rows. Scaler và climatology chỉ fit train.

Chronological OOF dùng expanding-prefix replicas cho outer years 2020–2023. Correction fit trên OOF 2020–2021, chọn bằng 2022 và audit trên 2023 sau lock. Nghiên cứu xác suất có các role base fit, base tune, calibration fit, calibration selection và policy selection trước outer year. Training prefix của point OOF khác probability models, nên cùng outer cohort chưa đủ cho kết luận nhân quả về kiến trúc. Family priors, base errors năm 2023, validation năm 2024 và historical test 2025–2026 đã được xem trong quá trình nghiên cứu. Các thời kỳ này không trở thành blind holdout mới khi đổi tên split.

Benchmark RAW chỉ dùng origins 00Z có support thực sự và đúng interval, reference, target, grid. Primary intersection, pairwise support và complete-origin sensitivity là những cohort riêng. Không xếp hạng AI bốn cycles/ngày với RAW một cycle/ngày bằng điểm gộp. MOS V14 thiếu generation receipt nên comparison là NOT_AVAILABLE; weight identity không thay lineage của dự báo.

## Metric và so sánh thống kê

Quy ước `e = forecast − reference`. MAE, RMSE, Bias và CRPS cùng đơn vị target; Bias dương là dự báo cao hơn reference. Brier và skill không có đơn vị. Skill bằng `1 − loss_model/loss_named_baseline`; mẫu số zero trả unavailable. POD, FAR, CSI và ETS giữ đủ contingency. FAR undefined khi không có cảnh báo, không được đổi thành zero. Brier đánh giá xác suất, AUC/AP đánh giá phân biệt và contingency đánh giá decision policy; chúng không thay thế nhau. Quantile coverage giữ cả strict và weak do atom tại zero. Công thức và quy ước nằm trong `metric_dictionary.csv`, cùng dictionaries gốc của từng thí nghiệm.

Các CI đã lưu dùng paired calendar-origin blocks 30/60 ngày và giữ toàn grid/lead của origin trong block. Consolidation không tính lại bootstrap. Chỉ đối chiếu interval khi cùng experiment, model, baseline, role, fold, metric, event và lead group. CI là nominal/unadjusted, với nhiều phép so sánh và các cells phụ thuộc. Không suy p-value xác nhận từ dấu CI; interval chứa zero không chứng minh hai phương án bằng nhau. Grid/lead/origin cases không phải các mẫu độc lập. Không lấy trung bình MAE khác đơn vị hoặc cộng các strata overlap. Month có thể theo origin hoặc valid time tùy source và được giữ nguyên; DJF/MAM/JJA/SON không tự đại diện mùa khí hậu địa phương.

## Tổng hợp và tái lập

Mỗi record được hợp nhất giữ source CSV, SHA256, ordinal dòng dữ liệu, các trường gốc và namespace của experiment/role/fold/cohort. Các cấu hình phức tạp giữ JSON trong bảng lineage. `cohort_scope_id` phục vụ truy vết, không phải hash case mới. Nếu source row không có cohort hash, báo `SOURCE_CONTRACT_REFERENCE_ONLY` và dẫn manifest/registry. Không suy hash từ model name hoặc N. Missing numeric giữ blank, trạng thái và lý do, khác giá trị zero thực.

Các CSV được chọn trong accepted manifests được parse toàn bộ; source reading index nêu rõ bảng nào chỉ được stream để kiểm schema/count và bảng nào được dùng diễn giải. Để tránh nhân bản archive, các bảng chính ưu tiên registered primary streams và group summaries theo chính sách trong `export_scope.csv`; toàn bộ lead/month/grid/season strata và candidate rows khác vẫn giữ nguyên ở source CSV đã khóa. Việc chọn records không phụ thuộc điểm lỗi. Các payload dự báo, weights và bootstrap NPZ lớn không được full revalidate hoặc thực thi lại. Biên bản nghiệm thu cũ được dẫn đúng phạm vi, không gọi là independent replay mới. Mọi file thực sự dùng được đối chiếu hash khi manifest có binding; mutable context được snapshot riêng. Source/config/test snapshots, environment, validation log và reproducibility manifest khóa lần tổng hợp này.

Scientific failed trials, support fallback, engineering failure, non-improvement và lịch sử attempts không được log là các loại riêng. Không có marker không chứng minh zero failures. Trạng thái PREPARED trong config lịch sử được giữ nguyên khi completion/import receipt về sau đã chốt run. Không sửa lịch sử để tạo tính nhất quán giả. Figure index dẫn original PNG, source table, caption, renderer và QA cũ; không tạo PNG hoặc learning curves mới và chưa chứng nhận mọi hình ở print size.

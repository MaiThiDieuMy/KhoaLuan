# Cơ sở phương pháp và độ đo Weather MOS candidate

Tài liệu này phân biệt rõ phương pháp có nguồn khoa học, quyết định kỹ thuật của
đề tài và những điều kết quả **không** chứng minh. Mọi bảng/hình test chỉ được
dùng cho báo cáo khoa học khi `training_profile=full`; smoke chỉ kiểm tra dây
chuyền và pilot chỉ chọn cấu hình trên validation.

## Cơ sở khoa học

| Thành phần | Cơ sở | Cách áp dụng trong đề tài |
|---|---|---|
| Model Output Statistics | Glahn & Lowry (1972), *The Use of Model Output Statistics in Objective Weather Forecasting*, DOI [10.1175/1520-0450(1972)011<1203:TUOMOS>2.0.CO;2](https://doi.org/10.1175/1520-0450(1972)011%3C1203:TUOMOS%3E2.0.CO;2) | Học quan hệ thống kê giữa predictors dự báo TIGGE và correction `ERA5 - RAW`; không coi MOS là mô hình vật lý mới. |
| Gradient boosting | Friedman (2001), *Greedy Function Approximation: A Gradient Boosting Machine*, DOI [10.1214/aos/1013203451](https://doi.org/10.1214/aos/1013203451) | Dùng histogram gradient boosting để xử lý tập lớn và quan hệ phi tuyến. Việc chọn HGB thay vì một họ model khác là quyết định kỹ thuật, không phải kết luận HGB luôn tối ưu cho khí tượng. |
| Calibration xác suất | Niculescu-Mizil & Caruana (2005), *Predicting Good Probabilities with Supervised Learning*, DOI [10.1145/1102351.1102430](https://doi.org/10.1145/1102351.1102430) | Isotonic calibration chỉ fit trên validation block riêng; không fit hoặc chọn bằng test. Tác giả cũng cảnh báo isotonic dễ overfit khi ít dữ liệu. |
| Brier score | Brier (1950), *Verification of Forecasts Expressed in Terms of Probability*, DOI [10.1175/1520-0493(1950)078<0001:VOFEIT>2.0.CO;2](https://doi.org/10.1175/1520-0493(1950)078%3C0001:VOFEIT%3E2.0.CO;2) | Đánh giá xác suất occurrence mưa; reliability diagram đi kèm để không chỉ nhìn một scalar score. |
| Xác suất vượt nhiều ngưỡng | Wilks (2009), *Extending Logistic Regression to Provide Full-Probability-Distribution MOS Forecasts*, DOI [10.1002/met.134](https://doi.org/10.1002/met.134) | V11/V12 dự báo riêng xác suất vượt 0,1/1/5/10 mm rồi chiếu đơn điệu để không có xác suất ngưỡng lớn vượt xác suất ngưỡng nhỏ. Đây là multi-head HGB có coherence projection, không phải implementation extended-logistic-regression của bài báo. |
| Shared-threshold occurrence | Messner et al. (2014), *Heteroscedastic Extended Logistic Regression for Postprocessing of Ensemble Guidance*, DOI [10.1175/MWR-D-13-00271.1](https://doi.org/10.1175/MWR-D-13-00271.1) | V13 thêm một regularized logistic equation dùng chung hệ số khí tượng cho bốn ngưỡng và `log1p(threshold)` làm feature. Dự án không có ensemble spread đầy đủ nên không tuyên bố triển khai toàn bộ heteroscedastic ensemble model của bài báo. |
| Sự kiện mất cân bằng | Saito & Rehmsmeier (2015), *The Precision-Recall Plot Is More Informative than the ROC Plot When Evaluating Binary Classifiers on Imbalanced Datasets*, DOI [10.1371/journal.pone.0118432](https://doi.org/10.1371/journal.pone.0118432) | Pilot chọn từng event head bằng objective khóa trước gồm Brier skill và average precision; không dùng accuracy vốn có thể che khuất bỏ sót mưa 5/10 mm. |
| Proper scoring rules | Gneiting & Raftery (2007), *Strictly Proper Scoring Rules, Prediction, and Estimation*, DOI [10.1198/016214506000001437](https://doi.org/10.1198/016214506000001437) | Brier được dùng cho xác suất; threshold event metrics được báo riêng và không thay thế chất lượng calibration. |
| Forecast verification | [ECMWF Forecast User Guide — Statistical Concepts](https://confluence.ecmwf.int/spaces/FUG/pages/673551834/Section%2B12.A%2BStatistical%2BConcepts%2B-%2BDeterministic%2BData) | Báo accuracy (MAE/RMSE/Bias), skill so với RAW và existing MOS, đồng thời phân tích lead/month. Không gọi một model tốt hơn chỉ từ một metric tổng hợp. |
| Event verification | Hamill (1999), *Hypothesis Tests for Evaluating Numerical Precipitation Forecasts*, DOI [10.1175/1520-0434(1999)014<0155:HTFENP>2.0.CO;2](https://doi.org/10.1175/1520-0434(1999)014%3C0155:HTFENP%3E2.0.CO;2) | POD/FAR/CSI/ETS và counts được báo cùng nhau; không coi các grid points tương quan là các mẫu độc lập. |
| Bootstrap so sánh forecast | Gilleland (2020), *Bootstrap Methods for Statistical Inference. Part I*, DOI [10.1175/JTECH-D-20-0069.1](https://doi.org/10.1175/JTECH-D-20-0069.1) | Resample theo forecast issue để giữ cùng các grid/lead phụ thuộc trong một issue. Đây là issue-cluster percentile bootstrap; nó vẫn không loại hết serial dependence giữa các issue gần nhau, nên khoảng tin cậy phải được diễn giải thận trọng. |
| Tổng quan post-processing | Vannitsem et al. (2021), *Statistical Postprocessing for Weather Forecasts: Review, Challenges, and Avenues in a Big Data World*, DOI [10.1175/BAMS-D-19-0308.1](https://doi.org/10.1175/BAMS-D-19-0308.1) | Giữ split thời gian, đánh giá theo lead/mùa, kiểm tra thay đổi miền TIGGE → Open Data và không xem một correction độc lập theo biến là đủ cho tính nhất quán đa biến. |
| Mưa hai thành phần | Berrocal, Raftery & Gneiting (2008), *Probabilistic Quantitative Precipitation Field Forecasting Using a Two-Stage Spatial Model*, DOI [10.1214/08-AOAS203](https://doi.org/10.1214/08-AOAS203) | Duy trì mô hình occurrence + conditional amount để biểu diễn khối lượng xác suất tại 0 và phân phối amount lệch phải. Candidate hiện tại là deterministic ML hurdle approximation, không phải mô hình không gian Gamma đầy đủ của bài báo. |
| Phân phối mưa theo lớp có thứ tự | Vigaud et al. (2021), *Probabilistic Precipitation Forecasts Using Deep Neural Networks*, DOI [10.1175/MWR-D-20-0096.1](https://doi.org/10.1175/MWR-D-20-0096.1) | V18 chia nhãn thành năm khoảng cố định `<0,1`, `0,1–1`, `1–5`, `5–10`, `>=10 mm/6h` và học một vector xác suất chung. Dự án dùng HGB/LightGBM tabular chứ không sao chép kiến trúc deep network hay kết quả subseasonal của bài báo. Xác suất exceedance là tổng các lớp phía trên nên nested chính xác. |
| Class-balanced challenger | Cui et al. (2019), *Class-Balanced Loss Based on Effective Number of Samples*, DOI [10.1109/CVPR.2019.00949](https://doi.org/10.1109/CVPR.2019.00949) | V18 so sánh uniform với effective-number sample weights trên train. Đây chỉ là challenger cho lớp 5/10 mm hiếm; Brier-skill validation có quyền loại nó nếu calibration xấu đi. |
| Threshold-weighted proper score | Gneiting & Ranjan (2011), *Comparing Density Forecasts Using Threshold- and Quantile-Weighted Scoring Rules*, DOI [10.1198/jbes.2010.08110](https://doi.org/10.1198/jbes.2010.08110) | V18 dùng trọng số ngưỡng cố định từ trước và Brier skill làm tiêu chí chính khi chọn occurrence family. Không tối ưu trực tiếp protected-test CSI/ETS và không dùng outcome-dependent weight. |
| EMOS cho mưa 6 giờ | Scheuerer (2014), *Probabilistic Quantitative Precipitation Forecasting Using Ensemble Model Output Statistics*, DOI [10.1002/qj.2183](https://doi.org/10.1002/qj.2183) | Củng cố yêu cầu xử lý zero censoring, đuôi lệch và đánh giá phân phối. Đề tài không có ensemble members đầy đủ nên không tuyên bố triển khai censored-GEV EMOS; thay vào đó pilot so sánh log, quantile và Poisson loss cho conditional amount. |
| Gamma cho lượng mưa | Baran & Nemoda (2016), *Censored and Shifted Gamma Distribution Based EMOS Model for Probabilistic Quantitative Precipitation Forecasting*, DOI [10.1002/env.2391](https://doi.org/10.1002/env.2391) | V13 chỉ thêm Gamma GLM log-link cho `amount | wet` làm challenger của HGB trong hurdle pipeline. Đây không phải ensemble EMOS/censored-shifted Gamma đầy đủ và chỉ được dùng nếu validation chọn. |
| So sánh ML post-processor mưa | Zhang & Ye (2021), *Machine Learning for Precipitation Forecasts Postprocessing: Multimodel Comparison and Experimental Investigation*, DOI [10.1175/JHM-D-21-0096.1](https://doi.org/10.1175/JHM-D-21-0096.1) | Paper cho thấy bagging/boosting có thể hữu ích, predictor khí tượng bổ sung và lịch sử dài quan trọng, nhưng extreme vẫn khó vì mất cân bằng. V17 so sánh HGB với LightGBM trên chính validation của dự án; không mượn kết quả của lưu vực Trung Quốc làm kết quả Bình Định/Gia Lai. |
| Boosting vận hành cho biến liên tục | Hieta & Partio (2025), *Operational Machine Learning Post-Processing of Short-Range Temperature, Humidity, Wind Speed and Gust Forecasts*, DOI [10.1002/met.70074](https://doi.org/10.1002/met.70074); Tang et al. (2022), DOI [10.3390/s22010193](https://doi.org/10.3390/s22010193) | XGBoost/LightGBM và predictor đa biến là challenger có căn cứ cho temperature/wind/humidity. V17 thêm LightGBM L2/Huber theo từng target nhưng không chuyển mức giảm RMSE 24–29% hay kết quả trạm của paper sang cohort dự án. Coupled wind/RH/net-radiation gates vẫn bắt buộc. |
| Weighted distributional rain boosting | Iwase & Takenawa (2026), *Improvements to the post-processing of weather forecasts using machine learning and feature selection*, [arXiv:2604.19340](https://arxiv.org/abs/2604.19340), `UNVERIFIED_PREPRINT`; Wang, Tian & Carroll (2023), DOI [10.5194/gmd-16-535-2023](https://doi.org/10.5194/gmd-16-535-2023) | Preprint báo weighted Tweedie cải thiện event metrics tùy địa điểm, không đồng đều; Wang et al. cho thấy weighted precipitation loss hữu ích nhưng multitask complexity có thể làm extreme kém. V17 vì vậy chỉ thêm Gamma/Tweedie LightGBM trong positive-amount hurdle và giữ HGB/Poisson làm baseline, selection hoàn toàn trên validation. |
| Context không gian cho mưa | Li et al. (2022), *CNN-based Statistical Post-processing of Ensemble Precipitation Forecasts*, DOI [10.1016/j.jhydrol.2021.127301](https://doi.org/10.1016/j.jhydrol.2021.127301) | Kết quả được công bố hỗ trợ giả thuyết rằng spatial information và auxiliary atmospheric predictors hữu ích cho mưa lớn. V14 chỉ dùng các thống kê context gọn nhẹ với HGB, không tuyên bố là CNN hay chuyển kết quả của paper sang dự án. |
| Sub-grid/conditional precipitation | Hewson & Pillosu (2021), *A low-cost post-processing technique improves weather forecasts around the world*, DOI [10.1038/s43247-021-00185-9](https://doi.org/10.1038/s43247-021-00185-9) | ecPoint nhấn mạnh weather-dependent bias và sub-grid variability. Gold của đề tài chỉ đối chiếu ERA5 grid, không có rain-gauge point labels, nên không triển khai hoặc tuyên bố tương đương ecPoint; các predictor độ ẩm, mây, gió và raw rain chỉ là conditional diagnostics ở grid scale. |
| Hurdle mưa phân cấp | Scheuerer & Hamill (2015), *Statistical Postprocessing of Ensemble Precipitation Forecasts by Fitting Censored, Shifted Gamma Distributions*, DOI [10.1175/MWR-D-14-00169.1](https://doi.org/10.1175/MWR-D-14-00169.1); Baran & Nemoda (2016), DOI [10.1002/env.2391](https://doi.org/10.1002/env.2391) | Các công trình này hỗ trợ việc biểu diễn mưa như phân phối hỗn hợp có xác suất tại 0 và đuôi dương lệch. V15 chuyển nguyên lý đó thành chuỗi xác suất vượt ngưỡng có điều kiện; đây không phải bản triển khai CSG-EMOS vì dữ liệu chỉ có control forecast, không có ensemble spread đầy đủ. |
| Mất cân bằng nhãn | Lin et al. (2017), *Focal Loss for Dense Object Detection*, DOI [10.1109/ICCV.2017.324](https://doi.org/10.1109/ICCV.2017.324), [arXiv:1708.02002](https://arxiv.org/abs/1708.02002); Wang, Tian & Carroll (2023), DOI [10.5194/gmd-16-535-2023](https://doi.org/10.5194/gmd-16-535-2023) | V16 thử HGB hai lượt: pass đầu chỉ dùng train để ước lượng `p_t`, pass hai dùng `alpha*(1-p_t)^gamma` làm sample weight. Đây là focal-inspired hard-example reweighting, không phải exact focal gradient. Paper hỗ trợ giả thuyết weighted loss/covariates hữu ích cho mưa lệch và mất cân bằng; skill phải do validation/test dự án xác nhận. |
| Pretraining mưa | Finn (2023), *Self-Supervised Pre-Training for Precipitation Post-Processor*, [arXiv:2310.20187](https://arxiv.org/abs/2310.20187) | Preprint hỗ trợ hướng dùng atmospheric context và xử lý nhãn mưa mất cân bằng. V15 chưa dùng neural pretraining vì Gold chỉ có 18 grid cells và pipeline hiện tại cần candidate gọn, tái lập; nguồn này được ghi `UNVERIFIED_PREPRINT`, không dùng để tuyên bố skill. |

## Chia dữ liệu và chống leakage

- Split theo **forecast issue time**, không random theo hàng.
- Embargo 360 giờ giữa train/validation/test để valid time của forecast 15 ngày
  không chồng qua biên.
- Pilot chỉ đọc train/validation. Full chỉ fit candidate pilot đã chọn rồi mới
  mở protected test một lần.
- Validation được chia tiếp thành các block thời gian không chồng nhau cho chọn
  model, fit calibration và kiểm tra calibration.
- ERA5 label, `target_error` và các biến suy ra từ ERA5 không đi vào feature.
- V10--V13 dùng valid-hour, gió 10 m/850 hPa, dew-point depression, RH, net
  radiation, `log1p(tp/tcw)` và các indicator raw-rain cố định. Tất cả được suy
  ra từ NWP tại issue/valid time; không có neighborhood observation hoặc ERA5
  trong feature.

## Độ đo và công thức

Với sai số `e_i = forecast_i - ERA5_i`:

- `Bias = mean(e_i)`: dấu của sai lệch hệ thống.
- `MAE = mean(|e_i|)`: độ lớn sai số trung bình, ít nhạy với outlier hơn RMSE.
- `RMSE = sqrt(mean(e_i²))`: phạt mạnh sai số lớn.
- `RMSE skill = 1 - RMSE_candidate / RMSE_baseline`: dương là tốt hơn baseline.
- `Brier = mean((p_i - o_i)²)` cho occurrence mưa.
- `Brier skill = 1 - Brier_candidate / Brier_climatology`.
- `Average precision`: trung bình precision theo các mức recall của ranking xác
  suất; được báo riêng cho từng ngưỡng, không thay thế reliability.
- `POD = hits / (hits + misses)`.
- `FAR = false alarms / (hits + false alarms)`.
- `CSI = hits / (hits + misses + false alarms)`.
- `ETS` hiệu chỉnh số hit kỳ vọng ngẫu nhiên.

Mưa được báo tại bốn ngưỡng khí tượng khóa trước: 0,1; 1; 5; 10 mm/6 giờ.
Chúng không phải ngưỡng tưới hoặc ngưỡng gây hại cây trồng.

## Phần là quyết định kỹ thuật, không phải “paper chứng minh”

- Dải learning rate, số leaves, `min_samples_leaf`, L2 và số iteration là bounded
  search được khóa trước theo tài nguyên Kaggle. Pilot phải chọn bằng validation.
- Trọng số objective mưa và tail sample weights là giả thuyết kỹ thuật định
  trước. Chúng chỉ được giữ khi protected test và event metrics xác nhận.
- V11 chọn riêng classifier cho mỗi ngưỡng bằng `0,5×Brier skill +
  0,5×average precision` trên model-selection block. Sau isotonic calibration,
  V11 chọn decision threshold bằng `0,4×CSI + 0,4×ETS -
  0,2×|log(frequency bias)|`. Đây là objective kỹ thuật khóa trước để tránh lời
  giải gần như luôn dự báo mưa; không phải công thức do một paper quy định.
- V12 giữ nguyên probability heads nhưng không còn chọn decision threshold chỉ
  từ 01/10--15/11. Nó dùng các tháng validation 2024 ngoài block Jul--Sep đã
  dành cho isotonic calibration, sau đó chọn `RAW` hoặc
  `calibrated_head OR RAW`. Route chỉ hợp lệ nếu CSI và ETS không kém RAW ở cả
  bốn ngưỡng. Đây là safety/no-regression gate của dự án, không phải kết luận
  từ Wilks hay Hamill rằng phép hợp luôn cải thiện mọi cohort.
- V13 so sánh nguyên strategy `separate_hgb_heads` với hai mức L2 của
  `shared_threshold_logistic_sgd`; không trộn head thắng ở test. Shared model
  dùng mini-batch `partial_fit`, standardization chỉ từ train, L2 và averaged
  SGD. Nếu learned event route không qua CSI/ETS floor, candidate bị block;
  V13 không chọn RAW để làm kết quả learned model trông đạt gate.
- V14 thêm spatial-domain và adjacent-lead forecast context chỉ cho occurrence
  heads. Mọi giá trị đều có sẵn tại issue time; không có ERA5 label, future
  issue hay nội suy missing. Context được tính trước pilot cap. Sáu continuous
  branches và conditional amount giữ nguyên để quy kết thay đổi cho occurrence.
- V15 thêm strategy `conditional_exceedance_hgb`. Head đầu học trên toàn bộ train;
  mỗi head sau chỉ học trên risk set đạt ngưỡng cha theo ERA5 train label. Khi
  inference, mọi head chỉ dùng forecast predictors và xác suất không điều kiện là
  tích các xác suất có điều kiện. Trọng số chọn strategy theo ngưỡng
  0,15/0,20/0,30/0,35 được khóa trước khi mở test; đây là quyết định kỹ thuật cần
  được xác nhận, không phải hằng số do paper quy định.
- V16 thêm hai separate-HGB candidate focal-inspired. First pass và trọng số chỉ
  dùng train labels; validation 2024 chọn/reject candidate bằng Brier skill và
  average precision. Test 2025–2026 không tham gia tính trọng số, hyperparameter
  hay threshold. `focal_min_weight` giữ một phần tín hiệu easy cases; mọi trọng
  số được chuẩn hóa mean=1 trước second fit để scale loss ổn định.
- V17 thêm một model family thật sự khác: LightGBM leaf-wise regularized. Mỗi
  continuous target tự chọn HGB/LightGBM bằng validation RMSE. Occurrence so
  sánh LightGBM binary và two-pass hard-example reweighting. Positive amount
  so sánh thêm Gamma/Tweedie deviance có tail weights. Đây là hurdle
  `P(wet)` + `amount|wet`; không tuyên bố là CSGD-EMOS hay probabilistic
  ensemble đầy đủ vì Gold chỉ có control forecast.
- V18 là rain-only ablation. Sáu continuous candidate và positive amount được
  khóa theo lựa chọn V14. Occurrence so sánh các head cũ với một categorical
  distribution năm lớp dùng local native-grid context. Strategy được chọn bằng
  weighted Brier skill trên block selection 2024; average precision được báo
  như ranking diagnostic, còn CSI/ETS chỉ tham gia threshold/release diagnostics
  sau khi family đã khóa. Effective-number weighting là candidate có thể bị
  validation loại, không phải mặc định “cân bằng càng mạnh càng tốt”.
- Bốn xác suất exceedance được chiếu thành chuỗi không tăng; bốn quyết định nhị
  phân được đóng bao lồng nhau. Lượng mưa deterministic vẫn do hurdle amount
  branch sinh và tiếp tục chịu gate RMSE/MAE riêng, nên event head không thể che
  một amount forecast kém.
- Conditional amount pilot so sánh squared-error trên `log1p`, quantile-0,70
  trên `log1p`, Poisson HGB và Gamma/Tweedie LightGBM trên mm gốc. Full
  validation tiếp tục chọn giữa
  hard gate và hurdle mean `P(wet)×E(amount|wet)`, có/không blend 25% RAW, bằng
  objective khóa trước gồm RMSE, MAE và CSI ở 1/5/10 mm mỗi 6 giờ.
- Calibration liên biến V10 duyệt tối đa bốn tổ hợp identity/accepted cho từng
  cặp `10u/10v`, `2t/2d`, `ssr/str`. Chỉ tổ hợp không làm xấu cả hai component
  và đại lượng dẫn xuất trên calibration-check block mới hợp lệ; test không
  tham gia lựa chọn.
- Physical guards (`tp/ssr >= 0`, `2d <= 2t`, SSR bằng 0 khi toàn khoảng dưới
  đường chân trời) là ràng buộc tính hợp lệ vật lý; chúng không chứng minh model
  chính xác hơn.
- Gate yêu cầu RMSE và MAE cùng cải thiện là tiêu chí release bảo thủ của dự án,
  không phải định luật từ một paper.
- V12 chọn deterministic-rain amount blend riêng theo lead trên validation đa
  mùa, trong lưới weight khóa trước `{0; 0,25; 0,5; 0,75; 1}`. Một weight chỉ
  hợp lệ khi cả RMSE lẫn MAE không kém RAW ở lead đó; nếu không có correction
  nào hợp lệ thì weight `0` giữ RAW. Đây là guard chống regression theo lead,
  không phải bằng chứng rằng correction đã học tốt hơn. Test 2025--2026 không
  được dùng để chọn weight.

## Artifacts dùng trực tiếp cho báo cáo

Mỗi pilot tạo `pilot_validation_metrics.csv` và
`pilot_validation_selection.png`. Mỗi smoke/full tạo các CSV metrics cùng:

- `full_validation_diagnostics.png`;
- `all_target_rmse_skill.png`;
- `rmse_skill_by_lead_all_targets.png`;
- `rmse_skill_by_month_heatmap.png`;
- `derived_field_rmse_skill.png`;
- `paired_bootstrap_rmse_skill.png`;
- `rain_reliability.png` và `rain_csi_by_threshold.png`.
- `rain_event_csi_by_lead.png`; CSV event theo lead/tháng và issue-cluster
  bootstrap chênh lệch CSI/ETS tại đủ bốn ngưỡng.
- `validation_event_route_selection.csv` và
  `validation_rain_amount_lead_blend.csv`, lưu đầy đủ candidate, metric và lý do
  chọn event route/amount weight bằng validation trước khi mở test.

Mọi hình phải đi cùng CSV nguồn, số mẫu, split, model version và
`candidate_spec.json`. Không dùng smoke/pilot figure làm kết quả thực nghiệm
cuối và không tuyên bố lợi ích vận hành chỉ từ TIGGE--ERA5 historical holdout.

## Giới hạn nghiệm thu sau V13

Holdout 2025-01-16..2026-06-30 đã được mở cho V9/V10/V11. V12 được thiết kế sau
khi thấy các phiên bản trước còn thiếu ổn định ở decision heads, nên cùng cohort này
chỉ còn là development benchmark, không phải bằng chứng độc lập cho V13. Một release mới
phải có prospective Open Data--ERA5/ERA5T cohort hoặc future holdout chưa dùng
để thiết kế. Không được đổi tên cùng test thành “độc lập” chỉ vì train lại model.

Các guard event/amount của V13 dùng lại những tháng validation ngoài block
calibration để có đại diện nhiều mùa. Chúng không đọc test, nhưng đây vẫn là
sequential reuse của validation vì một phần các tháng đó đã tham gia chọn model.
Do đó kết quả validation chỉ dùng để chọn candidate; không được diễn giải thành
ước lượng skill độc lập hoặc thay cho prospective verification.

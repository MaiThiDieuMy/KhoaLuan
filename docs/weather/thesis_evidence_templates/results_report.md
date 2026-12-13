# Kết quả thực nghiệm và thảo luận

Ngày báo cáo: 23/11/2026, Asia/Saigon. **VERIFIED:** đây là tổng hợp saved evidence, không có forecasting experiment mới. Các kết quả dự báo là **EXPERIMENTAL**, dùng ERA5 final và các thời kỳ retrospective đã khai báo exposure. Exact experiment IDs, source filters, hashes và row ordinals nằm trong các bảng phụ lục. Không xếp hạng qua các cohort khác nhau.

## Dự báo từ lịch sử trạng thái surface

Lagged LightGBM và causal TCN tạo được chuỗi đến 360 giờ trên những windows hợp lệ. Khả năng xuất 60 bước chưa chứng minh có skill 15 ngày. Lợi ích thay đổi theo biến và hạn; nhiều short-lead targets vẫn thua daily persistence. TCN có lower MAE so LightGBM trong 21/28 target×lead-group cells trên final cohort. Chỉ 10/28 cells có nominal CI thuận lợi ở cả 30/60-day blocks và 5/28 bất lợi. Các counts này mô tả những cells tương quan, chưa điều chỉnh multiple comparisons. SSR của TCN kém LightGBM ở cả bốn nhóm hạn. Các ablation history/features không cho thấy thêm lịch sử luôn tốt hơn. Compute và training samples không hoàn toàn matched, nên chưa tách được tác động riêng của kiến trúc.

Trong nhóm 6–24h, lượng mưa LightGBM có MAE @B2_MAE@, RMSE @B2_RMSE@ và Bias @B2_BIAS@ mm/6h. TCN tương ứng @TCN_MAE@, @TCN_RMSE@ và @TCN_BIAS@ mm/6h. MAE thấp hơn đi cùng RMSE lớn hơn và thiếu lượng nhiều hơn. Kết quả phù hợp giả thuyết point loss co biên độ, nhưng không chứng minh nguyên nhân duy nhất. Max rainfall của TCN final dưới 5 mm/6h trên test, nên không có cảnh báo ≥5/≥10. Amount MAE không đủ để đánh giá detector mưa lớn.

## So với dự báo khí tượng số

Trên benchmark 00Z có RAW support, LightGBM và TCN có lower MAE so RAW trong 7/28 và 9/28 cells. Nhiệt độ 2 m thuận lợi ở cả bốn nhóm hạn. RAW có bias nền so ERA5, vì vậy lợi ích có thể chứa thành phần hiệu chỉnh reference bias. Kết quả chưa chứng minh AI học dynamics tốt hơn NWP hoặc tốt hơn khi kiểm chứng trên trạm độc lập. Các biến điểm sương, gió, bức xạ và mưa hạn ngắn nhìn chung chưa hơn RAW; SSR của cả hai AI kém RAW ở cả bốn nhóm.

Ở ngưỡng 10 mm/6h, short cohort RAW có 554 hits, 460 misses và 547 false alarms, CSI khoảng 0,355. B2/TCN không có hit trong 1.014 positive cases của cohort này. Không trộn con số đó với 4.069 positive cases của AI bốn cycles trên final test. Hai origins 00Z thiếu RAW và sensitivity trên 37 complete origins được giữ riêng; complete subset không đại diện không thiên lệch cho toàn matched support. Native và processed RAW giữ thành hai arms. Processing flags, material changes và float rounding không đồng nghĩa. Comparison với production MOS V14 là **NOT_AVAILABLE** do thiếu prediction-generation receipt.

## Hiệu chỉnh sai số và chuyển sang mô hình final

OOF prefix-safe cho phép fit correction bằng forecasts không được fit trên outer labels tương ứng. Family priors vẫn chịu ảnh hưởng các nghiên cứu đã xem. Learned L1 residual và projection giảm MAE ở một số biến nhưng không cải thiện đồng thời RMSE và khả năng nhận diện mưa lớn. Trên final-transfer historical role, C1 có lower MAE 17/28 cells ở B2 và 12/28 ở TCN, trong khi lower RMSE chỉ 7/28 và 5/28. Không có primary target×group cell nào ở cả hai evaluation roles có RMSE CI thuận lợi ở cả hai block lengths. Các tiny temperature gains không đủ cơ sở áp correction cho mọi biến.

Short B2 rainfall MAE giảm 1,351084→1,177847 mm/6h, nhưng RMSE tăng 3,784617→3,851798 và Bias từ −0,118228 thành −0,647968. TCN rainfall có cùng tradeoff. Compatibility và reload đạt không bảo đảm transfer thành công thống kê. Năm khí tượng, training prefix và model distribution thay đổi đồng thời; feature-shift diagnostics chỉ mô tả. Projection loại SSR âm là property hỗ trợ vật lý, chưa chứng minh học dynamics mới. Projection điểm sương dựa trên nhiệt độ dự báo không bảo đảm giảm dewpoint error từng case. C0 và support-only controls được giữ, không chọn lại winner từ historical cells thuận lợi.

## Xác suất, quantiles và full CDF của mưa

Selected threshold probabilities có lower Brier so P0 trong @BRIER_LOWER@/@BRIER_CELLS@ fold×threshold×lead-group cells. Nominal CI thuận lợi ở cả hai block lengths chỉ 5/64, bất lợi 20/64. Full CDF zero-inflated exponential có higher CRPS trong @CRPS_HIGHER@/@CRPS_CELLS@ cells; 15/16 có nominal CI bất lợi ở cả hai block lengths. Một CDF đúng toán học và coherent chưa đồng nghĩa mô tả phân phối mưa tốt. Conditional mean P3 thua frozen TCN về MAE/RMSE trong 16/16 groups, nhưng training prefix khác nhau giới hạn kết luận về kiến trúc.

Raw, Platt, isotonic, PAVA và policy arms cho thấy calibration không cải thiện mọi event. Support fallbacks và constant scores được ghi từ execution thật. Label counts đủ chưa bảo đảm đủ unique scores hoặc learnability. Fixed cutoff 0,5 có thể không cảnh báo; selected short ≥10 policy năm 2023 lại cảnh báo toàn bộ 100.800 cases, với 99.136 false alarms. POD 100% trong ô này không chứng minh cảnh báo hữu ích. Joint-five projection giữ vai trò diagnostic và không thay selection đã khóa. Strict/weak quantile coverage phải xét zero atom; ba quantiles không cung cấp full-distribution CRPS. Nghiên cứu rainfall probabilities chưa hoàn tất probabilistic forecasting cho cả bảy targets.

## Error analysis và giới hạn nhân quả

Episode sensitivity loại origin/lead duplication trước khi áp dụng chín temporal/spatial rules. Với ≥10 mm/6h trên short outer physical support, components ranges của các năm 2020–2023 lần lượt là 36–81, 33–59, 35–109 và 37–89. Đây là connected-component proxies, không phải independent storm catalogue hoặc confidence intervals. Rare-event support nhỏ và thay đổi theo role/mùa giải thích được các engineering fallbacks; chưa chứng minh thay chronology sẽ cải thiện skill.

Bounded pi/mu, trace và tail diagnostics gợi ý những hạn chế của phân phối đã chọn. Chúng chưa tách riêng lỗi pi, mu, weather year, training-prefix shift và CDF family. Full intensity-bin CRPS/Brier/pinball chưa được xuất, nên attribution đầy đủ là **NOT_AVAILABLE**. Không thể khẳng định một mixture hoặc distribution mới sẽ thắng empirical P0 chỉ từ tính đúng toán học.

Upper-air và spatial context chưa có controlled experiment tương ứng. Không quy thiếu 850/500 là nguyên nhân đã chứng minh của lỗi mưa. Pilot vẫn **PAUSED_WAITING_FOR_CDS**, không được poll/resume. Aurora chuẩn cần global fields/static, có yêu cầu soil static xung đột scope không soil, và chưa có GPU peak/runtime đo cho contract thực tế. Dữ liệu regional ở hai tầng không tự đáp ứng interface của checkpoint.

## External validity và quyết định nông nghiệp

ERA5 final initialization có lợi thế reanalysis, chưa có actual available_at và không phải current operational input. Reference không phải station truth. Self-host model không tự cung cấp analysis, history và prior accumulated fluxes; ERA5T phù hợp delayed reference hơn current initialization. Thiếu prospective holdout, independent station verification và MOS V14 generation lineage ngăn các tuyên bố operational hoặc blanket 15-day skill. Non-improvements theo tháng/grid vẫn được giữ; calendar seasons không tự là mùa khí hậu địa phương.

Weather + RAG + Farm Context là kiến trúc nghiên cứu chung. Forecast MAE không tự chứng minh hiệu quả tưới hoặc chăm sóc cây. Frozen RAG validation ghi chưa có independent human gold; technical validator fixtures không thay nhãn nông học. Cần expected action, citation và faithfulness được chấm độc lập, evidence eligibility, cùng context/time/unit và kiểm thử failure/fallback. Các cost-loss scenarios giả định không phải utility thực tế của nông hộ. Không tạo ngưỡng nông học, nhãn chuyên gia hoặc soil inputs. Lượt tổng hợp này không truy vấn annotation database hiện tại và không sửa RAG.

## Kết luận và mức bằng chứng cần bổ sung

**GO thesis reporting:** dữ liệu, baselines, TCN, correction và rainfall probabilities đã có bằng chứng retrospective đủ để trình bày phương pháp, ablation, kết quả hỗn hợp và negative results. Không cần tạo model mới để có chương thực nghiệm. Phần còn lại tối thiểu cho phạm vi này là chọn bảng/hình đúng cohort, kiểm typography ở print size và trình bày đầy đủ limitations/failures.

**PROPOSED:** ưu tiên chronological support/calibration và matched-prefix controls trước nghiên cứu tail hoặc candidate CDF mới. **NO-GO Phase6D hiện tại**, không tạo handoff thực thi. Multi-level training pending data, Aurora conditional NO-GO, seven-target probabilistic forecasting chưa hoàn tất và full benchmark/operations còn planned.

Nếu luận văn muốn tuyên bố thắng production MOS, cần generation receipt và common cohort hợp lệ. Nếu muốn giải thích nguyên nhân tail, cần score attribution và controlled ablation theo protocol riêng. Nếu muốn tuyên bố lợi ích nông nghiệp hoặc vận hành, cần independent human/prospective/available_at evidence. Các yêu cầu này gắn với claim cụ thể, không ngầm cho phép thí nghiệm. Hoàn tất tổng hợp không hoàn tất mọi nhánh nghiên cứu.

Phụ lục truy vết: `research_question_matrix.csv` và `research_question_evidence.csv` gắn câu hỏi với source filter và numerical rows; `headline_numerical_evidence.csv` lưu các cell dùng kiểm counts trong nội dung. `statistical_evidence.csv` giữ original CI; limitations và missing-evidence tables giữ các giới hạn. `reproducibility_manifest.json` khóa nguồn và outputs. Các experiment IDs chỉ dùng để truy vết trong phụ lục.

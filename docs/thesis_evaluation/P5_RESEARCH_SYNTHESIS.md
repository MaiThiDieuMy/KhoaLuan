# P5 — Tổng hợp kết quả nghiên cứu và thảo luận

> **Cập nhật bằng chứng hậu P5 — 14/11/2026.** P5 ban đầu được chốt ngày
> 03/11/2026, trước khi có tập ghép ECMWF Open Data–ERA5/ERA5T. Vì vậy các câu
> trong phần gốc nói rằng Open Data chưa được kiểm định đã bị thay thế bởi kết
> quả thực nghiệm mới trong
> [`OPEN_DATA_MOS_VS_ERA5.md`](../weather/mos_validation/OPEN_DATA_MOS_VS_ERA5.md).
> Cập nhật này không thay đổi bất kỳ số liệu P0–P4 nào.

## Cập nhật RQ1: bằng chứng chuyển miền sang Open Data vận hành

V14 đã được chấm trên cùng mẫu với RAW ECMWF Open Data và ERA5/ERA5T: năm
forecast issues cuối tháng 10/2026, 18 ô lưới, lead 6–186 giờ và 2.430 cặp cho
mỗi target. Đây là một cohort vận hành thật nhưng nhỏ, tương quan theo issue và
chưa phủ lead 192–360 giờ hay các mùa khác.

| Target | RAW RMSE | V14 RMSE | RMSE skill so với RAW |
| --- | ---: | ---: | ---: |
| `10u` (m s⁻¹) | 1,0352 | 0,6867 | +33,66% |
| `10v` (m s⁻¹) | 1,2622 | 0,9084 | +28,03% |
| `2d` (K) | 1,1079 | 0,7719 | +30,33% |
| `2t` (K) | 1,7754 | 0,8165 | +54,01% |
| `ssr` (J m⁻²/6 h) | 1.082.271 | 643.762 | +40,52% |
| `str` (J m⁻²/6 h) | 261.763 | 221.082 | +15,54% |
| `tp` (mm/6 h) | 1,8447 | 1,3129 | +28,83% |

Vì vậy kết luận cập nhật cho RQ1 là: **V14 giảm RMSE so với RAW ở cả bảy
target trên cohort Open Data–ERA5/ERA5T đã ghép**, ngoài kết quả lịch sử
TIGGE–ERA5. Kết luận này chỉ có hiệu lực cho cohort nêu trên; chưa chứng minh
skill ổn định quanh năm, toàn bộ horizon 15 ngày hoặc tại trạm/ruộng.

Đối với mưa, kết luận phải tách lượng liên tục và phân loại sự kiện. Trên 2.430
cặp, V14 cải thiện CSI ở 0,1 mm/6 h (0,613 → 0,780 theo direct event head trong
so sánh release) và 1 mm/6 h (0,444 → 0,471), nhưng bỏ lỡ toàn bộ 55 sự kiện
ERA5 ≥5 mm/6 h. Do đó V14 là **`LIMITED_OPERATIONAL_ACTIVE` cho hiệu chỉnh liên
tục và thông tin tham khảo**, còn **full rain-decision vẫn `BLOCKED`**. Đây
không phải trạng thái “toàn bộ model bị chặn”: bảy output vẫn được phục vụ với
provenance; chỉ không được dùng probability mưa để tự động hoãn tưới hoặc phát
cảnh báo mưa lớn có tính hành động.

MLOps hai run/ngày, ghép ERA5T trễ và eligibility 90/365 ngày là cơ chế theo
dõi drift và tạo candidate tương lai. Nó không được dùng để thay thế hoặc che
đi kết quả hiện tại. Candidate mới chỉ được promotion khi đánh bại RAW và
champion trên cohort độc lập, giữ các cổng MAE/RMSE/Bias và CSI/ETS đã khai báo
trước; thời tiết biến động là lý do phải giám sát/retrain có kiểm soát, không
phải lý do chấp nhận một release kém.

Ngày tổng hợp: 2026-11-03 (Asia/Ho_Chi_Minh)  
Phạm vi: P0–P4, các CSV/artifact đã liệt kê trong từng báo cáo.  
Kết luận tổng quát tại thời điểm P5 gốc: **có bằng chứng thực nghiệm tái lập được cho kỹ năng MOS lịch sử TIGGE–ERA5 và ET0 suy dẫn; có bằng chứng kỹ thuật cho kiểm soát phạm vi/citation RAG V2; chưa có bằng chứng để khẳng định lợi ích ngoài đồng hay RAG tốt hơn Gemini không RAG.** Bằng chứng Open Data phát sinh sau P5 được tách trong addendum: nó xác nhận gain trên cohort giới hạn, không xác nhận độ ổn định toàn mùa/horizon.

## 1. Cách đọc bằng chứng

| Nhóm | Quy tắc sử dụng trong luận văn | Ví dụ trong đề tài |
| --- | --- | --- |
| Thực nghiệm tái lập | Có input xác định, công thức/chương trình, CSV hoặc artifact và số mẫu. Có thể báo cáo là kết quả của đề tài trong đúng phạm vi dữ liệu. | P1 `test_predictions.parquet` 2.759.400 dòng; P2 91.980 ngày ET0 suy dẫn. |
| Runtime/kiểm thử kỹ thuật | Có trace, HTTP response hoặc test pass; chứng minh hành vi phần mềm, không chứng minh đúng đắn nông học. | P4 V2 Qdrant 14 points, `KNOWLEDGE_UNAVAILABLE`, 141 test pass. |
| Chỉ ghi trong báo cáo/artifact | Có provenance nhưng không được tái tính lại ở P5 hoặc không có paired reference phù hợp. Phải nêu rõ trạng thái đó. | P0 replay/physical guard trên Open Data; artifact historical report. |
| Kiểm định mở rộng chưa đủ | Không biến cohort nhỏ thành kết luận tổng quát. | Open Data đã có paired ERA5/ERA5T cho 5 issue nhưng còn thiếu đa mùa, lead 192–360 h và station/farm truth; farm ET0, ETc/lượng tưới, A/B/C RAG và field outcome vẫn chưa được kiểm định. |

P5 không thay số để “khớp” báo cáo. Các số bên dưới được đọc lại từ CSV P1/P2/P3/P4 và đối chiếu với bảng trong báo cáo nguồn. Sai khác duy nhất về trạng thái test là theo thời điểm: P1/P2/P3 ghi các suite cũ; P4 sau cùng ghi **141 passed, 1 skipped**, là trạng thái regression cuối, không làm thay đổi số liệu nghiên cứu P1/P2.

## 2. Câu hỏi nghiên cứu

### RQ1 — MOS cải thiện dự báo ECMWF như thế nào trên tập lịch sử?

**Thiết kế.** Baseline là `raw_tigge`; phương pháp là output `mos` và `mos_constrained` của artifact đã đóng băng. Tập test gồm forecast TIGGE ECMWF control (`ecmf/cf`) năm 2023 ghép ERA5 tại cùng `issue_time`, `valid_time`, lead 6–360 giờ, 18 grid, bảy target; không fit/chọn model trên test. Mỗi target có 394.200 forecast identity, tổng 2.759.400 dòng. `tp`, `ssr`, `str` giữ cửa sổ tích lũy sáu giờ; MAE, RMSE, Bias tính cùng dòng.

| Target | RAW RMSE | MOS RMSE | MOS constrained RMSE | RMSE skill constrained vs RAW | Kết luận đúng phạm vi |
| --- | ---: | ---: | ---: | ---: | --- |
| `10u` (m s⁻¹) | 1,533 | 1,246 | 1,246 | +18,74% | Cải thiện ở 60/60 lead lịch sử. |
| `10v` (m s⁻¹) | 1,796 | 1,506 | 1,506 | +16,18% | Cải thiện ở 60/60 lead lịch sử. |
| `2d` (K) | 1,336 | 1,141 | 1,141 | +14,61% | Cải thiện ở 60/60 lead lịch sử. |
| `2t` (K) | 1,741 | 1,160 | 1,160 | +33,39% | Cải thiện ở 60/60 lead lịch sử. |
| `ssr` (J m⁻² / 6 h) | 1.381.346 | 1.194.414 | 1.192.740 | +13,65% | Gain tổng hợp; **30/60 lead xấu hơn RAW**. |
| `str` (J m⁻² / 6 h) | 316.741 | 236.858 | 236.858 | +25,22% | Cải thiện ở 60/60 lead lịch sử. |
| `tp` (kg m⁻² / 6 h) | 4,015 | 2,709 | 2,700 | +32,74% | Cải thiện sai số lượng liên tục; xem caveat sự kiện mưa. |

Nguồn: [`P1_skill_summary.csv`](../weather/mos_validation/P1_skill_summary.csv), mỗi hàng `n=394200`; skill tính `1 − RMSE_method/RMSE_RAW`. Bảng P1 dùng +32,53% cho MOS chưa constraint và +32,74% cho constrained; hai con số này không mâu thuẫn vì là hai phương pháp khác nhau.

![Hình 1. RMSE skill theo target, TIGGE–ERA5 lịch sử.](../weather/mos_validation/P1_rmse_skill_by_target.png)

*Hình 1 — Dữ liệu nguồn: `P1_rmse_skill_by_target.png`; chỉ minh họa tập lịch sử, không phải đánh giá ECMWF Open Data.*

**Diễn giải SSR.** Additive MOS gặp điều kiện gần biên 0 của bức xạ đêm/chuyển tiếp; P0 cũng quan sát unguarded negative `ssr` ở Open Data. Constraint cuối chuỗi đặt `tp`/`ssr` âm thành 0 vì tính khả dụng vật lý, không phải một model mới hay bằng chứng calibration tốt hơn. P1 vẫn cho thấy 30/60 bin lead của `ssr` có RMSE xấu hơn RAW; do đó luận văn không được chỉ trích dẫn skill gộp +13,65% mà bỏ caveat lead-specific này.

![Hình 2. Skill theo mùa/valid time trên tập lịch sử.](../weather/mos_validation/P1_seasonal_rmse_skill.png)

### Mưa: lỗi lượng giảm nhưng false alarm tăng

Ngưỡng là sự kiện khí tượng `tp ≥ 0,1 kg m⁻²/6 h`, không phải ngưỡng gây hại cho cây. Vì vậy bảng chỉ trả lời kỹ năng nhận diện mưa theo ERA5.

| Method | POD | FAR | CSI | ETS | False alarms | Wet-event MAE (kg m⁻²) | Kết luận |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| RAW TIGGE | 0,778 | 0,229 | 0,632 | 0,308 | 52.048 | 2,316 | Baseline. |
| MOS | 0,953 | 0,381 | 0,601 | 0,106 | 131.595 | 1,685 | Nhạy hơn và lượng mưa khi wet-event tốt hơn, nhưng overforecast. |
| MOS constrained | 0,953 | 0,381 | 0,601 | 0,106 | 131.595 | 1,676 | Classification không đổi; invalid count về 0. |

Nguồn: [`P1_precipitation_metrics.csv`](../weather/mos_validation/P1_precipitation_metrics.csv), `n=394200`. MOS tăng hit từ 174.949 lên 214.249 và giảm miss, nhưng thêm 79.547 false alarm so với RAW; vì CSI/ETS giảm, không thể kết luận MOS tốt hơn đồng đều cho quyết định liên quan mưa.

![Hình 3. RMSE mưa theo lead trên tập TIGGE–ERA5 lịch sử.](../weather/mos_validation/P1_tp_rmse_by_lead.png)

**Trả lời RQ1 theo P1.** Trên đúng tập TIGGE–ERA5 2023, MOS constrained giảm RMSE gộp ở cả bảy target. Riêng P1 không được chuyển kết quả sang ECMWF Open Data IFS (`od/oper/fc`) chỉ vì interface runtime hợp lệ. Sau P5, phép ghép Open Data–ERA5/ERA5T độc lập trong addendum đã bổ sung bằng chứng gain cho đủ bảy target trên năm issue; hai cohort vẫn được báo cáo tách biệt.

### RQ2 — Cải thiện khí tượng có chuyển thành ET0 và nhận diện điều kiện nông học?

**ET0.** P2 dùng FAO-56 Penman–Monteith hằng ngày như một sensitivity calculation thống nhất trên RAW/MOS/ERA5: bốn interval sáu giờ hoàn chỉnh tạo một ngày địa phương, `Rn=Σ(ssr+str)/10⁶`, gió 10 m quy về 2 m, `G=0`, áp suất cố định 101,3 kPa. ERA5-derived ET0 là comparison reference, **không phải lysimeter/ET0 tại ruộng**.

| Forcing | n complete forecast-days | MAE (mm d⁻¹) | RMSE (mm d⁻¹) | Bias (mm d⁻¹) | Skill vs RAW |
| --- | ---: | ---: | ---: | ---: | ---: |
| RAW TIGGE | 91.980 | 0,686 | 0,944 | +0,066 | reference |
| MOS | 91.980 | 0,584 | 0,792 | −0,005 | +16,07% |
| MOS constrained | 91.980 | 0,583 | 0,792 | +0,008 | **+16,14%** |

Nguồn: [`P2_et0_comparison.csv`](../agro_weather/P2_et0_comparison.csv). Gain constrained dương ở 14 complete daily-lead bins (7,96% tại 18 h đến 20,86% tại 282 h) và mọi mùa valid-time; đây vẫn là kết quả lịch sử TIGGE–ERA5/standard-pressure.

Diagnostic SSR không đảo dấu kết luận ET0: thay MOS `ssr` tại 30 bad bin bằng RAW làm RMSE ET0 0,796 (skill +15,65%), kém hơn constrained MOS 0,792; thay bằng ERA5 cho 0,784 chỉ là upper-bound không vận hành. Vì một ngày chứa nhiều bin, quan hệ target-level SSR và ET0 daily không thể suy ra chỉ từ một bin xấu.

**Cảnh báo/so sánh điều kiện.** P2 chỉ kiểm định event có comparator nguồn hợp lệ. Với lettuce >25°C, CSI RAW/MOS là 0,776/0,864; với rau muống cạn ngoài 25–30°C là 0,687/0,753. Đây là recognition của một **CROP_GENERAL reference range**, không phải heat-stress alert theo tuổi. Gió, ẩm đất/rễ, hoãn tưới theo mưa và ngập không có threshold/evidence phù hợp nên `NOT_EVALUATED`.

**Trả lời RQ2.** Có bằng chứng gián tiếp rằng cải thiện forcing lịch sử đi kèm giảm lỗi ET0 suy dẫn. Không có bằng chứng rằng lượng nước tưới, ETc, năng suất hoặc lợi ích nông học thực địa được cải thiện: thiếu áp suất/elevation tại site, Kc theo stage được duyệt, effective rainfall, đất/rễ, lịch tưới và outcome field.

### RQ3 — RAG có giúp dùng kiến thức có căn cứ và tránh khuyến nghị không được hỗ trợ?

P3 đánh giá retrieval bằng 14 câu tiếng Việt; chín case có expected fact ID `provisional_programmatic`, năm case là safety/no-gold probes. Đây không phải nhãn do chuyên gia.

| Chỉ số retrieval | Kết quả | Mẫu nhãn | Diễn giải |
| --- | ---: | ---: | --- |
| Recall@1 / @3 / @4 | 0,444 / 0,889 / 1,000 | 9 case có gold provisional | Fact expected xuất hiện hết ở top 4, không xác nhận semantic relevance bởi chuyên gia. |
| Precision@1 / @3 / @4 | 0,444 / 0,463 / 0,472 | 9 | General chunks làm precision thấp. |
| MRR | 0,676 | 9 | Ranking theo fact ID provisional. |
| `KNOWLEDGE_UNAVAILABLE` ở no-gold probes | 0,20 (1/5) | 5 | Không được diễn giải thành evidence đủ cho bốn case còn lại. |

Nguồn: [`P3_retrieval_metrics.csv`](../rag_evaluation/P3_retrieval_metrics.csv). P4 sửa đúng failure P3: một vector hit phải qua gate topic/scope trước khi có thể đi vào generation. Live trace cải xanh 12 DAS hỏi tưới đã retrieve general rain-cover fact nhưng trả `KNOWLEDGE_UNAVAILABLE`, 0 action và không fallback V1. Hai answer Gemini với fact general chỉ giữ weather/reference; `actions_after_validation=0`.

**Kiểm tra riêng rau muống P4 không citations.** Trace `f372c719-0651-4180-9bc0-827db66ef5f1` có `source_ids=[]`, nhưng text persisted chỉ nêu forecast nhiệt độ/RH/gió/mưa 1,9 mm theo interval, sau đó nói rõ “chưa có nhánh chăm sóc nào được tài liệu truy xuất hỗ trợ trực tiếp”. Không có claim nông học, lượng tưới, ngập rễ hay khuyến nghị chăm sóc; vì vậy thiếu citation ở đây là phù hợp với việc không tạo claim nông học. Nó **không** chứng minh answer nông học đúng hoặc evidence general đủ để trả lời mưa lớn.

**Trả lời RQ3.** V2 hiện chứng minh được một property kỹ thuật hẹp: chỉ đọc 14 fact `PUBLISHED`/active, giữ source–evidence–fact provenance, tách `LLM_TIMEOUT` khỏi thiếu knowledge, không fallback V1, và block các claim/action trong case thiếu evidence. Chưa chứng minh RAG cải thiện Gemini so với no-RAG: A/B/C không có cohort matched frozen snapshot và chưa có nhãn chuyên gia; `NOT_EVALUATED` là kết luận bắt buộc.

## 3. Failure cases cần đưa vào Discussion

| Failure/qualification | Bằng chứng | Diễn giải khoa học đúng |
| --- | --- | --- |
| MOS amount rain tốt nhưng CSI/ETS kém | P1 `tp`: FAR 0,229→0,381, CSI 0,632→0,601 | Calibration amount/detection không đồng nghĩa event decision utility; false alarm quan trọng với hoãn tưới. |
| SSR bad leads | 30/60 bin xấu hơn RAW | Aggregate score che lấp condition/lead failure; cần lead-level verification. |
| Open Data transition | P0 metadata PASS; hậu P5 có 5 issue/2.430 pairs mỗi target | Independent verification đã có nhưng nhỏ, chỉ lead 6–186 h/cuối tháng 10; không suy rộng đa mùa. |
| V2 broad fact | P3 fertilizer/irrigation probes; P4 topic gate | Retrieval hit không là entailment hoặc coverage đủ cho advice. |
| Gemini availability | P3 timeout, P4 có 2 calls hoàn chỉnh nhưng n=2 | Provider reliability/cost/latency distribution chưa đo được. |
| Rau muống no citation | P4 trace cited above | Weather-only answer không phải citation failure khi không có agronomic claim; UI nên hiển thị ranh giới này rõ. |

## 4. Kết luận dùng trong chương Kết quả

Các câu có thể dùng nếu luôn giữ qualifier:

1. “Trên tập test lịch sử TIGGE–ERA5 2023 đóng băng, MOS constrained giảm RMSE gộp của bảy target so với RAW; với ET0 FAO-56 suy dẫn chuẩn áp, RMSE giảm từ 0,944 xuống 0,792 mm/ngày.”
2. “Đối với sự kiện mưa ≥0,1 kg m⁻²/6 h, MOS tăng POD nhưng cũng tăng FAR và giảm CSI/ETS; vì thế không đủ cơ sở để tự động hoãn tưới.”
3. “RAG V2 bảo toàn truy vết fact–evidence–source và fail closed khi evidence không phù hợp chủ đề/phạm vi; hiệu quả tương đối với Gemini baseline chưa được đánh giá.”

Không dùng câu tuyệt đối “MOS chính xác hơn ECMWF Open Data”. Có thể dùng câu có phạm vi: “V14 giảm RMSE so với RAW ở cả bảy target trên năm issue Open Data cuối tháng 10/2026, lead 6–186 giờ”. Không dùng các câu “ET0 đã chứng minh lượng tưới”, “RAG tốt hơn Gemini”, “hệ thống an toàn cho vận hành nông trại”, hoặc “software tests PASS chứng minh accuracy nông học”. Chi tiết RQ, bảng, literature, validity threats và checklist lần lượt nằm trong các file P5 còn lại.

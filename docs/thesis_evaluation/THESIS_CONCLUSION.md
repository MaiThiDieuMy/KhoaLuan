# P5 — Kết luận khóa luận và hướng phát triển

> **Cập nhật hậu P5 — 14/11/2026:** sau khi P5 ban đầu hoàn tất, đề tài đã ghép
> thành công ECMWF Open Data với ERA5/ERA5T cho cả bảy target. Vì vậy kết luận
> cũ “không có chứng cứ Open Data” không còn đúng; kết luận thay thế được nêu
> dưới đây mà không sửa số liệu P0–P4.

## Kết luận release hiện tại

V14 là model hiện hành có bằng chứng thực nghiệm, không phải model tạm dùng chỉ
để chờ MLOps. Trên năm issue Open Data cuối tháng 10/2026 (`n=2.430` cặp mỗi
target, lead 6–186 giờ), V14 giảm RMSE so với RAW ở đủ bảy target, từ 15,54%
(`str`) đến 54,01% (`2t`); riêng `tp` giảm 28,83%. Kết quả này hỗ trợ sử dụng
V14 để hiển thị forecast đã hiệu chỉnh và tạo Weather Context trong đúng phạm
vi đã kiểm định.

Release được gọi là **`LIMITED_OPERATIONAL_ACTIVE`** vì nhánh nhận diện mưa
lớn chưa đạt: V14 bỏ lỡ toàn bộ 55 event ERA5 ≥5 mm/6 h trong cohort hiện có.
Do đó hệ thống có thể hỗ trợ người dùng đọc dự báo, so sánh điều kiện và nhận
thông tin có điều kiện, nhưng không tự động hoãn tưới, không tự quyết định lượng
tưới và không phát cảnh báo mưa lớn như một quyết định đã được kiểm chứng.

MLOps dài hạn chỉ làm ba việc: thu forecast bất biến, ghép nhãn ERA5T khi đủ
trễ và đánh giá/retrain candidate theo gate cố định. Nó không phải bằng chứng
cho độ chính xác hiện tại. Nếu dữ liệu mới cho thấy drift, model được học lại
và chỉ thay champion sau shadow/canary khi metrics thực sự tốt hơn; nếu không,
V14 vẫn giữ nguyên.

## Đóng góp có thể bảo vệ

1. **Chuỗi đánh giá forecast có truy vết.** Đề tài định nghĩa identity forecast gồm issue/valid time, lead, grid và accumulation interval; so sánh RAW, MOS và constrained MOS cùng sample trên 2.759.400 rows frozen TIGGE–ERA5. MOS constrained giảm RMSE gộp cho bảy target, đồng thời report lead-specific SSR limitation và rain false-alarm trade-off.
2. **Nối forecast error với ET0 một cách giới hạn.** Cùng forcing lịch sử qua daily FAO-56 PM chuẩn áp, MOS constrained giảm ET0 RMSE từ 0,944 xuống 0,792 mm ngày⁻¹ trên 91.980 ngày. Đây là evidence về derived ET0 sensitivity, không phải lượng tưới hoặc hiệu quả cây trồng.
3. **Agro-RAG V2 source-bound.** V2 tách V1, chỉ phát hành 14 fact/evidence đã PUBLISHED, lưu lineage source–evidence–fact, giữ AGE→observed STAGE→GENERAL và không fallback V1 khi thiếu evidence.
4. **Safety-oriented failure handling.** P4 thêm gate topic/scope để general rain fact không biến thành fertilizer/irrigation advice; phân biệt timeout provider với missing knowledge; physical constraints giữ `tp`/`ssr` non-negative có audit trail.

## Trả lời ngắn cho ba RQ

- **RQ1:** Có cải thiện aggregate RMSE trên TIGGE–ERA5 lịch sử và trên cohort ECMWF Open Data–ERA5/ERA5T đã ghép đủ bảy target; bằng chứng Open Data mới chỉ gồm năm issue cuối tháng 10, lead 6–186 giờ nên chưa chứng minh độ ổn định đa mùa hay đủ horizon 15 ngày.
- **RQ2:** Có giảm historical error của ET0 suy dẫn và một số recognition điều kiện tham khảo chung; không có chứng cứ ETc, nhu cầu tưới, yield hay farm benefit.
- **RQ3:** Có evidence rằng V2 bảo toàn source/scope và block advice khi topic evidence thiếu; không có controlled A/B/C hoặc expert labels để nói RAG tốt hơn Gemini hay safe agronomically.

## Kết luận nghiệm thu khoa học

Weather V14 đạt mức **vận hành có giới hạn và có ranh giới công bố rõ** cho dự báo liên tục; không chỉ là local demo. Toàn hệ thống vẫn chưa đạt mức autonomous/decision-grade irrigation advisory vì nhánh mưa lớn, dữ liệu đất–rễ, ETc/lượng tưới và hiệu quả thực địa chưa đủ bằng chứng. Chương Kết quả có thể trình bày P1/P2 như thí nghiệm lịch sử tái lập, bổ sung phép chuyển miền Open Data có giới hạn, và P3/P4 như evidence về retrieval/runtime safety.

## Hướng phát triển ưu tiên

1. Mở rộng Open Data IFS–ERA5/ERA5T prospective verification từ năm issue hiện có sang nhiều mùa và lead 192–360 giờ; không trộn scores với TIGGE lịch sử.
2. Field protocol có soil-water/pressure/elevation, irrigation logs, observed crop stage, damage/yield outcomes và pre-registered endpoints.
3. Reviewer nông học phê duyệt bổ sung fact age/stage/system-specific trước bất kỳ action về nước, mưa, phân, gió hoặc stress.
4. A/B/C Gemini evaluation blind, fixed snapshot/model/decode và reviewer-labelled references; report cả timeout/cost/failure.
5. Browser QA chuyên dụng và usability testing trước deployment beyond local demo.

Tất cả claim, file chứng minh và điều kiện không được suy diễn vượt quá evidence có trong [FINAL_EVIDENCE_CHECKLIST.md](FINAL_EVIDENCE_CHECKLIST.md).

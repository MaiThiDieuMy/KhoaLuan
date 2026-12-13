# Khoảng trống dữ liệu nông học cần xử lý

## Trạng thái cần nói rõ với người dùng

Hệ thống có thể cung cấp dự báo thời tiết và tìm fact RAG V2 đã công bố. Hiện chưa có ánh xạ tuổi cây sang giai đoạn, yêu cầu môi trường và thực hành canh tác có cấu trúc đã duyệt cho cả năm cây. Vì vậy câu trả lời theo cây và tuổi có thể nêu điều kiện dự báo, nhưng không được tuyên bố điều kiện đó đạt/ngược ngưỡng của giai đoạn nếu chưa có ngưỡng có nguồn. Chỉ số mưa không phải phép đo nước trong vùng rễ.

## Các khoảng trống cụ thể

| Nhóm | Thiếu gì | Tác động | Việc cần làm |
|---|---|---|---|
| Danh tính và phạm vi | Ngò rí có 2 evidence chờ review, cải cúc có 1; cả hai vẫn có 0 fact công bố. Nguồn Cần Thơ xét ngò lấy hạt, nguồn Hưng Yên khác vùng Gia Lai | Truy xuất runtime không đủ bằng chứng cho hai cây | Review nguyên bản, locator, phạm vi ăn lá/lấy hạt, vùng và quyền tái sử dụng; không dùng candidate trước publish |
| Giai đoạn | Hai cửa sổ thu hoạch tham khảo đang `REVIEW_REQUIRED`; chưa có ánh xạ tuổi được công bố cho năm cây, nhất là ngò 15 DAS | Không thể chọn yêu cầu theo giai đoạn | Thẩm định mốc ngày, giống, ngày sau gieo/cấy/cắt, đặc điểm hình thái và phạm vi áp dụng; tìm giai đoạn cây non riêng |
| Yêu cầu nhiệt | Không có khoảng/điều kiện cùng thống kê và thời gian phơi nhiễm | Không thể kết luận nóng/lạnh theo cây | Xác nhận yêu cầu cho đúng cây, giai đoạn, đơn vị và thống kê |
| Ẩm, bức xạ, gió | Chưa có yêu cầu tương ứng với ngữ nghĩa biến thời tiết | Không thể đưa cảnh báo đặc thù | Bổ sung nguồn và kiểm độ cao, khoảng tích lũy, đơn vị |
| Mưa và tưới | Chưa có quy tắc đã duyệt nối dự báo với nhu cầu và lượng tưới | Không thể quyết định tưới/hoãn hoặc số lít | Bổ sung bằng chứng, bối cảnh và trạng thái nước thực đo khi cần |
| Thu hoạch | Chưa có điều kiện thu hoạch theo cây/giai đoạn và thời tiết | Không thể kết luận thời điểm thu hoạch | Thẩm định tiêu chí và phạm vi áp dụng |
| Dữ liệu hiện trường | Chưa có quan trắc tại ruộng xác thực theo thời điểm | Forecast không chứng minh hiện trạng ruộng | Hiển thị rõ forecast, ô lưới, thời gian hiệu lực; tích hợp quan trắc khi có |
| Quy trình biên tập | Form admin và API đã tạo được fact/stage draft; chưa có dữ liệu cấu trúc được chuyên gia duyệt, chưa có review thực với chú giải nguồn | Engine tiếp tục trả trạng thái thiếu evidence | Chuyên gia kiểm tra fact candidate, duyệt evidence → fact → bản ghi theo đúng release; ghi lý do, kiểm tra lại UI trên bản build cuối |
| Kiểm chứng tư vấn | Năm ca chat có Weather nhưng đều thiếu stage được công bố; chưa có ca đối chiếu với kết quả canh tác tại ruộng | Không thể tuyên bố khuyến nghị tưới/thu hoạch đúng | Bổ sung dữ liệu đã duyệt, thử ca quan trắc độc lập, kiểm từng citation và sai số thời tiết |

## Ưu tiên thực hiện

1. Review ba nguồn mới cho `ngo`, `cai_cuc`: [Đại học Cần Thơ](https://coa.ctu.edu.vn/khuyen-nong-khct/539-canh-tac-ngo-ri-phan-1-ky-thuat-trong.html) và [quy trình Hưng Yên](https://sonnmt.hungyen.gov.vn/ckfinder/userfiles/files/vanban/document.pdf). Hai fact thu hoạch 35–65 và 30–40 DAS chỉ là ứng viên; không được dùng cho ngò 15 DAS hoặc chuyển thẳng sang Gia Lai.
2. Lập ánh xạ giai đoạn được dẫn nguồn cho năm cây, tránh gán một khoảng ngày chung cho mọi giống và điều kiện.
3. Nhập yêu cầu theo từng đại lượng với đơn vị, thống kê, cửa sổ, độ cao đo và phạm vi. Kiểm tra độc lập mỗi hàng trước công bố.
4. Chỉ sau đó đánh giá hồi cứu trên câu hỏi, forecast và kết quả canh tác thực tế. Không lấy số bản ghi làm thước đo chất lượng quyết định.

## Tiến độ trích xuất ngày 15/11 và điểm nghẽn còn lại

Đã kiểm kê 14 nguồn, 17 phiên bản, 49 evidence và 37 fact trong PostgreSQL V2. Bảng kiểm theo từng nguồn ở [phiếu nguồn → ứng viên](SOURCE_TO_FACT_REVIEW_2026-11-15.md) phân biệt 14 fact đã công bố, 20 fact chờ duyệt và 3 fact bị từ chối. Đã soạn [manifest trích đoạn](../../configs/rag_sources/agro_rag_v2_gap_review_20261115.yaml) cho ngò, cải cúc, cải xanh, xà lách và rau muống cạn; các trích đoạn mới **chưa được nhập vào DB**, nên không cộng vào số liệu ở trên.

Đối với ngò, [Chi cục TP.HCM](https://chicucttbvtvhcm.gov.vn/chuyen-de-ky-thuat/ky-thuat-trong-ngo-ri-trong-mua-mua-va-bien-phap-phong-tri-benh-thoi-nhun-339.html) ghép mốc 7–10 DAS với 1–2 lá thật; [quy trình Đà Nẵng](https://cttdt.danangportal.gov.vn/documents/37638/164901/94.2025.QD.UBND.signed%20-1-.signed.signed.pdf) và [Hưng Yên](https://sonnmt.hungyen.gov.vn/ckfinder/userfiles/files/vanban/document.pdf) bổ sung bối cảnh khí hậu, chăm sóc, nhưng **không xác nhận số lá hoặc chiều cao ở 15 DAS tại Hoài Nhơn**. Nguồn [Đại học Cần Thơ](https://coa.ctu.edu.vn/khuyen-nong-khct/539-canh-tac-ngo-ri-phan-1-ky-thuat-trong.html) chủ yếu mô tả sản xuất lấy hạt; không lấy chu kỳ đó làm tuổi ngò ăn lá.

Các khoảng nhiệt được tìm thấy cho cải cúc, xà lách và rau muống vẫn là bối cảnh chung của cây. Nguồn chưa xác định thống kê nhiệt giờ/ngày và thời gian phơi nhiễm tương thích với forecast, nên ô `STAGE_SPECIFIC` ở ma trận vẫn `MISSING`. Quy trình chăm sóc theo lá và sau cắt là ứng viên có điều kiện, chưa phải hành động của Decision Engine. Theo phạm vi sản phẩm đã thống nhất, dữ liệu đất không tham gia phép suy tưới từ forecast.

Môi trường thực thi công cụ hiện không tạo được tiến trình shell; lượt nâng quyền bị hệ thống xét duyệt tự động từ chối vì hết hạn mức. Vì vậy chưa chạy importer, chưa xác minh exact match bằng pipeline, chưa thực hiện ca chat Hoài Nhơn trên DB sau nhập và chưa chạy hồi quy mới. Đây là **BLOCKED về thao tác thực thi**, không phải bằng chứng rằng nguồn đã được chấp nhận hoặc hệ thống đã nghiệm thu.

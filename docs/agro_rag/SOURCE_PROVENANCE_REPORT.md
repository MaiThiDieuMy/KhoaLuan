# Báo cáo nguồn gốc tri thức và kiểm soát xuất bản

## Ảnh chụp dữ liệu hiện có

Kiểm tra cơ sở dữ liệu phát triển ngày 15/11/2026 ghi nhận 11 nguồn, 14 phiên bản nguồn (13 mã băm nội dung duy nhất), 46 đoạn bằng chứng và 35 fact. Trong 35 fact, 14 đã công bố, 18 cần duyệt và 3 bị từ chối. Số liệu này phản ánh trạng thái lưu trữ, chưa chứng minh 14 fact bao phủ mọi câu hỏi hay đủ điều kiện cho quyết định canh tác. Sau khi thêm nguồn hoặc chạy di trú, cần đếm lại từ cơ sở dữ liệu đang phục vụ.

## Chuỗi truy vết bắt buộc

```text
Tài liệu/URL có tổ chức phát hành
  → AgroSource (danh tính và loại nguồn)
  → AgroSourceVersion (phiên bản, thời điểm, content hash)
  → AgroEvidence (đoạn văn, vị trí/trang, trạng thái người duyệt)
  → AgroFact (phát biểu, cây, chủ đề, phạm vi, release công bố)
  → CropGrowthStage / CropEnvironmentRequirement / CropCarePractice
  → kết quả Decision Engine và citation trong câu trả lời
```

Không chuyển một phát biểu thành ngưỡng chỉ vì có thể truy xuất bằng vector. Người duyệt phải xác nhận phát biểu khớp với đoạn gốc, đúng cây, đúng giai đoạn/hệ canh tác, đúng đơn vị và phạm vi địa lý. Một nguồn quốc tế có thể bổ sung khoảng trống sau khi đánh giá tính áp dụng ở Việt Nam; không coi đó là giá trị mặc định cho khu vực nghiên cứu.

## Nguồn tham chiếu và giới hạn nhập liệu

FAO Irrigation and Drainage Paper 56 là nguồn phương pháp để phân biệt ET0, hệ số cây trồng và điều kiện stress nước: [chương 6](https://www.fao.org/4/x0490e/x0490e0b.htm), [chương 8](https://www.fao.org/4/x0490e/x0490e0e.htm). Các chương này không cung cấp giá trị đã được thẩm định cho mọi cây/giai đoạn/vườn trong dự án; chưa nhập chúng thành ngưỡng. Các cổng [Khuyến nông Việt Nam](https://khuyennongvn.gov.vn/) và [Cục Trồng trọt và Bảo vệ thực vật](https://ppd.gov.vn/) là điểm bắt đầu tìm nguồn trong nước, không phải bằng chứng cho một phát biểu cụ thể khi chưa lưu tài liệu, phiên bản và đoạn trích.

Quy trình tiếp theo: khám phá nguồn → xác nhận liên quan → thẩm định nguồn → lưu phiên bản/đoạn → duyệt từng phát biểu → công bố. Không áp dụng danh sách miền cố định trong bước khám phá. Không đưa tài liệu tải về, PDF, chỉ mục vector hoặc bản phát sinh vào git.
# Bổ sung kiểm toán nguồn ngày 15/11/2026

Hồ sơ trích xuất theo từng cây và từng đoạn chứng cứ nằm tại [SOURCE_TO_FACT_REVIEW_2026-11-15.md](SOURCE_TO_FACT_REVIEW_2026-11-15.md). Danh mục nguồn và đoạn trích mới được **soạn để kiểm duyệt**, chưa nhập vào PostgreSQL, tại [`configs/rag_sources/agro_rag_v2_gap_review_20261115.yaml`](../../configs/rag_sources/agro_rag_v2_gap_review_20261115.yaml). Trạng thái này không đồng nghĩa với xác minh khớp nguyên văn, chấp thuận nông học hoặc công bố cho người dùng.

| Nguồn | Vai trò trong đợt rà soát | Phạm vi và giới hạn |
|---|---|---|
| Chi cục Trồng trọt và Bảo vệ thực vật TP.HCM, kỹ thuật ngò mùa mưa | Ứng viên mới cho mốc 7–10 ngày sau gieo, 1–2 lá thật và che mưa | Ngò trồng mùa mưa; không chứng minh giai đoạn của cây 15 ngày tại Hoài Nhơn; bỏ qua khuyến cáo hóa chất cũ |
| Quy trình sản xuất rau của Đà Nẵng năm 2025 | Đối chiếu ngò, xà lách, rau muống | Quy trình địa phương; lần mở PDF trực tiếp trong lượt này trả HTTP 403, nên locator và đoạn trích phải kiểm lại từ bản gốc trước khi nhập; kiểm tra loại hình canh tác và tuổi tính từ gieo hay trồng trước khi áp dụng ở Gia Lai |
| Quy trình Hưng Yên | Đối chiếu ngò và cải cúc, gồm cửa sổ thu hoạch và điều kiện nhiệt chung của cải cúc | Khác vùng nghiên cứu; các fact thu hoạch hiện chờ duyệt, không chuyển thành ngưỡng hoặc lịch tại Hoài Nhơn |
| Đại học Cần Thơ, kỹ thuật trồng ngò rí phần 1 | Kiểm toán nguồn đã có | Nhấn mạnh ngò lấy hạt trong điều kiện Đồng bằng sông Cửu Long; không suy ra chăm sóc ngò lấy lá 15 ngày |
| Khuyến nông Hà Tĩnh, kỹ thuật tái sinh rau | Ứng viên mới cho rau muống sau cắt | Khoảng ngày sau thu hoạch đầu tiên, không phải ngày sau gieo; không dùng trực tiếp cho rau muống thủy canh |
| Khuyến nông Hà Nội, cải xanh hữu cơ | Đối chiếu thao tác tỉa theo số lá thật | Hữu cơ và địa phương khác; không suy ngày tuổi từ số lá |

**Quyền và bản gốc:** các URL công khai giúp truy vết nguồn; chưa xác minh quyền lưu hoặc tái phân phối toàn văn. Chỉ lưu locator, đoạn trích ngắn phục vụ review và metadata trong manifest. Người kiểm duyệt cần đối chiếu trực tiếp phiên bản gốc, phạm vi áp dụng, quyền sử dụng và checksum trước khi nhập hoặc công bố.

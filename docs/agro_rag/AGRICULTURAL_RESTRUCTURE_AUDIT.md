# Kiểm toán trước khi mở rộng hệ hỗ trợ quyết định nông học

Ngày kiểm tra: 15/11/2026. Phạm vi: mã nguồn tại workspace và các dịch vụ Docker cục bộ; không chạy ingest, publish, promote model hoặc migration trên dữ liệu đang chạy.

## Những phần dùng lại được

| Nhánh | Hiện trạng quan sát | Quyết định |
|---|---|---|
| Weather | ECMWF Open Data → MOS bảy target trong PostgreSQL; `WeatherContextService`, `/api/weather`, `/api/weather/overview`; Open-Meteo hourly có cache, stale state và khoảng tích lũy riêng. | Giữ pipeline, release và hai nguồn tách biệt. Adapter nông học chỉ đọc context có sẵn. |
| RAG V1/V2 | V1 và V2 dùng collection riêng. V2 có registry nguồn → phiên bản → evidence → fact → release; bộ lọc review/scope ở retrieval và bước publish riêng. | Không sao chép V1 sang V2 và không tự publish. |
| Chat | `ChatService` lấy MOS, hourly và V2 song song; có topic gate, citation validator, trace, fallback khi Gemini lỗi. | Thêm đánh giá xác định từ fact đã publish trước bước diễn đạt; giữ hợp đồng cũ. |
| UI | Dashboard đã có lịch ngày 3/7/15 ngày, dải giờ và Recharts; admin có màn V2 và trace. | Bổ sung biểu đồ mưa đúng interval và điều kiện chăm sóc vào màn hiện có. |

## Kiểm kê runtime tại thời điểm audit

PostgreSQL cục bộ: 11 `agro_sources`, 46 `agro_evidence`, 35 `agro_facts`: 14 `PUBLISHED`, 18 `REVIEW_REQUIRED`, 3 `REJECTED`. Fact đã publish chỉ thuộc `cai_xanh` (4), `rau_muong/upland` (4), `xa_lach` (6). `ngo` và `cai_cuc` chưa có fact V2. Các con số là ảnh chụp tại thời điểm kiểm tra, không phải cam kết dữ liệu luôn có.

Baseline: `python -m pytest -q tests` đạt **245 passed, 2 skipped** (86,30 giây), có một cảnh báo SQLAlchemy 1.4/2.0. Docker backend và PostgreSQL đang healthy; frontend, Redis, Qdrant, MinIO đang chạy. Chưa xác minh độc lập quyền sử dụng/tính đúng nông học của từng nguồn; trạng thái review trong DB chỉ là trạng thái kỹ thuật của release hiện có.

## Thiếu và sai lệch cần xử lý

- `configs/crops.yaml` chỉ có định danh/tên; chưa có catalog truy vấn được, hệ thống canh tác, cơ sở tuổi DAS/DAT/DAC, giai đoạn hình thái, requirement và practice có nguồn.
- V2 hiện giới hạn retrieval vào ba cây, và rau muống `upland`; `ngo`, `cai_cuc` phải đi qua quy trình nguồn → review → publish trước khi dùng làm tri thức V2.
- Payload fact có một số measurement và stage nhưng không đủ thống kê, khoảng phơi nhiễm hay phương pháp đo để so sánh mọi forecast một cách an toàn. Không chuyển `REVIEW_REQUIRED` vào evaluator.
- Dashboard đang có đường mưa theo giờ ở phần kỹ thuật; cần cột mưa với ranh giới interval và trạng thái thiếu dữ liệu. Lịch ngày cần thể hiện coverage trước khi hiển thị tổng mưa.
- Không có dữ liệu cảm biến độ ẩm vùng rễ. Theo yêu cầu vận hành, đây không phải điều kiện bắt buộc để mô tả bối cảnh mưa và đánh giá lịch tưới có điều kiện; không suy ra lượng nước tưới từ nhiệt độ hoặc lượng mưa dự báo.

## Thay đổi dự kiến và rủi ro

Thêm migration cộng dồn cho catalog/giai đoạn/requirement/practice, service evaluator và API đọc, mở rộng chat response, tích hợp vào dashboard/admin, thêm test và tài liệu. Migration chỉ tạo bảng/index/foreign key mới, không sửa bảng Weather, V1 hoặc V2; rollback an toàn cho code là trở về bản API trước, còn downgrade schema chỉ thực hiện sau khi sao lưu và xác nhận không còn dữ liệu mới. Không chạy migration trên production trong đợt này.

Tiêu chí chứng minh: test resolver theo age basis và ranh giới; matcher kiểm đơn vị/thống kê/khoảng; không tạo lệnh tưới từ nhiệt độ; không dùng fact pending; mưa 6 giờ không biến thành giờ; frontend build và API smoke. Các lỗ hổng nông học sẽ ghi `MISSING`, không gán số giả.

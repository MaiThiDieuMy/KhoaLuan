# Luồng xử lý yêu cầu và phản hồi Agro-Weather

**Theo implementation hiện tại, 16/11/2026.** [Sơ đồ kiến trúc tổng thể](../BAO_CAO_TONG_QUAN_DU_AN_2026-11-14.md#2-kiến-trúc-tổng-thể-hệ-thống) là hình chuẩn của luồng. Tài liệu này bổ sung contract, điều phối, phương pháp retrieval và cơ chế sử dụng đầu ra Gemini.

## 1. Đường vào và input

| Route | Dữ liệu/chức năng | Quyền |
|---|---|---|
| `/chat` | Hỏi theo cây, tuổi/mốc, vị trí và mode sử dụng tri thức | Người dùng đăng nhập |
| `/weather` | Xem forecast, hỏi trợ lý theo cửa sổ đang chọn | Người dùng đăng nhập |
| `/conversations` | Đọc response đã lưu, nguồn và tải phiếu | Chủ hội thoại |
| `/admin/rag-v2` | Kiểm nguồn, lifecycle, nội dung và review | Admin |
| `/api/advisories/{trace_id}/document.pdf` hoặc `.html` | Xuất đúng response snapshot | Chủ hội thoại hoặc Admin |

Ví dụ input minh họa, không phải forecast:

```json
{
  "question": "Sáng mai có nên tưới cải xanh 12 ngày sau gieo?",
  "crop": "cai_xanh",
  "crop_age_days": 12,
  "age_basis": "DAS",
  "production_system": "upland",
  "production_goal": "leaf",
  "rag_version": "v2",
  "advisory_usage_mode": "reference",
  "location_label": "Điểm thử Hoài Nhơn",
  "latitude": 14.49,
  "longitude": 109.02
}
```

Giao diện hiện gửi `rag_version=v2`; phương pháp retrieval trong sơ đồ được chọn bằng `advisory_usage_mode`. Request có thể dùng ngày bắt đầu thay hoặc kiểm cùng tuổi; hai giá trị mâu thuẫn bị từ chối. DAS/DAT/DAC giữ riêng. Quan sát có thời điểm được tách khỏi forecast. Luồng hiện không có input đất, cảm biến hoặc lịch sử tưới.

## 2. Điều phối request

| Bước | Thành phần | Input → xử lý → output |
|---|---|---|
| 1 | FastAPI route, schema và conversation service | Session/quyền + JSON → validate → request hợp lệ |
| 2 | ChatService | Câu hỏi/crop/age/location/window → chuẩn hóa intent, mốc tuổi, thời gian địa phương sang UTC → farm context/cửa sổ |
| 3 | Weather services | Vị trí/cửa sổ → đọc MOS PostgreSQL và hourly MinIO → hai context riêng, coverage/quality/provenance |
| 4 | Knowledge Retrieval theo mode | Farm context/câu hỏi → SQL hoặc E5/Qdrant theo mục 3 → evidence phù hợp và cấu trúc đủ cổng |
| 5 | Agronomic Decision Engine | Weather + profile/lifecycle/requirement/practice + farm context → matching/luật Python → kế hoạch/action/tham khảo và lý do |
| 6 | Context Builder | Câu hỏi + evidence + Weather + kết quả engine/giới hạn → context được chọn |
| 7 | Gemini và Response Validation/Presentation | Context → biểu đạt; áp dụng cách dùng biểu đạt của mode → final response |
| 8 | Persistence và UI | Final response → exact snapshot/message/trace → Chat, lịch sử, PDF |

Ở published, ChatService chạy đọc MOS, hourly và semantic retrieval song song. Ở reference, MOS/hourly đọc song song rồi engine nạp knowledge SQL. Model MOS chạy trong worker trước đó; request không tải run ECMWF hoặc thực hiện inference/huấn luyện lại.

## 3. Retrieval thực sự đi theo đường nào?

### Reference — mặc định

`respond()` chuyển request sang `_respond_structured()`. Engine gọi `load_knowledge(reference)`, lọc SQL theo crop/system/release và kiểm chuỗi nguồn. Loader đối chiếu snapshot MinIO, excerpt nguyên văn, locator và assertion. Matcher kiểm intent, điều kiện và an toàn. Đường này không gọi query embedding hoặc vector search.

### Published

Câu hỏi được bổ sung topic anchors khi phù hợp, rồi `encode_query()` dùng **`intfloat/multilingual-e5-base`** với tiền tố **`query: `**. Query vector chuẩn hóa **768 chiều** được gửi đến Qdrant collection **`agro_knowledge_v2`**, tìm bằng **Cosine** với metadata filters. **Top-k = 6** nghĩa là trả tối đa sáu fact kèm evidence sau lọc và loại trùng. Với mỗi nhóm age/stage/general, Qdrant được yêu cầu tối đa 18 ứng viên; server lọc từng nhóm rồi gộp theo thứ tự ưu tiên, giữ tối đa sáu kết quả tổng. Kết quả gồm text evidence, score, ID và locator; ChatService kiểm lại topic/provenance nên số thực sự dùng có thể ít hơn. Một tài liệu có thể đóng góp nhiều fact; engine chọn hành động ở bước sau.

Vector đã index được tạo offline từ **`passage: ` + `evidence.statement`**, một point/fact. Đơn vị evidence chọn bằng manifest/excerpt và kiểm nguyên văn; không giả định có semantic chunking tự động. Engine vẫn nạp tri thức có cấu trúc từ PostgreSQL theo mode, không chuyển score Qdrant thành chỉ dẫn chăm sóc.

## 4. Vai trò của engine và Gemini

Engine là luật Python: resolver lifecycle, so requirement đúng unit/statistic/window, care matcher theo intent/precondition và forecast scheduling. Không có model quyết định được huấn luyện riêng. Thiếu stage không tự tạo stage; thiếu điều kiện không tự xác nhận thao tác.

Reference phân loại ý định, lọc bằng chứng rồi tạo `advice_plan` trong engine trước Gemini. Context chỉ gửi câu hỏi và plan gồm Weather cần dùng, lý do, quyết định, điều kiện và citation; không gửi cả tập fact để model tự chọn. Gemini viết một đoạn tổng hợp; server kiểm quyết định không đổi, số liệu, citation, phạm vi, suy diễn mới và độ dài. Đoạn hợp lệ được dùng trong final; lỗi hoặc bị từ chối thì dùng đoạn tổng hợp engine. Plan, biểu đạt, lý do từ chối và final snapshot đều lưu trace. Published dựng context từ evidence đã chọn, Weather và engine, gọi Gemini rồi kiểm quote/citation/action trước final response. Vì vậy một mũi tên LLM → final response không thể dùng chung vô điều kiện cho cả hai mode.

Provider lỗi được xử lý bằng fallback của nhánh, giữ dữ liệu/nguồn hợp lệ. Forecast không tạo quan sát bệnh/úng hoặc số lá. Các chỉ dẫn liều, lượng tưới, ngưỡng stress hoặc can thiệp không đủ nguồn tiếp tục bị chặn.

## 5. Kết quả chuẩn, lỗi và phiếu

`ChatResponse` giữ lời đáp, mode/nhãn, sections, Weather context, nguồn/locator, giới hạn và conversation/trace ID. `AdviceTrace.request_normalized.response_snapshot` và metadata message giữ nguyên response cuối. Full internal trace tách khỏi public projection.

Thiếu input bắt buộc được yêu cầu bổ sung; nguồn thiếu/sai scope/REJECTED/SUPERSEDED bị loại; thiếu forecast thiết yếu giữ kế hoạch mở. Một nguồn Weather lỗi không tạo dữ liệu thay thế hoặc biến missing thành 0. Chế độ reference không thay review status thành PUBLISHED.

Phiếu PDF/HTML đọc snapshot sau kiểm chủ hội thoại/Admin. Anonymous nhận 401, người khác 404, trace thiếu snapshot nhận 409. Renderer dùng nội dung/nguồn đã lưu và font tiếng Việt; không gọi lại Weather/Gemini, không tạo citation mới, không phân phối PDF nguồn. Đổi mode đầu vào không đổi nhãn của kết quả cũ.

## 6. Điểm chưa hợp nhất trong implementation

Hai mode đang khác cả phương pháp retrieval lẫn cách sử dụng biểu đạt Gemini. Báo cáo giữ đúng điều này; chưa có thay đổi hợp nhất thành một đường vector retrieval hoặc một đường LLM final chung. Kiến trúc chỉ có các component đã triển khai. [Cơ chế tri thức](../agro_rag/AGRICULTURAL_KNOWLEDGE_ARCHITECTURE.md), [bằng chứng nghiệm thu](../agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md), [README](../../README.md).

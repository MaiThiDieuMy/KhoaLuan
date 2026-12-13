# Kiến trúc Agricultural RAG và tri thức có cấu trúc

**Mô tả implementation hiện tại, 16/11/2026.** [Báo cáo tổng quan](../BAO_CAO_TONG_QUAN_DU_AN_2026-11-14.md#2-kiến-trúc-tổng-thể-hệ-thống) chứa sơ đồ Mermaid chuẩn và bản SVG của toàn hệ thống. Tài liệu này bổ sung cơ chế tạo đơn vị văn bản, provenance và retrieval; không lập các phiên bản RAG thành những nhánh kiến trúc song song.

## 1. Chuẩn bị tri thức từ tài liệu

Nguồn PDF, Web, DOCX, TXT đi qua discovery → relevance validation → source validation. Không khóa domain trong discovery. `extract_parts()` trích text và vị trí: PDF theo trang bằng PyMuPDF, HTML bằng BeautifulSoup, DOCX theo paragraph, TXT UTF-8. File gốc và text giữ ở MinIO; metadata/quan hệ nằm ở PostgreSQL. PDF không có text được báo cần OCR; hiện không có bước OCR tự động được mặc định thực hiện.

**Evidence-based Segmentation / Chunking** là chọn excerpt theo evidence seed trong manifest. Seed phải có `statement` và `locator`. Importer đối chiếu statement với text đã trích sau chuẩn hóa; đoạn không kiểm được bị từ chối. Locator gắn đoạn với trang hoặc section/anchor. Việc này tách khỏi trích xuất tài liệu và tách khỏi embedding; không phải một thuật toán semantic chunking tự động.

`AgroEvidence` giữ excerpt nguyên văn và nguồn. `AgroFact` liên kết evidence với phát biểu, crop/system, age basis/range hoặc stage khi nguồn có, điều kiện và payload. Các assertion dùng cho stage/requirement/practice phải hỗ trợ đúng bản ghi cấu trúc. Mốc quản lý và cửa sổ thu hoạch không tự thành stage sinh học.

## 2. Lưu trữ và các quan hệ

| Tầng | Bản ghi/kho | Trách nhiệm |
|---|---|---|
| File | MinIO | Tài liệu gốc và extracted text để đối chiếu |
| Nguồn | `agro_sources`, `agro_source_versions` | Tổ chức/tài liệu, phiên bản, object gốc và metadata |
| Bằng chứng | `agro_evidence` | Nguyên văn và locator đúng phiên bản |
| Phát biểu | `agro_facts` | Statement/scope/payload, evidence ID và trạng thái review |
| Danh tính | `crop_profiles` | Loài, mục tiêu và hệ canh tác |
| Cấu trúc | `crop_growth_stages`, `crop_environment_requirements`, `crop_care_practices` | Stage trực tiếp, chỉ tiêu có statistic/window, hành động có precondition |
| Chỉ mục | Qdrant `agro_knowledge_v2` | Vector và payload text/IDs/locator/scope cho semantic retrieval |

Fact chung không tự cấp quyền tạo ngưỡng hoặc practice. `editor.py` kiểm quan hệ crop/system/evidence/version/release và assertion khi tạo/duyệt; `knowledge.py` kiểm lại khi đọc. Những lớp này dùng cùng kho quan hệ, không dùng Qdrant làm nguồn trạng thái chuẩn.

## 3. Review, passage embedding và chỉ mục

Dữ liệu nhập ở trạng thái chờ review. Chuỗi đủ publication gate và release mới được `publish_approved()` đưa vào Qdrant. Publisher gọi `get_embedder().encode_passages([evidence.statement])` cho từng fact. Model là **`intfloat/multilingual-e5-base`**, qua SentenceTransformer, thêm tiền tố **`passage: `**, tạo vector chuẩn hóa **768 chiều**.

Một point ứng với một fact; `chunk_id` trong payload hiện chính là fact ID. Text được lưu/index là evidence statement cùng fact/evidence/source/version IDs, source URL, locator, crop/system, age/stage scope, release và trạng thái. Khoảng cách truy vấn là **Cosine**. Tên trường chunk không hàm ý đã dùng cửa sổ chia ký tự hoặc semantic chunking tự động.

Quyền sử dụng nguồn, phê duyệt nội dung và quyền phát hành curated tiếp tục có các cổng riêng. Đọc tham khảo không ghi approval hoặc tự làm tăng chỉ mục published.

## 4. Retrieval theo mode trong cùng hệ thống

| Mode | Cơ chế hiện có | Nội dung chuyển tiếp |
|---|---|---|
| `reference`, mặc định trên giao diện tư vấn | SQL theo crop/system/release; kiểm trạng thái, snapshot gốc, nguyên văn/locator và fact–practice assertion; rule filtering theo câu hỏi/điều kiện | Record/evidence có nguồn và điều kiện cho engine/context; không encode query hoặc search Qdrant |
| `published` | Query embedding bằng cùng E5 với `query: `; Qdrant Cosine search và metadata filters; hậu lọc payload/tuổi/topic/provenance | Text evidence, score, ID và locator cho context/DecisionAssessment; engine nạp cấu trúc tương ứng từ PostgreSQL |

Các filter ngữ nghĩa gồm active/publication, release, cây, production system và fact scope; tuổi/age basis/stage chỉ được xét khi có căn cứ. **Top-k = 6 là tối đa sáu fact/evidence trả về sau lọc và loại trùng**, một tài liệu có thể cung cấp nhiều fact. Mỗi nhóm yêu cầu Qdrant tối đa 18 ứng viên, lọc còn tối đa sáu; sau đó ưu tiên AGE_SPECIFIC, STAGE_SPECIFIC có chứng cứ, rồi CROP_GENERAL và gộp thành tối đa sáu kết quả tổng. Các kiểm tra tiếp theo có thể giảm số được dùng. Điểm gần nghĩa không chứng minh thao tác áp dụng được; giới hạn top-k này thuộc nhánh published.

Reference có thể dùng REVIEW_REQUIRED sau kiểm nguồn kỹ thuật; REJECTED/SUPERSEDED bị chặn ở cả hai mode. Đó là chính sách sử dụng nội dung trong một kiến trúc. Không mô tả reference đi qua E5/Qdrant hoặc tuyên bố hai phương pháp đã hợp nhất.

## 5. Kết hợp Weather và Decision Engine

Engine đọc profile, stage, requirement và practice từ PostgreSQL theo mode, kiểm assertion/provenance rồi kết hợp farm context và forecast. `resolve_stage`/`resolve_lifecycle` giữ tuổi/mốc/hình thái đúng phạm vi; `compare_requirement` kiểm unit/statistic/window; `plan_weather_care` xử lý intent/precondition; `plan_irrigation` dùng luật lập lịch có version. Đây là code Python xác định, không phải model quyết định ML/LLM.

Weather context gồm MOS ECMWF và hourly Open-Meteo riêng, giữ nguồn/interval/coverage/quality. Forecast không tự xác nhận bệnh, úng, nước vùng rễ hoặc sẵn sàng thu. Thiếu điều kiện thiết yếu giữ tham khảo có điều kiện/việc cần xác minh; sai scope hoặc bị chặn an toàn thì loại.

Context Builder tập hợp câu hỏi, Weather, evidence và kết quả engine. Published dùng biểu đạt Gemini sau hậu kiểm; reference lấy sections engine làm kết quả chuẩn và lưu biểu đạt Gemini trong trace. [Luồng request/response](../architecture/request_to_response.md) mô tả chính xác hai đường.

## 6. Trạng thái dữ liệu và giới hạn

Báo cáo kiến trúc không dùng số lượng bản ghi hoặc điểm kiểm thử để mô tả cơ chế. [Báo cáo nghiệm thu](AGRICULTURAL_ACCEPTANCE_REPORT.md) giữ tồn kho, review/release, mức bao phủ, dữ liệu đánh giá và các giới hạn. Stage/requirement/practice thiếu bằng chứng được giữ thiếu; không tạo tham số để lấp bảng. Những đường tương thích cũ không thuộc sơ đồ kiến trúc đang trình bày và không được dùng thay thế âm thầm cho request hiện tại.

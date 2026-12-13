# Báo cáo tổng quan kiến trúc hệ thống Agro-Weather

**Cập nhật theo implementation ngày 16/11/2026. Địa bàn nghiên cứu: Bình Định cũ, nay thuộc Gia Lai.**

Báo cáo mô tả hệ thống đang triển khai: xử lý tri thức nông nghiệp, hiệu chỉnh dự báo thời tiết và tạo tư vấn theo bối cảnh cây trồng. Tên file giữ ngày khởi tạo để duy trì liên kết. Các kết quả thực nghiệm được trình bày riêng ở mục 8, không dùng làm các nhánh của kiến trúc.

**Bản runtime mới nhất 16/11:** chọn bằng chứng theo ý định trước khi tạo advice plan; Gemini tổng hợp một đoạn từ plan, server hậu kiểm và dùng đoạn engine khi cần. Replay cùng forecast cho câu tưới cải xanh 15 ngày giảm 346 → 121 từ, sáu → một đoạn lý do, quyết định không đổi. Câu hỏi ghi `17/11/2026` ưu tiên hơn cửa sổ biểu đồ. Xem [nghiệm thu chất lượng lời đáp](agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md#chất-lượng-lời-đáp-và-đúng-bối-cảnh--16112026).

**Lượt hourly trước đó ngày 16/11:** sửa mất ngày ở `00:00–00:00`, khoảng “7–12 giờ”/qua đêm, tách “tuổi” khỏi “tưới”; giữ interval và scope trong `advisory_analysis`. Biểu đồ mưa dùng hai trục mm/% và đánh dấu cửa sổ Chat. Lượt đó đạt 742 tests, bảy lượt Chrome, 92 interval/16 citation; không phải kết quả kiểm thử của bản chất lượng lời đáp mới.

## 1. Mục tiêu, phạm vi và đầu ra

Agro-Weather kết hợp **Weather + Agricultural RAG + Farm Context → Agronomic Decision Engine → tư vấn có nguồn**. Người dùng cung cấp câu hỏi, cây, tuổi hoặc ngày bắt đầu theo đúng mốc, vị trí và các quan sát nếu có. Hệ thống đọc forecast đã chuẩn bị, lấy tri thức phù hợp, kiểm điều kiện áp dụng và trả lời cùng tài liệu tham khảo. Kết quả được lưu để xem lại và xuất phiếu PDF/HTML.

Năm cây trong phạm vi lấy lá là cải xanh (*Brassica juncea*), ngò rí (*Coriandrum sativum*), cải cúc (*Glebionis coronaria*), rau muống cạn (*Ipomoea aquatica*) và xà lách (*Lactuca sativa*). Mã `ngo` chỉ ngò rí. Luồng tư vấn hiện áp dụng hệ canh tác ngoài trời `upland`; DAS, DAT và DAC lần lượt là số ngày sau gieo, sau cấy/trồng và sau cắt, được giữ riêng.

Hệ thống có hai nhóm công việc. **Chuẩn bị tri thức** tiếp nhận tài liệu, xây evidence/fact, kiểm duyệt và tạo chỉ mục tìm kiếm. **Xử lý yêu cầu** đọc các dữ liệu đã có để truy xuất tri thức, kết hợp thời tiết và tạo phản hồi. Việc huấn luyện model Weather, thu forecast và nhập tài liệu chạy ngoài request chatbot.

| Thành phần | Vai trò hiện tại |
|---|---|
| Weather ML | Hiệu chỉnh forecast ECMWF bằng model MOS đã phát hành; hourly Open-Meteo là nguồn riêng |
| Agricultural RAG | Lưu chứng cứ có nguồn; cung cấp truy xuất quan hệ hoặc ngữ nghĩa theo chế độ sử dụng |
| Agronomic Decision Engine | Các luật Python xác định để giải lifecycle, so requirement và lập kế hoạch chăm sóc |
| Gemini LLM | Nhận context đã chọn để tạo biểu đạt có cấu trúc; cách sử dụng biểu đạt phụ thuộc chế độ |
| React/FastAPI | Hỏi đáp, xem Weather, lịch sử và phiếu tư vấn theo quyền tài khoản |

## 2. Kiến trúc tổng thể hệ thống

### 2.1 Hai luồng trong một kiến trúc

Giao diện người dùng hiện có một luồng tư vấn tự động; cây/tuổi/vị trí và hội thoại dùng chung giữa Weather và Chat. Không có form chọn mode. Các nhánh reference/published dưới đây mô tả contract backend; published được giữ cho API tương thích/quản trị. Xem [kiểm chứng UI nhiều lượt](agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md#chat-đơn-giản-và-hội-thoại-nhiều-lượt--16112026).

Hình 1 thể hiện đường chuẩn bị tri thức và đường xử lý câu hỏi. Hai nhánh `reference` và `published` là lựa chọn sử dụng tri thức trong cùng hệ thống. Nhánh Weather biểu diễn dữ liệu đã được worker chuẩn bị cho request; model MOS không chạy lại khi người dùng hỏi.

```mermaid
%%{init: {"flowchart": {"htmlLabels": false, "wrappingWidth": 270, "nodeSpacing": 24, "rankSpacing": 44, "curve": "linear", "padding": 14, "subGraphTitleMargin": {"top": 8, "bottom": 28}}}}%%
flowchart TB
  subgraph KP["KNOWLEDGE PREPARATION"]
    direction LR
    DS["Document Sources<br/>PDF, Web, DOCX, TXT"] --> DX["Document Extraction<br/>Trích text và vị trí trang/section"]
    DX --> SEG["Evidence-based Segmentation / Chunking<br/>Chọn excerpt theo manifest<br/>Đối chiếu nguyên văn và locator"]
    SEG --> FC["Evidence / Fact Construction<br/>Liên kết bằng chứng, phát biểu<br/>cây, tuổi/giai đoạn và điều kiện"]
    FC --> KPG[("PostgreSQL — Knowledge<br/>Tri thức có cấu trúc<br/>và metadata nguồn")]
    DX --> DOCS[("MinIO — Documents<br/>Tài liệu gốc và text trích xuất")]
    KPG --> RP["Review / Publish<br/>Duyệt nội dung được phép<br/>đưa vào chỉ mục ngữ nghĩa"]
    RP --> PE["Embedding Model<br/>intfloat/multilingual-e5-base<br/>passage: text → vector 768 chiều"]
    PE --> QD[("Qdrant — Vector Database<br/>Vector, text và metadata nguồn<br/>Cosine similarity")]
  end
  subgraph UP["USER REQUEST PROCESSING"]
    direction TB
    UI["React User Interface<br/>Câu hỏi, cây, tuổi/mốc, vị trí"] --> API["FastAPI / ChatService<br/>Xác thực request<br/>Chuẩn hóa câu hỏi và context"]
    API --> KR["Knowledge Retrieval<br/>Chọn phương pháp truy xuất<br/>theo advisory_usage_mode"]
    KR --> MODE{"Chế độ sử dụng tri thức?"}
    MODE -->|"reference — mặc định"| SQL["SQL Evidence Retrieval<br/>Lọc cây, hệ, release<br/>Kiểm excerpt và nguồn gốc"]
    MODE -->|"published"| QE["Query Embedding<br/>intfloat/multilingual-e5-base<br/>query: question → vector 768 chiều"]
    QE --> VS["Vector Search — Qdrant<br/>Cosine; tối đa 18 ứng viên/nhóm<br/>Lọc và gộp còn tối đa 6 fact (k = 6)"]
    SQL --> RE["Retrieved Evidence<br/>Text phù hợp, phạm vi áp dụng<br/>và thông tin nguồn/citation"]
    VS --> RE
    API --> SL["Structured Knowledge Loader<br/>Nạp profile, stage, requirement<br/>và practice đủ cổng theo mode"]
    SL --> DE["Agronomic Decision Engine<br/>Luật Python xác định<br/>Lifecycle, care, lịch theo forecast<br/>Reference: tạo advice plan"]
    API -->|"farm context đã chuẩn hóa"| DE
    RE -->|"published: context evidence"| CB["Context Builder — ChatService<br/>Reference: câu hỏi + advice plan<br/>Intent, lý do, Weather chọn lọc<br/>Published: context evidence"]
    RE -->|"reference: lọc ý định + bối cảnh"| DE
    DE --> CB
    API -->|"câu hỏi và bối cảnh"| CB
    CB --> GM["Gemini LLM<br/>gemini-3.1-flash-lite (mặc định)<br/>Plan/context → đoạn tổng hợp"]
    GM -->|"đoạn tổng hợp để hậu kiểm"| RV["Response Validation / Presentation<br/>Nguồn, citations, action và giới hạn<br/>Kiểm quyết định, số liệu, phạm vi"]
    DE -->|"quyết định cố định; đoạn dự phòng"| RV
    RV --> FR["Final Response<br/>Chatbot và tài liệu tham khảo<br/>Lưu kết quả cho lịch sử/PDF"]
    EC["ECMWF Open Data<br/>GRIB → feature khí tượng"] --> WM["Weather ML Model — MOS<br/>HistGradientBoosting<br/>Feature → forecast hiệu chỉnh"]
    WM --> WPG[("PostgreSQL — Forecast<br/>Forecast theo run, điểm lưới<br/>thời gian và khoảng tích lũy")]
    OM["Hourly Open-Meteo<br/>Dự báo theo giờ"] --> HMO[("MinIO — Hourly Snapshots<br/>Dữ liệu hourly và provenance")]
    WPG --> WC["Weather Context<br/>ECMWF MOS + hourly Open-Meteo<br/>Nguồn, interval, coverage, quality"]
    HMO --> WC
    API -->|"vị trí và cửa sổ được hỏi"| WC
    WC --> DE
    WC --> CB
  end
  KPG -->|"SQL records đúng scope"| SQL
  DOCS -->|"bản nguồn để đối chiếu"| SQL
  KPG -->|"tri thức có cấu trúc"| SL
  VS -->|"query vector + filters"| QD
  QD -->|"text + score + metadata"| VS
  classDef model fill:#e9f0fc,stroke:#4a6692,color:#172b48
  classDef store fill:#edf4f2,stroke:#53776a,color:#173c2f
  classDef rule fill:#fff2df,stroke:#a57935,color:#513817
  class PE,QE,WM,GM model
  class KPG,DOCS,QD,WPG,HMO store
  class DE rule
```

**Hình 1. Kiến trúc hệ thống đang triển khai.** Các ô model được tách khỏi kho dữ liệu và Decision Engine. PostgreSQL Knowledge/Forecast là hai nhóm dữ liệu trong cùng hệ quản trị; MinIO Documents/Hourly là hai nhóm object trong cùng dịch vụ lưu trữ. Query Embedding và Vector Search chỉ thuộc nhánh published. Mũi tên đi hai chiều giữa Vector Search và Qdrant biểu diễn gửi truy vấn và nhận kết quả.

**Đọc ô tìm kiếm trong sơ đồ:** `top-k` là giới hạn số kết quả tri thức được lấy ra; `k = 6` nghĩa là **chọn tối đa 6 phát biểu có bằng chứng (fact/evidence) để đưa sang bước xây context**. Luồng published là: câu hỏi → E5 mã hóa thành vector → tìm trong Qdrant `agro_knowledge_v2` → lấy tối đa 18 ứng viên mỗi nhóm tuổi/giai đoạn/kiến thức chung → lọc điều kiện, ưu tiên nhóm và loại trùng → giữ tối đa 6 fact tổng cộng. Số này đếm phát biểu kèm đoạn chứng cứ, không đếm tài liệu hoặc hành động. Nhánh reference mặc định truy xuất PostgreSQL và kiểm nguồn, không dùng bước top-k vector này.

Ở mode reference, engine phân loại ý định và lọc bằng chứng trước khi dựng `advice_plan` gồm quyết định, lý do, Weather cần dùng, điều kiện và citation. Gemini viết một đoạn tổng hợp từ plan; server giữ nguyên kết luận và hậu kiểm số liệu/nguồn/phạm vi/độ dài. Nội dung vi phạm dùng đoạn dự phòng từ engine; không đưa raw corpus cho Gemini tự quyết định. Nhánh published giữ truy xuất vector và hậu kiểm riêng; không phải mọi câu hỏi đều chạy vector search. Xem [nghiệm thu chất lượng lời đáp](agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md#chất-lượng-lời-đáp-và-đúng-bối-cảnh--16112026).

Bản SVG của cùng sơ đồ để phóng to: [system-overview.svg](architecture/assets/system-overview.svg). Mermaid ở trên là nguồn chỉnh sửa chuẩn của hình.

### 2.2 Phân biệt các model và cơ chế

| Thành phần | Implementation thực tế | Input → output |
|---|---|---|
| **Weather ML Model** | Họ `scikit-learn` HistGradientBoosting trong artifact MOS đang pin; sáu regressor cho biến không mưa, các head mưa và calibration | Feature khí tượng của forecast ECMWF → giá trị hiệu chỉnh và đầu ra xác suất mưa theo contract |
| **Embedding Model** | `intfloat/multilingual-e5-base` qua SentenceTransformer; vector chuẩn hóa **768 chiều** | `passage: <evidence.statement>` khi index; `query: <question>` khi tìm → vector |
| **Gemini LLM** | Adapter `gemini.py`; cấu hình `GEMINI_MODEL`, mặc định `gemini-3.1-flash-lite`, fallback `gemini-3.5-flash-lite` | Context có câu hỏi, tri thức, Weather, kết quả engine và giới hạn → biểu đạt cấu trúc |
| **Decision Engine** | Code Python xác định trong `decision.py`, `lifecycle.py`, `planning.py` | Farm context + Weather + tri thức đủ điều kiện → stage, phép so sánh, kế hoạch, action và lý do |

Tên Gemini ở bảng là giá trị mặc định trong cấu hình; model thực sự sử dụng được lưu trong trace. Embedding chỉ mã hóa văn bản, không tạo forecast hoặc quyết định thao tác. Decision Engine không có bước huấn luyện một model ML/LLM riêng. E5 mặc định chạy local; adapter embedding service là tùy chọn triển khai, không phải bước bắt buộc mới trong kiến trúc.

Cấu hình backend local được đối chiếu khi biên soạn cũng dùng E5 nêu trên, dimension 768, embedding local, collection `agro_knowledge_v2`, top-k 6 và Gemini `gemini-3.1-flash-lite`. Danh tính Weather đang chạy khớp artifact được pin ở mục 3.1.

### 2.3 Ba kho dữ liệu và dữ liệu trao đổi

| Kho | Dữ liệu giữ | Cách dùng trong luồng |
|---|---|---|
| **PostgreSQL** | Nguồn/phiên bản/evidence/fact; profile, stage, requirement, practice; forecast; tài khoản, hội thoại và response snapshot | SQL theo scope và quan hệ nguồn; đọc forecast theo run/grid/window; lưu kết quả chuẩn |
| **MinIO** | File tài liệu gốc/text trích xuất; GRIB, snapshot hourly và provenance | Trích xuất/đối chiếu nguồn; worker thu Weather; API đọc hourly đã chuẩn bị |
| **Qdrant** | Vector và payload gồm text, ID nguồn/evidence/fact, locator, crop/system/age/release/status | Similarity search bằng query vector với metadata filters; không thay file gốc hoặc quan hệ PostgreSQL |

Collection tri thức dùng cho đường published hiện tại là `agro_knowledge_v2`, khoảng cách **Cosine**; database ứng dụng theo Compose là `agro`, bucket MinIO do `S3_BUCKET` cấu hình. Những tên triển khai này định danh nơi lưu dữ liệu, không biểu diễn các thế hệ kiến trúc song song. Redis phục vụ cache/điều tiết request; nó không là nguồn tri thức chuẩn.

### 2.4 Ánh xạ từ thành phần sang mã nguồn

| Thành phần | File/nhóm file |
|---|---|
| Extraction, segmentation, evidence/fact và publish | `pipelines/knowledge/ingest.py`, `pipelines/knowledge/agro_rag_v2.py` |
| Passage/query embedding | `backend/app/services/rag/retrieval.py`: `get_embedder`, `encode_passages`, `encode_query` |
| Vector retrieval/filter/top-k | `backend/app/services/agro_rag_v2/retrieval.py` |
| SQL/source gate và tri thức cấu trúc | `backend/app/services/agronomy/knowledge.py` |
| Lifecycle, requirement, care planning | `backend/app/services/agronomy/{decision,lifecycle,planning}.py` |
| Context, biểu đạt và hậu kiểm | `backend/app/services/chat/service.py`, `agronomy/presentation.py`, `llm/gemini.py` |
| Weather model và context | `pipelines/weather/{operational,candidate_inference,import_forecast}.py`; `backend/app/services/{weather,hourly_weather}/` |
| UI và response lưu | `frontend/src/pages/{chat-page,conversations-page}.tsx`; `components/{advisory-answer,source-list,weather-intelligence-dashboard}.tsx` |

## 3. Nhánh Weather: chuẩn bị model và forecast

Sơ đồ phụ này phân biệt dữ liệu dùng để học/hậu kiểm với input suy luận của run mới. Nó bổ sung vai trò của ERA5 và cổng model, không lặp đường phục vụ câu hỏi ở Hình 1.

```mermaid
flowchart LR
  H["TIGGE forecast lịch sử + ERA5 nhãn"] --> GOLD["Gold Parquet<br/>Chia train/validation/test theo issue"]
  GOLD --> TRAIN["Huấn luyện và đánh giá MOS"]
  TRAIN --> ART["Artifact model và calibration<br/>Được duyệt, pin trong release manifest"]
  OD["ECMWF Open Data<br/>Run forecast mới"] --> QC["GRIB QC và feature engineering"]
  QC --> INF["Suy luận MOS bằng artifact đã pin"]
  ART --> INF
  INF --> DB["PostgreSQL: RAW/MOS<br/>run, grid, valid time, interval"]
  DB --> CHECK["Ghép cùng thời gian/lưới/khoảng<br/>Đánh giá forecast sau khi đủ nhãn"]
  ERA["ERA5T/ERA5 đến trễ"] --> CHECK
```

**Hình 2. Chuẩn bị và sử dụng model Weather.** Huấn luyện không nằm trên request. ERA5/ERA5T làm nhãn nghiên cứu/hậu kiểm; forecast đang suy luận nhận feature từ ECMWF Open Data.

### 3.1 Model và hợp đồng đầu vào

Artifact đang pin là `weather-mos-v14-c9269f2b7d46`, đường dẫn do [weather_model_release.json](../configs/weather_model_release.json) quy định. Model thuộc họ HistGradientBoosting: sáu regressor hiệu chỉnh `10u`, `10v`, `2d`, `2t`, `ssr`, `str`; bốn classifier sự kiện mưa và regressor lượng mưa có điều kiện. Calibration và ràng buộc vật lý được đóng gói cùng artifact.

Contract có 15 predictor gốc; adapter xây 41 feature chung và 59 feature cho nhánh occurrence mưa. Phạm vi là lưới 0,25°, lead 6–360 giờ cách sáu giờ. `tp`, `ssr`, `str` giữ đúng khoảng tích lũy sáu giờ cùng run. QC kiểm field/unit/step/grid và feature trước inference. Xem [contract](../configs/weather_contract.yaml), [hồ sơ model](../training/kaggle_weather/README.md).

### 3.2 Forecast phục vụ câu hỏi

Worker tải ECMWF Open Data, kiểm dữ liệu, suy luận và ghi RAW/MOS vào PostgreSQL. `WeatherContextService` lấy một run sẵn sàng, điểm lưới và giá trị giao đúng cửa sổ được hỏi. Snapshot hourly Open-Meteo được lưu và đọc riêng qua MinIO; dữ liệu này không đi qua model MOS của dự án.

Resolution giữ nguồn, thời gian, đơn vị, interval, coverage và quality; chỉ so block giao nhau hoàn chỉnh. Không điền missing bằng 0 hoặc chia một phần lượng tích lũy để giả đủ cửa sổ. Cấu hình model hiện cho phép vận hành có giới hạn; xác suất mưa chỉ tham khảo và tự động hoãn tưới bị tắt. Kết quả kỹ năng và giới hạn được trình bày ở mục 8.

## 4. Agricultural RAG: segmentation, embedding và truy xuất

### 4.1 Trích xuất tài liệu

Nguồn đi qua discovery → kiểm liên quan → kiểm nguồn. `extract_parts()` đọc PDF bằng PyMuPDF theo trang; HTML bằng BeautifulSoup; DOCX lấy paragraph; TXT đọc UTF-8. Kết quả là text và vị trí `page_or_section`. Locator cụ thể cho evidence được giữ từ manifest và kiểm trong bản nguồn. PDF không có text được báo cần OCR; pipeline không tự giả định đã có một model OCR/semantic chunking.

File gốc và text trích xuất giữ ở MinIO. PostgreSQL lưu danh tính nguồn, phiên bản và liên kết nội dung. Đọc PDF/HTML mới chỉ tạo text; bước này chưa tạo embedding và chưa công bố tri thức.

### 4.2 Evidence-based Segmentation / Chunking

Đơn vị truy xuất hiện tại được xây từ **excerpt có nguồn**, không phải chia toàn bộ text bằng cửa sổ ký tự. Người chuẩn bị manifest khai báo `statement` và `locator`; importer đối chiếu statement trong text trích xuất sau chuẩn hóa khoảng trắng/Unicode. Excerpt sai nguyên văn hoặc thiếu locator không được tạo thành evidence hợp lệ.

Importer liên kết excerpt với `AgroEvidence`, sau đó tạo hoặc liên kết `AgroFact` cùng crop, production system, tuổi/giai đoạn hoặc phạm vi chung và điều kiện. Các assertion hỗ trợ stage/requirement/practice được giữ trong payload; phát biểu chung không tự cho phép tạo hành động hay ngưỡng số mới.

| Bước | Input | Xử lý | Output |
|---|---|---|---|
| Extraction | File nguồn | Đọc text và vị trí tài liệu | Text có thể kiểm nguyên văn |
| Segmentation | Text + evidence seed trong manifest | Chọn excerpt và kiểm locator/nguyên văn | Đơn vị evidence có thể truy về nguồn |
| Fact construction | Evidence + fact draft/scope | Liên kết phát biểu, crop/system, tuổi/giai đoạn/điều kiện | Fact và quan hệ cấu trúc chờ review |
| Embedding | Evidence của fact đủ publication gate | Encode text bằng E5 | Vector cho chỉ mục ngữ nghĩa |

Importer hiện không triển khai thuật toán tự động phân đoạn theo ngữ nghĩa. Tham số chia ký tự của đường tương thích cũ không phải cơ chế segmentation chính đang mô tả ở đây.

### 4.3 Review, passage embedding và Qdrant

Chuỗi nguồn/phiên bản/evidence/fact đủ điều kiện PUBLISHED và đúng release được publisher đưa vào chỉ mục. Một point tương ứng một fact; **text thực sự được embed là `evidence.statement`**. `get_embedder().encode_passages()` thêm tiền tố `passage: `, gọi `intfloat/multilingual-e5-base` và chuẩn hóa vector 768 chiều.

Point Qdrant chứa vector cùng payload text, fact/evidence/source/version IDs, URL/locator, crop/system, age basis/range, fact scope, release và trạng thái. Trường `chunk_id` hiện dùng fact ID; tên trường này không hàm ý đã chạy một thuật toán chia đoạn tự động khác. Quyền phát hành curated còn có cổng review quyền nguồn và phạm vi dự án.

### 4.4 Hai phương pháp retrieval trong cùng hệ thống

| Thuộc tính | `reference` — mặc định | `published` |
|---|---|---|
| Phương pháp | SQL evidence retrieval + rule filtering | Semantic retrieval bằng query embedding và Qdrant, kết hợp kiểm nguồn phía server |
| Cách lấy nội dung | `load_knowledge(reference)` chọn record/fact/practice theo crop/system/release | Câu hỏi được bổ sung topic anchors khi phù hợp; `encode_query()` thêm `query: ` và sinh vector chuẩn hóa 768 chiều bằng cùng E5 |
| Lọc/chọn | Kiểm trạng thái, raw snapshot MinIO, nguyên văn/locator/assertion; matcher xét intent và điều kiện | Cosine search với filter active/publication/release/crop/system/fact scope/age; ưu tiên AGE_SPECIFIC, stage có căn cứ, rồi CROP_GENERAL; loại trùng và trả tối đa 6 fact/evidence (`top-k = 6`) |
| Dữ liệu nhận | Record có statement, phạm vi, nguồn và điều kiện | Text evidence, similarity score, ID nguồn/fact/evidence và locator |
| Vai trò vector | Không encode query hoặc gọi search Qdrant | Có Query Embedding và Vector Search |

**Top-k = 6 nghĩa là retriever trả tối đa sáu fact kèm evidence phù hợp sau lọc và loại trùng.** Đơn vị đếm là fact/evidence; một tài liệu có thể cung cấp nhiều fact, còn hành động chăm sóc được engine chọn ở bước sau. Nếu chỉ có ít nội dung đạt điều kiện thì trả ít hơn sáu.

Ví dụ minh họa cách đếm: hai tài liệu có thể cung cấp sáu fact được chọn; khi đó kết quả là sáu fact từ hai tài liệu. Nếu chỉ ba fact qua bộ lọc thì trả ba. Đây là ví dụ giải thích cấu hình, không phải số liệu của một lượt hỏi thực tế.

Cụ thể, với cấu hình `RAG_V2_TOP_K=6`, mỗi nhóm truy xuất yêu cầu Qdrant tối đa `3 × 6 = 18` ứng viên, xếp hạng bằng Cosine trong nhóm đã lọc metadata. Server kiểm tuổi, payload, ngưỡng điểm và nguồn, giữ tối đa sáu ứng viên hợp lệ mỗi nhóm. Sau đó gộp theo thứ tự **AGE_SPECIFIC → STAGE_SPECIFIC khi có stage được xác lập → CROP_GENERAL**, loại trùng fact ID và dừng ở tối đa sáu kết quả tổng cộng. Do có thứ tự ưu tiên nhóm, kết quả cuối không đơn thuần là sáu điểm Cosine cao nhất trên toàn collection. Các kiểm tra topic/provenance tiếp theo còn có thể loại thêm. Giới hạn này thuộc nhánh published; reference dùng SQL và matcher riêng.

Các cấu trúc cho Decision Engine được nạp từ PostgreSQL theo cùng mode, có kiểm assertion/provenance. Vì vậy nhánh published có cả semantic evidence cho context và structured knowledge cho engine; không chuyển điểm Cosine thành quyết định canh tác. REJECTED/SUPERSEDED bị chặn ở mọi mode. Reference có thể đọc REVIEW_REQUIRED sau kiểm kỹ thuật, không đổi trạng thái thành đã duyệt.

## 5. Từ câu hỏi người dùng đến câu trả lời

| Bước | Input và xử lý | Output |
|---|---|---|
| 1. React → API | Câu hỏi, cây, tuổi/mốc/ngày bắt đầu, vị trí, mode và cửa sổ nếu chọn từ Weather | Request đã xác thực và validate |
| 2. Chuẩn hóa context | ChatService nhận diện intent, kiểm age basis/tuổi/ngày bắt đầu; chuyển giờ địa phương sang UTC | Farm context và cửa sổ nửa mở của ngày được hỏi |
| 3. Weather và retrieval | Đọc MOS/hourly; truy xuất theo nút mode ở Hình 1 | Weather context và evidence/structured records phù hợp |
| 4. Decision Engine | Kiểm lifecycle, requirement, care conditions, forecast quality | Kế hoạch, action/tham khảo có điều kiện, lý do và evidence IDs |
| 5. Context Builder | Gộp câu hỏi, dữ liệu Weather, nội dung được chọn, kết quả engine và giới hạn | Context giới hạn cho biểu đạt |
| 6. Gemini | Tạo biểu đạt cấu trúc nếu provider khả dụng; không thêm forecast/nguồn ngoài context | Biểu đạt và trạng thái provider |
| 7. Validation/Presentation | Áp dụng quy tắc của mode, kiểm nguồn/citation/quote/action và giới hạn | Final response chuẩn được phép hiển thị |
| 8. Lưu và trả | Lưu hội thoại, exact response snapshot và execution trace | Chatbot có nguồn, lịch sử và đầu vào xuất phiếu |

Published thực hiện Weather và semantic retrieval song song trong ChatService. Reference đọc Weather song song rồi chạy engine/knowledge loader. Tính song song này chỉ thay đổi cách điều phối, không thay ý nghĩa nguồn dữ liệu.

### Khác biệt hiện có cần đọc đúng

**Retrieval chưa hợp nhất:** mode reference mặc định dùng SQL và kiểm snapshot; mode published dùng E5/Qdrant cho evidence. Đây là hai phương pháp của cùng hệ thống, không phải hai thế hệ kiến trúc được triển khai cạnh tranh. Không thể mô tả mọi request là vector RAG nếu không thay implementation.

**Phân tích có nguồn ở reference:** `agronomy/explanation.py` chọn bằng chứng đúng ý định, sau đó tạo một đoạn kết nối nguyên tắc chăm sóc với forecast và quyết định đã chốt trong plan. Câu tưới không kéo theo mốc đem cấy, phân bón, thu hoạch hoặc sâu bệnh. Chỉ số hourly đầy đủ vẫn giữ ở analysis/trace; lời đáp chỉ chọn số liệu cần cho kết luận. Giai đoạn thiếu bằng chứng giữ chưa xác định. Gemini được viết lại lời giải thích nhưng không thêm quyết định, số liệu, nguồn, liều hoặc stage. Cổng thực hành và publication không thay đổi.

Người dùng dùng `/chat`, trợ lý ở `/weather` và lịch sử tại `/conversations`. Vị trí/cửa sổ chọn trên dashboard được server đọc lại từ nguồn chuẩn. Context không có đất/cảm biến/lịch sử tưới; forecast không tự xác nhận triệu chứng, úng, số lá hoặc sẵn sàng thu.

## 6. Decision Engine: cơ chế luật và điều kiện áp dụng

Decision Engine dùng các phép so sánh, matching và luật `if/elif` trong Python. `resolve_stage`/`resolve_lifecycle` xử lý tuổi và hình thái; `compare_requirement` kiểm tương thích metric/unit/statistic/window/scope; `plan_weather_care` chọn care theo intent/precondition; `plan_irrigation` phân loại cơ hội lập lịch theo forecast. Những hàm này không được gọi là model học máy quyết định.

```mermaid
flowchart TB
  IN["Farm context + Weather + knowledge đủ cổng"] --> S["Kiểm scope, tuổi/mốc và lifecycle"]
  S --> ENV["So requirement khi cùng đơn vị<br/>statistic, window và phạm vi"]
  S --> CARE["Match care theo intent, sự kiện<br/>phương pháp và precondition"]
  CARE --> BAD{"Sai scope, mâu thuẫn hoặc bị chặn?"}
  BAD -->|"Có"| EX["Loại, giữ lý do trong trace"]
  BAD -->|"Không"| COND{"Đủ điều kiện thiết yếu?"}
  COND -->|"Chưa"| REF["Tham khảo có điều kiện<br/>và việc cần xác minh"]
  COND -->|"Đủ"| ACT["Thao tác trong giới hạn nguồn"]
  IN --> W["Kiểm độ phủ, chất lượng và<br/>bất đồng forecast trong cửa sổ"]
  W --> PLAN["Lập kế hoạch có điều kiện<br/>hoặc chờ forecast đủ căn cứ"]
  ENV --> OUT["Kết quả engine có evidence và giới hạn"]
  REF --> OUT
  ACT --> OUT
  PLAN --> OUT
```

**Hình 3. Cổng lựa chọn và điều kiện của engine.** Hình này giải thích khi nào giữ thao tác, giữ tham khảo hoặc loại nội dung; nó bổ sung cơ chế bên trong khối engine của Hình 1.

Policy care hiện là `intent-and-evidence-care-v2`; policy lập lịch là `forecast-scheduling-v2`. Các mốc trong policy là heuristic lập lịch, không phải ngưỡng sinh lý hay phép tính nhu cầu nước. Thiếu dữ liệu thiết yếu trong cửa sổ hoặc chất lượng thấp giữ kế hoạch mở; thiếu ngữ cảnh bổ trợ trước/sau giữ thiếu, không điền 0.

Kết quả lịch gồm `IRRIGATION_FAVORED`, `DEFER_IRRIGATION_FAVORED`, `NO_ADDITIONAL_IRRIGATION_PLANNED`, `MONITOR_FORECAST`. Chúng mô tả việc giữ/dời/chưa lên lịch/chờ thông tin, không là lệnh điều khiển tưới. Requirement/practice cụ thể cần bằng chứng đúng phạm vi; không suy liều, ETc, cân bằng nước hoặc stress từ một giá trị khí tượng đơn lẻ.

Observation tuổi/hình thái, khoảng stage sinh học, mốc quản lý và harvest window được tách riêng. Không đổi DAS/DAT/DAC hoặc lấy mốc tỉa/thu hoạch thành một khoảng stage. Stage chưa xác nhận vẫn có thể có tham khảo chăm sóc với điều kiện rõ ràng. Câu “nếu mưa lớn” không tạo forecast mưa lớn; cây sau gieo không nhận thao tác trước trồng chỉ vì cùng loài.

## 7. Kiểm phản hồi, lưu kết quả và phiếu tư vấn

Server kiểm phạm vi nội dung, nguồn/locator, citation/quote và action theo đường xử lý của mode. Public response chỉ giữ context được chọn; trace nội bộ giữ thông tin cần đối chiếu. Reference label, giới hạn áp dụng và điều kiện cần kiểm tra được diễn đạt bằng tiếng Việt; không xuất nguyên JSON điều kiện trong lời khuyên.

`ChatResponse` cuối được lưu nguyên trong AdviceTrace và metadata message. Thẻ trả lời dùng chung ở Chat, lịch sử và trợ lý Weather; đổi mode cho câu hỏi tiếp theo không đổi nhãn của response đã lưu. Nguồn mở URL gốc.

```mermaid
sequenceDiagram
  actor U as Chủ hội thoại hoặc Admin
  participant API as Document API
  participant PG as PostgreSQL
  participant R as PDF/HTML renderer
  U->>API: GET advisory document với session và trace_id
  API->>PG: Kiểm quyền hội thoại, đọc response_snapshot
  alt Không đủ quyền hoặc thiếu snapshot
    API-->>U: 401, 404 hoặc 409 theo trường hợp
  else Hợp lệ
    PG-->>API: Nội dung, nguồn, locator và metadata đã lưu
    API->>R: Render từ cùng kết quả chuẩn
    R-->>API: PDF/HTML tiếng Việt
    API-->>U: Phiếu tư vấn riêng tư
  end
```

**Hình 4. Đường xuất phiếu từ kết quả đã lưu.** Xuất PDF/HTML không gọi lại Weather/Gemini, không dựng citation mới và không phân phối PDF nguồn. Đây là đường đọc sau request, bổ sung cho đầu ra ở Hình 1.

## 8. Kết quả đánh giá và phạm vi kết luận

Số Weather dưới đây giữ nguyên cohort/phương pháp đã lưu. Chúng không phải lượt chấm mới ngày 16/11. Phần 8.5 cập nhật kiểm tra chức năng nông nghiệp; không gộp các cohort thành một “độ chính xác toàn hệ thống”.

### 8.1 P1: frozen TIGGE–ERA5 test 2023

Tập test cố định có **394.200 cặp cho mỗi biến**. Bảng giữ RMSE theo đơn vị vật lý của từng biến để người đọc có thể thấy mức sai số thực, thay vì chỉ nhìn phần trăm cải thiện. Cột MOS là đầu ra sau guard vật lý.

*Bảng Weather 1. RMSE trên frozen test TIGGE–ERA5 năm 2023; skill tính so với RAW.*

| Target              |  RAW RMSE | MOS constrained RMSE | Skill vs RAW | Lưu ý                                      |
| ------------------- | --------: | -------------------: | -----------: | -------------------------------------------- |
| `10u` m/s         |     1,533 |                1,246 |      +18,74% | 60/60 lead tốt hơn RAW.                    |
| `10v` m/s         |     1,796 |                1,506 |      +16,18% | 60/60 lead.                                  |
| `2d` K            |     1,336 |                1,141 |      +14,61% | 60/60 lead.                                  |
| `2t` K            |     1,741 |                1,160 |      +33,39% | 60/60 lead.                                  |
| `ssr` J m⁻²/6 h | 1.381.346 |            1.192.740 |      +13,65% | **30/60 lead xấu hơn RAW.**          |
| `str` J m⁻²/6 h |   316.741 |              236.858 |      +25,22% | 60/60 lead.                                  |
| `tp` mm/6 h       |     4,015 |                2,700 |      +32,74% | Amount gain không đồng nghĩa event gain. |

Ở mức gộp, cả bảy biến đều có RMSE thấp hơn RAW. Phần bức xạ `ssr` cho thấy vì sao cần xem thêm từng lead: **30/60 lead** của biến này lại xấu hơn. Kết quả mưa còn có sự đánh đổi rõ hơn. Tại ngưỡng ≥0,1 mm/6 giờ, POD tăng **0,778 → 0,953**, nhưng FAR cũng tăng **0,229 → 0,381**, CSI giảm **0,632 → 0,601**, ETS giảm **0,308 → 0,106** và số báo động giả tăng **52.048 → 131.595**. Mưa có RMSE thấp hơn vì thế chưa phải căn cứ để mở chức năng tự động hoãn tưới. [Bảng P1](weather/mos_validation/P1_skill_summary.csv) · [bảng sự kiện mưa](weather/mos_validation/P1_precipitation_metrics.csv) · [phân tích P1](weather/mos_validation/P1_FORECAST_SKILL_EVALUATION.md).

### 8.2 P2: ET0 và điều kiện nguồn chung

P2 kiểm tra xem cải thiện ở biến khí tượng có còn thấy được sau khi tính ET0 hay không. Trên **91.980 ngày dự báo** đủ bốn block, RMSE ET0 của RAW/MOS/MOS có ràng buộc lần lượt là **0,944/0,792/0,792 mm/ngày**; MAE là **0,686/0,584/0,583**, bias là **+0,066/−0,005/+0,008**. Mức giảm RMSE của MOS có ràng buộc so với RAW là **16,14%**. Đây vẫn là so sánh với ET0 suy dẫn từ ERA5, chưa phải đo đạc tại ruộng. Với một số điều kiện nhiệt độ chung, CSI của xà lách >25°C tăng **0,776 → 0,864**, và của rau muống cạn ngoài 25–30°C tăng **0,687 → 0,753**; các điều kiện này không được diễn giải thành ngưỡng stress theo DAS. [Bảng ET0](agro_weather/P2_et0_comparison.csv) · [phân tích P2](agro_weather/P2_AGRO_WEATHER_EVALUATION.md).

### 8.3 V14: kiểm định trực tiếp ECMWF Open Data–ERA5/ERA5T

Đây là phép thử gần hơn với nguồn dữ liệu phục vụ thực tế: năm issue ECMWF Open Data cuối tháng 10/2026 được ghép ERA5/ERA5T, cho **2.430 cặp mỗi biến** ở lead 6–186 giờ. Cohort này độc lập về nguồn và quy mô với tập TIGGE–ERA5 của P1; bảng kết quả được đọc riêng.

*Bảng Weather 2. RMSE của V14 trên cohort ECMWF Open Data–ERA5/ERA5T ban đầu.*

| Target              |  RAW RMSE | V14 RMSE | Skill vs RAW |
| ------------------- | --------: | -------: | -----------: |
| `10u` m/s         |    1,0352 |   0,6867 |      +33,66% |
| `10v` m/s         |    1,2622 |   0,9084 |      +28,03% |
| `2d` K            |    1,1079 |   0,7719 |      +30,33% |
| `2t` K            |    1,7754 |   0,8165 |      +54,01% |
| `ssr` J m⁻²/6 h | 1.082.271 |  643.762 |      +40,52% |
| `str` J m⁻²/6 h |   261.763 |  221.082 |      +15,54% |
| `tp` mm/6 h       |    1,8447 |   1,3129 |      +28,83% |

V14 giảm RMSE ở cả bảy biến trong cohort này, nhưng phát hiện mưa vẫn là điểm nghẽn. Rain head tăng CSI từ **0,613 → 0,780** ở ngưỡng 0,1 mm và **0,444 → 0,471** ở 1 mm so RAW/V12; ở ngưỡng ≥5 mm, hệ thống có **0 hit và 55 miss** (POD=0). Brier skill của V14 là **−0,1487**, AP **0,0271**. Không có sự kiện ERA5 ≥10 mm trong cohort đầu, nên ngưỡng ấy được ghi `NOT_EVALUATED`, không được xem là đạt hay không đạt. [Bảng theo biến](weather/mos_validation/OPEN_DATA_MOS_VS_ERA5_metrics_by_target.csv) · [phân tích Open Data](weather/mos_validation/OPEN_DATA_MOS_VS_ERA5.md).

### 8.4 Candidate ngày 07/11 và V15

Biên bản [candidate ngày 07/11](../data/weather/candidate_artifacts/full_20261107/evaluation_with_previous/candidate_acceptance.json) ghi `BLOCKED`. Sáu trong bảy biến qua gate RMSE/MAE, nhưng `2d` có RMSE skill so với MOS trước đó **−0,4387%**; các gate mưa ở 0,1/5/10 mm và kiểm SSR đêm/gần zero cũng thất bại. Đây là ví dụ cho thấy tiêu chí phát hành xét nhiều chiều, không chỉ RMSE gộp. Biên bản này không mô tả trạng thái đang chạy của V14.

V15 được đánh giá đầy đủ trên frozen set nhưng vẫn `BLOCKED`: `tp` RMSE/MAE kém V14, dù nhánh nhận diện sự kiện lịch sử tốt hơn ở một số ngưỡng. Trên phần shadow Open Data mở rộng, V15 bỏ lỡ **145/145** sự kiện ≥5 mm; V14 và V15 cùng bỏ lỡ năm sự kiện ≥10 mm, còn false alarms ở 5 mm tăng từ **19 lên 30** với V15. Tập 2025–2026 đã được xem và dùng nhiều lần trong phát triển, nên muốn quyết định promotion cần một cohort thu sau khi chốt model và gate. [V15 gate](../data/weather/candidate_artifacts/full_20261112_v15/evaluation_vs_v14/candidate_acceptance.json) · [trạng thái dự án](../README.md#current-status).

### 8.5 Agricultural RAG và tư vấn: bằng chứng mới ngày 16/11

| Phép kiểm      | Kết quả đã lưu                                                                                            | Kết luận cho phép                                           |
| ---------------- | -------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------- |
| Hồi quy         | 701 passed, 2 skipped; typecheck/build và Docker backend/frontend đạt                                       | Chức năng/code trong phạm vi bài kiểm                     |
| API thật        | 10 reference + 10 published; MOS PostgreSQL và hourly thật cho 17/11                                         | Xác thực, dữ liệu, mode và lưu kết quả hoạt động    |
| Audit            | 20/20 response snapshot khớp API; 35 citation, 17 liên kết practice; 0 lỗi                                 | Truy đầu ra về DB/snapshot/nguồn                           |
| Gemini           | 10/10 reference nhận response; model/biểu đạt lưu trace                                                   | Provider đã chạy; engine giữ kết quả cuối               |
| Browser/PDF      | Chat/history/Weather, desktop/tablet/mobile, reduced motion; năm phiếu 1–2 trang kiểm text/font/URL/layout | UI/tải phiếu hoạt động ở các ca đã kiểm              |
| Human evaluation | 0 ca do người chấm; metric nông học giữ null                                                             | Chưa kết luận độ đúng nông học/hiệu quả tại ruộng |

Replay trên **đúng 20 forecast cũ**: hành động lệch intent/mâu thuẫn 126 → 0; chỉ theo dõi forecast 20 → 0; kế hoạch có hướng và điều kiện 0 → 20; hiển thị 17 tham khảo nguồn và 19 bước kiểm tra/lập kế hoạch. Bộ input tối thiểu này có 0 practice đủ mọi điều kiện để tự thực hiện. Đây là kết quả matcher/policy, không là điểm chuyên gia.

Bộ 150 tình huống trước đó chạy `150 × 2 mode × 3 baseline = 900 lượt`, cố định input/clock/DB, 0 lỗi cổng kỹ thuật. Hai mode cũ là **Admin Preview/published**, không phải reference mới. 20 lượt engineering hourly giả lập được tách riêng. Dataset có output/file chấm, nhưng chưa chấm mù bởi người thật. P3/P4 cũ dùng nhãn tạm thời không trở thành expert evaluation. [Nghiệm thu chi tiết](agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md).

Bằng chứng local: [result](../.runtime/reference_advisory/delivery/result.json), [câu trả lời và phiếu](../.runtime/reference_advisory/delivery/answers.html), [fair replay](../.runtime/reference_advisory/replay.json), [hồi quy](../.runtime/reference_advisory/regression_release_check.log). `.runtime/` bị Git bỏ qua, chỉ mở trên máy có artifact. [Đối chiếu cũ](../.runtime/agronomy_eval/answers_comparison.html) ghi Preview/published theo chính sách cũ, không mô tả reference hiện tại.


## 9. Triển khai, giới hạn và công việc tiếp theo

### 9.1 Thành phần triển khai hiện tại

React/Vite phục vụ qua frontend; FastAPI xử lý API; PostgreSQL, MinIO và Qdrant có trách nhiệm dữ liệu riêng như mục 2.3. Các worker Weather/knowledge và tác vụ hậu kiểm chạy ngoài request. Docker Compose và cấu hình ứng dụng định nghĩa kết nối; thông tin bí mật nằm trong `.env`/secret, không đưa vào báo cáo.

```powershell
docker compose build backend frontend
docker compose up -d postgres redis minio qdrant backend frontend
docker compose --profile workers up -d pipeline weather-scheduler
```

Frontend local `http://localhost:8080`, backend `http://localhost:8000`. Khởi động container không tự tạo tri thức PUBLISHED hoặc chạy lại importer/publisher. Cây mã nguồn, biến môi trường và lệnh đầy đủ ở [README](../README.md). [Request/response](architecture/request_to_response.md) mô tả contract, xử lý lỗi và quyền; [kiến trúc tri thức](agro_rag/AGRICULTURAL_KNOWLEDGE_ARCHITECTURE.md) giải thích quan hệ evidence/fact và retrieval.

### 9.2 Giới hạn hiện tại và bước tiếp theo

Kiểm kỹ thuật nguồn và chức năng chưa thay thẩm định nông học riêng Gia Lai. Các stage sinh học/requirement/practice đã công bố còn thiếu; reference giữ trạng thái chờ review và điều kiện áp dụng. Curated chưa active; cần người thật duyệt nội dung, phạm vi và quyền trước khi phát hành. Kiểm kê, bảo toàn dữ liệu và bằng chứng nghiệm thu nằm ở [báo cáo nghiệm thu nông nghiệp](agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md).

Weather cần thêm cohort prospective đa mùa, lead dài và sự kiện mưa đủ để chấm; hourly có phép kiểm riêng. Tư vấn cần human labels và chấm các baseline trên cùng input/forecast; hiệu quả ngoài đồng cần outcome thực địa. Việc hợp nhất SQL/vector retrieval hoặc dùng cùng cơ chế biểu đạt giữa các mode là hướng thay đổi implementation cần thiết kế và kiểm thử riêng, chưa được tuyên bố là đã triển khai trong báo cáo này.

**Kết luận kiến trúc:** tài liệu được trích xuất và chọn excerpt có nguồn, dựng evidence/fact, lưu quan hệ ở PostgreSQL và bản gốc ở MinIO; phần được công bố được embed bằng E5 vào Qdrant. Câu hỏi chọn SQL hoặc vector retrieval theo mode, kết hợp Weather và luật engine để tạo context/biểu đạt/phản hồi chuẩn. Đây là một hệ thống với các phương pháp truy xuất có điều kiện, có đường lưu và xuất kết quả nhất quán.

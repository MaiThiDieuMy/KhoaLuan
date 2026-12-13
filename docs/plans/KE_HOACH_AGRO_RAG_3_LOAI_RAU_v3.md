# KẾ HOẠCH AGRO-RAG V3 — 3 LOẠI RAU, TÁCH BIỆT DỮ LIỆU CŨ, TRIỂN KHAI AN TOÀN

> **Trạng thái:** Bản chốt yêu cầu & kế hoạch kỹ thuật, 31/10/2026. Chưa phải báo cáo hoàn tất tải dữ liệu hay code đã được merge.  
> **Cây được chốt:** **Cải xanh** (*Brassica juncea*), **xà lách lá** (*Lactuca sativa*, phân biệt nhóm giống), **rau muống cạn** (*Ipomoea aquatica*, phân biệt gieo hạt/giâm hom).  
> **Ứng dụng:** Nông dân nhập *loại cây + số ngày tuổi + vị trí + câu hỏi*; hệ thống tự ước tính giai đoạn, tìm tri thức phù hợp, đối chiếu thời tiết/đất và nêu tác động + hành động **có dẫn nguồn**.  
> **Hạ tầng giữ nguyên:** FastAPI, PostgreSQL/Alembic, MinIO, Qdrant (kho cũ dự kiến `agri_knowledge`, kho mới `agro_knowledge_v2`), Gemini, Weather MOS/TIGGE 15 ngày, hourly API ở ngày gần, SoilGrids. **Không thêm LangGraph hoặc Neo4j.** Không xóa dữ liệu, vectors, tài liệu hoặc logic V1; cô lập trước khi tái cấu trúc.

## TÓM TẮT CÁC QUYẾT ĐỊNH ĐÃ CHỐT

| Vấn đề | Quyết định | Điều cần tránh |
|---|---|---|
| Nguồn dữ liệu | **Không giới hạn theo danh tiếng cơ quan**. Chấp nhận trang web, file PDF/CSV/XLSX, repository, phụ lục luận văn, báo cáo thử nghiệm, hướng dẫn thực địa… nếu **đúng cây, đúng nội dung gốc, kiểm tra được và hợp pháp để sử dụng**. | Không ưu ái một nguồn chỉ vì là FAO/USDA; không chép blog tổng hợp rồi xem như bằng chứng gốc. |
| Bộ dữ liệu | **Tự tổng hợp nhiều nguồn** cho một cây, theo độ tuổi/giai đoạn và vai trò từng nguồn; mỗi kết luận có provenance riêng. | Không đòi một nguồn chứa cả đời cây; không lắp ghép giá trị từ giống và điều kiện khác thành ngưỡng chung. |
| Phạm vi cây | Cố định 3 cây trên; có thể thêm nguồn bất kỳ cho 3 cây, chưa phát triển thêm loại cây mới. | Không thiên về xà lách/cải xanh chỉ vì nhiều link hơn. |
| Kiến trúc | **Hybrid RAG + bảng quan hệ chứng cứ**: PostgreSQL cho facts, tuổi, tác động, nguồn; Qdrant cho diễn giải theo ngữ nghĩa; Python đánh giá; Gemini diễn đạt. | Không dùng vector DB để lưu ngưỡng số như “chân lý”; không cho LLM tự tạo mức stress. |
| Code | **Modular monolith + ingestion worker**; mỗi module một trách nhiệm, schema/ports rõ, CLI idempotent, kiểm thử theo hợp đồng. | Không gom tất cả vào một `rag.py`/`pipeline.py` hàng nghìn dòng; không ghi đè raw. |
| Thứ tự | **P-1 kiểm kê + backup + cô lập V1** rồi mới thu thập/kiểm định V2; retrieval + evaluator sau; UI/LLM sau cùng. | Không code khuyến nghị trước khi có fact được duyệt, không xóa V1. |
| Bảo tồn hệ thống cũ | Cất riêng V1 ở đúng bảng, MinIO path và Qdrant collection; chỉ đọc khi admin chọn LEGACY. | Không trộn V1/V2 hoặc bật fallback tự động sang V1. |

---


## CHƯƠNG 0. CHUYỂN TỪ RAG CŨ SANG V2 — GIỮ NGUYÊN, KHÔNG LÀM NHIỄU

> **Tình trạng thực tế:** hệ thống RAG V1 đã hoạt động cơ bản, có dữ liệu PDF/web về ngò rí, cải cúc và những loại rau khác; tài liệu đã embedding vào Qdrant. Nhưng bộ nguồn V1 hỗn tạp, nhiều nguồn chưa đúng mục tiêu đánh giá thời tiết theo tuổi. **V1 là tài sản cần lưu giữ**, không phải dữ liệu để tái sử dụng vô điều kiện.
>
> **Chưa kiểm tra repository và kết nối máy chủ thật trong tài liệu này.** Tên collection `agri_knowledge` được lấy từ cấu hình dự án mô tả trước đó; Codex phải xác minh tên collection, bảng, bucket, jobs, cron và đường dẫn truy cập thực tế trước khi chạy bất kỳ migration nào. Không dùng tên ví dụ để thao tác phá hủy.

### 0.1. Quyết định thiết kế

**Tạo phiên bản RAG mới hoàn toàn ở cấp storage/retrieval, nhưng giữ lại API, UI, weather service, soil service và các hạ tầng chạy đúng.** V1 và V2 cùng tồn tại nhưng dữ liệu không tham gia cùng truy vấn.

| Thành phần | LEGACY / V1 (bất biến về mặt triển khai) | NEW / V2 (chỉ 3 cây) | Quy tắc cách ly |
|---|---|---|---|
| Qdrant | Collection hiện có `agri_knowledge` (tên phải kiểm kê) | Collection MỚI `agro_knowledge_v2` | Không upsert vào collection cũ; không search cả hai cùng lúc |
| Vectors | Giữ nguyên ID/vector/payload V1 | Embedding lại từ nguồn V2 đã duyệt, point IDs mới | Vectors cùng Qdrant server **không tự ảnh hưởng lẫn nhau**; chỉ query sai mới gây nhiễu |
| PostgreSQL | Giữ nguyên bảng `documents`, metadata và dữ liệu V1 đang dùng | Thêm các bảng `agro_*` theo Chương 4 (hoặc schema `agro_v2`, tùy repo) | Query V2 chỉ đọc bản ghi thuộc release V2, đã publish/approved |
| MinIO | Giữ file gốc/chunk cũ, không overwrite | Prefix mới `agro-rag/v2/raw/` + extracted/reviews | Version + SHA256; không viết cùng key V1 |
| Knowledge worker | V1 giữ code và lịch sử | Worker ingest V2 tách theo module | Đóng băng jobs **ghi tri thức V1**, không dừng weather worker hoặc các tác vụ không liên quan |
| API + admin UI | `legacy` để xem lại/đối chứng khi cần | `v2` để thử và triển khai chính | Phân tuyến theo mode; không nối câu trả lời 2 nguồn |
| Cache/log | Giữ lịch sử | Cache key + log có `rag_version`, `release_id`, `collection` | Không trả kết quả cache V1 cho request V2 |
| Catalog cây | Cây ngò, cải cúc còn ở V1 | `mustard_green`, `lettuce_leaf`, `water_spinach_land` | Cây ngoài scope V2 trả **UNSUPPORTED_CROP**, không fallback sang V1 |

**Ghi chú bản chất:** embeddings của ngò/cải cúc không làm "nhiễm" embeddings của cải xanh. Khi search vào collection mới, thuật toán chỉ xếp hạng các điểm thuộc collection mới. Nếu vẫn thấy tài liệu cũ, nguyên nhân thường là code trỏ tới collection cũ, đọc Postgres cũ, cache cũ, prompt/seed sample, hoặc worker tiếp tục ghi dữ liệu V1 vào chỗ mới.

### 0.2. Giai đoạn P-1 — BẮT BUỘC hoàn thành trước khi đổi code

**P-1a: Inventory (chỉ đọc)**. Liệt kê tất cả collection và alias Qdrant, số lượng points, vector dimension, distance, embedding model/dimension, payload keys; các đoạn code gọi client Qdrant (search, upsert, delete), lịch ingest đang chạy, bảng Postgres liên quan, bucket/prefix MinIO, API route, admin test UI, env config và cache. Xuất `docs/agro_rag/LEGACY_INVENTORY.md`. Không đoán từ bản kế hoạch.

**P-1b: Backup có thể phục hồi**. Tạo collection snapshot Qdrant (hoặc backup phù hợp deployment), backup database/schema, kiểm kê/backup MinIO raw, lưu `requirements`/model embedding, tên collection và alias riêng. Ghi checkpoint Git tag/commit. Snapshot collection **không bao gồm alias**; phải ghi alias mapping riêng. Xác thực backup tồn tại và thử restore sang tên khác hoặc môi trường test trước khi tuyên bố an toàn. Với Qdrant cluster phân tán, snapshot cần xử lý theo node/replica theo tài liệu Qdrant.

**P-1c: Freeze V1 ingest**. Xác định chính xác scheduler, worker, endpoint admin ingest nào ghi vào V1; tạm tắt riêng chúng qua cấu hình/feature flag, xác nhận counts/payload không bị thay đổi ngoài ý muốn. Tuyệt đối không tắt toàn bộ hệ thống thời tiết, MLflow, job workers chung hay xóa Qdrant volume.

**P-1d: Regression baseline**. Lưu 5–10 câu hỏi cũ và outputs hiện tại (có thể đang sai về nội dung, mục đích là đo compatibility), danh sách API endpoint và các test đang pass. V1 vẫn truy cập được ở chế độ admin sau khi chuyển.

**P-1e: Dựng V2**. Tạo collection mới, index `crop_id`, `review_status`, `release_id`, `source_id`, `production_system`, `age_basis` (chỉ những field dùng để filter), trước khi ingest. Đặt vector config theo embedding thực tế, không hardcode số chiều. Không copy hàng loạt từ legacy.

### 0.3. Cấu hình phân tuyến tuyệt đối (fail closed)

Đề xuất env (tên là **contract cần triển khai**, chưa phải biến đang có):

```dotenv
RAG_ACTIVE_VERSION=v2
RAG_LEGACY_COLLECTION=agri_knowledge
RAG_V2_COLLECTION=agro_knowledge_v2
RAG_V2_RELEASE_ID=agro_v2_r1
RAG_ALLOW_LEGACY_ADMIN_ONLY=true
RAG_ENABLE_CROSS_VERSION_MERGE=false
RAG_AUTO_FALLBACK_TO_LEGACY=false
```

`RAG_ACTIVE_VERSION` trong môi trường phát triển có thể là `legacy` hoặc `v2`; ở API nông dân chỉ dùng bản đang phát hành. Admin có thể chọn chế độ `compare`, **nhưng chạy hai pipeline riêng và hiển thị hai kết quả để đối chứng**, không hợp nhất chunks/facts/chỉ số từ cả hai vào một câu trả lời.

**Điểm chốt an toàn:** `v2` collection chưa có, không kết nối được, thiếu facts hoặc cây ngoài danh mục thì trả lỗi có ngữ nghĩa `KNOWLEDGE_UNAVAILABLE` / `UNSUPPORTED_CROP` hoặc giải thích thiếu dữ liệu; tuyệt đối không âm thầm dùng dữ liệu V1. Cũng phải kiểm tra đường truy vấn Postgres để không có fallback sang bảng cũ.

### 0.4. Mẫu repository và router cần viết (không phải code đã tích hợp)

```text
backend/app/agro_rag/
  version_router.py       # Chọn LEGACY hoặc V2, mặc định theo config
  legacy_adapter.py       # Bao gói old retriever, chỉ chạy legacy/admin
  evidence_retrieval.py   # Retriver của V2, chỉ agro_knowledge_v2
  fact_repository.py      # Query agro_* theo crop + tuổi + release + approved
  settings.py             # Qdrant collections/release/modes/flags duy nhất
backend/workers/knowledge/
  publisher.py            # Chỉ publish V2 vào V2 storage
  legacy_inventory.py     # Liệt kê/kiểm tra V1; chỉ read-only
backend/tests/agro_rag/
  test_legacy_isolation.py
  test_release_switch.py
  test_no_fallback.py
  test_crop_scope.py
  test_cache_version.py
  test_worker_destination.py
```

Luồng của `version_router.py`: kiểm tra `mode`; `legacy` chỉ khi admin được cấp quyền; `v2` gọi đúng V2. `compare` chỉ dùng admin, lưu log 2 outputs độc lập. Không có nhánh query V1 trong `evidence_retrieval.py`. `legacy_adapter.py` wrap code cũ để không duplicate logic. **Phải rà các call sites hiện hữu**: không để API A chạy V2 trong khi API B vẫn gọi V1 hoặc background knowledge worker publish V1 bằng mặc định.

**SQL data guard:** facts chỉ dùng khi `crop_id` thuộc 3 cây, `review_status='APPROVED'`/`PUBLISHED` và `release_id` trùng release đang active; không ghép các bản fact của nhiều release. Vectors cũng phải có `crop_id`, `release_id`, `source_id`, `review_status` và `locator`; thêm hard payload filter, không chỉ rely vào semantic ranking. Filters là **lớp phòng thủ thứ hai** sau tách collection vật lý.

### 0.5. Các bước chuyển từ V1 sang V2 an toàn

```mermaid
flowchart LR
    A[Kiểm kê V1] --> B[Backup + xác minh restore]
    B --> C[Freeze legacy ingest]
    C --> D[Tạo Postgres + MinIO + Qdrant V2]
    D --> E[Ingest nguồn V2 + review]
    E --> F[Kiểm thử truy xuất theo crop/tuổi]
    F --> G[Admin chạy V2 song song V1]
    G --> H{Test V2 pass?}
    H -->|Có| I[Chuyển active sang V2]
    H -->|Không| J[Sửa V2, giữ V1 nguyên]
    I --> K[Theo dõi + rollback được]
```

**Không phát hành V2 khi chỉ mới tạo collection trống**. Chỉ đổi `active_version` khi coverage và bộ test đủ điều kiện; không tự xóa hệ thống V1 sau khi V2 hoạt động.

**Chuyển hướng nâng cấp:** lúc đầu dùng config `RAG_V2_COLLECTION` để chuyển rõ và dễ debug; nếu cần triển khai zero-downtime/hay đổi phiên bản embedding thường xuyên, có thể dùng **Qdrant collection alias** `agro_rag_active` trỏ tới collection V2 theo `release_id`, đổi alias atomically. Aliases không thay thế được guard ở PostgreSQL hay cache, và không nên đổi alias nếu vẫn có code ghi trực tiếp vào alias không phân biệt release.

**Rollback:** chuyển active về `legacy` (chỉ khi hoạt động trong admin hoặc khi quyết định khôi phục theo release process), giữ v2 storage nguyên, restore cấu hình/router/cache. Nếu PostgreSQL đã áp migration dạng thêm bảng, không downgrade/xóa bảng dữ liệu V2 chỉ để rollback đường retrieval. Backup chỉ phục vụ khôi phục sự cố, không phải công cụ switch phiên bản thông thường.

### 0.6. Test chống nhiễu phải PASS

| Mã | Đầu vào / tình huống | Kỳ vọng |
|---|---|---|
| I01 | `v2`, hỏi **ngò rí** 12 ngày | Trả `UNSUPPORTED_CROP` có lời giải thích, không thấy citation V1 |
| I02 | `v2`, hỏi **cải cúc** | Trả `UNSUPPORTED_CROP`, không truy Qdrant V1 |
| I03 | `v2`, hỏi **cải xanh** 12 DAS | Chỉ có chunks/citations từ `agro_knowledge_v2` và facts V2 cùng `release_id` |
| I04 | `v2`, collection mới lỗi/đang trống | Thông báo thiếu dữ liệu, không fallback sang V1 |
| I05 | `v2`, Qdrant trả chunk khác cây | Filter loại bỏ, audit báo anomaly |
| I06 | Index source V2 lỗi nửa chừng | không query source chưa published; chạy lại không duplicate |
| I07 | Worker V1 cron còn chạy | Kiểm kê/phát hiện, không cho ghi vào V2, cảnh báo quản trị |
| I08 | Admin chọn `legacy` | Tái hiện retrieval V1 mà không sửa vectors/bảng gốc |
| I09 | Admin chọn `compare` | Hiển thị 2 output độc lập, không merge context hoặc score |
| I10 | Cache có kết quả V1 cho câu hỏi giống nhau | V2 không lấy cache V1; key chứa version + release |
| I11 | Sau chuyển, câu hỏi thời tiết hoạt động | Weather/Soil/MOS giữ nguyên và lấy đúng context; không bị đổi lịch jobs |
| I12 | Rollback có kiểm soát | V1 chạy lại được mà không xóa V2 hoặc restore snapshot không cần thiết |

### 0.7. Các quyết định về tái sử dụng nguồn cũ

- **Không migrate vectors cũ**: một chunk từ V1 có thể sai segmentation, thiếu provenance hoặc không tương thích model embedding mới; reindex qua pipeline V2 khi nguồn được phê duyệt.
- **Không xóa/copy toàn bộ nguồn cũ**: chỉ nguồn có nội dung phù hợp với một trong ba cây mới được đăng ký lại ở V2; ghi `legacy_source_id` làm tham chiếu nhưng metadata/review riêng. Nếu raw file V1 còn trong MinIO và giấy phép cho phép, có thể đọc lại *cùng bytes* để tránh download; V2 vẫn có `source_asset`/SHA và locator riêng.
- **Không dùng `age_days` đơn độc để tự suy tuổi**: giữ DAS/DAT/DAC; các nguồn thiếu tuổi vẫn có thể được lưu làm hướng dẫn chung nhưng không được biến thành ngưỡng theo tuổi.
- **Không tạo collection riêng cho mỗi cây ở V2**: ba cây chia sẻ taxonomy, embedding model và review policy; một collection V2 với **bộ lọc crop_id bắt buộc** dễ vận hành hơn. Chỉ tách theo từng cây nếu có bằng chứng về tải, kích thước dữ liệu hay yêu cầu truy cập độc lập.

### 0.8. Theo dõi & audit bắt buộc

Mỗi request lưu tối thiểu: `request_id`, `rag_version`, `release_id`, `collection`, `requested_crop_id`, `age_basis`, `age_days`, `retrieved_point_ids`, `fact_ids`, `source_ids`, `answer_citations`, `warnings`. Trên trang admin QA, hiển thị rõ **"Knowledge Version: V2 / agro_v2_r1"**, số chunks, source/fact approved, tuổi áp dụng và lý do loại evidence. Không lưu thông tin người dùng không cần thiết trong log; nếu có vị trí cá nhân thì hạn chế độ chi tiết/retention.

### 0.9. Checklist không sửa nhầm hệ thống cũ

- [ ] Xác định collections/aliases/embedding dim, bảng PostgreSQL, MinIO buckets, workers/jobs, nơi query Qdrant.
- [ ] Backup V1 + test restore + ghi commit/tag; không thao tác DELETE/DROP/TRUNCATE trên V1.
- [ ] Freeze đúng worker **knowledge V1**, không tắt worker weather/model hoặc pipeline Q&A cũ khi đang cần baseline.
- [ ] Tạo `agro_knowledge_v2`, schema `agro_*`, MinIO prefix riêng và data release ID.
- [ ] Code `version_router`, `legacy_adapter`, `evidence_retrieval V2`, `publisher V2`; rà toàn bộ call sites.
- [ ] Thêm filter `crop_id`, `release_id`, `review_status`, và chỉ ingest `approved`.
- [ ] Test ngò/cải cúc tuyệt đối không xuất hiện V2; test dữ liệu V1 không có trong citation V2.
- [ ] Duyệt sample nguồn tái dùng qua review trước khi index lại.
- [ ] Chuyển active sau khi test pass; có rollback và audit request.
- [ ] Cập nhật README, RUNBOOK, test matrix, trạng thái migration rõ ràng.

**Tài liệu Qdrant tham chiếu:** [Collections & aliases](https://qdrant.tech/documentation/manage-data/collections/), [Snapshots](https://qdrant.tech/documentation/snapshots/), [Filtering](https://qdrant.tech/documentation/search/filtering/), [Payload indexes](https://qdrant.tech/documentation/manage-data/indexing/). Điều kiện kỹ thuật cụ thể phải đối chiếu phiên bản Qdrant thực tế đang triển khai.

---

## CHƯƠNG 1. NGUYÊN TẮC THU THẬP DỮ LIỆU — NỘI DUNG QUAN TRỌNG HƠN TÊN TỔ CHỨC

### 1.1. Nguồn nào được phép đưa vào danh mục?

**Được chấp nhận làm *candidate*** khi có thông tin phù hợp, kể cả nguồn ít nổi tiếng:

- Bài nghiên cứu thực nghiệm, supplementary data, repository tự công bố, luận văn, dữ liệu thí nghiệm trong PDF/Excel, số liệu của viện/trường/nhóm nghiên cứu.
- Trang web kỹ thuật **gốc** của người nghiên cứu hoặc đơn vị thực hiện, sổ tay thực hành có tác giả và điều kiện sử dụng, báo cáo khuyến nông địa phương, quy trình của trang trại có ghi rõ điều kiện.
- Dữ liệu thời gian thực/quan trắc/hình thái sinh trưởng theo tuổi trong CSV, XLSX, JSON, bảng web, ảnh bảng có thể kiểm tra với bản gốc.
- Bài viết thứ cấp chỉ dùng để **lần về nguồn gốc**. Nếu không tìm được nguồn gốc, giữ trạng thái `UNVERIFIED`/`FIELD_NOTE`, không dùng để tạo ngưỡng cảnh báo cứng.

**Điều kiện được duyệt thành bằng chứng (evidence)**:
1. Đúng **loài**, giống/nhóm giống nếu được nêu; đúng kiểu trồng (ngoài đồng, nhà kính, thủy canh; gieo/cấy/giâm).
2. Có **nội dung thực tế đọc được**, không chỉ tiêu đề/abstract/trang chủ hay link tìm kiếm Google.
3. Có **vị trí chính xác** của bằng chứng: URL, tên file, trang, bảng/hình/đoạn, tác giả/ngày hoặc bản file gốc và SHA-256.
4. Nếu có con số: phải có **đơn vị, biến đo, mốc tuổi/giai đoạn, điều kiện thí nghiệm, thời gian phơi nhiễm** khi liên quan.
5. Được phép thu thập/lưu trữ/tái sử dụng theo giấy phép hoặc điều kiện website; nếu không rõ license, **lưu URL + metadata, tạm dừng tái phân phối toàn văn**, kiểm tra điều khoản trước khi ingest nội dung đầy đủ.
6. Tách **số đo thực nghiệm**, **hướng dẫn kỹ thuật**, **ước lượng mô hình**, **quan sát thực địa**, **diễn giải**. Mỗi loại có thể hữu ích nhưng không có sức nặng bằng nhau.

Không có quy tắc “FAO luôn đúng hơn một nhóm nghiên cứu địa phương”. Chất lượng được đánh giá bằng **độ trực tiếp của phép đo, phương pháp, phù hợp với cây/tuổi/địa bàn, khả năng đối chiếu và xung đột**; uy tín cơ quan chỉ là thông tin phụ.

### 1.2. Tìm dữ liệu theo *lỗ hổng*, không theo danh sách tên tuổi

Công việc tìm kiếm là vòng lặp:

```mermaid
flowchart LR
  Q[Coverage gap: crop × age × variable × effect] --> S[Search web / files / papers / datasets]
  S --> I[Inspect original content & license]
  I --> R[Register + download snapshot]
  R --> X[Extract candidates]
  X --> V[Review applicability & evidence]
  V --> P[Publish fact/chunk]
  P --> C[Recompute coverage]
  C --> Q
```

Ví dụ: nếu xà lách đã có nhiệt độ nảy mầm nhưng thiếu **nắng nóng ở giai đoạn phát triển lá**, tìm riêng về nhiệt–quang hợp–sinh khối giai đoạn đó, không lặp lại tìm tài liệu nảy mầm. Nếu rau muống thiếu **độ ẩm đất/úng khi gieo ngoài đồng**, tìm thực nghiệm về úng/thiếu oxy vùng rễ, không dùng bài thủy canh thay thế vô điều kiện.

**Truy vấn tìm kiếm mẫu:** `"Brassica juncea" seedling high temperature leaf growth dataset`, `"Lactuca sativa" field daily age irrigation Kc trial`, `"Ipomoea aquatica" waterlogging DAS soil experiment`, kết hợp từ khóa tiếng Việt, tên đồng nghĩa và giống. Các truy vấn chỉ là chiến lược tìm kiếm, **không phải nguồn khoa học**.

### 1.3. Không nhầm “đầy dữ liệu” với “nhiều tài liệu”

Đối với từng cây, tổ chức coverage theo **tuổi/giai đoạn × biến × loại bằng chứng**: tuổi–sinh trưởng, nhiệt, mưa/úng, nước/ẩm đất, RH/VPD, gió, bức xạ, bệnh liên quan thời tiết, hành động. Mỗi ô có `DIRECT`, `CONDITIONAL`, `GENERAL`, `MISSING`, `CONFLICTED`; kèm link `fact_id`. Không tự chấm đủ khi chỉ có môi trường đo nhưng không có phản ứng sinh trưởng.

---

## CHƯƠNG 2. TỔ CHỨC BỘ TRI THỨC HỢP NHẤT CHO MỖI CÂY

**Đầu vào nông dân:** `crop`, `age_days`, `location`, `question`; tùy chọn `age_basis`, giống, phương thức gieo/cấy/giâm, số lá, độ ẩm đất quan sát. Không yêu cầu người dùng chọn stage. Khi tuổi mơ hồ (xà lách 12 ngày *sau gieo* khác 12 ngày *sau cấy*), hệ thống phải hiển thị giả định hoặc xin đúng **một thông tin bổ sung cần thiết**.

| Lớp thông tin | Dùng để làm gì | Cách ghép nhiều nguồn |
|---|---|---|
| `AGE_STAGE` | Ước tính cây ngày thứ N phát triển đến đâu | Nguồn A: lịch sau gieo; nguồn B: số lá; ghi rõ DAS/DAT/DAC, giống và vùng |
| `OPTIMAL_ENV` | Điều kiện thích hợp khi ở tuổi/giai đoạn đó | Nguồn C: nhiệt độ cho cây con; nguồn D: sinh trưởng lá; **không nội suy ngưỡng stress** |
| `EXPERIMENT_EFFECT` | Tác động đo được của nhiệt/mưa/úng/ánh sáng/thiếu nước… | Nguồn E: phép đo và `exposure_duration`; chỉ áp dụng đúng điều kiện thí nghiệm |
| `WATER_PARAMETER` | ET0 → ETc, nhu cầu nước, tham số đất/rễ | FAO/phương pháp + tham số cây/tuổi từ nghiên cứu riêng; proxy phải đánh dấu |
| `MANAGEMENT_ACTION` | Gợi ý tưới, che nắng, thoát nước, lịch chăm sóc | Nguồn F: quy trình ngoài đồng; liên kết với `impact_fact_id` và điều kiện áp dụng |
| `DISEASE_CONDITION` | Điều kiện thuận lợi cho bệnh | Bằng chứng theo cây–mầm bệnh–nhiệt–ẩm–thời gian; **không suy ra cây chắc chắn nhiễm** |

**Ví dụ ghép cho xà lách:** nghiên cứu A có nhiệt độ nảy mầm theo giống; nghiên cứu B có quan trắc tăng trưởng theo thời gian; UC IPM/FAO có mô tả Kc/độ che phủ tán; tài liệu Việt Nam có thời vụ/tưới/chăm sóc. Mỗi fact được liên kết bằng `crop_profile_id`, `age_basis`, `age_interval`, `stage_code`, `conditions`; **không xóa xung đột giữa các nguồn**. Tương tự áp dụng cho cải xanh và rau muống.

### 2.1. Ma trận bao phủ mục tiêu — không phải thông báo dữ liệu đã có đủ

| Cây | Dữ liệu đang có ứng viên hữu ích | Hướng cần bổ sung ưu tiên |
|---|---|---|
| **Cải xanh** | Quy trình rau cải VN, tuổi từ gieo tới 3 lá; nghiên cứu stress nhiệt cây con | Bức xạ và nhiệt cho giai đoạn lá lớn; nghiên cứu ngoài đồng về mưa/úng, độ ẩm đất; phạm vi giống địa phương |
| **Xà lách lá** | Nảy mầm theo giống, dữ liệu khí hậu–tăng trưởng Excel, FAO/UC nước theo giai đoạn | Chuyển từ nhóm xà lách cuốn/nhà kính sang xà lách lá ngoài đồng; RH/VPD/gió và thời gian stress; lịch DAS Việt Nam |
| **Rau muống cạn** | Thí nghiệm 10/20/30 DAS tại VN, stress nhiệt cây nhân hom | Nhu cầu nước/Kc trồng cạn; tác động úng và khô hạn theo tuổi; so sánh gieo hạt với giâm hom |

Các cột chỉ nói **ứng viên đã được nhận diện**; mỗi số liệu cụ thể chỉ được nạp khi đã kiểm tra file gốc, trang/bảng, phép đo, điều kiện và quyền sử dụng.

---

## CHƯƠNG 3. DANH MỤC NGUỒN BAN ĐẦU (MỞ RỘNG LIÊN TỤC)

**Đây là seed registry, KHÔNG phải danh sách độc quyền hay xác nhận đã tải hết file.** Bất kỳ file/web gốc mới nào đạt Chương 1 phải được thêm bình đẳng vào `sources.yaml`; không phải sửa code để thêm một URL cùng kiểu file.

| Source ID | Cây / phạm vi | Link gốc | Thứ nên trích | Trạng thái bước tiếp theo |
|---|---|---|---|---|
| `VN_LEAFY_HANDBOOK` | Cải xanh, xà lách — kiểm từng chương | https://apictt.tuyenquang.gov.vn/uploads/attachments/cay-rau-an-la-final.pdf | Tuổi/giai đoạn, chăm sóc, tưới, khí hậu, hành động | Tải bản gốc, định vị từng bảng/trang |
| `VN_EXTENSION_2023` | Rau cải; chỉ mở rộng khi đúng mục cây | https://khuyennongvn.gov.vn/data/documents/0/2023/11/24/hangweb/so-6.pdf | Tưới theo giai đoạn, điều kiện áp dụng | Tải PDF + xác nhận mục/đơn vị |
| `VN_DANANG_LEAFY` | Cải, xà lách | https://khuyennong.danang.gov.vn/chi-tiet-tin/group/3/nid/2210/huong-dan-ky-thuat-trong-cac-loai-rau-an-la-theo-huong-huu-co | Trồng/cấy, mốc tuổi, chăm sóc | Snapshot HTML, kiểm DAS/DAT |
| `CTU_WATER_SPINACH` | Rau muống cạn? phải xác minh phương thức | https://ctujsvn.ctu.edu.vn/index.php/ctujsvn/article/download/5227/4564/16318 | Số liệu sinh trưởng tại 10/20/30 DAS | Tải PDF; lưu nghiệm thức phân bón |
| `LET_GROWTH_MENDELEY` | Xà lách (nhà kính) | https://data.mendeley.com/datasets/r7z9ttvkyh/2 | XLSX khí hậu/sinh trưởng thời gian, mã thí nghiệm | Tải, đọc mọi sheet + license |
| `LET_GERMINATION` | Xà lách theo giống | https://pmc.ncbi.nlm.nih.gov/articles/PMC4704578/ | Nhiệt độ nảy mầm theo cultivar | Lưu thí nghiệm/giống/phương pháp |
| `LET_UC_IRRIGATION` | Xà lách theo nhóm cây/trồng California | https://ipm.ucanr.edu/PMG/r441311511.html | Tưới, độ phủ tán, nhu cầu nước theo vụ | Snapshot và gắn điều kiện địa bàn |
| `WSP_HEAT_2023` | Rau muống nhân hom | https://www.mdpi.com/2311-7524/9/8/923 | Nhiệt × thời gian × phản ứng sinh khối | Lưu RH, ánh sáng, giống, 96h |
| `MUS_HEAT_MOLECULAR` | Cải xanh cây con | https://pmc.ncbi.nlm.nih.gov/articles/PMC3966790/ | Thí nghiệm heat-stress cây 7 ngày | Chỉ dùng cho phản ứng phân tử |
| `FAO56_METHOD` | Phương pháp chung; một số tham số lettuce | https://www.fao.org/4/x0490e/x0490e0b.htm | Kc, ETc và cách chọn hệ số; không gán proxy thành số đo cây Việt Nam | Trích bảng có locator và giả định |
| `FAO56_WATER` | Phương pháp chung | https://www.fao.org/4/x0490e/x0490e0e.htm | Water balance, Zr, p, Ks, yêu cầu input | Lưu thành phương pháp, không thành độ ẩm thực tế |

Nguồn khí tượng/đất cho runtime (không phải ngưỡng sinh lý cây): Open-Meteo `https://open-meteo.com/en/docs`, SoilGrids `https://docs.isric.org/globaldata/soilgrids/`. Dữ liệu Weather MOS hiện có tiếp tục làm nguồn dự báo 15 ngày.

### Quy tắc khi gặp nguồn mới

- Nếu là **website**: lưu URL trang bài cụ thể, ngày truy cập, snapshot HTML; truy dẫn link gốc, không chỉ home page.
- Nếu là **PDF**: lưu file gốc/phiên bản, trang và bảng; giữ riêng phương pháp, kết quả, kết luận.
- Nếu là **XLSX/CSV**: lưu file gốc, sheet/cột/đơn vị, metadata ngày tuổi, độ thiếu dữ liệu, mẫu kiểm thử.
- Nếu là **dữ liệu quan trắc cộng đồng/trang trại**: lưu điều kiện thực địa và cách đo; có thể làm nguồn quan sát bổ sung, **không tự nâng thành ngưỡng sinh lý phổ quát**.
- Nếu giấy phép **không rõ**, ghi `license_status=UNKNOWN` và kiểm tra điều khoản trước khi lưu/embedding toàn văn hoặc phân phối lại.

---

## CHƯƠNG 4. KIẾN TRÚC: RAG LAI + EVIDENCE GRAPH TRONG POSTGRES

Chưa cần Neo4j. **Evidence Graph** ở đây là quan hệ dữ liệu có cấu trúc, không phải một graph database riêng: `crop → cultivation_profile → stage/age → fact → impact/action → cited source/page`. PostgreSQL xử lý lọc chính xác; Qdrant truy vấn tài liệu giải thích; Python tính đánh giá; Gemini chỉ nhận context có dấu nguồn để diễn đạt.

```mermaid
flowchart LR
  U[User: crop + age + location] --> R[Request Understanding]
  R --> A[Age/Stage Resolver]
  A --> F[(Postgres: approved facts + citations)]
  R --> W[Weather: MOS 15d + hourly]
  R --> S[Soil: SoilGrids + measured observations]
  F --> E[Evidence Matcher + Evaluator]
  W --> E
  S --> E
  E --> K[Qdrant retrieval with crop/age filters]
  K --> C[Context Builder + Evidence IDs]
  C --> L[Gemini grounded answer]
  L --> O[Answer, uncertainty, links]
```

**Ghi chú:** Qdrant không bắt buộc phải truy sau evaluator trong mọi truy vấn; có thể truy song song phần giải thích. Nhưng các **ngưỡng dùng để tính** phải được lấy từ facts có cấu trúc đã duyệt, không rút tùy tiện từ văn bản tìm thấy bằng semantic search.

### 4.1. Các hợp đồng dữ liệu quan trọng

**PostgreSQL tối thiểu**:

| Bảng | Trách nhiệm | Những trường phải giữ |
|---|---|---|
| `agro_crop` | Danh tính loài, tên đồng nghĩa | `id, scientific_name, common_name` |
| `agro_cultivation_profile` | Giống/nhóm giống, ngoài đồng/nhà kính, gieo/cấy/giâm | `crop_id, cultivar, system, propagation, region` |
| `agro_source` | Nguồn và phiên bản | `id, title, original_url, author, year, license_status, review_status` |
| `agro_source_asset` | Snapshot gốc | `source_id, asset_uri, format, sha256, fetched_at, content_version` |
| `agro_stage_mapping` | Ánh xạ tuổi → giai đoạn **có điều kiện** | `profile_id, age_basis, min_day, max_day, stage_code, source_id, uncertainty` |
| `agro_fact` | Số liệu / định tính có phạm vi | `profile_id, fact_type, variable, age_basis, age_range, value_range, unit, exposure, conditions_json, effect, action, evidence_kind, review_status` |
| `agro_fact_citation` | Dẫn chứng nhiều–nhiều | `fact_id, source_id, asset_id, page_table_locator, excerpt, chunk_id` |
| `agro_conflict` | Các fact mâu thuẫn | `fact_a, fact_b, reason, review_status` |
| `agro_ingest_run` | Theo dõi tải/trích xuất/index | `source_id, stage, status, input_hash, parser_version, stats, error` |

**Metadata Qdrant V2:** `source_id`, `asset_hash`, `fact_ids`, `crop_ids`, `cultivar`, `age_basis`, `age_range`, `stage_code`, `evidence_kind`, `review_status`, `production_system`, `locator`. Chỉ index đoạn **approved** vào collection mới `agro_knowledge_v2`; **không chỉnh sửa payload, chunks hay vectors của `agri_knowledge` V1**. Mỗi point V2 cần `release_id` và `review_status`.

### 4.2. Schema cho một fact (ví dụ cấu trúc, không phải số liệu bịa)

```json
{
  "fact_id": "LET-EXAMPLE-001",
  "crop_id": "lettuce_leaf",
  "cultivar": "Salinas",
  "propagation": "seed",
  "age_basis": "DAS",
  "age_min_day": null,
  "age_max_day": null,
  "stage_code": "germination",
  "fact_type": "EXPERIMENT_EFFECT",
  "variable": "temperature",
  "value_min": null,
  "value_max": null,
  "unit": "degC",
  "exposure_hours": null,
  "conditions": {"system": "controlled_experiment"},
  "effect": "Germination response (read actual table before populating numbers)",
  "evidence_kind": "primary_experiment",
  "source_id": "LET_GERMINATION",
  "locator": "Pending exact table verification",
  "review_status": "CANDIDATE"
}
```

Mục đích ví dụ là khóa quy tắc **không tự điền số và ngày tuổi khi nguồn không ghi**. Ứng dụng chỉ sử dụng `APPROVED/PUBLISHED` fact trong đánh giá định lượng.

---

## CHƯƠNG 5. PIPELINE DỮ LIỆU — RÕ BƯỚC, CHẠY LẠI ĐƯỢC, KHÔNG GHI ĐÈ GỐC

```mermaid
flowchart LR
  M[01 Source Registry] --> D[02 Acquire]
  D --> R[(MinIO Raw + SHA256)]
  R --> X[03 Extract by file type]
  X --> N[04 Normalize candidate]
  N --> V[05 Validate + evidence review]
  V -->|APPROVED| P[06 Publish: Postgres + Qdrant]
  V -->|PENDING/REJECTED| B[(Review backlog)]
  P --> Q[07 Coverage & conflict report]
  Q --> M
```

| Bước | Input | Output | Trách nhiệm và lỗi phải xử lý |
|---|---|---|---|
| **01 Discover/Register** | URL/file/thông tin nguồn | `sources.yaml`, `agro_source` | Tên, loài, nội dung, lý do thêm, bản quyền, trạng thái; không cần code riêng cho từng URL. |
| **02 Acquire** | Registry + tải web/file | MinIO `raw/` + checksum, `agro_source_asset` | Retry có giới hạn; respect robots/ToS/rate limit; không ghi đè bản cũ; download 404 không làm sập cả batch. |
| **03 Extract** | PDF/HTML/XLSX/CSV | `extracted_document.json`, `table_rows.json` | Parser theo loại file; trang/sheet/ô phải truy vết được; lỗi scan/table thì đưa review thủ công. |
| **04 Normalize** | Text, rows, candidates | `fact_candidates.jsonl` | Chuẩn taxonomy, DAS/DAT/DAC, giống, đơn vị; không “chữa” dữ liệu nguồn bằng giả định im lặng. |
| **05 Validate/Review** | Candidates | `approved/rejected/pending` | Kiểm nguồn, locator, tuổi, thời gian phơi nhiễm, tương thích; fact tự sinh từ LLM chỉ là candidate. |
| **06 Publish** | Approved facts/chunks | Postgres + Qdrant đồng bộ | Upsert idempotent; record `publish_version`; rollback/soft-deactivate bản lỗi; chỉ index fact approved. |
| **07 Coverage/QA** | Published + pending | Bảng coverage/gaps/conflicts | Cho biết cụ thể tuổi–biến nào thiếu theo từng cây; kích hoạt tìm nguồn mới. |

**Trạng thái nguồn:** `DISCOVERED → ACQUIRED → EXTRACTED → REVIEW_PENDING → APPROVED → PUBLISHED`, hoặc `REJECTED`, `BLOCKED_LICENSE`, `FETCH_FAILED`. **Trạng thái fact** riêng nguồn: `CANDIDATE → REVIEW_PENDING → APPROVED / REJECTED → PUBLISHED`. Không suy rằng nguồn approved thì mọi fact trong đó đều đúng.

**Đối chiếu xung đột:** nếu nguồn A và B nêu khoảng nhiệt độ khác nhau, giữ cả hai cùng điều kiện/giống/địa bàn. Chỉ đánh dấu `CONFLICTED` nếu thực sự tương đương về biến, tuổi, đơn vị và điều kiện; khác giống hoặc khác nhà kính–ngoài đồng không nhất thiết là mâu thuẫn.

---

## CHƯƠNG 6. CẤU TRÚC THƯ MỤC VÀ FILE CODE — DỄ SỬA, KHÔNG QUÁ KỸ THUẬT HÓA

**Đây là cấu trúc mục tiêu, chưa khẳng định trùng với repo hiện tại.** Khi bắt đầu code, Codex phải **khảo sát cấu trúc thật** và tận dụng module FastAPI, knowledge worker, Alembic, config, client Qdrant/MinIO đã có. **Không tạo hai phiên bản logic trùng nhau**.

```text
repo/
├── backend/
│   ├── app/
│   │   └── agro_rag/
│   │       ├── api.py                 # Router mỏng: nhận request/trả response
│   │       ├── schemas.py             # Pydantic API + context + fact models
│   │       ├── settings.py            # Cấu hình qua env; không hardcode secrets
│   │       ├── version_router.py      # Chọn legacy/v2; fail closed; admin-only legacy
│   │       ├── legacy_adapter.py      # Wrap code V1, chỉ dùng admin/rollback
│   │       ├── crop_catalog.py        # 3 crop IDs, aliases, age basis
│   │       ├── age_resolver.py        # Ngày tuổi → giai đoạn có bất định
│   │       ├── fact_repository.py     # Truy vấn Postgres; không chứa business rule
│   │       ├── evidence_retrieval.py  # Kết hợp SQL filter + Qdrant search
│   │       ├── evidence_matcher.py    # Check profile/age/stage/exposure/đơn vị
│   │       ├── risk_evaluator.py      # Tính toán/so sánh có căn cứ
│   │       ├── context_builder.py     # Gói weather + soil + evidence cho Gemini
│   │       ├── weather_adapter.py     # Đọc weather context sẵn có, KHÔNG gọi lại chồng
│   │       └── soil_adapter.py        # Đọc soil context sẵn có
│   ├── workers/
│   │   └── knowledge/
│   │       ├── cli.py                 # CLI: register/fetch/extract/review/publish/report
│   │       ├── legacy_inventory.py    # Kiểm kê read-only legacy
│   │       ├── registry.py            # Parse/validate sources.yaml
│   │       ├── fetcher.py             # HTTP/file acquisition + SHA + MinIO
│   │       ├── extractor.py           # Dispatcher theo MIME/extension
│   │       ├── extractors/
│   │       │   ├── pdf.py             # Text, tables, page locators
│   │       │   ├── html.py            # Main article, sections, URLs
│   │       │   └── tabular.py         # XLSX/CSV sheet/row/unit/time
│   │       ├── normalizer.py          # Crop IDs, DAS/DAT/DAC, units
│   │       ├── candidate_builder.py   # Candidate facts/chunks; không tự approve
│   │       ├── validator.py           # Kiểm tra provenance/scope/units
│   │       ├── review_store.py        # Review decisions, approval log
│   │       ├── publisher.py           # Transactional-ish sync PG/Qdrant
│   │       └── coverage_report.py     # Coverage/gaps/conflicts per crop
│   ├── migrations/versions/           # Chỉ migration mới; giữ cấu hình hiện có
│   └── tests/
│       ├── agro_rag/                  # Unit + contract tests, isolation v1/v2
│       ├── knowledge/                 # Parser/normalize/publish tests
│       └── fixtures/agro/             # PDF/HTML/CSV sample nhỏ, source-neutral
├── data/agro/
│   ├── sources.yaml                   # Danh mục mở, thêm nguồn không sửa code
│   ├── crop_profiles.yaml             # Crop aliases, tuổi/giai đoạn có source
│   └── schemas/                       # JSON schemas for extraction outputs
├── docs/agro_rag/
│   ├── ARCHITECTURE.md                # Luồng & quyết định kỹ thuật
│   ├── LEGACY_INVENTORY.md            # V1 inventory, backup/restore status
│   ├── MIGRATION_V1_TO_V2.md          # Giữ legacy, cutover/rollback, tests
│   ├── DATA_CONTRACT.md               # Tuổi/đơn vị/provenance + trạng thái
│   ├── SOURCE_POLICY.md               # Tiêu chí nguồn + license + review
│   ├── RUNBOOK.md                     # Commands, retry, rollback, monitoring
│   └── COVERAGE.md                    # Gaps theo 3 cây; có thể auto-generate
└── README.md                          # Luồng chính, I/O, setup, test, rerun
```

### 6.1. Ranh giới trách nhiệm cần giữ

| Nhóm file | Chỉ nên làm | **Không** nên làm |
|---|---|---|
| `fetcher/extractors` | Lấy bytes, tách trang/sheet/đoạn, log metadata | Tự quyết định nắng 35°C nguy hiểm cho cây 12 ngày |
| `normalizer/candidate_builder` | Chuyển tài liệu gốc → cấu trúc candidates; giữ text gốc | Tự gán `DAS=12` cho “young plants” |
| `validator/review_store` | Phân loại thiếu nguồn, sai đơn vị, trùng, không phù hợp | Tự xóa nguồn có số khác nhau |
| `publisher` | Upsert idempotent, versioning, index approved | Trích xuất lại hoặc gọi Gemini để đoán |
| `age_resolver` | Ước tính stage từ ngày + profile có chứng cứ | Hardcode cố định 5 giai đoạn cho mọi cây |
| `evidence_matcher` | Kiểm tra điều kiện áp dụng và độ tuổi/phơi nhiễm | Coi thí nghiệm nóng 96h là ngưỡng cho forecast 1h |
| `risk_evaluator` | Phép tính và logic có nguồn, nêu thiếu đầu vào | Đưa ra mức nhẹ/vừa/nặng tùy cảm tính |
| `context_builder` | Trộn dữ liệu đã kiểm duyệt vào prompt | Lén tạo fact mới hoặc đơn vị mới |
| `api.py` | Validate I/O và gọi service | SQL/logic vật lý thời tiết/đọc PDF |

**Quy tắc maintainability:** file khoảng 100–300 dòng khi hợp lý (không đặt giới hạn cứng); hàm một nhiệm vụ; Pydantic/typing; structured logging với `run_id`, `source_id`, `fact_id`; config ở một chỗ; mỗi dependency có adapter; test fixtures nhỏ không phụ thuộc website còn sống; không hardcode URL vào logic đánh giá; không tự sửa các Weather APIs chạy ổn; migration Alembic idempotent và có downgrade nếu khả thi.

### 6.2. Contract các hàm chính (để viết code không lệch)

```python
# Chữ ký đề xuất — chưa phải code triển khai
register_sources(manifest_path) -> RegistryResult
acquire_source(source_id, force=False) -> SourceAsset
extract_asset(asset_id) -> ExtractedDocument
build_candidates(extracted_id) -> list[FactCandidate]
validate_candidate(candidate) -> list[ValidationIssue]
review_candidate(candidate_id, decision, note) -> ReviewRecord
publish_approved(source_id=None) -> PublishReport
build_coverage_report(crop_id=None) -> CoverageReport

resolve_stage(crop_id, age_days, age_basis, profile=None) -> StageEstimate
retrieve_evidence(crop_id, age, weather_variables, profile=None) -> EvidenceBundle
match_evidence(bundle, forecast, soil) -> MatchReport
evaluate_weather_risks(match_report) -> RiskAssessment
build_agro_context(request, weather, soil, assessment) -> AgroContext
```

**Lưu ý:** `match_evidence` phải đánh giá tương đồng về giống, điều kiện, biến đo, độ dài phơi nhiễm và mức chất lượng bằng chứng, không đơn giản so sánh forecast_hours ≥ experimental_hours rồi phát kết luận stress.

### 6.3. Manifest thêm nguồn mới không cần sửa Python

```yaml
sources:
  - id: LET_GERMINATION
    crop_ids: [lettuce_leaf]
    url: https://pmc.ncbi.nlm.nih.gov/articles/PMC4704578/
    kind: html_article
    language: en
    evidence_targets: [AGE_STAGE, EXPERIMENT_EFFECT]
    source_role: primary_study
    license_status: CHECK
    lifecycle_status: DISCOVERED
    notes: "Giữ cultivar; chỉ áp dụng giai đoạn nảy mầm"
  - id: NEW_LOCAL_FIELD_TRIAL
    crop_ids: [mustard_green]
    url: https://example.org/research-original.pdf  # PLACEHOLDER — phải thay bằng link thật
    kind: pdf
    evidence_targets: [WATER_PARAMETER, EXPERIMENT_EFFECT]
    source_role: primary_study
    license_status: CHECK
    lifecycle_status: DISCOVERED
```

`NEW_LOCAL_FIELD_TRIAL` chỉ minh họa cách cấu hình, **không phải nguồn thực tế**. Downloader phải từ chối URL `example.org` trong environment chạy thật.

---

## CHƯƠNG 7. QUY TẮC GHÉP CHỨNG CỨ VÀ ĐÁNH GIÁ THỜI TIẾT

**Đối với câu hỏi “cải xanh 12 ngày tuổi chiều nay có cần tưới?”**:
1. Request Understanding xác định loài, tuổi, mốc tuổi (nếu chưa có, đặt default minh bạch), vị trí.
2. `age_resolver` lấy **stage ước tính** và độ bất định từ `agro_stage_mapping` có nguồn.
3. `fact_repository` lấy facts tương thích cây/giống/kiểu trồng và tuổi; facts **không phụ thuộc tuổi** vẫn có thể cung cấp bối cảnh chung.
4. `weather_adapter` cung cấp nhiệt độ, mưa, gió, RH, bức xạ, ET0 ở **thời đoạn/hours cụ thể**; dự báo MOS và API hourly có nguồn riêng, không cộng hai forecast.
5. `soil_adapter` lấy ước tính texture + thông tin độ ẩm thực đo/người dùng nhập nếu có. **SoilGrids không đo độ ẩm đất tại vườn.**
6. `evidence_matcher` phân loại fact `DIRECT / CONDITIONAL / GENERAL / PROXY / INCOMPATIBLE`, kèm lý do.
7. `risk_evaluator` tính ETc khi Kc đủ phù hợp; so sánh điều kiện phù hợp với forecast, xử lý thiếu dữ liệu hoặc xung đột.
8. `evidence_retrieval` lấy đoạn giải thích Qdrant đúng cây/tuổi/biến; Gemini diễn đạt bằng văn bản **kèm source_id/locator**, không tự tạo con số.

**Phải phân biệt:** nhiệt độ ngoài khoảng *thuận lợi* ≠ nhiệt độ *gây tổn thương*; ngưỡng bệnh sinh ≠ chắc chắn nhiễm bệnh; “khả năng mưa lớn” ≠ “vườn sẽ ngập”; nghiên cứu ở cây nhân hom ≠ dữ liệu riêng cây 12 DAS gieo hạt; `Kc_proxy` ≠ `Kc_measured`.

### Cấu trúc JSON trả lời từ API (ví dụ trường, không giả dữ liệu forecast)

```json
{
  "crop_id": "mustard_green",
  "age_days": 12,
  "age_basis": "DAS",
  "stage": {"code": null, "label": "ước tính khi có mapping", "confidence": null},
  "location": {"lat": null, "lon": null, "forecast_grid": null},
  "weather_window": {"start": null, "end": null, "source": null},
  "observations": [],
  "assessments": [],
  "actions": [],
  "evidence": [],
  "missing_inputs": ["soil_moisture_if_quantitative_irrigation_needed"],
  "limitations": []
}
```

---

## CHƯƠNG 8. THỨ TỰ LÀM CODE — CHẶNG NHỎ, CÓ TIÊU CHÍ HOÀN THÀNH

| Giai đoạn | Việc làm | File/module chủ yếu | Điều kiện hoàn thành |
|---|---|---|---|
| **P-1 — Legacy safety** | Kiểm kê, backup/restore-test, freeze đúng V1 ingest, baseline API & docs | `LEGACY_INVENTORY.md`, `MIGRATION_V1_TO_V2.md`, `legacy_inventory.py` | Không xóa, không đổi kho V1; backup phục hồi được; bản đồ mọi callsite/cron. |
| **P0 — Repo inventory** | Codex đọc repo hiện tại; xác nhận service, worker, Postgres, Qdrant, MinIO, Weather API; không sửa logic đang đúng | `docs/agro_rag/ARCHITECTURE.md` | Liệt kê module đang có, điểm tích hợp và thay đổi tối thiểu. |
| **P1 — Source registry** | 3 crop profiles; manifest nguồn mở; fetch gốc nhiều loại file; checksum/license; phiên bản MinIO | `registry.py`, `fetcher.py`, `sources.yaml` | Thêm URL PDF/HTML/XLSX mới chỉ sửa YAML; tải lại không nhân bản; lỗi nguồn riêng không phá pipeline. |
| **P2 — Extract & review** | Parser từng định dạng; candidates; validators; trạng thái review | `extractors/*`, `candidate_builder.py`, `validator.py`, `review_store.py` | Có bảng kiểm fact/nguồn, giữ page/sheet/row; chưa review thì không publish. |
| **P3 — Structured DB** | Migration + repo + publish approved facts | `migrations`, `fact_repository.py`, `publisher.py` | Up/down migration; idempotent; giữ history; conflict không bị xóa. |
| **P4 — Retrieval** | Tạo collection V2 riêng; Qdrant index approved, SQL filters, metadata; version router chặn V1 | `evidence_retrieval.py` | Không lấy nhầm cây/tuổi/giống; chunk luôn có nguồn truy vết. |
| **P5 — Age & evaluator** | Stage resolver, evidence matcher, weather/soil adapters, ETc khi đủ đầu vào | `age_resolver.py`, `evidence_matcher.py`, `risk_evaluator.py`, adapters | Không suy diễn ngày tuổi, stress 96h thành 1h, SoilGrids thành ẩm đất; cảnh báo thiếu số liệu. |
| **P6 — Gemini + Admin test** | Context, grounded answer, fact/source inspector trong UI admin hiện có | `context_builder.py`, `api.py`, admin frontend | Câu nhận định định lượng truy nguồn; thấy forecast time & điểm lưới; test 3 cây. |
| **P7 — Quality & release** | Coverage report, regression, README/runbook, snapshot | `coverage_report.py`, `tests`, `README.md` | Có bảng coverage từng cây; báo cáo test pass/fail, câu trả lời theo tuổi, lệnh rerun. |

**Nguyên tắc giao Codex:** Mỗi PR chỉ nên giải một giai đoạn hoặc một lát cắt có thể test; không yêu cầu “làm trọn RAG” trong một prompt lớn. Sau mỗi PR nêu: *files changed, data contract, tests, run command, known gaps*. Không sửa frontend farmer hoàn chỉnh lúc này; tập trung admin QA.

### 8.1. Bộ test bắt buộc

| Test | Kỳ vọng |
|---|---|
| T01: Source mới ở một web cá nhân có nghiên cứu nguyên bản, DOI/file/method hợp lệ | Vào candidate như mọi nguồn; **không chặn do domain không nổi tiếng** |
| T02: Chỉ có trang chủ/abstract, không có dữ liệu | Không xuất bản ngưỡng định lượng |
| T03: XLSX có nhiều sheet, tuổi theo DAT và đơn vị khác nhau | Giữ metadata theo sheet; không nhập lẫn DAS |
| T04: Cải xanh 12 DAS | Giai đoạn ước tính có bất định; không mặc định cây đã ba lá |
| T05: Xà lách Salinas nảy mầm | Fact không áp sai cho cây lá 12 DAS/giống khác |
| T06: Rau muống 35°C trong 1 giờ | Không suy số giảm sinh khối từ thí nghiệm 35°C × 96 giờ |
| T07: Nguồn A/B khác nhau vì giống/địa bàn | Giữ cả hai, không gắn conflict sai |
| T08: Nguồn A/B thật sự mâu thuẫn trong cùng điều kiện | Tạo conflict và giữ provenance; không lấy trung bình tự động |
| T09: SoilGrids chỉ có texture | Không trả độ ẩm đất đo được hoặc lượng tưới chắc chắn |
| T10: Raw file tải 2 lần giống checksum | Không có duplicate fact/index; ghi re-run idempotent |
| T11: Nguồn web offline sau ngày publish | Snapshot vẫn truy xuất được; ghi phiên bản nguồn |
| T12: Fact thiếu license/locator/đơn vị | Block publication hoặc đánh dấu giới hạn phù hợp |
| T13: Qdrant có chunk approved khác loài | Query filter không trả nhầm cây |
| T14: Weather API thiếu hourly | Không bịa thời điểm mưa; fallback nguồn với giới hạn |
| T15: LLM trả ngưỡng không có trong evidence | Grounding check fail / bỏ câu khẳng định |

---

## CHƯƠNG 9. LỆNH VẬN HÀNH DỰ KIẾN (CLI CONTRACT, CHƯA PHẢI LỆNH ĐÃ CHẠY)

```bash
# Chỉ là hợp đồng cho chức năng CLI mà Codex phải tạo; điều chỉnh theo repo hiện hữu.
python -m workers.knowledge.cli sources validate --manifest data/agro/sources.yaml
python -m workers.knowledge.cli acquire --source LET_GERMINATION
python -m workers.knowledge.cli extract --source LET_GERMINATION
python -m workers.knowledge.cli candidates validate --source LET_GERMINATION
python -m workers.knowledge.cli review list --status REVIEW_PENDING
python -m workers.knowledge.cli publish --source LET_GERMINATION --approved-only
python -m workers.knowledge.cli coverage --all-crops
pytest backend/tests/agro_rag backend/tests/knowledge -q
```

Nếu đường dẫn import khác, cập nhật CLI một lần trong README/RUNBOOK; tuyệt đối không để tài liệu mô tả lệnh không chạy mà vẫn đánh dấu `DONE`.

---

## CHƯƠNG 10. TIÊU CHÍ “XONG” CỦA BỘ DATA VÀ CỦA HỆ THỐNG

**Data đủ dùng cho MVP** không có nghĩa mọi ô đã đủ số liệu. Điều kiện tối thiểu cho **mỗi cây**:

1. Có ít nhất một `agro_cultivation_profile` xác định kiểu trồng/tuổi, có bằng chứng tuổi hoặc stage dùng được.
2. Có facts đã duyệt cho ít nhất **nhóm điều kiện sinh trưởng** và **một đường khuyến nghị có điều kiện**, có trích dẫn rõ; phần thiếu phải nêu trong coverage.
3. Có phương pháp truy vấn theo `crop + age + variable` và đánh dấu `DIRECT/CONDITIONAL/GENERAL/MISSING` đúng.
4. Có 1–2 tình huống được thử bằng forecast giả định **đánh dấu là giả định**, và tình huống không đủ dữ liệu.
5. Mọi số liệu hiển thị có thể truy về nguồn/tính toán; không tự phát hành mức stress hoặc lượng tưới chắc chắn khi thiếu đầu vào.

**Chất lượng, không số lượng:** KPI gồm tỷ lệ fact approved với locator, tỷ lệ coverage theo biến/tuổi, conflicts, lỗi nhầm age basis/loài, retrieval precision@k, % câu định lượng có citation, % lời khuyên phù hợp điều kiện, tốc độ phản hồi. Ghi rõ tử số/mẫu số khi báo cáo KPI.

**Rủi ro cần quản lý:** xà lách nghiên cứu nhà kính ↔ ngoài đồng; cải xanh nhóm rau cải ↔ giống thực; rau muống giâm hom ↔ gieo hạt; lịch sau cấy ↔ sau gieo; license không rõ; nguy cơ cảnh báo thiếu nguồn. **Không xóa những điểm bất định bằng LLM.**

---

## CHƯƠNG 11. PROMPT GIAO CODEX (DÙNG SAU KHI ĐẶT FILE VÀO REPO)

```text
Đọc tài liệu KE_HOACH_AGRO_RAG_3_LOAI_RAU_v3.md. Ưu tiên **P-1 kiểm kê và cô lập kho cũ** rồi P0, P1; không tự làm P2–P7 trước.

Bối cảnh: 3 rau — Brassica juncea (cải xanh), Lactuca sativa (xà lách lá),
Ipomoea aquatica (rau muống cạn). Người dân chỉ nhập loại rau + tuổi + vị trí.
Hệ thống có FastAPI, PostgreSQL/Alembic, MinIO, Qdrant, Gemini, Weather MOS 15 ngày.

Yêu cầu trọng tâm:
0. PRESERVE LEGACY: RAG V1 đã có dữ liệu ngò rí/cải cúc và embeddings Qdrant; không xóa hay overwrite.
   Trước khi code phải liệt kê collection thật, payload, vectors, PG/MinIO, workers/cron,
   mọi callsite và cache; backup/restore-test. Tạo `agro_knowledge_v2` mới;
   đường V2 tuyệt đối không query/merge/fallback sang V1. Chỉ admin được dùng V1.
   Thêm test isolation, release switch, rollback; không chạy destructive SQL/Qdrant.
1. SOURCES ARE CONTENT-FIRST: nguồn web/PDF/XLSX/CSV bất kỳ, dù không nổi tiếng,
   được đăng ký nếu có nội dung gốc, minh bạch nguồn, đúng cây, kiểm tra được,
   quyền dùng phù hợp. Không hardcode whitelist domain.
2. Nhiều nguồn ghép thành một crop evidence profile; mỗi fact giữ source_id,
   locator, tuổi/age_basis, giống, phương thức, exposure, conditions và review status.
3. Thiết kế module/file rõ trách nhiệm theo Chương 6; không viết mega-file,
   không duplicate Weather/Soil pipeline và các service đang dùng được.
4. P0: Báo cáo cấu trúc repo thực tế, nơi tích hợp, schema/CI đang có.
5. P1: Tạo source registry YAML; fetcher cho HTML/PDF/XLSX/CSV với checksum,
   MinIO versioning, ingest-run idempotency, logs, lỗi riêng từng source;
   unit tests và một integration test với fixtures. Không tự publish facts.
6. Mọi biến/đơn vị/mốc tuổi phải chuẩn hóa theo data contract; không tạo ngưỡng
   giả, không coi controlled experiment là outside field threshold.
7. Cập nhật README: luồng, I/O, data locations, CLI, cách chạy/rerun, tests.
8. Cuối mỗi lượt: liệt kê file sửa, lý do, cách chạy, test đã chạy,
   kết quả và những việc CHƯA làm. Không báo DONE nếu chưa test.
```

---

## CHƯƠNG 12. BẢNG CHỐT CUỐI CÙNG

| Hạng mục | Chốt |
|---|---|
| Phạm vi | **3 cây**: cải xanh, xà lách lá, rau muống cạn |
| Chính sách nguồn | **Không phụ thuộc danh tiếng; nội dung đúng, bản gốc truy vết, điều kiện phù hợp, giấy phép được xem xét** |
| Cách tạo data | Nhiều nguồn → trích xuất → fact có nguồn → ghép theo tuổi/giai đoạn/giống/kiểu trồng → coverage gaps |
| Trọng tâm phong phú | Không chỉ nhiệt/Kc: nước, ẩm đất, RH/VPD, gió, bức xạ, mưa/úng, bệnh, hành động và tương tác thời tiết |
| Cấu trúc RAG | PostgreSQL facts + Qdrant **V2 collection độc lập** + deterministic evaluation + Gemini explanation; V1 vẫn lưu nguyên |
| Knowledge graph | Quan hệ có khóa trong Postgres; **chưa cần Neo4j** |
| File code | Tách source ingestion, normalization, review, publish, age, evidence, risk, context, API |
| Thứ tự triển khai | **P-1 backup/isolate V1 → P0–P1**, sau đó P2–P3 → P4–P5 → P6–P7 |
| Chưa làm | **Chưa kiểm kê kết nối repo thật, chưa backup V1, chưa tạo collection V2**, chưa chạy CLI, chưa phê duyệt facts |

**Quy tắc nhất quán:** mỗi nguồn mới làm dữ liệu **phong phú hơn**, nhưng chỉ các fact có phạm vi và bằng chứng kiểm định mới được chuyển thành khuyến nghị tự động.


---

## LỊCH SỬ THAY ĐỔI

- **V3 — 31/10/2026:** bổ sung chương 0 bắt buộc: bảo tồn V1, kiểm kê, Qdrant collection độc lập, PostgreSQL/MinIO namespace, version routing, test chống nhiễu, cutover/rollback và cập nhật prompt Codex. Các chương về nguồn mở và pipeline V2 từ bản V2 tiếp tục được giữ nguyên về định hướng.

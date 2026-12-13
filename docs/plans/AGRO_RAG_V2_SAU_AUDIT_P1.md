# AGRO-RAG V2 — KẾ HOẠCH TRIỂN KHAI SAU KIỂM KÊ REPOSITORY

> **Trạng thái:** Kế hoạch triển khai dựa trên báo cáo P-1 do Codex phân tích repository; **chưa xác minh runtime**. Kế hoạch này là phần bổ sung thực thi cho `KE_HOACH_AGRO_RAG_3_LOAI_RAU_v3.md`, không thay thế các nguyên tắc nghiên cứu dữ liệu và thiết kế evidence trong V3.
>
> **Ngày cập nhật:** 2026-10-31. **Phạm vi:** cải xanh (`cai_xanh`), xà lách lá (`xa_lach`), rau muống cạn (V2 dùng ID hiện tại `rau_muong` với trường bắt buộc nhận diện hình thức canh tác *trồng cạn*). Không thay đổi dữ liệu ngò rí (`ngo`) và cải cúc (`cai_cuc`) thuộc V1.

## 0. Đã biết và chưa biết

| Nội dung | Đã xác minh qua code | Chưa xác minh tại runtime |
|---|---|---|
| Qdrant | Collection cấu hình mặc định `agri_knowledge`; embedding E5 multilingual, cosine; search cho phép `advisory`, `archive_clean` | Tên collection do `.env` override, số points, vector dimension, payload thực tế |
| Ingest V1 | `pipelines/knowledge/ingest.py`; `sync_archive_clean.py`; admin-worker có lệnh `rag_sync` | Job bên ngoài Compose, trạng thái worker hiện chạy |
| PostgreSQL | `documents`, `advice_traces`, các bảng Weather; chưa có bảng fact/evidence V2 | Dữ liệu thực tế, backup thành công |
| MinIO | Có original và clean text ở các prefix V1 | Object thực tế, dung lượng, khả năng restore |
| Chat | `backend/app/services/chat/service.py` kết hợp Weather, RAG, Gemini và chặn citation ngoài retrieved | Kết quả baseline khi runtime hoạt động |
| Source audit | Manifest local 1.942 records; chỉ 1 `APPROVED`, còn lại `REJECTED`/`REVIEW` | Sự trùng khớp với vectors đã có |

**Chốt nguyên tắc:** Không xóa/sửa vectors, bảng hoặc object V1; không tự động đưa tài liệu V1 sang V2; V2 chỉ dùng source và evidence đã duyệt; không fallback V1 khi V2 thiếu dữ liệu; không phát hành V2 cho nông dân trước khi dữ liệu đạt tiêu chí kiểm thử. `APPROVED` được định nghĩa trong namespace/workflow mới, không tự diễn dịch trạng thái `ACCEPTED` của importer legacy.

## 1. Những lỗ hổng cần chặn trước

1. `pipelines/knowledge/sync_archive_clean.py` hiện quét corpus cũ mà không bắt buộc `vetting_status=APPROVED`; giao diện admin có nút đồng bộ. Chỉ khóa **đường ghi V1** khi đã có backup và cơ chế toggle rõ ràng; không làm hỏng workflow đọc V1.
2. `backend/app/services/rag/retrieval.py` lọc `is_active` + scope `advisory/archive_clean` nhưng hậu lọc cây ở Python. V2 phải dùng **collection riêng** và **payload filter cứng** cho `crop_id`, `review_status`, `release_id`, `production_system` trước similarity search.
3. `KnowledgeRetriever.search()` có `ensure_collection()` và có thể tự tạo collection khi hỏi. **Reader V2** phải fail-closed nếu collection chưa tồn tại, không tự tạo, không âm thầm tìm V1.
4. `configs/crops.yaml` đang có 5 crop IDs. Giữ V1 và dữ liệu 5 cây; ở V2 chỉ cho 3 cây, trong đó rau muống chỉ là **rau muống cạn**. Không sửa cấu hình 5 cây toàn hệ thống khi chưa biết callsites; dùng allow-list theo V2.
5. Chưa có source registry, fact/evidence DB hoặc age/stage resolver; chỉ truyền `crop_age_days` vào context. Xây sau khi cô lập và chứng minh có nguồn đáng tin cho từng quan hệ tuổi–thời tiết–tác động.

## 2. Quyết định kỹ thuật mặc định

| Chủ đề | Quyết định |
|---|---|
| V1 storage | Giữ nguyên `agri_knowledge` và các tài liệu, bảng, MinIO prefix cũ |
| V2 storage | Collection mới `agro_knowledge_v2` **chỉ tạo bằng lệnh provision có chủ đích**, không từ chat; PostgreSQL tables/prefix V2 riêng |
| Embedding | Tái sử dụng `intfloat/multilingual-e5-base` trước; xác minh runtime vector dimension rồi mới provision |
| Route switch | Feature flag `RAG_V2_ENABLED=false` mặc định, mode V1 vẫn hoạt động cho đến khi cutover được phê duyệt |
| V2 missing evidence | Trả `KNOWLEDGE_UNAVAILABLE`/thông tin thiếu nguồn, **không fallback** |
| Danh mục cây V2 | `cai_xanh`, `xa_lach`, `rau_muong`; với `rau_muong` bắt buộc metadata `cultivation_system=upland`; không dùng tư liệu rau muống nước như đương nhiên tương thích |
| Duyệt nguồn | Chỉ `APPROVED` mới được publish; lưu reviewer, thời gian và phiên bản; review có thể thực hiện thủ công |
| Điều kiện V2 | `crop_id`, `cultivar` nếu biết, `age_basis` DAS/DAT, khoảng ngày tuổi, `cultivation_system`, `environment`, `release_id`, `source/evidence locator` |
| Đất | SoilGrids/đặc tính đất là module bổ sung; không coi là số đo độ ẩm vùng rễ. Không chặn việc xây RAG V2 nếu chưa kết nối Soil |
| Rollback | Toggle mode có chủ đích sang V1 admin/legacy; không xóa dữ liệu mới và cũ |
| Secrets và backup | Không commit `.env`, passwords, backup, snapshots; dùng thư mục backup ngoài git, vị trí phải xác định từ runtime thực tế |

## 3. Chia giai đoạn thực thi — một thay đổi nhỏ mỗi lượt Codex

| Giai đoạn | Công việc / file cần đọc hoặc cập nhật | Điều kiện hoàn thành |
|---|---|---|
| **P-1A: Documentation & baseline** | Đặt V3 và tài liệu này tại `docs/plans/`; kiểm tra `git status` và diff; tạo `docs/agro_rag/LEGACY_INVENTORY.md` và `BACKUP_RESTORE_RUNBOOK.md` từ code; ghi rõ mọi trường chưa xác minh | Tài liệu sát code; V1 code không đổi |
| **P-1B: Runtime & backup** | Khi Docker/runtime sẵn: kiểm tra Qdrant collection/points/aliases, PostgreSQL và MinIO; tạo snapshots/backups **ngoài repo** và thử phục hồi trong môi trường cô lập | Có backup được xác minh; không ảnh hưởng dữ liệu V1 |
| **P-1C: Freeze V1 writes** | Thêm guard điều khiển rõ ràng ở lệnh `rag_sync`, `sync_archive_clean.py`, admin worker/UI theo config thực tế, không vô hiệu hóa reads | `rag_sync` legacy không chạy ngoài ý muốn; V1 chat vẫn hoạt động; tests pass |
| **P0: V2 isolation scaffolding** | Config (định vị module settings thực), V2 reader/writer interface tách biệt, allow-list 3 cây, no auto-create on read; integration tests bằng mocks | Mặc định chưa bật; không query/upsert legacy; fail-closed |
| **P1: Source Registry** | Bảng source + version + document asset + approval state; dùng ORM/Alembic repo hiện tại; import danh mục nguồn dưới trạng thái chờ duyệt | Lưu provenance, retry/idempotency, review audit |
| **P2: Evidence Extraction** | Tái sử dụng PDF/DOCX/HTML/TXT extractors, thêm XLSX/CSV nếu cần; trích đoạn chính xác và facts có đơn vị, crop, tuổi, nguồn, điều kiện áp dụng; không bịa ngưỡng | Evidence locator truy lại đoạn/file gốc; rejected chưa publish |
| **P3: Publish to V2** | Đưa only approved chunks vào collection `agro_knowledge_v2`, metadata filter cứng; SQL fact theo release; indexing bất biến theo release | Không có V1 point trong V2; không cross-crop |
| **P4: Age + weather evaluation** | Age resolver từ ngày sau gieo/cấy, risk evaluator định lượng có bằng chứng; tận dụng Weather MOS và hourly API; soil optional | Không nội suy ngưỡng stress vô căn cứ; output có giới hạn rõ |
| **P5: Chat & admin cutover** | Giữ `chat/service.py` làm orchestration; bổ sung context V2, citation validator, trace release; UI review và test | 3 cây được hỗ trợ, legacy admin vẫn giữ, rollback test pass |

### Thư mục thực tế phải tái sử dụng, không tự đặt lại tên

```text
backend/app/services/rag/retrieval.py         # E5/Qdrant V1: không refactor lớn trong lượt đầu
backend/app/services/chat/service.py          # Weather+RAG+Gemini orchestration
backend/app/services/weather/context.py       # Weather context V1
backend/app/models/entities.py                # ORM: thêm schema V2 sau backup
backend/migrations/versions/                  # Alembic existing
pipelines/knowledge/ingest.py                 # extract/chunk reusable
pipelines/knowledge/sync_archive_clean.py     # legacy sync: cần bảo vệ
pipelines/admin_worker.py                    # allow-list ops
frontend/src/pages/admin-page.tsx             # nút đồng bộ RAG cũ
configs/crops.yaml                           # 5 cây hiện có, giữ nguyên V1
compose.yaml                                  # worker profiles, volumes
README.md                                     # bắt buộc cập nhật cho thay đổi thực thi
```

> **Không tự tạo** các file giả định như `version_router.py`, `settings.py` hay các package mới nếu code hiện hữu có thể đáp ứng. Codex cần kiểm tra import/call graph và đề xuất file tối thiểu trước khi viết.

## 4. Quy tắc dữ liệu nghiên cứu cho ba cây

- Chấp nhận bất kỳ nguồn PDF, HTML, DOCX, XLSX, CSV, thí nghiệm, bảng kỹ thuật… nếu **nội dung gốc có thể kiểm tra và liên kết với cây/tuổi/điều kiện**, không ưu tiên uy tín tên cơ quan thay cho chứng cứ.
- Một cây ghép nhiều nguồn: `source A (nảy mầm)` + `source B (phát triển lá)` + `source C (nước cuối vụ)`, nhưng không tự biến số ngày **sau xử lý** thành **ngày sau gieo**.
- Lưu đúng tên khoa học, giống, trồng ngoài đồng/nhà kính, gieo trực tiếp/cấy/hom, phạm vi tuổi, thời gian stress, đơn vị, địa lý, trích dẫn và mức độ chuyển giao.
- Mỗi fact có `source_id`, `source_version`, `locator`, `review_status` và loại bằng chứng `measured`, `experimental`, `guideline`, `derived` hoặc `qualitative`.
- Không tự điền ngưỡng stress gió, RH, nhiệt, mưa, ánh sáng cho mọi ngày tuổi; nếu thiếu thì thiếu.
- V2 chỉ dùng các bằng chứng `APPROVED` tương ứng với release/crop/age/cultivation; dữ liệu còn trong hàng đợi review không được tạo embeddings active.

## 5. Tests tối thiểu bắt buộc

1. Default boot vẫn giữ V1, feature flag V2 mặc định false.
2. V2 reader không tự tạo collection; không tồn tại => unavailable.
3. V2 reader/writer không bao giờ trỏ vào `agri_knowledge`.
4. V2 request ngoài 3 cây => `UNSUPPORTED_CROP`.
5. V2 `rau_muong` bắt buộc canh tác trồng cạn khi dùng nguồn; không tìm dữ liệu rau muống nước.
6. Qdrant V2 search bắt buộc filter active + approved + release + crop + cultivation.
7. Chưa approved => chưa có active vectors, không đi vào Gemini context.
8. Không có V2 facts => không âm thầm fallback sang V1.
9. V1 chat vẫn không đổi khi V2 flag false.
10. `rag_sync` legacy không thể chạy bất ngờ sau khi guard được bật, nhưng có cơ chế hồi phục có chủ đích.
11. Source/citation locator truy được file và đoạn gốc; duplicate re-ingest không nhân bản records.
12. Thay đổi code phải cập nhật README; không ghi secrets/backup trong Git.

## 6. Prompt Codex đầu tiên sau audit

> Dán nội dung bên dưới vào Codex **sau khi đặt cả V3 và file này vào `docs/plans/`**. Đây là giai đoạn P-1A, không sửa code production.

```text
NHIỆM VỤ P-1A SAU AUDIT — TÀI LIỆU HÓA VÀ CHUẨN BỊ BẢO TỒN RAG V1

Đọc docs/plans/KE_HOACH_AGRO_RAG_3_LOAI_RAU_v3.md và docs/plans/AGRO_RAG_V2_SAU_AUDIT_P1.md.
Lấy repository thực tế làm nguồn sự thật. Đã có audit P-1 đọc code nhưng Docker runtime chưa hoạt động.

1) Chạy git status, xem diff liên quan (chỉ đọc), không ghi đè working tree đang dirty.
2) Xác nhận đường dẫn thật và các callsite: backend/app/services/rag/retrieval.py,
   backend/app/services/chat/service.py, pipelines/knowledge/ingest.py,
   pipelines/knowledge/sync_archive_clean.py, pipelines/admin_worker.py,
   frontend/src/pages/admin-page.tsx, configs/crops.yaml, compose.yaml.
3) Tạo hoặc cập nhật CHỈ tài liệu dưới docs/agro_rag/:
   - LEGACY_INVENTORY.md: đường ingest/read/search/upsert, bảng, prefix, workers, env var NAMES;
     phần xác minh qua code và phần chưa xác minh runtime tách riêng.
   - BACKUP_RESTORE_RUNBOOK.md: checklist backup PostgreSQL/Qdrant/MinIO và kiểm tra restore
     ở môi trường cô lập; KHÔNG chạy lệnh backup/restore lúc này.
   - MIGRATION_CHECKLIST.md: P-1B -> P-1C -> P0...; gate/rollback/acceptance tests.
4) Đánh dấu cụ thể nút admin rag_sync và worker command có thể re-ingest legacy.
5) Chỉ ra chính xác nơi cần đặt feature flag để chặn legacy ingest sau khi backup hoàn tất.
6) Đề xuất các file sửa ít nhất cho P-1C; KHÔNG sửa chúng ở lượt này.
7) Không chạy migration, Docker Compose, ingest, collection creation, Qdrant writes,
   database writes, git clean/reset/checkout, reformat toàn repo hay publish/deploy.
8) Không hiện giá trị secret trong output. Cập nhật README chỉ nếu cần chỉ dẫn tài liệu mới,
   không làm thay đổi run commands cũ.

Kết quả: 3 file Markdown ở docs/agro_rag/ + bảng file/callsite/risks/next step.
DỪNG SAU P-1A, KHÔNG TỰ TIẾP TỤC SỬA CODE.
```

## 7. Điểm dừng trước khi cho phép thực hiện P-1B hoặc P-1C

- Khi Docker chưa hoạt động, **không thể tuyên bố đã backup/restore thành công**.
- Trước thao tác snapshot: xác nhận đúng Docker context, Qdrant collection name/runtime, PostgreSQL DB/schema, MinIO bucket/objects; sao lưu ngoài Git; không xóa/truncate/recreate.
- Trước freeze ingest: chụp baseline V1 và thực hiện test sau toggle để không vô tình chặn weather workers hoặc toàn bộ admin worker.
- Trước tạo Qdrant V2: xác nhận embedding dimension và release/filter contract; collection chỉ được tạo có chủ đích.
- Trước thay đổi chat: phải có test không rò tài liệu V1 và source evidence approved.

## 8. Bảng chốt

| Câu hỏi | Câu trả lời |
|---|---|
| Có cần xóa ngò/cải cúc cũ? | Không; vẫn ở V1 |
| Có phải dựng Qdrant mới? | Không; tạo collection V2 mới khi tới P0/P3 |
| Có code lại chatbot? | Không; mở rộng điểm ghép context có kiểm soát |
| Bây giờ làm gì? | Copy 2 file kế hoạch vào `docs/plans/`, chạy prompt P-1A |
| Có được sửa DB/collection ngay? | Không; runtime/backup chưa xác minh |
| Tiêu chí nguồn? | Nội dung gốc, đúng cây/tuổi, kiểm chứng và truy vết được; không dựa vào tên tuổi website |

## 9. Prompt P-1B khi Docker runtime đã hoạt động — VERIFY & BACKUP, CHƯA MIGRATE

```text
NHIỆM VỤ P-1B — XÁC MINH RUNTIME VÀ SAO LƯU V1 CÓ THỂ PHỤC HỒI

Đã hoàn thành P-1A và đã đặt tài liệu V3 cùng AGRO_RAG_V2_SAU_AUDIT_P1.md vào docs/plans/.
Tất cả dữ liệu V1 phải được bảo tồn; không xóa, không đổi collection và không chạy ingest.

1. Kiểm tra `docker context`, Compose services và volumes theo compose.yaml; xác nhận runtime
   thực tế (Docker Desktop có thể chưa chạy). Nếu không kết nối được, ghi BLOCKED và DỪNG,
   không sửa file/config để thử khởi tạo hệ thống.
2. Nếu runtime chạy: kiểm tra Qdrant collections/aliases/point counts/vector config ở chế độ đọc;
   đối chiếu tên collection với cấu hình env hiện hành (chỉ in TÊN env, không in secret).
3. Kiểm tra PostgreSQL database/tables/record counts liên quan RAG, MinIO bucket/prefix
   và trạng thái admin-worker/knowledge pipeline theo cách đọc an toàn.
4. Đề xuất backup dựa trên loại deployment thật và vị trí volumes thật. Không sử dụng
   `docker compose down -v`, DROP/TRUNCATE/DELETE, collection recreate, data reindex.
5. Trước bất kỳ thao tác snapshot/export nào, cho biết phạm vi, lệnh, đường dẫn đích
   nằm ngoài repo và ảnh hưởng vận hành. Chỉ thực hiện khi đã được tôi chấp thuận rõ ràng.
6. Khi được phép tạo backup, xác minh checksum/metadata của file backup và thử restore
   trong môi trường cô lập hoặc collection/tên DB KHÁC; tuyệt đối không restore đè V1.
7. Xuất docs/agro_rag/RUNTIME_AND_BACKUP_REPORT.md với trạng thái PASS/BLOCKED từng mục,
   các thành phần chưa xác minh và bước P-1C có thể tiến hành hay chưa.

KHÔNG thay đổi code, env, dữ liệu hay triển khai V2 trong lượt này.
```

## 10. Prompt triển khai code an toàn P0 — chỉ sau khi P-1B PASS

```text
NHIỆM VỤ P0 — THIẾT LẬP RANH GIỚI RAG V2 Ở MỨC CODE, MẶC ĐỊNH TẮT

Đọc docs/plans/KE_HOACH_AGRO_RAG_3_LOAI_RAU_v3.md,
     docs/plans/AGRO_RAG_V2_SAU_AUDIT_P1.md,
     docs/agro_rag/RUNTIME_AND_BACKUP_REPORT.md.
Điều kiện: đã backup/restore-test V1, có baseline regression và phase P-1C được phê duyệt.
Nếu thiếu điều kiện, DỪNG; không tự ý chỉnh code.

- Kiểm tra file cấu hình settings thật; thêm các setting V2 với default DISABLED,
  collection V2 khác V1, explicit release ID, three-crop allow-list.
- Giữ nguyên V1 retrieval khi V2 tắt. Không sửa logic Weather, Gemini hoặc dữ liệu V1.
- Tạo lớp V2 retriever tách biệt, đọc collection V2 rõ ràng; read path không được gọi
  `ensure_collection`/create_collection; không fallback về V1; kiểm metadata crop,
  release, approval, cultivation_system. Dùng embedding model đang có khi phù hợp.
- Chưa tạo collection thực tế và chưa migrate database trong phase này.
- Thêm unit/integration tests dùng mock Qdrant: V2 unavailable, no fallback,
  cross-crop filtering, unapproved blocked, default V1 remains functional.
- Không sửa đổi worker RAG cũ khi phase P-1C chưa xác nhận an toàn.
- Cập nhật README: cấu hình, luồng input/output, cách chạy test, cách rollback.
- Báo cáo file đã sửa, test đã chạy, phần không xác minh được; dừng sau P0.
```

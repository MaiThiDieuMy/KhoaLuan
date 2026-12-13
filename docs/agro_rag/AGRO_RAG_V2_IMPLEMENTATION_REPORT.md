# Báo cáo triển khai Agro-RAG V2

**Ngày cập nhật:** 2026-11-01 (Asia/Ho_Chi_Minh)  
**Phạm vi thực hiện:** bảo tồn V1, schema/storage/code V2 tách biệt, source acquisition ở trạng thái review.  
**Trạng thái phát hành cho người dùng:** **BLOCKED — đúng chủ đích.** `RAG_V2_ENABLED=false`; không có fallback V1 cho request V2.

## 1. Kết luận điều hành

| Hạng mục | Trạng thái | Bằng chứng |
|---|---|---|
| Bảo tồn V1 | PASS | Backup ngoài Git, checksum và ba restore drill đều PASS. |
| Freeze ghi V1 | PASS | `RAG_V1_WRITES_ENABLED=false` mặc định; upload/ingest/sync/admin `rag_sync` bị chặn trước khi ghi. Đường đọc V1 giữ nguyên. |
| Schema PostgreSQL V2 | PASS | Alembic `20261031_04` đã thêm độc lập 5 bảng `agro_*`; không đổi bảng V1. |
| Qdrant/MinIO V2 | PASS | `agro_knowledge_v2` 768/Cosine, 0 points; prefix `agro-rag/v2/` riêng. |
| Thu thập source V2 | PASS cho import review | 3 asset thực tế đã được lưu, 3 evidence `REVIEW_REQUIRED`, 0 vector. |
| Evidence/facts đã duyệt và publish | BLOCKED | Chưa có reviewer phê duyệt, chưa có fact có age range/release đủ điều kiện. |
| V2 chat người dùng | BLOCKED | Feature flag tắt và collection không có evidence published. Không được bật trước acceptance. |

## 2. Backup và restore drill V1

Backup nằm **ngoài Git** tại:

```text
C:\Data\khoaluan\backups\KhoaLuan\rag-v1\v1-pre-v2-20261031-061558\
```

| Artifact | Dung lượng sau kiểm checksum |
|---|---:|
| `postgres/application.dump` | 2.270.162 bytes |
| `postgres/globals.sql` | 675 bytes |
| Qdrant snapshot `agri_knowledge-…snapshot` | 147.063.808 bytes |
| `minio/minio-data.tar` | 4.547.751.936 bytes |
| MinIO object manifest | 3.300 objects |
| `manifests/SHA256SUMS.json` | SHA-256 cho mọi artifact chính |

Kết quả restore cô lập:

| Thành phần | Môi trường restore tạm | Kiểm tra PASS |
|---|---|---|
| PostgreSQL 16 | container/volume tạm, đã dọn | `documents=1271`, 11 bảng public |
| Qdrant 1.14 | container/volume/cổng localhost tạm, đã dọn | `agri_knowledge` green, 12.958 points, 768/Cosine |
| MinIO | volume/container/cổng localhost tạm, đã dọn | 3.300 object, key chuẩn hóa và size khớp; đọc được object mẫu |

Các dump/snapshot nhị phân được export byte-safe bằng `docker cp`; không dùng PowerShell redirect cho binary artifact. Không có restore nào ghi đè V1.

## 3. Bảo tồn và freeze V1

V1 được giữ nguyên:

- PostgreSQL `documents`: 1.271 rows; Qdrant `agri_knowledge`: 12.958 points, 768/Cosine.
- Bucket `agro-verification` và prefix V1 không bị đổi tên/xóa/reindex.
- V1 reader vẫn là `backend/app/services/rag/retrieval.py`; nó chỉ hoạt động khi request dùng mode mặc định `v1`.

Guard đã thêm:

| Đường ghi V1 | Hành vi mới |
|---|---|
| `pipelines/knowledge/ingest.py` | Chặn ở đầu `ingest_document()` nếu flag freeze còn hiệu lực. |
| `pipelines/knowledge/sync_archive_clean.py` | Chặn trước mọi thay đổi DB/MinIO/Qdrant. |
| `pipelines/admin_worker.py` và API admin | Từ chối `rag_sync` khi freeze còn hiệu lực. |
| `POST /documents` | Trả 409, hướng sang workflow review V2. |
| Admin UI V1 | Nút `rag_sync` hiển thị disabled cùng lý do. |

Chỉ một thao tác có chủ đích đặt `RAG_V1_WRITES_ENABLED=true` mới có thể mở lại đường ghi V1; việc đó không xảy ra trong lần triển khai này.

## 4. Schema và storage V2

Migration `backend/migrations/versions/20261031_04_agro_rag_v2.py` đã tạo additive-only:

```text
agro_sources
agro_source_versions
agro_evidence
agro_facts
agro_ingest_runs
```

Các lifecycle được code hóa: `DISCOVERED → EXTRACTED → REVIEW_REQUIRED → APPROVED → PUBLISHED`, cùng `REJECTED` và `SUPERSEDED`. Chỉ `APPROVED`/`PUBLISHED` mới là đầu vào hợp lệ của publisher; importer không tự phê duyệt.

Qdrant đã provision riêng:

| Property | Giá trị |
|---|---|
| Collection | `agro_knowledge_v2` |
| Vector | 768, Cosine (lấy từ dimension V1 đã xác minh; không thay V1) |
| Points hiện có | 0 |
| Payload indexes | `crop_id`, `review_status`, `release_id`, `source_id`, `production_system`, `age_basis` |

MinIO V2 dùng namespace riêng trong bucket thực tế:

```text
agro-rag/v2/releases/agro_v2_r1/.keep
agro-rag/v2/sources/<source-id>/sha256/<content-hash>/source.*
agro-rag/v2/sources/<source-id>/sha256/<content-hash>/extracted.txt
```

Không có copy/migration hàng loạt từ V1. V2 reader không gọi `ensure_collection()` và không query `agri_knowledge`.

## 5. Source discovery, validation và import review

Manifest là [agro_rag_v2_review_candidates.yaml](../../configs/rag_sources/agro_rag_v2_review_candidates.yaml). Đây là kết quả **sau discovery**, không phải whitelist discovery. Mỗi entry có URL công khai, crop/scope, ghi chú áp dụng/reuse; toàn bộ excerpt phải khớp text trích xuất **trước khi importer ghi object V2 hoặc tạo evidence**.

| Crop V2 | Source công khai đã import | Scope đã xác minh | Runtime state |
|---|---|---|---|
| `cai_xanh` / *Brassica juncea* | [Quy trình kỹ thuật sản xuất cải xanh hữu cơ — Khuyến nông Hà Nội](https://khuyennonghanoi.gov.vn/vi/bai-viet/quy-trinh-ky-thuat-san-xuat-cai-xanh-huu-co-ban-hanh-kem-theo-quyet-dinh-so-2660-qd-snn-ngay-29-12-2017--) | Việt Nam; production `upland` | asset + extracted text; 1 evidence `REVIEW_REQUIRED` |
| `xa_lach` / *Lactuca sativa* | [Sổ tay rau ăn lá — Tuyên Quang](https://apictt.tuyenquang.gov.vn/uploads/attachments/cay-rau-an-la-final.pdf) | Việt Nam; production `upland` | asset + extracted text; 1 evidence `REVIEW_REQUIRED` |
| `rau_muong` / *Ipomoea aquatica* | [Quy trình sản xuất rau muống — Đà Nẵng](https://cttdt.danangportal.gov.vn/documents/37638/164901/94.2025.QD.UBND.signed%20-1-.signed.signed.pdf) | Nguồn phân biệt rõ rau muống cạn; production bắt buộc `upland` | asset + extracted text; 1 evidence `REVIEW_REQUIRED` |

Inventory sau import:

```text
agro_sources:          3, toàn bộ REVIEW_REQUIRED
agro_source_versions:  3
agro_evidence:         3, toàn bộ REVIEW_REQUIRED
agro_facts:            0
agro_ingest_runs:      import thành công, 3 source / 3 evidence / 0 vector
MinIO V2:              7 objects (marker + 3 source asset + 3 extracted text)
Qdrant V2:             0 points
```

Điều này không phải tuyên bố rằng các source đã được duyệt cho tư vấn. Importer chỉ xác thực URL/download/hash/extraction và excerpt. Reviewer vẫn phải đánh giá nội dung, điều kiện áp dụng địa phương, locator và quyền sử dụng trước khi approve.

## 6. Retrieval, age/risk, chat và admin

- `backend/app/services/agro_rag_v2/retrieval.py` là reader tách biệt. Nó bắt buộc filter server-side: `is_active`, `review_status`, `release_id`, `crop_id`, `production_system`, `age_basis`; hậu lọc age range và score. Thiếu collection/evidence trả `KNOWLEDGE_UNAVAILABLE`.
- V2 chỉ cho `cai_xanh`, `xa_lach`, `rau_muong`; rau muống phải dùng `production_system=upland`. `ngo`, `cai_cuc` trả `UNSUPPORTED_CROP`.
- `backend/app/services/agro_rag_v2/risk.py` chỉ evaluate điều kiện thời tiết khi fact đã duyệt cung cấp comparison, citation locator và age scope. Không có ngưỡng nông học hard-code trong code/profile.
- `ChatRequest` có mode rõ ràng `rag_version: v1|v2`, `production_system`, `age_basis`. `v1` là default. Request V2 khi feature tắt/missing evidence trả `unavailable` kèm `KNOWLEDGE_UNAVAILABLE`, không fallback V1 và không có document URL V1 trong citation.
- Chat trace lưu request mode/release qua `request_normalized`; response V2 có `knowledge_version` và `knowledge_release_id`.
- Admin có endpoint và UI `RAG V2 review`: inventory, approve/reject evidence, tạo fact chỉ từ evidence `APPROVED` có age scope đầy đủ, rồi publish fact. Scope crop/production/age và locator/statement của fact được copy từ evidence, không nhận từ form. UI V1 vẫn giữ read/verify, còn sync bị freeze.
- Publisher chỉ vector hoá evidence khi có fact cùng release ở trạng thái `PUBLISHED`; fact/evidence/source phải qua lifecycle publish. Fact không có age scope hoặc chưa publish không thể tạo vector.

## 7. Verification đã chạy

| Check | Kết quả |
|---|---|
| `python -m pytest -q tests` | **85 passed, 1 skipped** |
| V2 + V1 focused regression | **31 passed** |
| `python -m compileall -q backend/app pipelines/knowledge` | PASS |
| Manifest source structural validation | PASS (đúng 3 crop, rau muống upland) |
| `npm run build` trong `frontend/` | PASS |
| Migration live | PASS, revision `20261031_04` applied |
| Full repository `pytest` | BLOCKED ở collection bởi test archive cũ `archive/weather_training_pipeline/test_historical_pipeline.py` import package `src` đã được repository dọn có chủ đích; không khôi phục archive cũ. |

## 8. Điều kiện bắt buộc trước khi bật V2

1. Reviewer approve/reject từng evidence theo source text, locator, crop, production system, geographic applicability và reuse terms.
2. Tạo `agro_facts` có `release_id=agro_v2_r1`, `crop_id`, `production_system`, `age_basis`, age range, fact/evidence locator; không bịa threshold hay liều lượng.
3. Publish facts đã approved; chỉ sau đó chạy explicit publisher với `RAG_V2_WRITE_ENABLED=true` trong một lệnh V2 có xác nhận để tạo vectors. Publisher chỉ nhận fact đã `PUBLISHED` và evidence/source cùng lifecycle.
4. Xác minh Qdrant V2 chỉ có payload approved/published đúng release và test integration cho 3 crop, age mismatch, `rau_muong` non-upland, empty collection và no-V1-fallback.
5. Chạy acceptance chat/admin với Weather context và Gemini, kiểm citation/trace/release; sau đó mới có thể đề xuất đổi `RAG_V2_ENABLED=true` bằng thay đổi cấu hình được phê duyệt riêng.

## 9. Rollback và rủi ro còn lại

Rollback đường đọc là đặt/giữ `RAG_V2_ENABLED=false`; không xóa V2/V1 data và không cần restore backup. V1 tiếp tục mode mặc định.

Rủi ro còn lại:

- Không có evidence/fact V2 đã được reviewer phê duyệt; đây là blocker chính cho publisher/chat.
- Ba source có phạm vi địa phương/production khác nhau; không được tổng quát hóa sang Bình Định/Gia Lai nếu reviewer chưa xác nhận.
- V2 profile cố ý không có threshold. Bất kỳ risk rule thực tế nào phải đến từ fact approved có citation và locator.
- V1 Qdrant legacy vẫn không có payload index và có một point `review` thiếu scope; không sửa trong phạm vi V2.
- Backend/frontend không được khởi động cho người dùng trong lượt này; V2 chưa được vận hành như production deployment.

## 10. Inventory runtime cuối — 2026-11-01

Kiểm tra chỉ đọc sau lần import/review và sau migration xác nhận:

| Hạng mục | Kết quả cuối |
|---|---|
| Docker services dữ liệu | PostgreSQL, Qdrant và MinIO `Up`/healthy; 11 container Compose khác `Exited` |
| Writer/job RAG | backend, pipeline và admin-worker đều dừng; `admin_operations` chỉ có 1 `model_prepare` và 1 `model_verify` queued, không có job RAG |
| V1 PostgreSQL | `documents=1.271`: `ready/archive_clean=1.270`, `ready/review=1` |
| V1 Qdrant | `agri_knowledge` green, 12.958 points, 768/Cosine, aliases rỗng |
| Schema | `alembic_version=20261031_04` |
| V2 PostgreSQL | 3 source + 3 version + 3 evidence, tất cả `REVIEW_REQUIRED`; 0 fact |
| V2 scopes | đúng một candidate `upland` cho mỗi `cai_xanh`, `xa_lach`, `rau_muong` |
| V2 Qdrant | `agro_knowledge_v2` green, 0 points, 768/Cosine; có 6 payload index scope/release/review |
| V2 MinIO | 7 object: marker release + 3 source asset + 3 extracted text dưới `agro-rag/v2/` |

Các chỉ số V1 PostgreSQL/Qdrant khớp baseline trước V2. Cổng hiện tại là **V1 preservation PASS**, **V2 staging PASS**, và **V2 user release BLOCKED** cho đến khi hoàn thành các điều kiện ở mục 8. Không có V2 vector, reindex V1, hoặc thay đổi dữ liệu V1 trong inventory cuối.

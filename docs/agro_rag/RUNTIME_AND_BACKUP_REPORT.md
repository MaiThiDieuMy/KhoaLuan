# P-1B — Xác minh runtime và bảo tồn Agro-RAG V1

**Ngày kiểm tra:** 2026-10-31  
**Phạm vi ban đầu:** chỉ đọc; không chạy backup/restore, migration, ingest, reindex, xoá dữ liệu, tạo collection hay sửa `.env`.  
**Trạng thái được thay thế bởi cập nhật 2026-11-01 bên dưới.**

## Cập nhật 2026-11-01 — backup/restore V1 PASS và cổng bảo tồn đã mở

Backup V1 thực tế nằm ngoài Git tại `C:\Data\khoaluan\backups\KhoaLuan\rag-v1\v1-pre-v2-20261031-061558\`. SHA-256 đã được tạo cho các artifact chính. PostgreSQL custom dump (2.270.162 bytes), globals SQL (675 bytes), Qdrant snapshot `agri_knowledge` (147.063.808 bytes), MinIO volume archive (4.547.751.936 bytes) và manifest 3.300 object đều tồn tại.

Restore drill hoàn toàn cô lập đã PASS:

- PostgreSQL: restore dump cho ra 1.271 `documents`, 11 bảng public.
- Qdrant: restore snapshot cho ra collection green, 12.958 points, 768/Cosine.
- MinIO: 3.300 object khớp key chuẩn hóa và size; đọc được object mẫu.

Container/volume tạm của drill đã được dọn; V1 không bị restore đè. Vì PowerShell redirect làm hỏng binary ở lần thử đầu, dump Qdrant/PostgreSQL cuối cùng được export lại bằng `docker cp` byte-safe trước khi kiểm checksum/restore.

**Kết luận cập nhật:** V1 preservation gate **PASS**. Các đoạn trong báo cáo cũ nói backup chưa được thực hiện hoặc P-1C bị BLOCKED chỉ còn là lịch sử probe, không phải trạng thái hiện hành.

> Cập nhật 2026-10-31 dưới đây là kết quả runtime hiện hành và thay thế các trạng thái UNKNOWN/BLOCKED của lần probe đầu tiên ở các mục lịch sử phía dưới.

## Cập nhật 2026-11-01 — bảo tồn V1 sau staging V2

Sau backup/restore drill PASS, migration additive V2 và import review-only, kiểm tra chỉ đọc xác nhận V1 vẫn giữ `documents=1.271` (1.270 `archive_clean`, 1 `review`) và Qdrant `agri_knowledge=12.958` point, 768/Cosine, aliases rỗng. Không có backend, pipeline hay admin-worker đang chạy; queue chỉ có hai job model, không có writer RAG.

V2 dùng collection/prefix riêng `agro_knowledge_v2` / `agro-rag/v2/`: 3 source + 3 evidence đều `REVIEW_REQUIRED`, 0 fact và 0 V2 vector. Toàn bộ inventory V2, gate phát hành và lệnh publish tương lai được ghi tại [AGRO_RAG_V2_IMPLEMENTATION_REPORT.md](AGRO_RAG_V2_IMPLEMENTATION_REPORT.md). V2 user release vẫn **BLOCKED**; V1 preservation **PASS**.

## Cập nhật 2026-10-31 — inventory runtime đã xác minh

Docker Engine truy cập được. Có 14 container Compose; PostgreSQL, Qdrant và MinIO đang chạy, còn 11 container khác Exited. Không có backend, pipeline hoặc admin-worker đang chạy, nên không có writer RAG Compose hoạt động.

| Service | Trạng thái quan sát | Kết luận |
|---|---|---|
| postgres | Up, healthy | Đã query chỉ đọc |
| qdrant | Up; collection status green, optimizer ok | Đã query chỉ đọc |
| minio | Up, healthy | Đã inventory chỉ đọc |
| backend | Exited (137) | Không có retrieval/ingest API process |
| pipeline | Exited (137) | Không có pipeline writer |
| admin-worker | Exited (1) | Không thể chạy rag_sync --ingest |
| frontend | Exited (0) | Không có UI process |
| weather-scheduler | Exited (137) | Không thuộc writer RAG |
| alertmanager, grafana, prometheus, promtail | Exited (0) | Không ảnh hưởng RAG data |
| loki, mlflow | Exited (137) | Không ảnh hưởng RAG data |

Danh sách process của ba data container chỉ có PostgreSQL server/background workers, binary Qdrant và MinIO server. Bảng admin_operations chỉ có hai job queued: model_prepare và model_verify. Không có rag_sync hoặc rag_verify queued/running.

### Docker volumes và dung lượng

| Volume thực tế | Mountpoint Docker | Dung lượng | Trạng thái |
|---|---|---:|---|
| agro-weather_postgres_data | /var/lib/docker/volumes/agro-weather_postgres_data/_data | 106 MB | gắn với PostgreSQL |
| agro-weather_qdrant_data | /var/lib/docker/volumes/agro-weather_qdrant_data/_data | 656,1 MB | gắn với Qdrant |
| agro-weather_minio_data | /var/lib/docker/volumes/agro-weather_minio_data/_data | 4,539 GB | gắn với MinIO |

Các volume dùng driver local, Compose project agro-weather và network agro-weather_default. Ổ C: có 98.340.630.528 byte trống, xấp xỉ 91,6 GiB.

### Qdrant V1

| Hạng mục | Giá trị xác minh |
|---|---|
| Collections | chỉ có agri_knowledge |
| Aliases | không có |
| QDRANT_COLLECTION trong backend, pipeline, admin-worker | agri_knowledge |
| Points | 12.958 |
| Distinct document_id trong payload | 1.271 |
| Vector size / distance | 768 / Cosine |
| Status / optimizer / segments | green / ok / 8 |
| Payload storage | on_disk_payload=true |
| Indexed vectors | 0; collection có ngưỡng indexing 20.000 |
| Payload index schema | rỗng |

Payload field xuất hiện trên mọi point: chunk_id, content_hash, crop_tags, document_id, geography, is_active, knowledge_group, page_or_section, published_date, source_id, source_org, source_url, text, title và version. Có 12.957 point có retrieval_scope và source_metadata.

| Retrieval scope | Points |
|---|---:|
| archive_clean | 12.957 |
| thiếu field | 1 |

Point thiếu retrieval_scope thuộc document PostgreSQL ready/review, không thuộc corpus archive_clean. Không sửa payload này trong P-1B. Endpoint facet cho retrieval_scope trả HTTP 400 do payload index schema rỗng; scope được kiểm kê bằng scroll chỉ đọc, không lấy vector.

### PostgreSQL V1

Bảng documents tồn tại, có 18 cột gồm object_path, ingest_text_path, clean_text_path, content_hash, crop_tags, retrieval_scope và source_metadata.

| Chỉ số | Giá trị |
|---|---:|
| Tổng documents | 1.271 |
| Có clean_text_path | 1.271 |
| Có ingest_text_path | 1.270 |
| Có content_hash / hash phân biệt | 1.271 / 1.271 |
| Lần tải sớm nhất / mới nhất | 2026-09-10 / 2026-10-22 UTC |

| Status | Retrieval scope | Documents |
|---|---|---:|
| ready | archive_clean | 1.270 |
| ready | review | 1 |

Metadata của toàn bộ 1.270 archive_clean document có các nhóm khóa archive_clean_sync, archive_clean_manifest_source_ids, archive_clean_paths, archive_clean_source_urls, clean_path, raw_path, source_id, source_category, source_tier, vetting_status, extraction_status và extraction_method. Báo cáo không xuất giá trị metadata hoặc URL.

Phân bố crop tag: cai_cuc 118, cai_xanh 194, ngo 135, rau_muong 196, xa_lach 224.

### MinIO V1

S3_BUCKET hiệu lực trong backend, pipeline và admin-worker là agro-verification, không phải giá trị mặc định agro-data. Bucket agro-verification là un-versioned.

| Prefix | Objects | Tổng byte |
|---|---:|---:|
| archive-clean/ | 551 | 5.868.534 |
| crawled-corpus/ | 1.438 | 144.031.049 |
| documents/ | 1.272 | 13.705.208 |
| forecast-imports/ | 1 | 6.833 |
| mlflow/ | 18 | 1.699.380 |
| weather/ | 20 | 4.372.468.168 |

Ba prefix RAG có 3.261 object, tổng 163.604.791 byte. Alias mc local không có quyền list bucket; inventory đã dùng alias in-memory với credential sẵn trong container. Credential không được in, ghi file hay thêm cấu hình.

### Đối chiếu runtime với manifest RAG V1

| Hạng mục | Kết quả |
|---|---|
| Archive manifest cục bộ | 1.942 records: 1.315 SUCCESS, 591 FAILED, 36 DUPLICATE |
| SUCCESS có clean file cục bộ còn tồn tại | 1.270 |
| PostgreSQL archive_clean documents | 1.270 |
| Source ID manifest-clean thiếu document runtime | 0 |
| Source ID runtime ngoài manifest-clean | 0 |
| Qdrant distinct document_id | 1.271, khớp tổng documents PostgreSQL |
| DB object/text path tồn tại MinIO | 3.261 / 3.261 |
| Object dư trong ba prefix RAG so với DB | 0 |

45 record SUCCESS trong manifest không còn clean file cục bộ và không có document archive_clean runtime. Đây là chênh lệch lịch sử đã có; không được tự ingest, reindex hay materialize lại. Document thứ 1.271 có scope review, object nguồn riêng dưới documents/, và là point Qdrant duy nhất thiếu retrieval_scope; vẫn phải giữ trong backup V1.

### Rủi ro hiện hành

1. Chưa có backup ngoài Git và chưa có restore drill; đây là blocker duy nhất để bảo tồn trước P-1C.
2. Backup phải dùng bucket thực tế agro-verification, không phải agro-data.
3. Backup phải giữ toàn bộ bucket, gồm weather/, forecast-imports/ và mlflow/, để không làm tổn hại Weather branch hay liên kết ứng dụng.
4. Qdrant V1 không có payload index và có một point review thiếu scope. Đây là dữ liệu/hiệu năng legacy để ghi nhận, không tự sửa ở V1.
5. 11 container đang Exited. Không tự khởi động backend, pipeline hay admin-worker trong P-1B.

## Kế hoạch backup cụ thể — chưa được phê duyệt, chưa thực thi

### Đích, dung lượng và phạm vi

Đích ngoài Git đề xuất:

    C:\Data\khoaluan\backups\KhoaLuan\rag-v1\<UTC-timestamp>\

Không tạo thư mục này trong lượt P-1B. Phạm vi là toàn bộ database ứng dụng, Qdrant collection agri_knowledge, toàn bộ bucket agro-verification và snapshot cục bộ data\agri_rag\. Ba volume hiện dùng khoảng 5,30 GB; cần tối thiểu 20 GiB trống tại đích để chứa backup, checksum và khoảng đệm restore drill. Ổ C: hiện đủ dung lượng.

Trước backup cần xác nhận lại postgres/qdrant/minio vẫn healthy, writer vẫn dừng, không có rag_sync queued/running, collection/bucket không đổi và người phụ trách phê duyệt cửa sổ backup.

### Lệnh chỉ được chạy sau phê duyệt

Chuẩn bị thư mục:

    $BackupRoot = 'C:\Data\khoaluan\backups\KhoaLuan\rag-v1'
    $RunId = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
    $BackupRun = Join-Path $BackupRoot $RunId
    New-Item -ItemType Directory -Force -Path "$BackupRun\postgres", "$BackupRun\qdrant", "$BackupRun\minio", "$BackupRun\local-manifests" | Out-Null

PostgreSQL logical dump toàn bộ database ứng dụng và globals:

    docker exec agro-weather-postgres-1 sh -lc 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner --no-privileges' > "$BackupRun\postgres\application.dump"
    docker exec agro-weather-postgres-1 sh -lc 'exec pg_dumpall -U "$POSTGRES_USER" --globals-only' > "$BackupRun\postgres\globals.sql"
    docker run --rm -v "$BackupRun\postgres:/backup:ro" --entrypoint pg_restore postgres:16-alpine --list /backup/application.dump > "$BackupRun\postgres\archive-list.txt"

Qdrant metadata và snapshot. Snapshot path đã xác minh là /qdrant/snapshots và không phải volume mount; phải docker cp snapshot ngay ra $BackupRun:

    docker exec agro-weather-postgres-1 wget -qO- http://qdrant:6333/collections/agri_knowledge > "$BackupRun\qdrant\collection-info.json"
    docker exec agro-weather-postgres-1 wget -qO- http://qdrant:6333/aliases > "$BackupRun\qdrant\aliases.json"
    $SnapshotResponse = '{}' | docker exec -i agro-weather-postgres-1 wget -qO- --header "Content-Type: application/json" --post-file - http://qdrant:6333/collections/agri_knowledge/snapshots
    $SnapshotName = ($SnapshotResponse | ConvertFrom-Json).result.name
    docker cp "agro-weather-qdrant-1:/qdrant/snapshots/$SnapshotName" "$BackupRun\qdrant\$SnapshotName"

MinIO logical mirror toàn bộ bucket un-versioned. File secret ngoài repo có đúng một dòng MC_HOST_source=http://<url-encoded-access-key>:<url-encoded-secret>@minio:9000; không echo hoặc commit file đó:

    $MinioSecretFile = 'C:\Data\khoaluan\secrets\minio-backup.env'
    docker run --rm --network agro-weather_default --env-file $MinioSecretFile --mount "type=bind,src=$BackupRun\minio,dst=/backup" --entrypoint mc cgr.dev/chainguard/minio@sha256:d88920d6a50bd0b088223b688be3b76c63e6205dbe494437f67ba1240ea12880 mirror --preserve source/agro-verification /backup/agro-verification

Snapshot cục bộ và evidence:

    robocopy "$PWD\data\agri_rag" "$BackupRun\local-manifests\agri_rag" /E /COPY:DAT /R:1 /W:1
    Get-ChildItem $BackupRun -File -Recurse | Get-FileHash -Algorithm SHA256 | Export-Csv "$BackupRun\sha256.csv" -NoTypeInformation
    Get-ChildItem $BackupRun -File -Recurse | Select-Object FullName,Length,LastWriteTimeUtc | Export-Csv "$BackupRun\inventory.csv" -NoTypeInformation

### Restore drill bắt buộc

Không restore đè runtime hiện tại. Sau khi backup được phê duyệt/thực hiện:

1. Tạo project Docker tách biệt agro-v1-restore, network/volume/container name và port khác runtime hiện tại.
2. Restore globals.sql và application.dump vào PostgreSQL 16 tách biệt; xác nhận 1.271 documents, gồm 1.270 archive_clean và 1 review.
3. Restore snapshot vào Qdrant 1.14 tách biệt qua snapshot recovery/upload API; xác nhận agri_knowledge, 12.958 points, vector 768/Cosine, aliases rỗng và scope 12.957/1.
4. Mirror bản sao MinIO vào MinIO tách biệt; xác nhận sáu prefix cùng số object/byte như inventory.
5. Chạy lại đối chiếu DB–MinIO: 3.261 path, 0 missing; source ID manifest-clean 1.270 và chênh lệch hai chiều 0.
6. Lưu kết quả drill cùng SHA-256 trong thư mục backup. Chỉ sau khi mọi chỉ số khớp mới coi V1 có thể phục hồi.

## Điều kiện chuyển sang P-1C

- Backup và restore drill nêu trên đã được phê duyệt, hoàn thành và kiểm tra thành công.
- Bản backup/evidence tồn tại ngoài Git tại đích đã xác nhận.
- V1 được freeze: không migration, ingest, reindex, xóa hoặc đổi tên agri_knowledge, agro-verification hay dữ liệu documents.
- V2 có collection, object prefix và metadata tách biệt hoàn toàn khỏi V1.

**Trạng thái cập nhật cuối:** inventory runtime P-1B **PASS**. Bảo tồn V1 trước khi sửa code/P-1C **BLOCKED** cho đến khi backup và restore drill được phê duyệt rồi hoàn thành.

## Lịch sử lần probe đầu tiên

## 1. Kết luận

Docker CLI đang ở context `default`, nhưng Docker daemon không thể truy cập được. Lệnh `docker compose ps --all` kết thúc với:

```text
failed to connect to the docker API at npipe:////./pipe/docker_engine
... The system cannot find the file specified.
```

Vì vậy, theo điều kiện dừng của P-1B, không có truy vấn nào được gửi đến Qdrant, PostgreSQL hoặc MinIO. Không được suy ra rằng một service đang dừng, collection rỗng, hay dữ liệu V1 không tồn tại: các trạng thái đó hiện là **không xác minh được**.

Docker CLI đồng thời cảnh báo không đọc được `C:\Users\user\.docker\config.json` do quyền truy cập. Cảnh báo này không thay thế lỗi daemon và cần được xử lý nếu vẫn còn sau khi Docker Desktop/Engine hoạt động.

## 2. Trạng thái service

`compose.yaml` khai báo các service sau. Đây là danh sách cấu hình tĩnh, **không phải** bằng chứng service đang chạy.

| Service | Vai trò | Trạng thái thực tế |
|---|---|---|
| Docker daemon | Điều kiện tiên quyết của toàn bộ runtime Compose | **BLOCKED** — named pipe Docker Engine không tồn tại/không truy cập được |
| `postgres` | CSDL ứng dụng, gồm bảng `documents` | **UNKNOWN / BLOCKED** — không được probe |
| `qdrant` | Vector store RAG | **UNKNOWN / BLOCKED** — không được probe |
| `minio` | Object store tài liệu và text đã trích xuất | **UNKNOWN / BLOCKED** — không được probe |
| `backend` | API và retrieval | **UNKNOWN / BLOCKED** — không được probe |
| `frontend` | UI quản trị và hỏi đáp | **UNKNOWN / BLOCKED** — không được probe |
| `pipeline` | Worker pipeline theo profile | **UNKNOWN / BLOCKED** — không được probe |
| `weather-scheduler` | Worker thời tiết theo profile | **UNKNOWN / BLOCKED** — không được probe |
| `admin-worker` | Thực thi tác vụ quản trị, gồm RAG sync | **UNKNOWN / BLOCKED** — không được probe |
| `alertmanager`, `loki`, `prometheus`, `grafana`, `mlflow`, `promtail` | Quan sát/MLflow | **UNKNOWN / BLOCKED** — không được probe |

## 3. Qdrant V1 — trạng thái và các điểm cần giữ

### 3.1. Các kiểm tra runtime chưa thể thực hiện

| Hạng mục bắt buộc | Kết quả |
|---|---|
| Danh sách collection và aliases | **BLOCKED** |
| Số point/vector của từng collection | **BLOCKED** |
| Vector size và distance thực tế | **BLOCKED** |
| Payload thực tế, đặc biệt `retrieval_scope` | **BLOCKED** |
| Collection name hiệu lực sau environment override | **BLOCKED** |
| Process/worker đang ghi vector | **BLOCKED** |

Không có HTTP/API call tới Qdrant, không tạo snapshot, và không gọi bất kỳ hàm nào có thể tạo collection.

### 3.2. Đối chiếu cấu hình và đường code đã xác minh

- `compose.yaml` gắn volume `qdrant_data` vào `/qdrant/storage` và đặt `QDRANT_COLLECTION=${QDRANT_COLLECTION:-agri_knowledge}` cho `backend`, worker pipeline và `admin-worker`.
- Do daemon không hoạt động, tên collection **hiệu lực** chưa được xác nhận. `agri_knowledge` chỉ là giá trị mặc định tĩnh; một giá trị trong environment có thể override nó. Không đọc hay thay đổi `.env` trong P-1B.
- `backend/app/services/rag/retrieval.py` lấy collection từ settings, dùng embedding E5 và cấu hình vector theo dimension của model; đường code có khả năng `ensure_collection()` khi thao tác retrieval/ingest. Không dùng đường code này để kiểm tra collection, vì một probe sai có thể tạo collection.
- `pipelines/knowledge/ingest.py` ghi `clean.txt` theo đường dẫn `documents/<document_id>/v<version>/clean.txt`, upsert point vào Qdrant và cập nhật metadata vector của document. Đây là writer, không được chạy trước backup.
- `pipelines/knowledge/sync_archive_clean.py` dùng các scope `archive_clean` và `archive_clean_removed`; nó có thể cập nhật payload scope. Khi có `--ingest`, nó tiếp tục gọi ingestion và ghi object/vector.
- `pipelines/admin_worker.py` map tác vụ `rag_sync` thành `python -m pipelines.knowledge.sync_archive_clean --ingest --progress-every 10`.
- `frontend/src/pages/admin-page.tsx` hiển thị `rag_sync` là tác vụ có thể “tạo/cập nhật document, chunk và vector”. Trang cũng hiển thị số liệu document/scope từ PostgreSQL; nó không chứng minh số point Qdrant hiện tại.

### 3.3. Nguy cơ còn tồn tại

1. Không biết collection V1 thật sự là `agri_knowledge` hay tên đã override.
2. Không biết collection nào khác, aliases, payload schema, số point hay dimension cần snapshot.
3. Nếu `admin-worker` đang chạy khi daemon trở lại hoặc một quản trị viên kích hoạt `rag_sync`, lệnh có thể ghi vào PostgreSQL, MinIO và Qdrant trước khi backup.
4. Không được dùng luồng retrieval/ingest để “thử” Qdrant: nó không bảo đảm chỉ đọc.

## 4. PostgreSQL và MinIO V1 — dữ liệu cần bảo tồn

### 4.1. PostgreSQL

`compose.yaml` khai báo volume `postgres_data` tại `/var/lib/postgresql/data`. Theo model hiện có, bảng `documents` là bản ghi trung tâm RAG, gồm tối thiểu các liên kết cần giữ:

- định danh, nguồn, thời điểm tải và hash nội dung;
- `object_path`, `ingest_text_path`, `clean_text_path`;
- version, trạng thái và lỗi ingest;
- `retrieval_scope`, metadata nguồn, nhóm tri thức và geography.

Các bảng liên quan cần được bảo toàn cùng database, không chỉ riêng `documents`: migration/schema, `admin_operations`, trace/audit liên quan và mọi bảng có khoá/liên kết tới document. Vì chưa thể truy cập PostgreSQL, **không xác nhận được** sự tồn tại, số dòng, status/scope distribution hay object path nào còn tham chiếu.

Khuyến nghị bảo tồn là logical dump **toàn bộ database ứng dụng**, thay vì chỉ export bảng `documents`; cách này cũng bảo toàn weather branch theo yêu cầu kiến trúc chung.

### 4.2. MinIO

`compose.yaml` khai báo volume `minio_data` tại `/data`. Các prefix V1 được code/luồng đã xác minh sử dụng hoặc có khả năng cần giữ gồm:

| Prefix/nhóm | Ý nghĩa |
|---|---|
| `documents/` | object nguồn và `clean.txt` theo document/version |
| `archive-clean/` | đầu vào/text từ đồng bộ archive-clean |
| `crawled-corpus/` | dữ liệu corpus đã crawl trước đó |
| `legacy-archive/` | dữ liệu archive lịch sử nếu còn được tham chiếu |

Không thể liệt kê bucket, prefix, số object, versioning hoặc kiểm tra object thiếu khi MinIO không thể truy cập. Do đó, backup đầu tiên nên mirror **toàn bộ bucket MinIO** và lưu object manifest; không nên chỉ chọn các prefix dự đoán trước khi đối chiếu `documents.object_path`, `ingest_text_path` và `clean_text_path` thực tế.

### 4.3. Bằng chứng V1 cục bộ từ P-1 (không phải bằng chứng runtime)

Kiểm kê P-1 trước đó ghi nhận metadata V1 còn ở `data/agri_rag/` (được gitignore), gồm archive manifest 1.942 dòng: 1.315 `SUCCESS`, 591 `FAILED`, 36 `DUPLICATE`; có 1.271 file clean cục bộ. Đây là inventory ở workspace, không khẳng định các object/vector/database record tương ứng vẫn còn trên runtime. Các manifest và file clean cục bộ này cũng cần được đưa vào phạm vi snapshot hồ sơ ngoài Git nếu chúng là nguồn duy nhất còn lại.

## 5. Kế hoạch backup được đề xuất — chưa được thực thi

### 5.1. Vị trí, phạm vi và nguyên tắc

**Vị trí đề xuất:** `C:\Data\khoaluan\backups\KhoaLuan\rag-v1\<YYYYMMDDTHHMMSSZ>\`.

Đường dẫn trên nằm ngoài Git repository `C:\Data\khoaluan\code1\KhoaLuan`. Cần xác nhận dung lượng trống và quyền truy cập trước khi dùng; nếu không phù hợp, người phê duyệt phải chỉ định một ổ/đích ngoài repository khác.

| Thành phần | Phạm vi backup đề xuất | Lý do |
|---|---|---|
| PostgreSQL | Full logical dump database ứng dụng + globals/roles cần thiết | Giữ `documents` và tất cả quan hệ/migration; không làm mất Weather |
| Qdrant | Snapshot API của **mọi collection thực tế** + collection config/aliases/point count/payload-key manifest | Snapshot nhất quán hơn copy trực tiếp live volume |
| MinIO | Mirror toàn bộ bucket + inventory object/checksum nếu khả dụng | Chưa biết đầy đủ bucket/prefix mà DB tham chiếu |
| Local V1 manifests | `data/agri_rag/` metadata/manifests và clean text chỉ khi được xác nhận là nguồn duy nhất | Bổ sung cho dữ liệu runtime, không thay thế DB/object store |
| Bằng chứng backup | `manifest.json`, SHA-256, output inventory đã redaction secrets | Cho phép kiểm tra và restore drill |

**Không dùng `tar` trực tiếp live `qdrant_data`, `postgres_data` hoặc `minio_data` làm backup chính.** Copy nóng ở mức volume không bảo đảm nhất quán. Nếu buộc phải dùng snapshot filesystem, service tương ứng phải được quiesce/dừng theo một cửa sổ bảo trì được phê duyệt riêng.

### 5.2. Trình tự thực thi sau khi được phê duyệt

1. Khởi động Docker Engine; xác minh `docker info` và `docker compose ps --all` không còn lỗi daemon.
2. Chỉ đọc: resolve container ID, Compose project/network và **tên volume thực tế**. Docker thường thêm project prefix vào `postgres_data`, `qdrant_data`, `minio_data`; không được đoán tên volume.
3. Chỉ đọc Qdrant/PostgreSQL/MinIO theo checklist ở mục 6, lưu inventory đã redaction secrets.
4. Tạm thời ngăn mọi writer RAG (đặc biệt `admin-worker`/`rag_sync`) trong cửa sổ backup đã phê duyệt.
5. Thực hiện logical dump PostgreSQL, Qdrant snapshot API cho tất cả collection, rồi MinIO mirror.
6. Tạo SHA-256, so sánh số collection/point/object với inventory trước backup.
7. Restore drill vào project/volume/cổng **tách biệt**; không restore đè V1 production/local runtime.

### 5.3. Các lệnh mẫu cần phê duyệt trước khi chạy

Các lệnh dưới đây là kế hoạch, **chưa chạy**. Placeholder `<...>` chỉ được thay bằng giá trị đã xác minh ở bước chuẩn bị; không in password, connection string hay nội dung `.env` vào log/report.

```powershell
# 0) Chuẩn bị chỉ đọc sau khi Docker daemon hoạt động.
$BackupRoot = 'C:\Data\khoaluan\backups\KhoaLuan\rag-v1'
$RunId = Get-Date -Format 'yyyyMMddTHHmmssZ'
$BackupRun = Join-Path $BackupRoot $RunId
docker compose ps --all
docker volume ls
docker volume inspect <resolved-postgres-volume> <resolved-qdrant-volume> <resolved-minio-volume>
```

```powershell
# 1) PostgreSQL: logical dump đầy đủ database ứng dụng và globals.
# Việc ghi chỉ tạo file tạm trong container và file backup ở $BackupRun, không sửa dữ liệu DB.
docker compose exec -T postgres sh -lc 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner --no-privileges --file=/tmp/rag-v1-postgres.dump'
docker cp "$(docker compose ps -q postgres):/tmp/rag-v1-postgres.dump" "$BackupRun\postgres\rag-v1-postgres.dump"
docker compose exec -T postgres sh -lc 'pg_dumpall -U "$POSTGRES_USER" --globals-only > /tmp/rag-v1-globals.sql'
docker cp "$(docker compose ps -q postgres):/tmp/rag-v1-globals.sql" "$BackupRun\postgres\rag-v1-globals.sql"
```

```powershell
# 2) Qdrant: chỉ sau khi danh sách collection thực tế đã được chốt.
# Chạy một lần cho MỖI <effective-collection>; API tạo snapshot nên cần phê duyệt.
docker compose exec -T backend python -c "from qdrant_client import QdrantClient; c=QdrantClient(url='http://qdrant:6333'); print(c.create_snapshot(collection_name='<effective-collection>'))"

# Copy ngay snapshot có tên trả về từ Qdrant ra ngoài Git. Không giả định tên/đường dẫn
# trước khi kiểm tra container image; ví dụ nguồn thường là /qdrant/snapshots/<snapshot-name>.
docker cp "$(docker compose ps -q qdrant):<verified-snapshot-path>" "$BackupRun\qdrant\<effective-collection>-<snapshot-name>"
```

```powershell
# 3) MinIO: mirror mọi bucket thực tế qua MinIO API vào $BackupRun\minio.
# Thực thi bằng mc/toolbox trong Compose network đã resolve; inject credentials bằng cơ chế
# secret đã phê duyệt, không đặt literal hay echo chúng vào terminal/log.
docker run --rm --network <resolved-compose-network> -v "${BackupRun}\minio:/backup" <approved-mc-image> `
  mirror --preserve <configured-minio-alias>/<bucket> "/backup/<bucket>"

# 4) Kiểm tra toàn vẹn file backup ngoài Git.
Get-ChildItem $BackupRun -File -Recurse | Get-FileHash -Algorithm SHA256 |
  Export-Csv (Join-Path $BackupRun 'sha256.csv') -NoTypeInformation
```

Lệnh MinIO cần được hoàn thiện sau khi đọc bucket/network thực tế. Từ cấu hình hiện có chỉ biết MinIO API dùng nội bộ Compose; port publish ra host không được giả định. Nếu không thể dùng mirror API, lựa chọn volume-level chỉ được xem xét trong cửa sổ quiesce được phê duyệt, kèm kiểm tra restore bắt buộc.

## 6. Checklist để chuyển P-1B từ BLOCKED sang PASS

Sau khi Docker hoạt động, thực hiện **chỉ đọc** các bước dưới đây trước khi cho bất cứ writer nào chạy:

1. `docker compose ps --all`, health và container/process của `backend`, `pipeline`, `admin-worker`.
2. Resolve effective environment trong container mà không xuất secret; ghi riêng giá trị `QDRANT_COLLECTION` đã redaction các biến không liên quan.
3. Dùng Qdrant read API/client chỉ đọc để liệt kê collections/aliases, lấy collection info (points, vector size, distance), sample payload keys và đếm `retrieval_scope`.
4. Dùng PostgreSQL `SELECT` chỉ đọc để kiểm tra `documents`, phân bố `status`/`retrieval_scope`, và đối chiếu các đường dẫn object/text với MinIO.
5. Dùng MinIO list/stat chỉ đọc để ghi bucket, prefix, số object và object thiếu theo các path từ PostgreSQL.
6. Xác minh không có job `rag_sync`, CLI ingest, hay writer khác đang chạy; nếu có, dừng ở bước báo cáo và xin phê duyệt một cửa sổ quiesce — không tự dừng container.
7. Trình người phụ trách phê duyệt vị trí, dung lượng, command cụ thể, phạm vi collection/bucket và restore drill trước khi tạo bất kỳ backup nào.

## 7. Điều kiện trước khi bắt đầu sửa code V2

P-1C và mọi thay đổi code V2 chỉ được bắt đầu khi tất cả điều kiện sau đạt:

- Docker daemon hoạt động và inventory runtime P-1B hoàn tất.
- Tên collection thực tế, schema vector, scopes, dữ liệu `documents` và bucket/prefix đã được ghi nhận.
- Có xác nhận rằng không còn writer RAG nào chạy trong thời điểm backup.
- Backup ngoài Git đã được phê duyệt, thực hiện, có checksum và restore drill tách biệt thành công.
- V1 được khoanh rõ: collection/bucket/database không bị đổi tên, xoá, migrate, ingest hay reindex bởi lộ trình V2.
- Kế hoạch V2 tách collection, namespace/object prefix và bảng metadata khỏi V1 đã được phê duyệt.

## 8. Xác nhận không thực hiện thay đổi nguy hiểm

- Không khởi động Docker hoặc Compose.
- Không truy vấn Qdrant, PostgreSQL hay MinIO khi daemon không sẵn sàng.
- Không tạo/xoá collection, point, object, bucket hay row.
- Không chạy migration, ingest, sync, reindex, backup hoặc restore.
- Không sửa code ứng dụng, `compose.yaml` hay `.env`.

**Trạng thái lịch sử:** kết quả BLOCKED ở lần probe đầu tiên này đã được thay thế bởi inventory runtime PASS ở phần cập nhật đầu tài liệu. Cổng bảo tồn trước P-1C vẫn BLOCKED cho đến khi backup và restore drill hoàn tất.

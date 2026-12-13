# Nghiệm thu cuối hệ thống Agro-weather / Agro-RAG V2

Ngày kiểm tra: 2026-11-02 (môi trường Docker cục bộ)

## Kết luận

**PASS CÓ ĐIỀU KIỆN cho bản local demo/integration.** Weather, RAG V2, MinIO,
PostgreSQL, Qdrant, frontend và Gemini đã được kiểm tra với dữ liệu đang chạy.
RAG V2 release `agro_v2_r1` được bật cục bộ; nó chỉ đọc 14 fact đã publish,
không fallback sang V1 và V1 không bị ghi.

**Chưa đạt trạng thái production/decision-grade.** Không được diễn giải kết quả
này là chứng nhận nông học chuyên môn hoặc là xác nhận dự báo có thể dùng để ra
quyết định canh tác thực tế. Các điều kiện còn thiếu nằm ở cuối báo cáo.

Không có collection, document, vector, dữ liệu V1, backup hoặc restore nào bị
xóa. Không chạy ingest/reindex RAG V1 và không tạo dữ liệu mô phỏng để thay cho
kiểm thử runtime.

## Phạm vi và actor review

- Phạm vi RAG V2: `cai_xanh`, `xa_lach`, và `rau_muong` **upland**.
- Actor ghi trong review ledger: `codex-delegated-technical-review`.
- Phê duyệt kỹ thuật chỉ được thực hiện sau khi so khớp statement của từng fact
  với extracted text gốc trong MinIO. Đó là kiểm tra truy xuất nguồn, scope và
  giới hạn theo ủy quyền của chủ dự án; **không phải** chứng nhận của nhà nông
  học/nhà nghiên cứu đủ thẩm quyền.
- Fact không xác minh được đầy đủ vẫn giữ `REVIEW_REQUIRED`; không có auto-
  approval chỉ dựa vào tên nguồn.

## Runtime đã xác minh

| Thành phần | Trạng thái | Bằng chứng/ghi chú |
| --- | --- | --- |
| `backend` | PASS, healthy | FastAPI ở `127.0.0.1:8000`; `RAG_V2_ENABLED=true`, `RAG_V1_WRITES_ENABLED=false`, release `agro_v2_r1`. |
| `frontend` | PASS | Nginx/Vite build ở `127.0.0.1:8080`; `GET /admin/rag-v2` trả HTTP 200. Kiểm tra HTTP và frontend production build pass. |
| PostgreSQL | PASS, healthy | Có V1 documents, V2 review ledger và weather records. |
| Qdrant | PASS | V1 và V2 là hai collection riêng, đều 768-dim/Cosine. |
| MinIO | PASS, healthy | Bucket `agro-verification` truy xuất được. |
| Weather scheduler | PASS, đang chạy | Chỉ writer đang hoạt động: `python -m pipelines.weather.operational scheduler`. Nó nhận run mới nhất là `duplicate`, không tạo import thứ hai. |
| Pipeline / admin worker RAG | Không chạy | `pipeline` exited; `admin-worker` exited (1). Last log says `admin_operations` did not exist when that old worker started; current backend applies revision `20261031_04`, but worker was not restarted because it may process queued operations. Không có writer vector/ingest RAG đang chạy. |
| Monitoring/MLflow profile | Không chạy | Không cần để kiểm tra luồng chat local; đây là giới hạn vận hành cần xử lý trước production. |

Browser automation tích hợp không có browser được phép trong môi trường này.
Chrome hiện hữu cũng không được cấp quyền. Vì vậy kiểm tra UI trực quan/click-
through là **BLOCKED bởi quyền môi trường**, không được suy diễn thành đã kiểm
tra bằng mắt. HTTP frontend/backend và build production đã được kiểm tra.

## Weather và forecast giờ

Run MOS mới nhất là dữ liệu thực `ecmwf_open_data_ifs_control`, run time
`2026-11-01T12:00:00Z`, ID
`b2d95511-14bc-41d2-8884-9f18ae134908`, hoàn tất ngày 2026-11-02. Run có
7.560 giá trị cho 7 target. Một yêu cầu `/api/weather/overview` tại Quy Nhơn
trả:

| Nguồn | Kết quả |
| --- | --- |
| MOS PostgreSQL | `available`, coverage `complete`, 87 values cho cửa sổ truy vấn |
| Hourly Open-Meteo | `available`, 72 points, 16 deterministic insights, cache `cached` |
| Provenance | MOS và Open-Meteo được giữ là hai nguồn độc lập; Open-Meteo là forecast, không phải quan trắc ruộng. |

Guard runtime đã được deploy: corrected value âm của đại lượng tích lũy không
âm (`tp`, `ssr`) bị loại khỏi context/answer và phản hồi có limitation rõ ràng.
Không sửa dữ liệu raw lịch sử chỉ để làm đẹp kết quả.

## Bảo tồn V1 và inventory dữ liệu

| Hạng mục | Inventory xác minh |
| --- | --- |
| V1 Qdrant `agri_knowledge` | 12.958 points, 768, Cosine, không alias; số point giữ nguyên trong lượt này. |
| V1 PostgreSQL documents | 1.271 document `ready`: 1.270 `archive_clean`, 1 `review`; cả 1.271 có original + clean path, 1.270 có ingest text path. |
| V2 source/evidence/fact | 11 sources, 14 source versions, 46 evidence, 35 facts. |
| V2 source lifecycle | 5 `PUBLISHED`, 2 `REJECTED`, 4 `REVIEW_REQUIRED`. Source lifecycle không thay thế filter nghiêm ngặt trên evidence/fact. |
| V2 evidence | 14 `PUBLISHED`, 3 `REJECTED`, 29 `REVIEW_REQUIRED`. |
| V2 facts | 14 `PUBLISHED`, 3 `REJECTED`, 18 `REVIEW_REQUIRED`. |
| MinIO toàn bucket | 3.333 objects, 5.460.838.493 bytes. |
| V2 MinIO | `agro-rag/v2/`: 29 objects, 26.125.105 bytes, gồm original (`source.html`/`source.pdf`) và `extracted.txt` theo source-version. |

Các prefix MinIO cần giữ khi backup gồm `agro-rag/v2/`, `documents/`,
`archive-clean/`, `crawled-corpus/`, `weather/`, `forecast-imports/` và
metadata `mlflow/`. Không chỉ backup Qdrant: citation/audit của V2 phụ thuộc
PostgreSQL và các original/extracted object đó.

## Review và published V2 facts

Tất cả 35 statement đã được đối chiếu trực tiếp với extracted object MinIO.
Publisher chỉ xuất bản fact/evidence `PUBLISHED` trong release `agro_v2_r1`.

| Scope | Published | Ý nghĩa sử dụng |
| --- | ---: | --- |
| `AGE_SPECIFIC` | 3 | Cải xanh: DAS 2, 7, 35; phần lớn là protocol/harvest thí nghiệm, không được biến thành ngưỡng tư vấn thời tiết. |
| `STAGE_SPECIFIC` | 3 | Rau muống 4–5 lá; xà lách 2–3 lá và post-transplant. Chỉ được chọn khi age-specific evidence xác lập đúng stage code. |
| `CROP_GENERAL` | 8 | Context chung cho cải xanh, xà lách, rau muống upland; luôn gắn nhãn thông tin chung, không là ngưỡng stress theo tuổi. |

Phân bố published theo cây: `cai_xanh` 4, `rau_muong` 4, `xa_lach` 6.

### Published set (fact → evidence)

| Fact ID | Evidence ID | Cây | Scope | Nội dung có thể dùng an toàn |
| --- | --- | --- | --- | --- |
| `4891ab99-f036-4b58-9ccb-4e87b838028b` | `c109b2e1-afe2-446a-a1b9-d130f12efb85` | cải xanh | AGE | protocol DAS 2; context nguồn, không phải threshold. |
| `e25c5bd7-525d-4817-bac8-5785cbea8ade` | `e700935a-00f9-452e-97f0-6d1fb5fcc112` | cải xanh | AGE | mốc transplant thí nghiệm DAS 7. |
| `0e310443-bc3b-42a8-9f33-4dc62d630e6e` | `34c39692-7c0a-48e3-aa7a-8de6ec0a33e3` | cải xanh | AGE | whole-plant harvest thí nghiệm DAS 35. |
| `b27ece63-2da1-43f8-86e5-f7374997c5ad` | `143f380d-5b37-4146-b98f-53956a38a5c6` | cải xanh | GENERAL | che vòm trong mùa mưa; không suy ra mùa mưa hiện tại. |
| `403e341d-f52d-4d41-b308-aa4d5238aa5c` | `e2c2144c-5323-48ca-95e1-9ce88a3e6162` | rau muống | GENERAL | raised-bed context mùa mưa. |
| `0ebfc471-d58a-4f1d-a096-74cbf227315d` | `1cb272ad-766b-40ea-ab89-562a7f8c08fb` | rau muống | STAGE | thinning 4–5 lá. |
| `63d02b2b-ab86-4362-a08b-7e1e52159d5e` | `1050d8e6-fc98-462f-b2d5-0c966b8dfdae` | rau muống | GENERAL | temperature/light context 25–30°C, không phải age stress threshold. |
| `c37ab38b-9d14-49ca-9cca-1f5a862ba036` | `ec4997e1-d55c-40f3-bc11-c221cf447d60` | rau muống | GENERAL | upland water context. |
| `85b479d7-f81d-4b75-a2ac-69784551ba6e` | `0e600f12-a67d-41ee-8f07-1c6809cfdc1e` | xà lách | GENERAL | temperature reference 15–25°C. |
| `09dd608f-ba3b-477d-af0d-a9ecd4f74cf5` | `466bdcbb-06d2-40e1-a0dd-ebca96019020` | xà lách | GENERAL | RH/soil-moisture context. |
| `d3c569dd-f230-419f-becc-a3715a617cbc` | `76910c37-4183-4c7a-ab21-9edfea36fcb8` | xà lách | GENERAL | daylight context 10–12 h. |
| `05ca95c5-fbf4-462a-b444-6e5dcb28c7eb` | `33524973-e0a8-4875-a1b7-c43a5e868544` | xà lách | GENERAL | rainy-season cover context. |
| `d6c9cfcf-d40f-41a7-a1cc-bd4cccc359d4` | `1ccb02d6-53b2-4dc3-90e2-96323c970bd6` | xà lách | STAGE | transplant at 2–3 true leaves. |
| `420b1aeb-43f2-4068-a908-78b369e8b65c` | `09c8ef8a-6e64-4585-a3b4-e004fdf525e1` | xà lách | STAGE | post-transplant watering context. |

### Rejected set

| Fact ID | Evidence ID | Lý do |
| --- | --- | --- |
| `17e083a9-b77a-4ced-85b5-ba835fa99a1f` | `3f4b6ff7-ae3b-4cc5-859a-f68f3ea4d6f2` | Duplicate germination fact retained in another equivalent record. |
| `26da066d-bddf-4cb7-86a4-a9419c97b627` | `79dc1dfa-f81c-4b3a-8437-812431e8a9cb` | Duplicate leaf-harvest fact. |
| `667dc293-6380-4472-b7a8-f5e3bcfd3613` | `86da1854-ac11-47a9-91c3-dcae1db88cca` | DAP was mapped as DAT; saline RGR experiment is not a weather-management threshold. |

### Reviewer queue retained

The following are still `REVIEW_REQUIRED` and never enter Qdrant retrieval:

`0a82c821-380d-4ec8-80a5-800ce481988e`,
`0e6bbb56-66ac-4f39-80b4-5bdbdac7d6b9`,
`17205f5c-0cb1-4147-aba1-53f958ec44a7`,
`1ace45db-1fa8-4e10-9cae-e5373d293269`,
`1d600baf-242a-4aa7-a0d3-63e62c3c410c`,
`290c45e9-7c54-4a4e-9ec0-85d7ff32faca`,
`2c81a688-badd-443c-9b34-1988b557a06a`,
`318f71de-63db-42be-aefa-e0df0a50e4a9`,
`3234517a-4f34-438f-85bf-4415258b239d`,
`41742392-e42c-4e98-a6df-916dd2737571`,
`61d27f83-8d08-4df7-a296-84cb4a3e8a89`,
`68ee5896-ed36-4ae7-86c0-c9c2e6958ec8`,
`722ff1be-7790-4b23-9e61-1096fa52c6cc`,
`9357b606-eaf5-4696-b182-7f34ca8ff20e`,
`98bb68c8-affb-423d-81bf-1b1ac13885b8`,
`99e0ddb4-f454-4d2d-b3a0-396f965ce18c`,
`f7c9b252-bf5e-40fc-9c73-7bd0111bdff2`,
`fd2bebc0-0911-401e-86bb-d85c5ddf6fd9`.

## Qdrant release verification

| Collection | Points | Vector | Payload/index result |
| --- | ---: | --- | --- |
| `agri_knowledge` (V1) | 12.958 | 768 / Cosine | Preserved; no alias. |
| `agro_knowledge_v2` | 14 | 768 / Cosine | All scanned points have `is_active=true`, `review_status=PUBLISHED`, `release_id=agro_v2_r1`. |

V2 payload indexes present: `age_basis`, `crop_id`, `fact_scope`, `is_active`,
`production_system`, `release_id`, `review_status`, `source_id`, `stage_code`.
No Qdrant alias exists. V2 scanned scopes are exactly `AGE_SPECIFIC`,
`STAGE_SPECIFIC`, and `CROP_GENERAL`; neither review-required nor rejected
facts are retrievable.

Three older fact records use legacy inferred `AGE_SPECIFIC` scope in their
database payload (they have complete DAS ranges); the publisher resolves and
writes their explicit Qdrant `fact_scope=AGE_SPECIFIC`. This is safe at query
time but should be normalized through an audited fact-metadata workflow before
the next release rather than edited ad hoc in production.

## Retrieval and risk safeguards

1. V2 always applies server-side crop, production-system, release, active,
   review-status and fact-scope filters. Missing V2 evidence produces
   `KNOWLEDGE_UNAVAILABLE`; it never calls V1.
2. Retrieval order is `AGE_SPECIFIC` → evidence-established matching
   `STAGE_SPECIFIC` → labelled `CROP_GENERAL`. It cannot infer a 4–5 leaf
   stage from “20 DAS”.
3. A deterministic Vietnamese/English weather-topic anchor is appended only
   for embedding retrieval. It fixed the live xà lách heat question so the
   published temperature fact is selected; it does not change fact content or
   filters.
4. `CROP_GENERAL` appears as “thông tin tham khảo chung, không phải ngưỡng
   theo tuổi.” It may support a source-linked general explanation/reference
   comparison but not an age-specific stress band. It cannot authorize an
   irrigation action without suitable evidence.
5. Negative corrected `tp`/`ssr` is withheld from Weather evidence before
   Gemini receives context.

## Live HTTP + Gemini checks

These were actual calls to the running local `POST /api/chat`, not fixtures.
All successful calls returned `knowledge_version=v2`, release `agro_v2_r1`,
trace IDs, source citations and the actual forecast provenance. Gemini model
in successful traces was `gemini-3.1-flash-lite`.

| Case | Result | Evidence/safety outcome |
| --- | --- | --- |
| Cải xanh 12 DAS, irrigation/fertilizer | `answered`, trace `ee53319a-a193-4584-bdd9-7d68a86d254d` | Only general rainy-season fact `b27…` cited; zero actions. It explicitly says no direct care evidence for a current irrigation decision. |
| Xà lách 15 DAS, heat | `answered`, trace `d522859b-1975-4d27-b195-93570bf8e0af` | Citations include temperature fact `85b…`; implication labels it general, not an age threshold. |
| Rau muống upland 20 DAS, rain | `answered`, trace `b922b9ca-eaab-4529-a06d-b12ab60dd7d8` | V2 only; upland scope accepted; general context cited and zero unsupported action. |
| Xà lách, strongest rain over next 3 days | `answered`, trace `911e3f30-1b5c-4d7b-9b35-d4a0697b2c5e` | MOS response says partial coverage and independent hourly source stays available; no simulated forecast is presented as real. |
| Xà lách, risks next 15 days | `answered`, trace `b7527061-2ea5-4650-88c2-4dcc6513d7aa` | Requested window is persisted; partial coverage is exposed rather than fabricated. |

One Cải xanh retry (`d5c1437d-249e-431a-9ccb-3b054b5ae6cb`) recorded
`Gemini request failed after bounded retries`. It kept its V2-only source
trace and did not fall back to V1. A later real retry succeeded as shown
above. This is an external-provider reliability limitation, not a hidden
fallback.

## Automated verification

| Command | Result |
| --- | --- |
| `python -m pytest -q tests/test_agro_rag_v2.py tests/test_advice_presentation.py tests/test_weather_context.py` | 59 passed; one SQLAlchemy deprecation warning. |
| `python -m pytest -q tests` | 128 passed, 1 skipped; one SQLAlchemy deprecation warning. |
| `cmd /c npm run build` | PASS; Vite reports only the existing large-chunk warning. |
| Runtime deployment check | PASS: backend exposes topic-anchor V2 retrieval and `tp`/`ssr` safety guards. |
| `/api/weather/overview` local HTTP | PASS: MOS available/complete and hourly available. |

## Backup plan — proposed only, not executed

No backup, snapshot, restore, deletion or migration is executed by this
section. Obtain a separate approval before running these commands. The target
is outside the repository:

```powershell
$BackupRoot = "C:\Data\agro-weather-backups\$(Get-Date -Format 'yyyyMMdd-HHmmss')"
New-Item -ItemType Directory -Force -Path "$BackupRoot\postgres", "$BackupRoot\qdrant", "$BackupRoot\minio" | Out-Null
```

Current capacity budget (add headroom): PostgreSQL volume 112.2 MB, Qdrant
volume 1.044 GB, MinIO volume 5.463 GB. Retain at least two complete backup
sets on a disk outside `C:\Data\khoaluan\code1\KhoaLuan`.

### PostgreSQL

```powershell
docker compose exec -T postgres sh -lc 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' `
  > "$BackupRoot\postgres\agro-weather.postgres.custom"
Get-FileHash "$BackupRoot\postgres\agro-weather.postgres.custom" -Algorithm SHA256 `
  | Format-List | Out-File "$BackupRoot\postgres\SHA256SUMS.txt"
```

This preserves V1 documents, V2 sources/versions/evidence/facts/review
statuses, publish ledger, weather runs/values, conversation traces and admin
operation state.

### Qdrant

Create a full Qdrant snapshot through the running backend client, then copy
the returned snapshot name from the Qdrant container. A full snapshot protects
both V1 and V2 collections together.

```powershell
docker compose exec -T backend python -c "from app.core.config import get_settings; from qdrant_client import QdrantClient; print(QdrantClient(url=get_settings().qdrant_url).create_full_snapshot().name)"
docker cp agro-weather-qdrant-1:/qdrant/snapshots/<returned-snapshot-name> "$BackupRoot\qdrant\"
Get-FileHash "$BackupRoot\qdrant\*" -Algorithm SHA256 | Out-File "$BackupRoot\qdrant\SHA256SUMS.txt"
```

Verify after snapshot creation that the snapshot reports both
`agri_knowledge` and `agro_knowledge_v2`; never use a V2 operation to replace
or delete the V1 collection.

### MinIO

The following command uses application storage credentials inside the temporary
pipeline container and copies every bucket object to the approved external
path without printing credentials. It is intentionally a proposed command,
not an action already performed.

```powershell
docker compose run --rm --no-deps -v "${BackupRoot}:/backup" pipeline python -c "from pathlib import Path; from app.services.object_store import ObjectStore; s=ObjectStore(); p=s.client.get_paginator('list_objects_v2'); [((Path('/backup/minio') / o['Key']).parent.mkdir(parents=True, exist_ok=True), (Path('/backup/minio') / o['Key']).write_bytes(s.client.get_object(Bucket=s.bucket, Key=o['Key'])['Body'].read())) for page in p.paginate(Bucket=s.bucket) for o in page.get('Contents', [])]"
Get-ChildItem "$BackupRoot\minio" -File -Recurse | Get-FileHash -Algorithm SHA256 | Out-File "$BackupRoot\minio\SHA256SUMS.txt"
```

Generate an inventory manifest after the copy (key, size, SHA-256) and compare
it with `list_objects_v2`; do not rely on a directory count alone.

### Isolated restore drill (mandatory before relying on the backup)

1. Start disposable PostgreSQL, Qdrant and MinIO containers with **new named
   volumes** and a distinct network/ports. Never attach production volumes.
2. Restore the PostgreSQL custom dump into a disposable database with
   `pg_restore --clean --if-exists`; count `documents`, `agro_*`, weather and
   trace tables against the manifest.
3. Upload/recover the Qdrant snapshot into the disposable Qdrant instance;
   verify V1 point count, V2 point count, 768/Cosine configuration and V2
   payload statuses. Do not point the production backend at this instance.
4. Restore MinIO objects to a disposable bucket; compare every key/size/hash
   and directly read one original plus `extracted.txt` for each published V2
   source-version.
5. Run only read-only V2 retrieval against the restored stack. Record command
   versions, counts, hashes, date and operator in a restore-drill report.
6. Stop and remove only the explicitly named disposable containers/volumes
   after the drill. Preserve the backup set and manifest.

## Conditions still required before production use

1. A qualified agronomic reviewer must assess the 18 remaining facts and the
   scientific appropriateness of the 14 technically source-verified facts.
2. Expand trustworthy age/stage evidence. Current published age facts are
   sparse and experimental; there is no production stage demonstration in
   which a published AGE fact resolves to a matching published stage fact.
3. Normalize legacy inferred AGE scope metadata through an audited workflow.
4. Complete browser visual/click-through validation when a permitted browser
   surface is available, including Admin review and citations UI.
5. Before starting the admin worker, inspect its queue, then restart it only
   under an approved operation window; the historical failure was a missing
   `admin_operations` table before the current Alembic revision. Verify its
   logs before accepting queued admin operations. Operate the monitoring
   profile as required by the deployment model.
6. Execute the approved external backup and the isolated restore drill above.
7. Complete the Open Data IFS-control versus historical TIGGE/ERA5 transition
   validation before labeling weather advice as decision-grade.
8. Review Open-Meteo terms/attribution and use a suitable provider plan before
   any commercial or production deployment.

Related history: `RUNTIME_AND_BACKUP_REPORT.md`,
`FACT_COVERAGE_AND_RETRIEVAL_REPORT.md`,
`V2_REVIEW_AND_RELEASE_REPORT.md`, and
`FINAL_AGRO_RAG_HOURLY_IMPLEMENTATION_REPORT.md`.

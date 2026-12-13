# Independent Verification Final — Weather + Agro-RAG V2 + Gemini

Ngày kiểm chứng: 2026-11-02. Phạm vi là đọc runtime/API, `SELECT` chỉ đọc, truy vấn Qdrant, ba HTTP request Chat thật, HTTP integration và regression/build. Không chạy migration, ingest, reindex, approve/publish thêm fact, thay đổi V1 hoặc thay đổi production setting.

## Kết luận ngắn

**Local demo core hoạt động, nhưng chưa thể nghiệm thu là “hoàn chỉnh” end-to-end.** Backend, PostgreSQL, Qdrant V1/V2, weather runtime, hourly API, V2 retrieval, một ca Gemini thực và frontend build đều hoạt động. Tuy nhiên hai trong ba ca Gemini thật vượt deadline, browser visual QA không có bề mặt browser được cấp, `admin-worker` đang dừng, và sự tương thích thống kê giữa sản phẩm Open Data với tập huấn luyện TIGGE chưa được chứng minh. Vì vậy đây là **PARTIAL / BLOCKED cho nghiệm thu đầy đủ**, không phải kết luận sẵn sàng quyết định nông học.

| Check | Actual result | PASS/FAIL/BLOCKED | Evidence |
| ----- | ------------- | ----------------- | -------- |
| Compose runtime lõi | `backend` healthy; `frontend`, `postgres`, `minio`, `qdrant`, `weather-scheduler` Up. | PASS | `docker compose ps` lúc kiểm chứng. |
| PostgreSQL V2 lifecycle | Sources 5 PUBLISHED / 2 REJECTED / 4 REVIEW_REQUIRED; evidence 14 / 3 / 29; facts 14 / 3 / 18. | PASS | `SELECT ... GROUP BY lifecycle_status/review_status` qua session backend. |
| Published facts ↔ vectors | PostgreSQL có 14 fact PUBLISHED; Qdrant V2 có 14 points và 14 `fact_ids`; hai hiệu ID không có phần tử chênh. | PASS | `db_minus_qdrant=[]`, `qdrant_minus_db=[]`. |
| V1 preservation | `agri_knowledge`: 12.958 points, 768 chiều, Cosine; V2 là collection riêng. | PASS | Qdrant collection metadata. |
| Qdrant V2 payload/retrieval guard | Cả 14 point đều `is_active=true`, `review_status=PUBLISHED`, có source/evidence/fact ID; không có alias. | PASS | Scroll read-only; payload indexes có `is_active`, `fact_scope`, `stage_code`. |
| Retrieval V2 cho ba cây | Ba truy vấn thực đều chọn facts scope `v2:crop_general`; không suy diễn stage từ tuổi. | PASS | Advice trace và direct V2 retrieval. |
| Rejected/review-required/V1 fallback | Không có point không-PUBLISHED; ca V2 không có evidence trả `KNOWLEDGE_UNAVAILABLE` và “No V1 fallback was used.” | PASS | Trace `2395d285-1896-4ec4-b1c9-db2eb675d84f`; `sources=[]`. |
| Weather Overview contract | `GET /api/weather/overview` với đủ latitude, longitude, start, end trả 200; MOS available và target-level coverage complete. | PASS | URL và snapshot phần Weather MOS. |
| MOS model release/runtime | Release validator tải artifact `weather-correction-2026-10-17`, 7 targets, lead 6–360 giờ; run hiện tại có 60 lead × 18 grid cho mỗi target. | PASS (structural) | Validator trong `weather-scheduler`; PostgreSQL runtime inventory. |
| MOS training-product equivalence | Training là TIGGE `ecmf/cf`; inference là ECMWF Open Data IFS `od/oper/fc`. Không có back-test/revalidation cho chuyển sản phẩm. | FAIL cho decision-grade | Contract yêu cầu statistical revalidation trước decision use. |
| Hourly forecast | 72 points, không thiếu biến; mưa tổng 7,6 mm. ET0 hiện tại 10,57 mm, khác 11,12 mm audit trước. | PASS API / BLOCKED ET0 comparison | `GET /api/weather/hourly`; nguồn forecast động/cache-bounded. |
| Gemini: cải xanh 12 DAS/tưới | HTTP thật trả answered, Gemini thật, MOS + hourly + V2 citation có mặt; không tạo lượng tưới hay ngưỡng stress. | PASS | Trace `f51ee6ae-28b6-4843-adcb-e65990691d49`. |
| Gemini: xà lách 15 DAS/nắng nóng | Retrieval, MOS và hourly hoàn tất nhưng Gemini vượt response deadline; API trả unavailable an toàn. | FAIL | Trace `d615f77b-5101-4bcf-87b1-2893be99aa1e`; error deadline. |
| Gemini: rau muống cạn 20 DAS/mưa lớn | Retrieval, MOS và hourly hoàn tất nhưng Gemini vượt response deadline; API trả unavailable an toàn. | FAIL | Trace `9f714478-6ade-4d01-a89a-fc3e91406b4b`; error deadline. |
| Frontend route/API integration | SPA `/weather`, `/admin/chat-test`, `/admin/rag-v2` đều HTTP 200; weather APIs 200; admin traces đọc được. | PASS (HTTP) | curl/HTTP integration và OpenAPI. |
| Browser visual QA | Không có browser automation surface (`cua.getState()` trả `browsers: []`). Không quan sát DOM/chart/loading/error. | BLOCKED | Computer Use inventory; không tuyên bố visual PASS. |
| Regression và build | `python -m pytest -q tests`: 128 passed, 1 skipped; `npm run build`: PASS. | PASS | Output kiểm chứng trong lượt này. |

## 1. PostgreSQL và Qdrant V2

### PostgreSQL — chỉ đọc

Các bảng kiểm tra là `agro_sources`, `agro_evidence`, `agro_facts`. Cột đúng là `lifecycle_status` cho source và `review_status` cho evidence/fact. Phân bố 14 facts published theo phạm vi publisher/Qdrant:

| Crop | AGE_SPECIFIC | STAGE_SPECIFIC | CROP_GENERAL | Tổng published |
| ---- | ------------ | -------------- | ------------ | ------------- |
| `cai_xanh` | 3 (DAS 2, 7, 35) | 0 | 1 | 4 |
| `xa_lach` | 0 | 2 | 4 | 6 |
| `rau_muong` | 0 | 1 | 3 | 4 |
| **Tổng** | **3** | **3** | **8** | **14** |

Database giữ phạm vi tuổi cải xanh ở `age_basis`, `age_min_days`, `age_max_days`; publisher chuẩn hoá thành `AGE_SPECIFIC` khi chiếu sang Qdrant. Đây là phép chiếu dữ liệu có thể đối chiếu, không phải một fact mới.

### Qdrant — chỉ đọc

| Collection | Points | Vector | Distance | Vai trò |
| ---------- | -----: | ------ | -------- | ------- |
| `agri_knowledge` | 12.958 | 768 | Cosine | V1, không bị ghi/sửa trong lượt này |
| `agro_knowledge_v2` | 14 | 768 | Cosine | V2 release `agro_v2_r1` |

V2 không có alias. Payload indexes thực tế là `age_basis`, `crop_id`, `fact_scope`, `is_active`, `production_system`, `release_id`, `review_status`, `source_id`, `stage_code`.

| Crop/scope | Source | Evidence | Fact | Status/active |
| ---------- | ------ | -------- | ---- | ------------- |
| `rau_muong` / STAGE_SPECIFIC, FOUR_TO_FIVE_LEAVES | `5511d26c-…` | `1cb272ad-…` | `0ebfc471-…` | PUBLISHED / true |
| `xa_lach` / CROP_GENERAL | `ed005e8e-…` | `76910c37-…` | `d3c569dd-…` | PUBLISHED / true |
| `cai_xanh` / CROP_GENERAL | `cd55f10c-…` | `143f380d-…` | `b27ece63-…` | PUBLISHED / true |

Tất cả 14 payload đều có `source_id`, `source_version_id`, `evidence_ids`, `fact_ids`; toàn bộ PUBLISHED/active. Vì collection V2 chỉ có 14 payload này và `db_minus_qdrant=[]`, không có point REJECTED hoặc REVIEW_REQUIRED được retrieve.

### Retrieval thực tế và không fallback V1

Requests dùng `rag_version=v2`, `production_system=upland`, `age_basis=DAS`, vị trí Quy Nhơn. Trace cho thấy scope `v2`, không phải `v1`.

| Case | Facts thực được retrieve | Kết luận scope |
| ---- | ------------------------- | -------------- |
| Cải xanh, 12 DAS | `b27ece63-…` (CROP_GENERAL; score 0,856405) | Không có age fact ở DAS 12 và không có stage evidence; chỉ dùng general, không coi là ngưỡng tuổi. |
| Xà lách, 15 DAS, nắng nóng | `85b479d7-…`, `09dd608f-…`, `d3c569dd-…`, `05ca95c5-…` (0,829585–0,803504) | Bốn CROP_GENERAL; không giả định stage 2–3 lá hay sau cấy chỉ từ tuổi. |
| Rau muống cạn, 20 DAS, mưa lớn | `403e341d-…`, `c37ab38b-…`, `63d02b2b-…` (0,853259–0,829185) | Ba CROP_GENERAL; không dùng FOUR_TO_FIVE_LEAVES nếu chưa xác lập stage. |

Negative path đã gọi HTTP thật với `production_system=greenhouse`, nơi V2 không có evidence approved. Kết quả `status=unavailable`, `knowledge_version=v2`, `sources=[]` và chuỗi chính xác “No V1 fallback was used.” Đây là xác minh failure mode, không chỉ suy luận từ code.

## 2. Weather MOS

### Endpoint và run hiện tại

Request đúng OpenAPI contract:

```text
GET /api/weather/overview?latitude=13.77&longitude=109.22&start=2026-11-02T00:00:00Z&end=2026-11-17T00:00:00Z&hours=72
```

Kết quả HTTP 200: MOS `available`, coverage target-level `complete`, source `ecmwf_open_data_ifs_control`, model `weather-correction-2026-10-17`, selected grid `13.75, 109.25`.

| Thuộc tính | Giá trị thực |
| ---------- | ------------ |
| Run ID | `2e4f4244-19c3-45e0-813f-fc3bfedd8996` |
| Issue/run time | `2026-11-02T00:00:00Z` |
| Imported completed | `2026-11-02T09:10:22.982054Z` |
| Source / processing | `ecmwf_open_data_ifs_control` / `forecast-import-v1` |
| Status database | `ready` |
| Valid range | `2026-11-02T06:00:00Z` đến `2026-11-17T00:00:00Z` |
| Lead / cadence | 6–360 giờ / 6 giờ |
| Grid runtime | 18 ô, lat 13.50–14.75, lon 108.75–109.25, bước 0,25° |

Mỗi trong 7 target có 1.080 value (18 grid × 60 lead): `10u`, `10v`, `2d`, `2t`, `ssr`, `str`, `tp`; units lần lượt `m s**-1`, `m s**-1`, `K`, `K`, `J m**-2`, `J m**-2`, `kg m**-2`. Overview có 410 values trong window: 60 cho mọi target ngoại trừ 50 `ssr`; 10 corrected SSR âm bị guard loại. `tp` có 6 value âm và `ssr` có 96 value âm trên toàn run; guard không cho cumulative quantity âm đi vào context. `str` là net thermal radiation có dấu, không được diễn giải như bức xạ mặt trời không âm.

Validator chạy trong đúng container `weather-scheduler`:

```json
{"status":"valid","model_version":"weather-correction-2026-10-17","targets":["10u","10v","2d","2t","ssr","str","tp"],"lead_time_hours":[6,360]}
```

### Open Data → MOS input và phán định tương thích

Artifact có 15 predictor theo thứ tự: `10u, 10v, 2d, 2t, gh_500hpa, q_850hpa, sp, ssr, str, t_850hpa, tcc, tcw, tp, u_850hpa, v_850hpa`, cùng base columns `lead_time_hours, latitude, longitude, run_month, run_day`.

Contract thực hiện các kiểm tra/chuyển đổi sau:

- instantaneous surface: `2t, 2d, 10u, 10v, sp, tcc, tcw`;
- accumulated 6 giờ với `interval_start/end`: `tp, ssr, str`;
- pressure levels: `t, q, u, v` tại 850 hPa và `gh` tại 500 hPa;
- `tp` Open Data m → canonical `kg m**-2` bằng ×1000;
- native global GRIB phải đủ study-grid 0,25°; sai unit, vertical level, step type hoặc grid bị reject trước inference.

| Lớp tương thích | Kết luận | Lý do |
| ---------------- | -------- | ----- |
| Schema, unit, level, feature order, grid, lead | **PASS** | Latest run và release validator hoàn tất với 7 target/15 predictor/6–360h; không thiếu feature required. |
| Sản phẩm/dân số dữ liệu để suy ra skill | **FAIL cho decision-grade** | Train/provenance là TIGGE ECMWF control `ecmf/cf`; live input là IFS Open Data `od/oper/fc`. Contract ghi statistical revalidation remains required before decision use. |

Vì vậy MOS có **input kỹ thuật hợp lệ**, nhưng không được tuyên bố chính xác chỉ vì inference chạy được. Cần back-test có lưu snapshot Open Data và reference độc lập trước khi dùng corrected forecast để ra quyết định nông học.

### Hourly independent check

`GET /api/weather/hourly?latitude=13.77&longitude=109.22&hours=72` trả `available` từ Open-Meteo Forecast API, 72 points từ `2026-11-02T12:00:00Z` đến `2026-11-05T11:00:00Z`, `missing_variables=[]`. Tổng mưa **7,6 mm** khớp audit trước. Tổng ET0 response hiện tại là **10,57 mm**, không phải 11,12 mm của audit trước. Đây là khác biệt snapshot nguồn forecast live/cache-bounded có bằng chứng; không đủ để quy là lỗi code. Đối chiếu ET0 lịch sử là BLOCKED cho đến khi giữ được payload/provider timestamp audit cũ.

## 3. Gemini end-to-end — HTTP thật, JSON redacted

Mọi call là `POST /api/chat` thật với `rag_version=v2`, không mock. `conversation_id` bị loại; không có API key/secret trong snapshot. Các trường có tiền tố `trace_` và các fact/evidence ID là phần bổ sung từ advice trace/read-only payload để đối chiếu citation/evidence; các trường còn lại là từ HTTP response.

### Cải xanh 12 DAS — hỏi tưới ngày mai

```json
{
  "conversation_id": "[removed]",
  "status": "answered",
  "crop": "cai_xanh",
  "knowledge_version": "v2",
  "knowledge_release_id": "agro_v2_r1",
  "trace_id": "f51ee6ae-28b6-4843-adcb-e65990691d49",
  "trace_llm_model": "gemini-3.1-flash-lite",
  "mos": {"status": "available", "run": "2e4f4244-…", "model": "weather-correction-2026-10-17"},
  "hourly": {"status": "available", "provider": "open_meteo", "points": 72},
  "facts": ["b27ece63-2da1-43f8-86e5-f7374997c5ad"],
  "evidence": ["143f380d-5b37-4146-b98f-53956a38a5c6"],
  "conditional_actions_after_validation": 0
}
```

Response đặt thời điểm rõ ràng là **03/11/2026**, có mốc sáng/chiều/tối, nhiệt độ, RH, gió và mưa MOS 7,2 mm cho các khoảng 01:00–19:00 địa phương. Citation trỏ fact `b27ece63-…` về source `cd55f10c-…`, evidence `143f380d-…`; đối chiếu payload thành công. Fact là CROP_GENERAL về che mùa mưa, nên response ghi là thông tin chung, không thành ngưỡng ở 12 DAS. Không có số lít nước, không biến general fact thành stress band, và không đưa action tưới khi không có evidence applicability trực tiếp.

### Xà lách 15 DAS — hỏi nắng nóng

```json
{
  "conversation_id": "[removed]",
  "status": "unavailable",
  "crop": "xa_lach",
  "knowledge_version": "v2",
  "knowledge_release_id": "agro_v2_r1",
  "trace_id": "d615f77b-5101-4bcf-87b1-2893be99aa1e",
  "trace_error": "Gemini request exceeded the configured response deadline.",
  "answer": "KNOWLEDGE_UNAVAILABLE … No V1 fallback was used."
}
```

Trước lỗi Gemini, trace xác nhận MOS available, hourly cache 72 points và V2 retrieval chọn `85b479d7-…`, `09dd608f-…`, `d3c569dd-…`, `05ca95c5-…` từ source `ed005e8e-…`. Không có answer/citation Gemini để đánh giá correctness, nên ca này không đạt.

### Rau muống cạn 20 DAS — hỏi mưa lớn

```json
{
  "conversation_id": "[removed]",
  "status": "unavailable",
  "crop": "rau_muong",
  "knowledge_version": "v2",
  "knowledge_release_id": "agro_v2_r1",
  "trace_id": "9f714478-6ade-4d01-a89a-fc3e91406b4b",
  "trace_error": "Gemini request exceeded the configured response deadline.",
  "answer": "KNOWLEDGE_UNAVAILABLE … No V1 fallback was used."
}
```

Trước deadline, trace ghi MOS available, hourly 72 points và retrieve `403e341d-…`, `c37ab38b-…`, `63d02b2b-…` từ source `15b30053-…` và `5511d26c-…`. Fact stage 4–5 lá không được dùng cho 20 DAS vì request không có evidence xác lập stage. Không có answer Gemini để kiểm tra citation/giờ/ngưỡng, nên ca này không đạt.

Hai timeout tái hiện được là lỗi Gemini runtime thực, không phải mock. Không tăng deadline hay thay model/setting trong lượt này vì phạm vi cấm tự đổi production settings. API fail closed, không fallback V1, là an toàn; nhưng độ tin cậy Gemini end-to-end hiện **1/3 thành công**.

## 4. Frontend và vận hành

HTTP integration xác nhận:

- `GET http://127.0.0.1:8080/weather` → 200;
- `GET http://127.0.0.1:8080/admin/chat-test` → 200;
- `GET http://127.0.0.1:8080/admin/rag-v2` → 200;
- `GET /ready`, `/openapi.json`, weather hourly/overview theo đúng query → 200;
- `GET /api/admin/traces` → list 50 records; `/api/admin/weather` và `/api/admin/monitoring` trả JSON hợp lệ.

Không có browser automation surface được cấp, nên không quan sát trực tiếp chart 72 giờ, MOS panel, loading/stale/error, citation hoặc rendering Admin trace. Đây là **BLOCKED visual QA**, không bị che bằng HTTP 200/build.

`admin-worker` vẫn `Exited (1)` từ 8 ngày trước; log cũ ghi `relation "admin_operations" does not exist`. Không khởi động lại worker trong lượt kiểm chứng. Điều này không chặn read-only Admin endpoint/Chat demo nhưng chặn nghiệm thu operation queue qua Admin cho đến khi worker được xác minh trên schema hiện tại.

## 5. Tests thực chạy

| Lệnh | Kết quả |
| ---- | ------- |
| `python -m pytest -q tests` | **128 passed, 1 skipped** trong 5,02s; 1 SQLAlchemy 2.0 deprecation warning. |
| `cmd /c npm run build` trong `frontend` | **PASS**; Vite build xong. Cảnh báo duy nhất: JS minified 727,29 kB vượt ngưỡng chunk 500 kB. |

Không sửa code trong lượt này: các tồn tại là deadline provider, browser capability bị thiếu, worker đang dừng và bằng chứng khoa học còn thiếu; tự đổi timeout/runtime setting/model để làm xanh kiểm thử sẽ không còn là kiểm chứng độc lập.

## 6. Kết luận nghiệm thu và thiếu sót khoa học

1. **Hệ thống kỹ thuật local demo hoàn chỉnh chưa?** Core API/data/frontend build PASS, nhưng nghiệm thu demo end-to-end **BLOCKED**: visual browser QA chưa làm được, Gemini chỉ thành công 1/3 call và admin-worker dừng.
2. **MOS runtime có tương thích model training không?** **PASS ở schema/runtime; FAIL ở tương thích thống kê để tuyên bố skill.** Open Data không phải TIGGE training product; cần back-test/recalibration đã nêu trong contract.
3. **RAG có thực sự retrieve 14 facts published không?** **PASS.** PostgreSQL và Qdrant khớp 14/14; payload gate chỉ PUBLISHED/active; three-crop requests retrieve V2 và negative path không fallback V1.
4. **Gemini có trả lời chính xác theo evidence không?** **PASS có điều kiện cho một ca cải xanh**: citation/evidence/time/MOS/hourly đúng và không bịa tưới/ngưỡng. **FAIL cho claim toàn bộ** vì hai case timeout trước answer.
5. **Thiếu sót khoa học:** chỉ 14 facts published; tuổi 12/15/20 chủ yếu dùng CROP_GENERAL, không phải ngưỡng stress theo tuổi; chưa có evidence stage resolver cho ba case; không có Kc/ETc/lượng tưới approved; hourly ET0 không được quy đổi thành lượng tưới; MOS Open Data transition chưa back-test.

## Điều kiện trước khi tuyên bố local demo fully accepted

- Lặp lại ba Chat call với Gemini thật cho đến khi cả ba có response trong deadline, rồi kiểm citation/evidence/timestamp; mọi thay đổi timeout/provider phải được chủ hệ thống phê duyệt.
- Thực hiện visual browser QA khi có browser surface: chart 72h, MOS, loading/stale/error, Chat citations và Admin traces.
- Khởi động/kiểm chứng lại `admin-worker` trên schema đã migrate nếu operation queue là một phần demo.
- Thực hiện statistical revalidation/back-test Open Data IFS so với model TIGGE trước mọi tuyên bố về độ chính xác hoặc khuyến nghị quyết định.


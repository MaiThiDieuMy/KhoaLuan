# Agro-RAG V2 — hồ sơ sẵn sàng review nông học

**Cập nhật:** 2026-11-02 (Asia/Ho_Chi_Minh)  
**Phạm vi:** `cai_xanh` (*Brassica juncea*), `xa_lach` (*Lactuca sativa*) và `rau_muong` **trồng cạn** (*Ipomoea aquatica*).  
**Kết luận:** **STAGING PASS / PUBLISH BLOCKED.** Hồ sơ đã sẵn sàng cho người có thẩm quyền review theo từng evidence và fact. Không có bản ghi nào được tự động approve, publish hoặc vector hoá.

> **Inventory cập nhật:** Sau khi bổ sung contract AGE/STAGE/GENERAL, current state là 46 evidence và 35 fact drafts (15 AGE_SPECIFIC, 3 STAGE_SPECIFIC, 17 CROP_GENERAL), tất cả `REVIEW_REQUIRED`. Danh sách 20 fact mới và các điều kiện retrieval nằm trong [FACT_COVERAGE_AND_RETRIEVAL_REPORT.md](FACT_COVERAGE_AND_RETRIEVAL_REPORT.md).

## 1. Ranh giới và kiểm tra runtime

- V2 vẫn tắt: `RAG_V2_ENABLED=false`; đường ghi V1 vẫn tắt; không thay đổi `.env`.
- Chỉ `postgres`, `minio` và `qdrant` đang chạy. Không có `backend`, `pipeline` hay `admin-worker` thường trực.
- Sau import, `pg_stat_activity` cho thấy **0** truy vấn ghi V2 đang chạy.
- `agro_knowledge_v2`: `green`, **0 points**, vector `768`, `Cosine`, **0 aliases**. Không gọi publisher và không ghi `agri_knowledge` (V1).
- V1 không nằm trong phạm vi thay đổi: baseline vẫn là `documents=1,271`, `agri_knowledge=12,958`.

## 2. Inventory trước và sau khi hoàn thiện

| Mốc | Sources | Source versions | Evidence | Fact drafts | Vectors |
|---|---:|---:|---:|---:|---:|
| Trước lượt này | 9 | 12 | 31 | 9 | 0 |
| Sau đối chiếu, staging và fact-scope completion | **11** | **14** | **46** | **35** | **0** |

| Crop | Evidence | Fact drafts | Diễn giải |
|---|---:|---:|---|
| `cai_xanh` | 19 | 13 | Có evidence 2, 7, 20–30, 21, 28 DAT và 35 DAS; không suy diễn các khoảng trống. |
| `xa_lach` | 14 | 12 | Bổ sung procedure Việt Nam về nhiệt/ẩm/ánh sáng/mưa và stage 2–3 lá thật; các statement không có DAS/DAT giữ CROP_GENERAL/STAGE_SPECIFIC. |
| `rau_muong` | 13 | 10 | Bổ sung procedure Đà Nẵng về nhiệt, mùa mưa, rau muống cạn và stage 4–5 lá; 10/20/30 DAS vẫn chưa có số liệu theo tuổi. |

MinIO chứa **29 objects**, tổng **26,125,105 bytes**, tất cả dưới `agro-verification/agro-rag/v2/`: một marker và 14 cặp raw/extracted. Không có object V1 bị sửa.

## 3. Tài liệu gốc đã đọc và lưu

Mỗi row dưới đây có raw asset và `extracted.txt` tại:

```text
agro-rag/v2/sources/<source-id>/sha256/<sha256>/source.<ext>
agro-rag/v2/sources/<source-id>/sha256/<sha256>/extracted.txt
```

| Crop | Source ID / hash | Tài liệu gốc đã tải | Đánh giá nguồn |
|---|---|---|---|
| Cải xanh | `cd55f10c…` / `00e94e05…` | [Quy trình cải xanh hữu cơ — Khuyến nông Hà Nội](https://khuyennonghanoi.gov.vn/vi/bai-viet/quy-trinh-ky-thuat-san-xuat-cai-xanh-huu-co-ban-hanh-kem-theo-quyet-dinh-so-2660-qd-snn-ngay-29-12-2017--) | Procedure Việt Nam; hiện có evidence mùa vụ/che mưa, còn thiếu age scope. |
| Cải xanh | `87801b4d…` / `ac973599…`, `ee3cc93…`, `da3ab102…` | [PROTA / Pl@ntUse](https://plantuse.plantnet.org/en/Brassica_juncea_(PROTA)) | Full source, trực tiếp cho loài nhưng tham chiếu châu Phi. Ba raw HTML có extracted text cùng 24,647 bytes: chỉ **một** nghiên cứu/nội dung. |
| Cải xanh | `d1aa5617…` / `68b7e247…` | [TNU: soybean-residue nutrient solution and mustard green](https://jst.tnu.edu.vn/jst/article/download/11102/pdf) | Full PDF Việt Nam, thí nghiệm chậu/dung dịch ở Kiên Giang; chỉ dùng như protocol/observation có điều kiện. |
| Xà lách | `ada6ee2…` / `c4641012…` | [Sổ tay rau ăn lá Tuyên Quang](https://apictt.tuyenquang.gov.vn/uploads/attachments/cay-rau-an-la-final.pdf) | Raw asset đã giữ, re-check công khai trả 403; evidence hiện tại chỉ xác định loài. |
| Xà lách | `77e8916d…` / `0c997ce6…` | [North Carolina Extension](https://plants.ces.ncsu.edu/plants/lactuca-sativa/) | Extension Hoa Kỳ; lifecycle/heat-dry context, không phải calibration Việt Nam. |
| Xà lách | `b18975ba…` / `86cecd0b…` | [FAO crop-water chapter](https://www.fao.org/4/s2022e/s2022e07.htm) | Bảng stage duration/Kc tham khảo; không local, không map sang DAS/DAT. |
| Xà lách | `fc5bd9bc…` / `15c494d1…` | [Lettuce under saline soil](https://revistas.unal.edu.co/index.php/agrocol/article/download/11330/11986/27522) | Full paper Colombia; RGR thí nghiệm đất mặn, không phải ngưỡng tư vấn. |
| Xà lách | `ed005e8e…` / `f4fb7bd…` | [Quy trình xà lách — Đà Nẵng](https://cttdt.danangportal.gov.vn/documents/37638/164901/94.2025.QD.UBND.signed%20-1-.signed.signed.pdf) | Procedure Việt Nam, có nhiệt 15–25oC, ẩm đất/RH, ánh sáng, mưa và stage 2–3 lá; điều kiện vẫn cần xét Gia Lai. |
| Rau muống cạn | `5511d26c…` / `f4fb7bd…` | [Quy trình rau muống — Đà Nẵng](https://cttdt.danangportal.gov.vn/documents/37638/164901/94.2025.QD.UBND.signed%20-1-.signed.signed.pdf) | Cùng PDF gốc, nhưng source scope độc lập theo crop. Có định nghĩa rau muống cạn, nhiệt 25–30oC, mùa mưa/bệnh và 4–5 lá. |
| Rau muống cạn | `3be94722…` / `af74e1c0…` | [ICAR water-spinach article](https://epubs.icar.org.in/index.php/IndHort/article/download/105361/41243) | Full PDF Ấn Độ; có scope upland và window DAS/DAT nhưng chưa local. |
| Rau muống cạn | `15b30053…` / `d63d5f8c…`, `63ec965d…` | [Chi cục Trồng trọt & BVTV TP.HCM](https://chicucttbvtvhcm.gov.vn/chuyen-de-ky-thuat/ky-thuat-trong-cay-rau-muong-338.html) | Hai HTML raw có extracted text cùng 12,833 bytes: chỉ **một** nội dung. |

`f4fb7bd…` xuất hiện cho hai source scopes do một quyết định Đà Nẵng chứa riêng procedure xà lách và rau muống. Đây là **cùng raw document**, không phải hai nghiên cứu độc lập; storage hiện giữ hai immutable V2 paths do mô hình source có scope crop cố định. Không xoá hoặc hợp nhất lịch sử trong lượt này.

## 4. Phân loại evidence sau khi đọc statement và locator

| Nhóm | Dùng được như thế nào | Evidence tiêu biểu |
|---|---|---|
| **Direct, có điều kiện rõ ràng** | Có thể review để giữ nguyên câu nguồn, scope và limitation. Không có nghĩa là đã publish. | Đà Nẵng xà lách `0e600f12…`, `466bdcbb…`, `76910c37…`, `33524973…`, `1ccb02d6…`, `09c8ef8a…`; Đà Nẵng rau muống `1050d8e6…`, `af8946cb…`, `1cb272ad…`; TNU cải xanh `c109b2e1…`, `e700935a…`, `34c39692…`. |
| **Context/reference** | Hữu ích để reviewer thấy quan hệ, nhưng không đủ cho khuyến cáo Việt Nam theo tuổi hoặc dự báo thời tiết. | PROTA heat/water/flowering; NCSU heat + dry soil; FAO Kc/table; ICAR temperature/rain/wind; HCM rainy-bed statement; Tuyên Quang identity. |
| **Không phù hợp cho fact tư vấn** | Không được dùng làm threshold/timing cho nông hộ. | RGR Colombia `86da1854…` / fact `667dc293…`: đất mặn, cv. Batavia, source nói DAP chứ không chứng minh DAT; không phải optimum. |
| **Trùng lặp** | Không coi là supporting studies độc lập. Retain để audit, đề xuất reject fact duplicate sau review. | PROTA: `0773bf4e…`/`3f4b6ff7…`/`be9c25d8…` và các statement trùng khác; HCM: hai cặp `8529c4cf…`/`beb5a6cd…`, `e2c2144c…`/`557e0591…`. |

Nguồn đã khảo sát nhưng **không import** vì không qua scope/quality gate:

- [Brassica juncea elevated-temperature tunnel study](https://journal.agrimetassociation.org/index.php/jam/article/view/1670): mustard oilseed/seed-yield phenology, không phải leafy-cải xanh advisory; không đưa vào V2.
- [Water-spinach prolonged heat-stress study](https://pmc.ncbi.nlm.nih.gov/articles/PMC7430824/): trial greenhouse/container/Hoagland ở six-leaf plants, 42°C trong 15 ngày; không phải rau muống cạn ngoài đồng Việt Nam. Không biến thành ngưỡng nắng nóng.
- Nghiên cứu germination lettuce có cultivar khác nhau và các bài nhiệt–ánh sáng được ghi nhận khi discovery, nhưng không import chỉ từ abstract/snippet hoặc khi không bổ sung age-local evidence có thể áp dụng.

## 5. Fact review: đề xuất, không phải quyết định đã áp dụng

Mọi fact bên dưới vẫn `REVIEW_REQUIRED`. Để chuyển bất kỳ fact nào sang `APPROVED`, reviewer phải approve evidence trích dẫn trước. `APPROVE`/`REJECT`/`NEEDS_MORE_EVIDENCE` ở bảng này là **khuyến nghị review**, không phải DB status.

| Đề xuất | Fact ID | Evidence ID | Scope | Lý do cụ thể |
|---|---|---|---|---|
| APPROVE có điều kiện | `4891ab99…` | `c109b2e1…` | Cải xanh, DAS 2 | Câu nguồn Việt Nam, định lượng 2 lần/ngày, nhưng payload đã giới hạn đây là protocol thí nghiệm dưới che nhẹ; không phải lịch tưới chung. |
| APPROVE có điều kiện | `e25c5bd7…` | `e700935a…` | Cải xanh, DAS 7 | Observation trực tiếp trong experiment Kiên Giang; chỉ approve với `experimental_care_protocol`, không biến thành thời điểm cấy ruộng. |
| APPROVE có điều kiện | `0e310443…` | `34c39692…` | Cải xanh, DAS 35 | Endpoint thu cây nguyên cây có thể giữ nguyên như protocol; không được diễn giải thành maturity của mọi giống. |
| NEEDS_MORE_EVIDENCE | `1d600baf…`, `290c45e9…` | `be9c25d8…`, `7161fbe9…` | Cải xanh, DAS 0–5 / 21 | PROTA full source, nhưng cultivar/substrate/Việt Nam không xác định; chỉ giữ làm gap-fill reference. |
| REJECT duplicate | `17e083a9…`, `26da066d…` | `3f4b6ff7…`, `79dc1dfa…` | Cải xanh, DAS 0–5 / 21 | Cùng statement với fact PROTA khác từ HTML churn; không có độc lập bằng chứng. Giữ raw/evidence audit, không publish hai lần. |
| NEEDS_MORE_EVIDENCE | `0a82c821…`, `3234517a…`, `61d27f83…` | `c6112030…`, `5812df65…`, `ec142fee…` | Cải xanh, DAS 35 / DAS 20–30 / DAT 28 | Statement rõ và DAS/DAT được giữ riêng, nhưng nguồn quốc tế, cultivar/mật độ/thị trường không cùng vùng nghiên cứu. |
| NEEDS_MORE_EVIDENCE | `0e6bbb56…`, `9357b606…` | `342bcb90…`, `b18e8bbc…` | Xà lách, DAS 50–60 / DAT 30–45 | Lifecycle từ NCSU; không có local cultivar/season và phải tuyệt đối giữ hai age basis tách biệt. |
| REJECT | `667dc293…` | `86da1854…` | Xà lách, hiện ghi DAT 10 | Paper chỉ cho RGR cực đại trong saline-soil study và gọi tuổi là DAP. Mapping thành DAT chưa được chứng minh; không phải weather/care fact. |
| NEEDS_MORE_EVIDENCE | `17205f5c…`, `318f71de…` | `90523ade…`, `2ff820e2…` | Rau muống cạn, DAS 50–60 / DAT 35–40 | Article India, line VRWS-1/context khác Việt Nam; giữ DAS và DAT tách biệt, không dùng cho 10/20/30 DAS. |

Facts được đề xuất `APPROVE có điều kiện` vẫn **không được tự approve**: reviewer phải xem PDF page 485, statement, source right, payload limitation và quyết định độc lập trong UI.

## 6. Contradictions và rủi ro cần giữ hiển thị

1. **DAS, DAT và DAP không đồng nhất.** Không đổi `DAT 28`, `DAT 30–45`, `DAT 35–40` sang DAS. Fact RGR có `DAP` nên được đề xuất reject thay vì đoán rằng đó là DAT.
2. **Mốc thu hoạch khác nhau không mâu thuẫn trực tiếp.** PROTA 21/28/35, TNU 35, NCSU 50–60 DAS và ICAR 50–60 DAS khác crop type, cultivar, source context, form of harvest và age basis. Không lấy trung bình hoặc hợp thành một calendar.
3. **Nhiệt độ không phải stress band.** Xà lách Đà Nẵng nêu 15–25oC; rau muống Đà Nẵng nêu 25–30oC; ICAR nêu 20–30ºC. Không suy ra mild/moderate/severe hoặc forecast threshold từ chúng.
4. **Mưa/ẩm khác production system.** Rau muống cạn “không cần nhiều nước” không được dùng cho rau muống nước. Xà lách “ưa ẩm, không chịu ngập” không tạo lịch tưới theo ngày nếu chưa có soil-moisture evidence theo stage.

## 7. Coverage matrix sau bổ sung

Legend: **Q** quantitative/explicit unit; **QL** qualitative locatable source statement; **I** indirect/general or non-Vietnam transfer; **MISSING** no retrievable V2 evidence. Không ô nào được xem là active cho chat cho đến khi reviewer approve và publisher chạy riêng.

| Crop / age or stage | Temperature | Water / ETc | Soil moisture | RH / VPD | Rain / flood | Wind | Radiation | Growth / physiology | Care |
|---|---|---|---|---|---|---|---|---|---|
| Cải xanh 0–7 DAS | I/Q (PROTA 0–5); Q protocol at DAS 2, 7 | QL only | QL protocol DAS 2 | MISSING | QL rain cover, no age | MISSING | QL light shade at DAS 2 | MISSING | Q protocol, not field rule |
| Cải xanh 8–15 DAS | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING |
| Cải xanh 16–25 DAS | I at DAS 20–21 (PROTA) | MISSING | I/QL | MISSING | MISSING | MISSING | MISSING | Q leaf-count stage at DAS 21 | I transplant/leaf-harvest context |
| Cải xanh pre-harvest | I/QL high-temperature flowering | MISSING | I/QL water-stress relation | MISSING | MISSING | MISSING | MISSING | QL early flowering / Q timing DAS 35 or DAT 28 | Q harvest forms, source-limited |
| Xà lách seedling / 2–3 true leaves | QL 15–25oC, no age | QL post-transplant | QL (70–80% field moisture, no age) | Q 65–75% RH, no age; VPD MISSING | QL no drought/no flooding | MISSING | Q 10–12 h/day, no age | MISSING | QL transplant at 2–3 leaves |
| Xà lách development | QL only, no age | I FAO Kc; no ETc schedule | QL only | I FAO climate context / VPD MISSING | QL rain protection, no age | MISSING | QL only | Q saline RGR is **rejected** for advisory | MISSING |
| Xà lách harvest | I lifecycle DAS 50–60 / DAT 30–45 | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | I only |
| Rau muống cạn 10 / 20 / 30 DAS | QL 25–30oC but no age | MISSING | QL “không cần nhiều nước”, no metric | MISSING | QL rainy-season disease, no age | I ICAR shelter-from-wind | QL full sunlight, no age | MISSING | QL 4–5 leaf thinning, no DAS |
| Rau muống cạn 4–5 leaf stage | QL | MISSING | MISSING | MISSING | MISSING | I | QL | MISSING | QL thinning and spacing |
| Rau muống cạn harvest | I DAS 50–60 / DAT 35–40 | MISSING | MISSING | MISSING | MISSING | I | QL | MISSING | I harvest context |

**Độ bất định tuổi:** source stage-only (2–3 leaves, 4–5 leaves) được giữ là stage, không gán sang ngày. Với người dùng nhập 7/12/25 DAS cải xanh hay 10/20/30 DAS rau muống, câu trả lời đúng hiện nay là thiếu evidence đã duyệt thay vì tự gán stage.

## 8. Câu hỏi có thể và chưa thể trả lời

| Tình huống người trồng hỏi | Evidence có thể truy vết | Trạng thái sử dụng hiện tại |
|---|---|---|
| “Procedure Đà Nẵng nêu điều kiện nhiệt/ẩm/ánh sáng nào cho xà lách?” | `0e600f12…`, `466bdcbb…`, `76910c37…` | Có nguồn để reviewer đánh giá; runtime chưa trả lời vì chưa approve/publish. |
| “Khi cây xà lách 2–3 lá thật, procedure nêu gì?” | `1ccb02d6…`, `09c8ef8a…` | Có stage evidence, nhưng không có DAS nên không suy diễn từ tuổi nhập. |
| “Rau muống cạn khác rau muống nước thế nào trong procedure?” | `ec4997e1…`, `1050d8e6…` | Có scope/source; chưa active và không thay thế điều kiện ruộng thực tế. |
| “Thí nghiệm cải xanh đã làm gì tại DAS 2/7/35?” | `c109b2e1…`, `e700935a…`, `34c39692…` | Có observation có điều kiện; không phải khuyến cáo field tự động. |
| “Dự báo 33°C hoặc mưa lớn hôm nay có vượt ngưỡng nguy hiểm không?” | Không có fact approved theo tuổi/cultivar/site | **Thiếu**; không tạo threshold. |
| “Cải xanh DAS 12 cần bao nhiêu nước/ETc?” | Không có evidence local, age-specific | **Thiếu**. |
| “Rau muống cạn DAS 10/20/30 phát triển bình thường thế nào?” | Không có measurement theo các mốc này | **Thiếu**. |
| “VPD/RH/gió ảnh hưởng theo stage ra sao?” | Không có evidence age-specific đủ scope | **Thiếu**. |

## 9. Quy trình reviewer trong Admin UI

1. Đăng nhập Admin → **Agro-RAG V2 — review và publish**.
2. Trong **Evidence chờ review**, đọc source URL, statement, locator, crop/system/age; xem raw và `extracted.txt` theo path ở mục 3. Approve/reject **từng evidence**.
3. Trong **Facts awaiting review**, kiểm tra statement, immutable scope, `measurements`, `applicability`, `limitations` và `inference_risk`. Chọn fact rồi dùng batch action chỉ sau khi evidence tương ứng đã approved.
4. UI/API sẽ từ chối approve fact nếu evidence chưa approved. Batch review là atomic; không có approve ngầm.
5. Các evidence stage-only không có DAS/DAT không được ép thành fact có age scope qua UI. Cần evidence nguồn gốc có age hoặc một thay đổi phạm vi được review riêng.
6. Fact `APPROVED` mới xuất hiện trong **Facts đã approved, chờ publish**. Đây vẫn chưa tạo vector.

## 10. Publish V2 chỉ sau khi hoàn tất approval

1. Reviewer hoàn tất decision có audit notes cho evidence và facts; xử lý duplicate PROTA/HCM/Da Nang theo mục 5–6.
2. Operator xác nhận collection/prefix/release tách V1, chạy acceptance query và kiểm tra V1 baseline.
3. Trong một thao tác được phê duyệt riêng, bật write flag bằng environment file **ngoài Git**, rồi chạy publisher V2 với `--confirm-publish`.
4. Kiểm tra Qdrant chỉ có `agro_knowledge_v2`, đúng point/payload scopes, và chạy retrieval cases theo crop/system/age.
5. Chỉ sau acceptance, một thay đổi riêng mới có thể đề xuất `RAG_V2_ENABLED=true`. Không bật cùng lượt review/publish.

## 11. Kiểm tra thực tế đã chạy

| Check | Kết quả |
|---|---|
| Download + extraction + exact statement validation (3 cải xanh, 6 xà lách, 4 rau muống) | PASS; trước khi staging. |
| `python -m compileall -q backend/app pipelines/knowledge` | PASS |
| `python -m pytest -q tests/test_agro_rag_v2.py` | PASS: 22 passed |
| `python -m pytest -q tests` | PASS: 106 passed, 1 skipped |
| `cmd /c npm run build` trong `frontend/` | PASS; chỉ có Vite bundle-size warning |
| Runtime V2 after staging | PASS: PostgreSQL 11/14/46/35 all `REVIEW_REQUIRED`; Qdrant green/0 points/768 Cosine/0 aliases; MinIO 29 V2 objects |
| Fail-closed safety | PASS: tests prove review-required facts never surface to farmer-age cases and V2 does not fall back to V1. |

Không chạy backup/restore/migration/reindex/ingest V1, không xoá collection/object/row, không publish V2 và không thay đổi feature flag trong lượt này.

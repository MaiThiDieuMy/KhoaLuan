# Agro-RAG V2 — fact coverage và retrieval theo tuổi/giai đoạn

**Cập nhật:** 2026-11-02 (Asia/Ho_Chi_Minh)  
**Kết luận:** **STAGING PASS / REVIEW & PUBLISH BLOCKED**

## 1. Phạm vi và trạng thái đã xác minh

V2 vẫn tách biệt hoàn toàn khỏi RAG V1. `RAG_V2_ENABLED` vẫn tắt; lần này không
approve evidence/fact, không publish, không ghi Qdrant, không ingest/reindex V1
và không sửa `.env`.

| Hạng mục | Kết quả thực tế |
|---|---|
| Compose chạy thường trực | `postgres`, `minio`, `qdrant` đang chạy; không có backend/worker thường trực |
| PostgreSQL V2 | 11 sources, 14 source versions, 46 evidence, 35 facts |
| Review state | 46/46 evidence và 35/35 facts là `REVIEW_REQUIRED`; 0 evidence/fact `PUBLISHED` |
| MinIO V2 | bucket `agro-verification`, prefix `agro-rag/v2/`: 29 objects, 26,125,105 bytes; 14 raw assets + 14 extracted texts + marker |
| Qdrant V2 | `agro_knowledge_v2`: 0 points, vector size 768, Cosine, 0 aliases |
| V1 | không bị truy vấn/ghi bởi luồng V2; không có fallback V1 |

`alembic upgrade head` đã chạy an toàn; data contract dùng các cột nullable
đã có (`age_basis`, `age_min_days`, `age_max_days`, `stage_code`) và payload
JSON, nên không cần thêm bảng hoặc migration mới.

## 2. Ba phạm vi fact

| Phạm vi | Contract | Cách dùng khi có tuổi cây |
|---|---|---|
| `AGE_SPECIFIC` | Có DAS/DAT do nguồn cung cấp cùng khoảng ngày hợp lệ. | Truy xuất đầu tiên và chỉ khớp đúng `age_basis`/khoảng tuổi. |
| `STAGE_SPECIFIC` | Có `stage_code` từ nguồn, không có DAS/DAT. | Chỉ truy xuất khi fact `AGE_SPECIFIC` đã truy xuất được xác lập **cùng** `stage_code`. Không quy đổi stage sang ngày. |
| `CROP_GENERAL` | Không có DAS/DAT và không có stage riêng. | Truy xuất sau cùng như thông tin chung theo loài/hệ canh tác; được gắn nhãn rõ ràng. |

`CROP_GENERAL` và `STAGE_SPECIFIC` bị loại khỏi `eligible_facts()` của bộ so
sánh Weather. Vì vậy chúng không thể tự biến thành ngưỡng stress hay phân mức
nhẹ/vừa/nặng. Chỉ fact `AGE_SPECIFIC` đã `APPROVED`/`PUBLISHED`, có điều kiện
số học và locator trích dẫn mới có thể được đánh giá với thời tiết.

## 3. Inventory fact đã tạo

Lần này tạo **20** draft từ evidence đang staging: **0 AGE_SPECIFIC, 3
STAGE_SPECIFIC, 17 CROP_GENERAL**. Toàn bộ giữ `REVIEW_REQUIRED`.

| Cây | AGE_SPECIFIC | STAGE_SPECIFIC | CROP_GENERAL | Tổng |
|---|---:|---:|---:|---:|
| `cai_xanh` | 10 | 0 | 3 | 13 |
| `xa_lach` | 3 | 2 | 7 | 12 |
| `rau_muong` (cạn/upland) | 2 | 1 | 7 | 10 |
| **Tổng** | **15** | **3** | **17** | **35** |

15 fact tuổi đã có trước đây vẫn được tương thích như `AGE_SPECIFIC` từ phạm
vi tuổi bất biến của evidence. Các fact mới mang `fact_scope` tường minh.

### Coverage theo biến thời tiết (số fact có khai báo biến)

| Cây | Biến / số fact |
|---|---|
| `cai_xanh` | temperature 3; rain 1; soil moisture 1; water stress 1; soil fertility 1; radiation 1 |
| `xa_lach` | water 5; temperature 2; rain 2; humidity 1; light 1 |
| `rau_muong` | rain 3; temperature 3; light 2; water 1; wind 1; drainage 1 |

Các số trên là phạm vi evidence/fact để review, **không** là số ngưỡng đã được
phê duyệt hay khuyến nghị vận hành.

## 4. Evidence được khai thác và evidence không tạo fact mới

### Đã khai thác trong 20 fact mới

- `cai_xanh`: quy trình Khuyến nông Hà Nội (mưa/che vòm); PROTA bản canonical
  giữ lại (stress nước–ra hoa sớm, nhiệt cao–ra hoa/năng suất).
- `rau_muong` cạn: Đà Nẵng (nhiệt/ánh sáng, nhu cầu nước, bệnh mùa mưa, stage
  4–5 lá); TP.HCM (luống mùa mưa); ICAR (scope cạn, nhiệt, mưa/nắng/gió).
- `xa_lach`: Đà Nẵng (15–25°C, ẩm đất/RH/ngập, ánh sáng, mưa, stage 2–3 lá,
  sau trồng); NCSU (nóng/đất khô–bolting như context); FAO (bảng duration/Kc
  như reference, không map sang DAS/DAT).

### Không tạo fact mới

11 evidence không có fact riêng: sáu bản PROTA trùng HTML/churn, ba bản trùng
TP.HCM, crop-identity Tuyên Quang và câu mở đầu FAO quá khái quát. Chúng vẫn
được giữ để audit, nhưng không được coi là nghiên cứu độc lập.

Evidence RGR xà lách đất mặn Colombia và fact draft cũ liên quan vẫn là
`REVIEW_REQUIRED`; không tự reject hay sửa mapping. Reviewer cần loại/rework
nó vì `DAP` không chứng minh `DAT`, điều kiện đất mặn/cv. Batavia không phải
ngưỡng tư vấn ngoài ruộng Việt Nam.

## 5. Danh sách fact mới sẵn sàng cho reviewer

| Crop | Fact ID | Scope | Fact type |
|---|---|---|---|
| `cai_xanh` | `b27ece63…` | CROP_GENERAL | seasonal_rain_protection_context |
| `cai_xanh` | `2c81a688…` | CROP_GENERAL | water_stress_flowering_context |
| `cai_xanh` | `68ee5896…` | CROP_GENERAL | heat_flowering_context |
| `rau_muong` | `c37ab38b…` | CROP_GENERAL | upland_water_context |
| `rau_muong` | `41742392…` | CROP_GENERAL | temperature_reference_context |
| `rau_muong` | `1ace45db…` | CROP_GENERAL | rainfall_wind_light_context |
| `rau_muong` | `f7c9b252…` | CROP_GENERAL | upland_production_scope |
| `rau_muong` | `403e341d…` | CROP_GENERAL | rainy_season_raised_bed_context |
| `rau_muong` | `63d02b2b…` | CROP_GENERAL | temperature_light_context |
| `rau_muong` | `722ff1be…` | CROP_GENERAL | rainy_season_disease_context |
| `rau_muong` | `0ebfc471…` | STAGE_SPECIFIC | thinning_leaf_stage (4–5 lá) |
| `xa_lach` | `99e0ddb4…` | CROP_GENERAL | heat_dry_bolting_context |
| `xa_lach` | `98bb68c8…` | CROP_GENERAL | growth_stage_duration_reference |
| `xa_lach` | `fd2bebc0…` | CROP_GENERAL | crop_coefficient_reference |
| `xa_lach` | `85b479d7…` | CROP_GENERAL | temperature_environment_context |
| `xa_lach` | `09dd608f…` | CROP_GENERAL | moisture_flood_rh_context |
| `xa_lach` | `d3c569dd…` | CROP_GENERAL | light_environment_context |
| `xa_lach` | `05ca95c5…` | CROP_GENERAL | rainy_season_protection_context |
| `xa_lach` | `d6c9cfcf…` | STAGE_SPECIFIC | transplant_leaf_stage (2–3 lá thật) |
| `xa_lach` | `420b1aeb…` | STAGE_SPECIFIC | post_transplant_moisture_stage |

Admin V2 hiển thị riêng statement gốc, fact đề xuất, scope, tuổi/stage, source
locator, điều kiện áp dụng, giới hạn, `inference_risk` và
`weather_advisory_usefulness`. Các fact cũ thiếu hai trường mới hiển thị trạng
thái yêu cầu reviewer đánh giá thay vì suy diễn.

## 6. Hành vi retrieval và kiểm thử

Các regression test bổ sung bao phủ:

- Cải xanh DAS 12 không có fact tuổi phù hợp: chỉ có thể trả CROP_GENERAL,
  không bịa stage.
- Xà lách DAS 15: general temperature context được gắn nhãn general; không
  trở thành ngưỡng nhiệt theo tuổi.
- Rau muống cạn DAS 20: trả general context khi có, không giả định stage 4–5
  lá và không truy xuất stage fact.
- Khi AGE_SPECIFIC xác lập stage, chỉ STAGE_SPECIFIC có `stage_code` khớp mới
  được truy xuất giữa age và general.
- Weather risk không dùng CROP_GENERAL làm điều kiện số học; không tạo band
  stress khi nguồn không nêu.
- Point `REVIEW_REQUIRED` bị loại ngay cả khi một client giả trả về; V1 không
  được gọi làm fallback.

Kết quả chạy:

```text
alembic upgrade head                 PASS (additive schema already at head)
python -m pytest -q tests            PASS — 106 passed, 1 skipped
cmd /c npm run typecheck             PASS
cmd /c npm run build                 PASS
Qdrant V2 post-check                 PASS — 0 points / 0 aliases
```

Vite báo bundle JS lớn hơn 500 kB sau minification; đây là cảnh báo hiệu năng
frontend hiện có, không làm build thất bại.

## 7. Giới hạn và điều kiện trước khi sửa/bật luồng phát hành

1. Reviewer phải review evidence nguồn trước, sau đó review từng fact; không
   batch-approve chỉ dựa vào tên tổ chức hoặc số liệu trong bảng.
2. Cần quyết định reject/rework các fact trùng và RGR đất mặn Colombia trước
   khi publish release.
3. Dải nhiệt, Kc, RH/ẩm đất, mưa/gió/ánh sáng chung vẫn cần đánh giá cultivar,
   production system, mùa vụ và khả năng áp dụng Gia Lai; chúng không phải
   ngưỡng stress tự động.
4. Cần evidence AGE_SPECIFIC địa phương cho khoảng trống quan trọng (ví dụ cải
   xanh DAS 12; rau muống cạn DAS 20) nếu muốn tư vấn theo tuổi, thay vì chỉ
   general context.
5. Collection hiện chỉ có payload index cũ (`age_basis`, crop/release/source,
   production system, review status). Trước khi publish/enable, operator cần
   chạy lại provision có xác nhận để thêm index `is_active`, `fact_scope` và
   `stage_code`; không chạy bước này trong lượt staging.
6. Chỉ sau khi evidence và fact liên quan là `APPROVED`, operator mới được
   publish từng fact, bật write flag bằng environment tạm thời được phê duyệt
   và chạy publisher có `--confirm-publish`. Cần kiểm tra Qdrant sau đó trước
   khi cân nhắc bật `RAG_V2_ENABLED`.

**Trạng thái cuối:** data/contract/retrieval staging **PASS**; review,
publish và enable V2 **BLOCKED** chờ phê duyệt con người.

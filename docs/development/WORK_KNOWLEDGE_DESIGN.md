# G6.5 — thiết kế lớp tri thức quan hệ Weather–RAG

**G6.5C/D — ràng buộc bảo toàn nguồn sau retrieval:** renderer canonical dùng
chế độ V2, giữ đặc điểm cây và giới hạn cách che trong phần công khai. Một
hướng dẫn xử lý sau ngập chỉ được chuyển nguyên khối sang tham khảo có điều
kiện; không suy trạng thái ruộng từ forecast và không biến nó thành bước làm
ngay. Năm lỗi mất nội dung ở câu `-07` đã sửa, V4 43/48 → 48/48 trên cùng bộ;
V3 cũ vẫn còn 16 ca theo hợp đồng riêng, không tự nới evaluator. Không thay
retrieval hoặc nhét dữ liệu vào prompt. [Bằng chứng và các lời](../../reports/development/20261209_legacy_source_retention01/RESULTS.md).

## G6.5C/D — thiết kế đã thực thi ở preview v11

Một quan hệ `work_relations` trong registry work lưu điều kiện, bằng chứng,
requires_works/material/crops và hạn chế. Builder kiểm trích nguồn → catalog
v11; compiler truy xuất đúng tập việc và đặt quan hệ trước các hướng dẫn riêng.
Quan hệ đầu tiên giải thích tưới làm ướt vùng vừa phun có thể làm loãng/rửa
thuốc, không định nghĩa mọi kiểu tưới là cấm hoặc tự tạo thời gian chờ.

Ba tầng tiếp tục tách trách nhiệm: `weather_reference` kiểm thời lượng/đơn vị
và ngưỡng nguồn; crop context chọn đúng gốc tuổi/phương thức/giai đoạn/profile;
`work_answer` chọn protocol/quan hệ và phát biểu có điều kiện. Gemini sắp xếp
các phát biểu đã kiểm; không tạo ngưỡng. E5/Qdrant/BM25/RRF/BGE vẫn chạy thực,
overlay reviewed không bị ghi thành vector hit. Cập nhật JSON không tự ingest
SQL/Qdrant hoặc bật phục vụ. Không thêm graph database khi typed relation đáp
ứng được nhiệm vụ hiện tại; có thể mở rộng sau bằng chính hợp đồng evidence.

Nguồn giờ trần384/default72; max24h của15ngày không phải tổng15ngày, cấp khí
tượng không là ngưỡng hành động.360/360giờ nguồn mới đã kiểm với ngày rõ ràng;
giờ quá khứ của câu bắt đầu hôm nay giữ missing. Bằng chứng và thiếu thực ở
[nghiệm thu](../../reports/development/20261209_integrated_acceptance01/RESULTS.md).

**G6.5C/D — lineage theo mục tài liệu:** registry nguồn work có
`section_metadata_reviews` để kiểm heading và ranh giới trang trước khi gán
title theo evidence. Document version giữ nguyên; quote/ID không đổi, bản
hiệu chỉnh giữ `source_title_original` và review ID. Không gán tên mục chỉ vì
crop query trùng. Projectionv10 đã áp bản duyệt mục xà lách; canonical và
vector index không tự đổi. [Bằng chứng/paired](../../reports/development/20261209_source_section_binding01/RESULTS.md).

## Dữ liệu mới được bổ sung vào đâu? — G6.5C/D, 09/12

Bổ sung hiện tại là **tri thức có cấu trúc**, không phải thêm nội dung vào prompt.
Luồng dữ liệu thực tế:

```text
Nguồn gốc → trích đoạn/phiên bản và kiểm phạm vi
          → configs/rag_sources/crop_stage_environment_reviews_v1.json
          → prepare-work-runtime → .runtime/work_advice_v9/catalog.json
          → work_answer / weather_reference đối chiếu → lời và thẻ nguồn
```

- Registry JSON chứa tuổi/gốc tuổi, cây/hệ trồng, vai trò stage/general, đại lượng,
  khoảng giá trị, nguyên văn/locator/SHA, điều kiện/giới hạn. Đặt trong `configs/`
  để version cùng code; nội dung này là dữ liệu tri thức, không là system prompt.
- PDF/text/receipt local ở `reports/development/20261209_crop_stage_sources01/sources/`
  giữ bằng chứng. Tài liệu tải về và catalog không commit vào Git.
- Catalog là projection có cấu trúc đã kiểm; không phải SQL/canonical corpus hoặc
  vector index. Thêm registry **không tự upsert Qdrant hoặc tạo embedding**.
- Canonical corpus/views và nhánh hybrid BM25/E5/Qdrant/RRF/BGE giữ nguyên. Nếu cần
  tài liệu mới tham gia dense retrieval phải có ingest/chunk/index/retrieval eval riêng.
- Registry có nguồn, catalog có nguồn và chat đã bật nguồn là các trạng thái riêng:
  v9 hiện preview; default còn v4. Không nhận giao diện phục vụ đã dùng v9.

Bốn hồ sơ môi trường/một mốc tuổi đã duyệt thuộc vòng trước. Vòng intake tiếp theo
kiểm thêm bốn nguồn/đầu mối nhưng chưa nhận ngưỡng mới: không chuyển nhiệt xử lý
buồng thí nghiệm, độ ẩm kiểm soát hoặc đoạn dẫn tài liệu khác thành chuẩn ngoài
ruộng. [Ledger và audit đường dữ liệu](../../reports/development/20261209_source_intake02/RESULTS.md).

**Cập nhật 09/12 — source-stage/environment v9:** hồ sơ nguồn có kiểu vai trò
`STAGE_ENVIRONMENT_REFERENCE` hoặc `PROTOCOL_GENERAL_INHERITED`. Observation
7–10 DAT chỉ là bối cảnh tham chiếu; giữ riêng gốc tuổi và require lineage khi
kế thừa nhiệt chung quy trình. Chọn dải theo crop/system/goal/stage, kiểm hai
đầu cửa sổ; conflict/khác gốc tuổi/chưa gieo không nhận. Supplementalcontext không
hard-filter primary retrieval. Độ lệch chỉ mô tả vị trí, không tự tạo stress,
liều hoặc quyền làm. [Phép đo paired/ca âm và nguồn](../../reports/development/20261209_crop_stage_sources01/RESULTS.md).
Vẫn thiếu nhiều ô cho 5 cây; bộ 15 là development source-binding, khôngexpertgold.
Catalog phục vụ v4/cờ falsegiữ nguyên; v9 preview, chưa rollout.

**Cập nhật09/12 — ranh giới dữ liệu/runtime:** projectionv6 đã giữ cả các quan
hệ môi trường đã kiểm khi chuyển sang `work_answer.py`; `weather_reference.py`
có adapter mẫu giờ để tái sử dụng cùng evaluator. Source anchors/SHA được kiểm
trước projection; không chỉ kiểm file có tồn tại. Giữ T/RH cùnginstant và
endpoint của mẫu giờ, loại adverse pesticide candidate, không chuyển số gió
instant thành mean/permission. [Đo paired/source gaps và preview](../../reports/development/20261209_environment_runtime_relations01/RESULTS.md).
Chưa bật chat. Ba stage references hiện chỉ là mốc quan sát,0so môi trường
riêngstage; topology/đếmrecord không thay bằng chứng của từng join.

## Yêu cầu gốc phải giữ qua mọi lần bàn giao

1. **Số liệu → ý nghĩa thời tiết có nguồn.** Đủ vai trò bảy biến gốc và các đại
   lượng suy ra, đúng đơn vị/thống kê/khoảng; chỉ dùng nhãn khi có chuẩn phù hợp.
2. **Tuổi → giai đoạn → môi trường phù hợp → độ lệch.** Dùng đúng cây, gốc
   gieo/cấy, quy trình và nguồn; nguồn khác nhau được nối khi tương thích.
3. **Cây + thời tiết + điều kiện công việc → phương án có lý do.** Nêu được
   việc nên làm/tránh/dời/có điều kiện và bằng chứng, áp dụng cho toàn bộ tưới,
   tiêu, phân, phun, gieo/cấy, thu và chống nóng. Đất là lưu ý bổ sung khi phù
   hợp, không mặc định bắt người dùng nhập số đo để nhận được thông tin.

Đây là yêu cầu sản phẩm, độc lập với việc dùng bảng quan hệ hay graph. Không
chọn công nghệ vì người dùng nhắc tên; không coi sửa prompt hoặc đếm đường
graph là hoàn thành ba tầng. Các phần triển khai phải ghi rõ tầng đã đo.

Thiết kế này chốt yêu cầu của người dùng ngày08/12/2026: xây dữ liệu và các quan
hệ có căn cứ để tư vấn, không lấy prompt làm nơi chứa khoa học. Trạng thái triển
khai ban đầu và phép đo tại [work_knowledge_graph01](../../reports/development/20261208_work_knowledge_graph01/RESULTS.md).

## 1. Kiến trúc được chọn theo hiện trạng repo

**Cập nhật G6.5B:** đã triển khai phép đối chiếu bảng nguồn và adapter reference
opt-in trong `weather_reference.py`; dữ liệu ở `weather_reference_v1.json`.
[Phép đo 19/5 và196 khoảng](../../reports/development/20261208_weather_interpretation01/RESULTS.md)
giữ Weather gốc và default projection. Có phân cấp đúng thời lượng mưa và tính
thông lượng SSR/STR, không ép instant thành Tmax/mean hoặc tự cấp quyền làm việc.
Tổng mưa của phần có độ phủ vẫn được giữ khi chưa đủ cả khoảng hỏi. Đây là một
phần của B, chưa có nguồn stage-specific/multi-variable effects mới hoặc đạt C/D.

**Giữ kho tài liệu và RAG hiện có; thêm lớp quan hệ có nguồn trên các phát biểu đã
chuẩn hóa.** PostgreSQL phù hợp để quản lý khóa/phiên bản/phạm vi; đồ thị là cách
biểu diễn và truy vấn quan hệ, không bắt buộc có thêm một graph database.
Đây là lựa chọn triển khai theo hiện trạng repo, không tuyên bố PostgreSQL hoặc
knowledge graph là phương án tối ưu chung cho mọi hệ thống.

```mermaid
flowchart TD
  A[Tài liệu và phiên bản nguồn] --> B[Đoạn bằng chứng: nguyên văn, trang, URL, hash]
  B --> C[Phát biểu có phạm vi cây, giống, giai đoạn, quy trình]
  C --> D[Quan hệ: điều kiện → ảnh hưởng → hướng dẫn]
  Q[Câu hỏi và bối cảnh cây] --> R[RAG tìm nguồn phù hợp]
  R --> C
  W[Weather: giá trị, đơn vị, mốc hoặc khoảng, QC, run] --> E[Đối chiếu điều kiện có nguồn]
  D --> E
  E --> F[Kiểm các phương án, điều kiện còn thiếu và mâu thuẫn]
  F --> G[Lời khuyên và lý do dễ hiểu]
  B --> G
```

Đường truy xuất Hybrid/E5/Qdrant/BM25/RRF/reranker vẫn phục vụ tìm bằng chứng.
Graph mở rộng từ các nguồn liên quan sang điều kiện, cơ chế, bước trước/sau và
ràng buộc. Không để RAG chỉ trả topK đoạn văn rồi giao model tự gộp các quy trình.

## 2. Dữ liệu có sẵn và phần cần thêm

Đã kiểm `backend/app/models/entities.py`:

| Có sẵn | Trách nhiệm |
|---|---|
|agro_sources / agro_source_versions|Nguồn, phiên bản, content hash, locator|
|agro_evidence|Đoạn trích, phạm vi cây/hệ trồng, mốc tuổi, trạng thái rà|
|agro_facts|Phát biểu có cấu trúc, release, evidence/version|
|crop_profiles / crop_growth_stages|Cây, giống, hệ trồng, gốc tuổi, điều kiện hình thái|
|crop_environment_requirements|Đại lượng, khoảng tham chiếu, đơn vị, thống kê, độ cao, điều kiện áp dụng|
|crop_care_practices|Công việc, trigger, thao tác, trước/sau/chống chỉ định, nguồn|

Những bảng ORM tồn tại không chứng minh tất cả nguồn chuẩn hóa đã được publish
vào chúng hoặc mọi quan hệ đã có dữ liệu. Canonical research views còn dùng
Parquet; ID như `version-<hash>` trong snapshot **không được chèn thẳng vào cột
UUID/String36 của SQL**. Muốn publish phải có bước ánh xạ canonical identity ↔
SQL identity và kiểm content/quote/release, không chỉ đổi tên trường.

**Phần mới triển khai trong vòng này:**

- `configs/rag_sources/work_relations_v1.json`:6 bản ghi seed tách điều kiện,
  ảnh hưởng khi nguồn thực sự có nêu, và hướng dẫn từ6predicate nguồn đã có.
- `work_knowledge.py`: kiểm bản ghi với source/hash/offset/scope, dựng đồ thị,
  truy vấn theo work/material/crop, giữ mốc tuổi và dependencies; không gọi model.
- Export JSONL là view kiểm toán tái tạo từ parent; không corpus phục vụ mới,
  không ghi SQL hoặc thay thế source of truth.

## 3. Một quan hệ phải lưu những gì

| Nhóm | Trường bắt buộc hoặc trạng thái thiếu rõ ràng |
|---|---|
|Identity|relation_id, version/release, parent rule/source record hashes|
|Scope|crop/species, variety nếu nguồn giới hạn, production_system, work/material, giai đoạn hoặc tuổi và đúng DAS/DAT/eventorigin|
|Condition|cây biểu thức ALL/ANY; mỗi atom có quantity, source term và vị trí trích|
|Numeric standard|metric, unit, statistic, interval, height, lower/upper và biên đóng/mở, nguồn định nghĩa/phạm vi; null khi chưa có|
|Effect|Phát biểu ảnh hưởng trích đúng nguồn; không có thì để thiếu, không tự điền cháy/rửa trôi/úng|
|Practice|Điều nên/tránh làm, thao tác trước/sau, điều kiện thực hiện; source riêng cho từng cạnh nếu khác tài liệu|
|Provenance|evidence/source_version/fact identity, nguyên văn, trang/section, URL, quote hash, điều kiện và giới hạn biên tập tách quote|
|Review|ai rà, lúc nào, rà cấu trúc hay nội dung, accepted/rejected/reviewrequired, supersedes và lý do|
|Evaluation|candidate/clock, Weather fact IDs và fullprecision, TRUE/FALSE/UNKNOWN, gap, chênh lệch, lý do giữ/loại|

Một relation record không được có tác động hay hướng dẫn không trỏ được tới
đoạn nguồn. Có URL chung ở cuối câu trả lời không thay thế chứng cứ cho từng cạnh.
Source khai báo điều kiện thí nghiệm không tự thành mức tối ưu. Khoảng phù hợp
không tự thành ngưỡng thiệt hại. “Phun thuốc” và “phun phân lá” là các scope khác.

### Ví dụ từ dữ liệu thật của repo

Seed `relation-source-weather-1`:

- Source condition ANY: **“trời nắng to”**, **“trời sắp mưa”**.
- Source effect: **“cháy lá, giảm hiệu lực của phân”**.
- Guidance: giữ nguyên toàn bộ hướng dẫn phun phân bón lá và sáng sớm/chiều mát.
- Source: [Liên hiệp hội Gia Lai — phân bón lá](https://lienhiephoi.gialai.gov.vn/news/khoa-hoc-tu-nhien/hieu-biet-co-ban-ve-phan-bon-la-cach-su-dung-hieu-qua-545.html).
- Numeric sunlight standard và product rainfreeinterval: **chưa có trong seed**.
  Không biến tổngmưa2,12mm/6h thành “sắp mưa vào09h”, hoặc SSR thành “nắng to”.

Đây là annotation tác giả trên nguồn lưu sẵn, chưa phải chuyên gia độc lập xác
nhận; annotation ANY mô tả điều kiện bất lợi của nguồn, không có nghĩa **ngoài
hai điều kiện này là chắc chắn phun được**. Nguồn nói hai ảnh hưởng chung; không
tự tách từng ảnh hưởng thành một hàm số định lượng đã được chứng minh.

Với source thuốc không nêu cơ chế, graph ghi `MISSING_EFFECT_LINK`; không lấy
hiện tượng của phân lá gán sang mọi thuốc. Tương tự, cần edge nguồn riêng nếu
muốn giải thích nhiệt/RH/gió gây bay hơi/drift. Chuẩn mưa/nhiệt chỉ CLASSIFIES,
không tự RECOMMENDS hoặc ALLOWS công việc.

Seed phân biệt `CONDITIONAL_GUIDANCE` với `CARE_GUIDANCE`. Hai đoạn khuyên
không tưới quá nhiều và chuẩn bị thoát nước là `SOURCE_PRACTICE_TEXT`, không
phải điều kiện khí tượng đã quan sát. Không gán câu hướng dẫn thành detector.

## 4. Lưu quan hệ vào database thế nào

**Chưa migrate database trong vòng này.** Mô hình logic đề xuất cho bước publish:

| Bảng/nhóm record | Nội dung | Tái sử dụng |
|---|---|---|
|knowledge_relation_releases|release, parent corpus/source manifest, schema, review summary|Cơ chế release/ingest hiện có|
|knowledge_relations|relation_id/version, kind, scope, condition_expr, effect/practice IDs, review state, supersedes|Các fact/requirement/practice có sẵn|
|knowledge_relation_support|relation_id, edge_role, evidence identity, source namespace/version, quote span/hash|agro_evidence hoặc canonical mapping đã kiểm|
|knowledge_relation_evaluations|relation version, request/candidate, input hashes/fact IDs, state/gaps/delta|AdviceTrace/forecast run; không ghi đè định nghĩa tri thức|

Các bảng quan hệ là **đề xuất schema**, chưa tồn tại do mã mới. Trước migration
cần chốt canonical→SQL mapping, UNIQUE(release,relation,version), FK hoặc mapping
namespace có xác minh, index(crop,stage,work,material,reviewstate). Không copy
nguyên tài liệu sang một DB mới; nguồn/version bất biến tiếp tục được tham chiếu.
Graph database riêng chỉ cân nhắc khi đo thấy truy vấn nhiều bước/quy mô cần,
không cài Neo4j chỉ vì muốn gọi kiến trúc là knowledge graph.

## 5. Thu thập và chuẩn hóa dữ liệu

1. Từ công việc và data gap lập nhu cầu bằng chứng; không ưu tiên mỗi từ khóa
   vừa xuất hiện trong chat. Kiểm dữ liệu đã có trước khi crawl lại.
2. Discovery mở → relevance → kiểm nguồn. Ưu tiên ViệtNam/khuvực nghiêncứu;
   nguồn quốc tế ghi rõ phạm vi và khả năng chuyển, không dùng whitelist ở discovery.
3. Lưu source/version/rawhash/quote/locator; extraction tạo bản nháp relation,
   không publish ngay. Gắn từng lượng vào đúng môi trường, unit, statistic và
   duration; giữ cả câu điều kiện và phủ định.
4. Rà xem nguồn thật nói gì và **không nói gì**. Tách mechanism, suitable-range,
   stress threshold, experimentalsetting, applicationlabel và generalcare.
5. Kiểm crop/species/variety, stage/dateorigin, system và work/material; nguồnA
   có tuổi→stage và nguồnB có stage→condition chỉ nối nếu scope/giaiđoạn tương
   thích có căn cứ. Khác tài liệu không bị cấm, nhưng không nối chỉ vì cùng tên cây.
6. Duyệt release, kiểm checksum/FK/scope/conflicts và cohort regression trước
   publish. Mọi cập nhật đều có lịch sử và phiên bản supersedes; không sửa lời
   nguồn cũ để khớp ý muốn của hệ thống.

Thêm node/cạnh mới thường là thêm **dữ liệu được kiểm**, không thêm if/else theo
câu hỏi. Vẫn cần code chung cho phép toán/logic/time/QC; không để data chứa
Python hoặc prompt tùy ý được thực thi.

## 6. Suy luận khi người trồng hỏi

1. Xác định việc, vật tư, cây/hệ trồng, tuổi ở ngày hỏi; truy xuất thông tin.
2. Query quan hệ phù hợp và nguồn hỗ trợ; không bỏ nguồn bắt buộc chỉ vì ranking.
3. Ghép mốc tuổi và số đo cùng semantics. T/RH cùngmốc; u/v cùngmốc/10m; mưa và
   bứcxạ giữ đúng khoảng. Gióinstant không tựmean/gust; SSRnet không tựGHI/PAR.
4. Dùng calculator/validator cho phép so số; không để LLM tính ngưỡng. Các atom
   có trạng thái TRUE/FALSE/UNKNOWN. Thiếu đầu vào không trở thành0 hoặc điều kiện tốt.
5. Với từng candidate, lưu tác động thuận/bất lợi, ràng buộc và lý do. Không
   chọn ítmưa nhất khi tráiPHI/quáđợtbón hoặc nóng/gió bấtlợi. Không đủ bằng chứng
   để chọngiờ thì vẫn trả hướng dẫn/chuẩn bị cónguồn và phươngán cóđiềukiện.
6. Diễn đạt kết quả đã kiểm: thời tiết gọn→nhận xét→việc nên làm→cây/mốc→nguồn.
   Có thể dùng LLM để viết tự nhiên, nhưng nó không được thêm quan hệ, số hoặc
   mứcchắcchắn ngoài kếtquả. Farmer không phải đọc JSON, tênnode hay trạng tháicode.

V1 mới dựng graph và kiểm identity/scope/trace. Các source term định tính chưa
có detector số nên cònUNKNOWN; **không đồng nghĩa source vôích hoặc cấm mọi việc**.
Advice thamkhảo cóđiềukiện vẫn được lưu. Không diễn đạtUNKNOWN như một kếtluận
“khôngđược làm” chỉ vì cơ sở dữ liệu chưa điền đủ.

## 7. Thứ tự triển khai và điều kiện qua bước

### Hợp đồng bổ sung: từ quan hệ đến kết luận, truy xuất có giới hạn

Đây là **thiết kế cho B/C**, chưa phải chức năng đã chạy của graph v1. Có đường
dẫn bằng chứng chưa đủ để quyết định. Cần một hồ sơ đánh giá cho từng phương án,
thay vì chuyển tất cả hàng xóm của node vào prompt.

**Một hồ sơ phương án** gồm công việc/vật tư/cây/giai đoạn, ngày hoặc khoảng
định làm, phiên bản nguồn, các phép đối chiếu và kết luận. Mỗi phép đối chiếu
lưu: điều kiện nguồn; vai trò (cấm, bắt buộc, ưu tiên, thông tin); Weather fact
hoặc dữ kiện canh tác; phép so và trạng thái; tác động có nguồn; source IDs.
Vai trò cấm/bắt buộc phải được nguồn và phạm vi hỗ trợ, không tự nâng một mức
khí tượng hoặc một lời lưu ý thành chống chỉ định. Một điều kiện có thể là
biểu thức nhiều biến, nhưng phải cùng thời điểm/khoảng tương thích. Không cộng
điểm nhiệt, ẩm, gió tùy ý rồi gọi tổng điểm là mức an toàn.

| Kết luận cho một phương án | Căn cứ để kết luận |
|---|---|
|Phù hợp theo các điều kiện đã kiểm|Đủ các bằng chứng bắt buộc của đúng công việc/vật tư; các điều kiện bắt buộc đạt; không có điều kiện cấm đang đúng hoặc mâu thuẫn chưa xử lý. Nêu phạm vi, không bảo đảm mọi rủi ro đều bằng không.|
|Không nên làm trong khoảng này|Có điều kiện tránh/cấm được nguồn phù hợp nêu và dữ kiện đủ chứng minh đang gặp điều kiện đó. Nêu lý do và tìm phương án khác.|
|Có thể cân nhắc nếu…|Có hướng dẫn hỗ trợ phương án có điều kiện; chưa xác minh một điều kiện cần. Phải nói đúng điều kiện còn thiếu, không gọi đây là phương án đã được xác nhận.|
|Chưa chọn được phương án cụ thể|Thiếu bằng chứng quyết định hoặc nguồn mâu thuẫn; vẫn trả thông tin/hướng dẫn có căn cứ, không đổi thiếu dữ liệu thành “không được làm”.|

Không dùng phủ định của một điều kiện cấm để suy ra được phép: “chưa thấy gió
vượt giới hạn” không chứng minh các điều kiện phun khác đã đạt. Ngược lại,
thiếu cơ chế giải thích bổ sung không tự chặn một hướng dẫn trực tiếp đã đủ căn
cứ. Nếu nguồn chỉ khuyên hạn chế một điều kiện, giữ đúng mức khuyến cáo đó.

**Truy xuất theo các ô bằng chứng cần cho công việc:**

1. Tách đúng việc và vật tư, xác định cây/gốc tuổi/giai đoạn cùng khoảng hỏi.
   Phun thuốc và phun phân lá không dùng chung một bộ điều kiện sản phẩm.
2. Lập các ô cần kiểm: điều kiện áp dụng; giới hạn thao tác; thời tiết liên
   quan; mốc canh tác/cách ly nếu liên quan; trước/sau làm. Các ô bắt buộc là
   hợp đồng của công việc được duyệt, không do topK hoặc LLM tự quyết định.
3. Hybrid retrieval tìm nguồn khởi đầu theo từng ô; lọc phạm vi, giữ riêng các
   quy trình. Graph chỉ mở rộng theo cạnh cần cho ô đó: điều kiện, ảnh hưởng,
   thao tác, ràng buộc và nguồn. Dự kiến giới hạn ban đầu 1–2 bước; đây là
   cấu hình cần đo độ đầy đủ/chi phí, không phải mức tối ưu đã chứng minh.
4. Khử trùng lặp, xếp hạng trong từng ô và lấy đoạn hỗ trợ ngắn nhất **đủ giữ
   điều kiện/phủ định/phạm vi**. Ràng buộc bắt buộc không bị loại chỉ vì điểm
   semantic thấp. Nếu ngân sách không chứa đủ, ghi ô chưa hoàn tất và chưa
   cấp kết luận phù hợp; không âm thầm cắt mất điều kiện.
5. Dừng khi các ô cần đã có bằng chứng hoặc đạt giới hạn tìm kiếm. Lưu ô thiếu,
   xung đột và nguồn bị loại cùng lý do. Không đi toàn đồ thị, không ghép các
   protocol khác nhau thành một quy trình tưởng tượng.
6. Calculator/validator tạo hồ sơ phương án và kết luận. LLM chỉ nhận kết luận,
   lý do quyết định, phần thông tin liên quan và trích đoạn nguồn đã chọn để
   diễn đạt; không nhận toàn đồ thị hay tự điền điều kiện còn trống.

**Kiểm trước khi triển khai:** với từng việc, đóng băng danh sách ô cần và nhãn
reviewer về quan hệ/bằng chứng; kiểm bỏ sót điều kiện bắt buộc, lấy sai vật tư/
giai đoạn, mâu thuẫn bị che, kết luận không đủ hỗ trợ và claim không có nguồn.
Đo thêm lượng context/token và độ trễ nhưng không đổi độ đầy đủ lấy câu ngắn.
Counterfactual phải kiểm một điều kiện cấm đúng thì không bị các điểm thuận lợi
bù mất; thiếu dữ liệu không thành đạt; đổi một biến không liên quan không đảo
kết luận vô cớ. Giữ development 19/5; diagnostic mở rộng tách version. Chỉ đo
được phần nào thì nhận phần đó, không lấy kiểm graph thay chấm lời cuối.

| Bước trong G6.5 | Hiện trạng | Gate |
|---|---|---|
|A. Schema/seed source relations + graph read-only|Đã triển khai vòng này|12path có nguồn trên cùng19/5; kiểm source/scope/hash/control và test phảnvídụ|
|B. Chuẩn số + quan hệ đa biến thật|Chưa hoàn tất|Mỗi ngưỡng đủ unit/statistic/height/period/cropstage và nguồn; không bịa để đủ7biến; cơ chế có edge nguồn riêng|
|C. So candidate và quan hệ công việc|Chưa hoàn tất|Tính lại tuổi/lịch/PHI/Weather; không chọn ngày chỉ vì ítmưa; xử lý JOINT/aftercare và mâu thuẫn|
|D. Đáp án cuối và tích hợp|Giữ bản hiện hành|Paired19/5 rubricv2 + ca diagnostic có version; nguồn đầyđủ/task hữuích; saupreview mới activation|

Đánh giáA là structural/data measurement, không được gọi là “câu trả lời tốt hơn”.
B thêm counterfactual đa biến có expectedscope/source, khác giờ/đơnvị và thiếu/QC/
stale; không coi author-designedfixture là goldnônghọc. C giữ cohort/clock/corpus
và có lýdo mỗi lựachọn. D chấm cả đápán về đúngviệc, Weatherreasoning, source,
context, focus, readability, safety; missing vẫnNV, không lấy testcounts thay điểm.
Weatherforecastskill đo riêng MAE/RMSE/Bias/events trên cohort phùhợp khi đổi model.

**Decision:** làm lớp dữ liệu có nguồn trước, không tiếp tục váprompt như giải
pháp chính. A xong trong phạmvi graphdevelopment; B/C/D còn dependency như bảng,
không nhận toànG6.5hoànthành hoặc hứachắc “tốt nhất” từ structuralreview.

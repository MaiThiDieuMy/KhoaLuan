# P5 — Giới hạn và nguy cơ sai lệch kết luận

## Cập nhật hậu P5 — phạm vi bằng chứng Open Data

Open Data không còn là `NOT_EVALUATED`: V14 đã được đối chiếu ERA5/ERA5T cho
đủ bảy target trên năm issue cuối tháng 10/2026, `n=2.430`/target và lead
6–186 giờ. Threat còn lại là **external validity**, không phải thiếu hoàn toàn
paired reference: các issue tương quan, chỉ một thời kỳ mưa, chưa có lead
192–360 giờ, chưa phủ chu kỳ mùa và chưa có station/farm observations.

Vì vậy có thể kết luận V14 giảm RMSE trong cohort đã quan sát và dùng nó cho
continuous forecast/context có giới hạn. Không thể suy ra độ ổn định quanh năm,
heavy-rain warning skill, lượng tưới hoặc lợi ích canh tác. MLOps prospective
giảm threat này bằng dữ liệu mới nhưng không làm tăng độ mạnh của kết luận hiện
tại trước khi các nhãn mới được chấm.

## 1. Construct validity — đang đo gì?

| Rủi ro | Hệ quả nếu diễn giải sai | Kiểm soát hiện có | Bằng chứng còn thiếu |
| --- | --- | --- | --- |
| ERA5 là reanalysis, không phải station/farm truth | Gọi RMSE là “độ chính xác tại ruộng”. | P1/P2 gọi ERA5 là reference, không là observation. | Station hoặc field sensor pair đã QC. |
| ET0 daily standard-pressure sensitivity | Gọi kết quả là ET0 farm, ETc hay lượng tưới. | P2 fixed P=101,3 kPa, giữ formula và source field. | Elevation/pressure, Kc/stage, soil water, effective rainfall, irrigation history. |
| Threshold mưa 0,1 kg m⁻²/6 h | Gọi meteorological event là damage/flood/crop decision threshold. | P1/P2 ghi non-crop weather signal. | Crop/stage/soil-specific risk labels. |
| CROP_GENERAL fact | Gọi reference range là stress threshold theo DAS. | Scope contract + P4 evidence gate. | AGE/STAGE evidence reviewed cho từng crop/system. |
| LLM response | Coi answer trôi chảy là factual/crop-safe. | Action/citation validation, fail closed. | Expert source-entailment/correctness labels. |

## 2. Internal validity

1. **Temporal leakage.** P1 dùng frozen 2023 chronological test artifact, không fit/tune; identity duplicate/lead range được kiểm tra. Tuy nhiên raw train/validation partitions đã bị loại khỏi workspace nên P5 không independently reconstruct toàn bộ training history.
2. **Product shift.** Train/evaluation historical là TIGGE `ecmf/cf`, runtime là Open Data IFS `od/oper/fc`. Metadata interface pass không chứng minh distribution/skill; đây là threat nghiêm trọng nhất đối với mọi claim vận hành.
3. **Accumulation semantics.** `tp`, `ssr`, `str` cần cùng preceding six-hour interval. P0/P1/P2 kiểm soát interval, nhưng một implementation khác hoặc ref data misalignment có thể làm metric sai.
4. **Multiple aggregation.** Aggregate RMSE che SSR lead failures; daily ET0 aggregation không cô lập được mọi six-hour mechanism. Report cần đồng thời bảng overall, lead và seasonal.
5. **Threshold selection.** `tp=0,1` là predeclared weather presence; không được hậu chọn để tạo CSI đẹp. Lettuce/water spinach ranges chỉ là published general references.
6. **RAG labels.** Expected fact IDs trong P3 là provisional programmatic; recall/precision/MRR không có human judgement. Ranking metrics không là faithfulness/utility.
7. **Provider nondeterminism.** Gemini latency/availability khác giữa calls; P3 có timeout, P4 only two completed calls. Không có cost/token recording và matched A/B/C output.

## 3. External validity

- 18 historical grid points của nghiên cứu không chứng minh location vi mô, canopy exposure hoặc farm management tại Bình Định/Gia Lai hiện tại.
- Một năm 2023 và five missing wider-manifest months không đại diện mọi climate regime; seasonal table không thay thế multi-year/operational validation.
- Ba crop evidence V2 chỉ có 14 published facts; rau muống bị giới hạn `upland`, không generalize sang hydroponic; stage không suy từ tuổi.
- Weather-only context không chứa varietal response, fertilizer regime, disease, root-zone moisture, drainage, irrigation hardware hay farmer objective.
- Browser visual UX chưa được thực hiện bằng browser surface; HTTP/build pass không chứng minh usability hoặc error presentation ngoài đời.

## 4. Reporting/selection bias

- Không chọn chỉ RMSE khi event CSI/ETS xấu: P5 giữ POD/FAR/CSI/ETS và false-alarm count.
- Không chọn một CROP_GENERAL answer thành success story: P5 ghi 0 actions, no-citation weather-only response, topic-blocked cases và absence of baseline.
- Không dùng test pass để thay expert evidence; tests chỉ chứng minh regression behavior.
- P5 không tính lại/điều chỉnh số để trùng report; bảng chỉ chép CSV source với provenance.

## 5. Điều kiện thu hẹp threat trước claim mạnh hơn

1. Lưu Open Data raw/MOS forecast và khi valid time qua, ghép ERA5/station cùng grid/time/interval; freeze split và score by lead/season/target.
2. Thu thập station/field, pressure/elevation, crop stage, soil-water, rain gauge, irrigation and outcome data; xác định trước endpoint/crop decision metrics.
3. Có agronomist review P3 question labels, source entailment, permitted/prohibited claims và adverse cases.
4. Chạy A/B/C cùng exact prompt/model/decode/frozen weather snapshot; lưu redacted outputs, latency, failure code, token/cost; blind human scoring.
5. Chạy browser QA checklist trên profile/browser chuyên dụng và ghi screenshot/error states.

Cho đến khi các điều kiện này có dữ liệu, status phù hợp là **research/local-demo, PARTIAL**, không phải decision-grade farm advisory.

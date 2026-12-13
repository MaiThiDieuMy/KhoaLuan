# Báo cáo nghiệm thu chức năng nông nghiệp và tích hợp Agro-Weather

**Cập nhật 16/11/2026 · Trạng thái: USER_REFERENCE_ADVISORY_VERIFIED · NOT_EXPERT_VALIDATED · CURATED_NOT_ACTIVATED.**

Báo cáo này tổng hợp trạng thái hiện tại, thay cho cách nối tiếp nhiều biên bản cũ. Mỗi lượt bên dưới ghi riêng phạm vi, kết quả thực thi và artifact; các số liệu lịch sử không được coi là kiểm thử mới. Xem [báo cáo tổng quan dự án](../BAO_CAO_TONG_QUAN_DU_AN_2026-11-14.md) để đọc cả nhánh Weather, các kết quả nghiên cứu và sơ đồ toàn hệ thống.

## Chất lượng lời đáp và đúng bối cảnh — 16/11/2026

**Đã sửa trực tiếp luồng reference hiện có.** Không nhập thêm tri thức, không đổi Weather API/model/pipeline, không thêm form hay mode. Kiểm kỹ thuật dưới đây không phải nghiệm thu nông học hoặc xác nhận quyền nguồn.

### Nguyên nhân và thay đổi

Trước đây, bộ dựng giải thích nhận nhiều fact đúng cây nhưng chưa chọn đủ chặt theo câu hỏi: câu tưới có thể kèm mốc đem cấy và khoảng nhiệt độ sinh trưởng chung. Gemini chỉ sắp các claim, nên không thực sự viết đoạn kết nối Weather với chăm sóc; renderer tiếp tục in nhiều đoạn và bước thực hiện lặp kết luận. Ngoài ra, ngày lịch dạng `17/11/2026` có thể bị khung biểu đồ đang xem ghi đè.

Đọc nguyên văn citation trong vòng kiểm cuối còn phát hiện câu hỏi che mưa đang chọn nguồn **tiêu nước khi ngập úng**, nhưng tóm tắt chung lại nói về lớp che. Đã buộc care card khớp chính evidence đang trích, phân biệt DRAINAGE với RAIN_PROTECTION và thêm hồi quy. Khi chỉ có nguồn thoát nước, câu trả lời nêu rõ chưa có căn cứ chọn cách che, chỉ bàn thoát nước dưới điều kiện quan sát thấy đọng nước; không gọi forecast mưa là ruộng đã úng.

Luồng hiện tại:

```mermaid
flowchart TD
  Q["Câu hỏi + hồ sơ + lượt trước thuộc người dùng"] --> T["Chuẩn hóa ngày/giờ và ý định chính"]
  T --> E["Chọn evidence/action đúng ý định<br/>cây, tuổi/mốc, phương pháp, stage, điều kiện và nguồn"]
  W["MOS + hourly đúng cửa sổ<br/>giữ interval, missing và nguồn"] --> D["Decision Engine: quyết định và advice plan"]
  E --> D
  D --> P["Plan: kết luận, lý do, Weather cần dùng<br/>điều kiện, citation và giới hạn"]
  P --> G["Gemini viết một đoạn tổng hợp từ plan"]
  G --> V{"Hậu kiểm quyết định, số liệu<br/>citation, phạm vi, suy diễn và độ dài"}
  V -->|"Đạt"| F["Kết luận + một đoạn lý do<br/>lưu ý mới + nguồn cuối"]
  V -->|"Sai hoặc provider lỗi"| B["Đoạn tổng hợp dự phòng từ engine"]
  B --> F
  F --> S["Snapshot/message/trace → Chat, lịch sử, PDF"]
```

Reference truy xuất SQL và kiểm snapshot MinIO; published tiếp tục có semantic retrieval E5 → Qdrant, top-k 6. Sơ đồ hai nhánh, chunk/excerpt, embedding, vector database và Weather model nằm tại [tổng quan hệ thống](../BAO_CAO_TONG_QUAN_DU_AN_2026-11-14.md#2-kiến-trúc-tổng-thể-hệ-thống). Không dùng điểm vector làm quyết định chăm sóc.

| File / hàm | Trách nhiệm sửa trong lượt này |
|---|---|
| `agronomy/planning.py::_question_intents` | Nhận ý định giai đoạn; giữ lịch theo forecast và điều kiện |
| `agronomy/explanation.py::question_intent`, `explanation_records` | Chọn ý định chính: tưới, nhiệt độ, mưa, gió, phân, sâu bệnh, giai đoạn, thu hoạch, chăm sóc; có nhánh che nắng/tái sinh. Loại fact ngoài ý định, sai mốc/phương pháp và care card không đủ cổng |
| `agronomy/decision.py::evaluate` | Tạo `advice_plan` trước khi gọi Gemini; không chuyển quyền quyết định cho LLM |
| `agronomy/explanation.py::build_explanation` | Kết nối nguyên tắc chăm sóc có nguồn với forecast và lý do chọn giờ; một đoạn, không tự gọi cây non. Che nắng dùng min/max cửa sổ, không coi hai mốc đầu/cuối là khoảng nhiệt cả ngày |
| `llm/gemini.py::express_advice` | Nhận câu hỏi và plan đã chọn, trả kết luận cố định/đoạn lý do/citation IDs; không nhận raw corpus để tự chọn fact |
| `agronomy/explanation.py::validate_synthesis`, `explanation_sections` | Chặn đổi quyết định, thêm số/nguồn/stage/liều/lợi ích không có căn cứ, tăng chắc chắn, lặp lưu ý; sai thì dùng đoạn engine. Chỉ giữ citation thực dùng |
| `chat/context.py::resolve_followup`, `chat/service.py::_local_understanding`, `_apply_dashboard_window`, `_respond_structured`, `_trace` | Ưu tiên ngày/giờ trong câu hỏi, giữ chủ đề của câu tiếp, đọc lại forecast đúng cửa sổ, lưu plan/biểu đạt/trạng thái và response cuối |
| `agronomy/presentation.py::render_sections`; frontend `advisory-answer.tsx`, `types/index.ts` | Lời đáp gọn, không lặp cây/tuổi ở header, không có “Cách thực hiện” chỉ nhắc lại kết luận; nguồn đầy đủ ở cuối |

Các đường backend trong bảng nằm dưới `backend/app/services/`, frontend nằm dưới `frontend/src/`. Trạng thái published/review, lịch sử nguồn và quyền PDF được giữ theo cổng hiện có.

### Cùng câu hỏi, cùng forecast: trước và sau

**“Cải xanh 15 ngày sau gieo, sáng 17/11/2026 có nên tưới không?”** Replay khóa cùng hourly đã lưu, vị trí và khung 06:00–12:00. So sánh này đo nội dung giải thích, không thay forecast để đạt kết luận tốt hơn. Lỗi parser ngày được kiểm riêng bằng test tích hợp và trình duyệt.

| Chỉ số có định nghĩa cụ thể | Trước | Sau — đoạn engine dự phòng |
|---|---:|---:|
| Từ tách bằng khoảng trắng, gồm kết luận/lý do/bước/lưu ý, không tính nguồn | 346 | 121 |
| Đoạn lý do | 6 | 1 |
| Bước cuối tách riêng | 2 | 0 |
| Fact ngoài ý định: mốc đem cấy, khoảng nhiệt sinh trưởng chung | 2 | 0 |
| Nhóm số liệu Weather được đọc trong thân bài | 7 | 4 |
| Citation trong lời đáp | 3 | 1, nguyên tắc chăm sóc nước |
| Quyết định engine | IRRIGATION_FAVORED | IRRIGATION_FAVORED |

Bảy nhóm số liệu cũ là mưa, xác suất, nhiệt độ, RH, gió, bức xạ và ET0. Bản tưới gọn giữ mưa/xác suất/nhiệt độ/RH; xu hướng bức xạ chỉ dùng định tính khi giải thích đầu/cuối buổi. Không suy ETc, nhu cầu nước thực tế hoặc lượng tưới. Mốc đem cấy bị loại vì ngoài ý định và chưa xác nhận phương pháp; khoảng nhiệt chung bị loại vì không cần để lập lịch tưới. Không xóa các fact khỏi DB.

Kết luận mới: **“Với cải xanh 15 ngày sau gieo, nên ưu tiên bố trí tưới vào đầu khung 06:00–12:00 ngày 17/11/2026.”** Đoạn sau nối nguyên tắc duy trì ẩm có nguồn với mưa 0 mm/xác suất cao nhất 20%, nhiệt độ 23,1 → 30,5 °C, RH 98 → 63% và lý do ưu tiên đầu buổi. Một lưu ý riêng yêu cầu điều chỉnh nếu bản tin đổi; không lặp thao tác tưới.

Đọc [toàn văn trước/sau](../../.runtime/response_quality/before_after.html), [chín lời đáp thật](../../.runtime/response_quality/answers.html), [phiếu tải từ câu trả lời đã lưu](../../.runtime/response_quality/irrigation.pdf). Độ dễ đọc được mô tả bằng số đoạn, độ dài, lặp và fact ngoài ý định; chưa có điểm người chấm nên không tạo điểm readability hoặc “citation precision nông học” giả.

### Kiểm chứng bản thực thi

- **757 passed, 2 skipped** trên bản cuối; frontend `tsc -b`/Vite build và Docker backend/frontend build đạt. Hồi quy có ngày lịch ưu tiên hơn dashboard, taxonomy ý định, lọc fact, stage thiếu bằng chứng, số liệu/citation/quyết định cố định và nguồn thoát nước không biến thành hướng dẫn che.
- **Chín lượt Chrome thật cùng một hội thoại**, không mock network: tưới sáng, hỏi tiếp buổi chiều, phân, che nắng, che mưa, gió/vòm, sâu bệnh, thu hoạch và giai đoạn. Cây/tuổi/vị trí được giữ qua câu tiếp; đổi giờ đọc lại Weather đúng cửa sổ. Lượt sáng đúng 06:00–12:00 ngày 17/11; lượt chiều đúng 12:00–18:00. Desktop 1440, tablet 768, mobile 390, reduced motion và tải lại hội thoại đạt; không lỗi JS hoặc tràn ngang.
- **9/9 provider trả biểu đạt**, trace ghi `gemini-3.1-flash-lite` và model dự phòng `gemini-3.5-flash-lite`. **7/9 đoạn được nhận; hai đoạn che nắng/giai đoạn bị cổng stage từ chối và dùng đoạn engine**. Không gọi cả chín lời đáp là do Gemini viết. Hai lời đáp tưới thật dài **139/133 từ**, không thêm fact ngoài ý định hoặc bước cuối trùng kết luận.
- **9/9 response snapshot và message khớp nguyên kết quả API; 6/6 citation khớp fact → evidence → version → source, locator, URL và hash snapshot**. Đã đọc nguyên văn và payload của từng citation để sửa lỗi che mưa/thoát nước nói trên. Đây là kiểm độ chính xác liên kết và sự phù hợp nội dung ở phạm vi phần mềm; không thay việc chuyên gia chấm độ đúng nông học. Câu gió, thu hoạch và giai đoạn thiếu nguồn khớp giữ thiếu, không dựng nguồn hoặc thao tác mới.
- **Phiếu tưới một trang**, trích text khớp tất cả sections trong snapshot, một URL nguồn đúng, font tiếng Việt và bounding box đạt; đã render PNG và đọc lại. Xuất phiếu không gọi lại Gemini/Weather. Thân lời khuyên không in tên cơ quan/tỉnh nguồn, JSON điều kiện hoặc trạng thái máy; nguồn đầy đủ nằm cuối phiếu/thẻ.
- **Chín bảng được bảo vệ giữ nguyên cả số hàng và fingerprint**: tám bảng tri thức cùng 166.330 hàng `forecast_values`. Không thêm source/evidence/fact/practice, không đổi review/release hoặc vector index. Curated chưa active, chưa có xác nhận nông học địa phương.

Kết quả chạy, trạng thái Gemini và kiểm citation/snapshot được lưu tại `.runtime/response_quality/{regression.log,browser_result.json,audit.json,pdf_qa.json,comparison.json}`. Các artifact local bị Git bỏ qua. Báo cáo lượt hourly bên dưới là lịch sử của bản trước khi đổi cách tổng hợp lời đáp.

## Sửa suy luận Chat và trình bày hourly — nghiệm thu 16/11/2026

**Đã triển khai localhost và kiểm trên bản cuối.** Luồng hiện có được sửa trực tiếp; không thêm form, mode, provider Weather, migration, nguồn nông học hoặc model dự báo. Kết quả dưới đây thuộc lượt kiểm mới trong `.runtime/hourly_reasoning/`; số liệu của các mục sau là lịch sử.

### 1. Nguyên nhân, file và cách sửa

| Lỗi | Nguyên nhân thực tế | Sửa tại |
|---|---|---|
| `00:00–00:00` mất nghĩa | `build_explanation()` dùng `_time()` chỉ lấy `%H:%M` cho cả hai đầu. Cửa sổ nội bộ vốn là `[00:00 ngày đầu, 00:00 ngày kế tiếp)`, nhưng bị bỏ ngày khi viết lời đáp | `agronomy/explanation.py::window_label()` giữ ngày và timezone `Asia/Ho_Chi_Minh`; cả ngày ghi `ngày 16/11/2026`, qua đêm ghi đủ hai ngày |
| “7–12 giờ” thành buổi sáng mặc định | Parser cũ đòi `7h`, `07:00` hoặc `7 giờ` ở vế đầu | `chat/service.py::_local_understanding()` nhận khoảng giờ rút gọn, ngày `DD/MM`, hai ngày rõ và khoảng qua nửa đêm; giữ UTC serialization có timezone |
| Hỏi nhiệt độ lại trả tưới | `_question_intents()` bỏ dấu “tuổi” thành “tuoi”, khớp nhầm “tưới” | `agronomy/planning.py` tách tuổi khỏi watering, thêm intent nhiệt độ; câu hỏi nhiệt độ không kéo theo bước tưới hoặc lưu ý mưa ngoài ý định |
| Chăm sóc chung kéo theo bão | Conditional care được lấy mục đầu dù không phù hợp câu hỏi | `explanation_records()` chọn nguồn mật độ/chăm sóc liên quan; không lấy hướng dẫn bão cho chăm sóc chung. `explanation_sections()` chỉ giữ nguồn được trích và đánh số lại đồng bộ |
| Biểu đồ chỉ có cột mưa | `TechnicalCharts` đã có biểu đồ mưa; thiếu đường xác suất, vùng câu hỏi và ô giờ thiếu | Tái sử dụng biểu đồ trong `weather-intelligence-dashboard.tsx`; `weather-dashboard.ts::hourlyRainSeries()` tạo trục interval, giữ `null`, dùng hai trục mm/% và highlight |

`formatDashboardDay()` dựng ngày lịch với offset `+07:00`, không dựa vào cách parse UTC của chuỗi date-only. Phần human label của Chat ưu tiên cửa sổ phân tích đã lưu. Mốc kết thúc 12:00 có thể dùng làm **mẫu nhiệt độ tức thời tại biên**, nhưng không tạo thêm interval mưa 12–13.

### 2. Hourly đã đi qua những module nào?

```mermaid
flowchart TD
  OM[Open-Meteo hourly hiện có] --> N[normalizer.normalize_hourly]
  N --> H[HourlyWeatherService / ChatService._timed_hourly_weather]
  H --> E[AgronomicDecisionEngine.evaluate]
  SQL[PostgreSQL Agro-RAG / cổng nguồn] --> E
  MOS[PostgreSQL ECMWF MOS / khoảng nguồn gốc] --> E
  E --> P[weather_observations / plan_weather_care / plan_irrigation]
  P --> X[build_explanation / hourly_intervals / comparison]
  H --> X
  X --> G[Gemini nhận claims và hourly_observations / trả thứ tự ID]
  X --> V[Kiểm claim ID / nguồn / sections]
  G --> V
  V --> R[ChatResponse.advisory_analysis / lời đáp / nguồn]
  R --> UI[Chat và TechnicalCharts hiện có]
  R --> S[AdviceTrace response_snapshot / lịch sử / PDF]
```

Mảng `HourlyWeatherPoint[]` đã đi vào engine trước đợt này; không phải chỉ có daily summary. Engine chuyển từng mẫu thành `ForecastObservation`: nhiệt độ/RH/gió là tức thời, mưa/ET0 là tổng khoảng, bức xạ là trung bình khoảng. Đợt này bổ sung projection **từng interval của đúng câu hỏi** vào `hourly_observations` gửi Gemini và `ChatResponse.advisory_analysis.hourly_intervals` để kiểm tra được từ đầu tới cuối.

Mỗi dòng có `start_time`, `end_time`, `local_date`, `instant_at`, temperature, RH, mưa, xác suất, gió, bức xạ, ET0, source, `missing_fields`, quality, provider status và fetched time. Thiếu giờ được giữ thành dòng `null`; không lặp daily thành hourly, chia mưa MOS 6 giờ hoặc gán Tmax ngày cho một giờ. MOS tiếp tục dùng đúng độ phân giải của nguồn.

### 3. Năm interval thật 07–12 ngày 17/11/2026

Ca B: cải xanh 15 DAS, Phường Quy Nhơn Bắc/Diêu Trì/Gia Lai, 13.795775°N / 109.171601°E. Đây là **snapshot forecast của lượt kiểm cuối ngày 16/11**, không trộn số liệu từ các lượt forecast trước.

| Khoảng địa phương | T đầu khoảng °C | RH đầu khoảng % | Mưa mm | Xác suất % | Gió đầu khoảng m/s | Bức xạ trung bình W/m² | ET0 mm |
|---|---:|---:|---:|---:|---:|---:|---:|
| 07:00–08:00 | 24,8 | 91 | 0 | 5 | 1,68 | 314 | 0,21 |
| 08:00–09:00 | 26,8 | 82 | 0 | 14 | 1,63 | 508 | 0,36 |
| 09:00–10:00 | 28,5 | 73 | 0 | 20 | 1,54 | 606 | 0,45 |
| 10:00–11:00 | 29,5 | 67 | 0 | 18 | 1,74 | 740 | 0,55 |
| 11:00–12:00 | 30,3 | 64 | 0 | 13 | 2,29 | 814 | 0,60 |

Tổng mưa năm khoảng **0 mm**, xác suất cao nhất **20%**, ET0 **2,17 mm**. Mẫu tức thời tại biên 12:00 là **30,5°C / RH 63%**; đây không phải interval thứ sáu. Nhiệt độ/RH/gió của bảng là mẫu ở đầu khoảng; mưa/bức xạ/ET0 thuộc đúng khoảng 1 giờ. Không chuyển ET0 thành lượng tưới hoặc tạo Kc/ETc.

Biểu đồ thực tế: cột mưa dùng trục trái mm, đường xác suất dùng trục phải 0–100%; tooltip có khoảng giờ, mm, %, nguồn Open-Meteo hourly. Nền xanh và `data-highlight-count=5` khớp ca B; bảng truy cập được có đúng năm dòng. Các cột mưa ca B có giá trị 0 thật. Nút **Xem mưa khung giờ trợ lý** chỉ đổi phần biểu đồ mưa khi người dùng bấm, không tự đổi ngày/giờ dashboard. Ảnh: `.runtime/hourly_reasoning/rain-B-desktop.png`.

### 4. Tri thức, stage và phép so sánh

| Nội dung được dùng | Nguồn/locator | Evidence trong PostgreSQL |
|---|---|---|
| Mốc cây con cải xanh 15–17 DAS đem trồng | Khuyến nông Quảng Nam, đăng lại tại Đà Nẵng; mục **Trồng cây** | `c3c9283d-b4f8-47d2-970e-67520a8b427c` |
| Rau cải nói chung sinh trưởng thuận lợi 18–22°C | QĐ 2699 Hưng Yên, QTSX25 I.1, trang in 201/PDF 210 | `28a06ec9-f4db-4cbf-8a93-07db855049bf` |
| Nguyên tắc tưới đủ ẩm trong quy trình cải xanh | Khuyến nông Hà Nội, mục **6. Tưới nước và chăm sóc** | `821da6cc-f5c1-45db-9e9f-12b075f2d9d6` |
| Tỉa khi mật độ quá dày | Khuyến nông Quảng Nam/Đà Nẵng, **g. Chăm sóc — Tỉa cây** | `ef12d10b-5121-41ad-980c-6c43062b34dd` |
| Che cho rau gieo trực tiếp trong phạm vi số lá nguồn nêu | Tài liệu vòm che thấp, Trường ĐH Lâm nghiệp, trang in 31/PDF 32, mục 2.2.2.1 | `1bbc55a2-a37e-480b-80a1-134a48b397b7` |

Các link gốc, cơ quan và locator hiển thị ngay dưới câu trả lời; có thể mở tài liệu gốc. Không tải lại hoặc phân phối PDF nguồn. Evidence được đối chiếu qua fact → evidence → version → source → locator/hash, không tự duyệt pending hoặc mở nguồn REJECTED.

Cải xanh 15 DAS hiện **chưa có ranh giới stage sinh học phù hợp để khẳng định**. Lời đáp dùng mốc quản lý 15–17 ngày **nếu ươm rồi cấy**, không biến nó thành stage, giai đoạn Kc hoặc mốc thu hoạch. Khi resolver có bằng chứng phù hợp, bộ diễn đạt đọc stage estimate có nguồn; không tự nội suy tuổi hoặc số lá.

`advisory_analysis` ghi crop, age/basis, estimated stage, relevant requirements, weather window, hourly intervals, actual metrics, comparisons, risk assessment, actions, evidence và confidence. Phép so sánh nhiệt ở ca D là **descriptive range comparison**: các mẫu nhiệt độ cao hơn 18–22°C; nguồn chỉ crop-general, statistic/window sinh lý chưa đủ nên `risk_inferred=false`, `stage_specific=false`. Không suy stress nhiệt hay bắt buộc tưới từ chênh lệch này.

Lịch tưới vẫn do `plan_irrigation()` chọn theo lượng/xác suất mưa đúng cửa sổ và chất lượng/coverage. Với ca B, năm khoảng đủ dữ liệu và ít mưa cho phép ưu tiên bố trí tưới; T/RH/gió/bức xạ/ET0 và hướng dẫn giữ ẩm giải thích lựa chọn đầu buổi. Thiếu mưa thiết yếu vẫn chặn lịch có hướng. Đây là kế hoạch theo forecast, chưa xác nhận thiếu/đủ nước thực tế.

### 5. Trước/sau và chuỗi hỏi thật

Trước sửa, cách định dạng giờ thuần tạo câu “Từ 00:00 đến 00:00…”; chuỗi “7–12 giờ” có thể rơi về buổi sáng mặc định. Kiểm Chrome còn phát hiện câu D bị hiểu nhầm “tuổi” thành “tưới”. Các ví dụ trước này mô tả lỗi đã truy từ code/lượt QA, không phải phép replay cùng forecast để chấm điểm nông học.

Sau sửa, ca B mở đầu:

> Với cây cải xanh 15 ngày sau gieo, có thể ưu tiên bố trí tưới vào đầu 07:00–12:00 ngày 17/11/2026: mưa dự báo ít, nhiệt độ và bức xạ tăng về cuối buổi.

Phần sau nêu mốc cây con có điều kiện, hướng dẫn giữ ẩm, T 24,8→30,5°C/RH 91→63%, bức xạ 314→814 W/m², mưa 0 mm/20% và ba nguồn hỗ trợ. Câu D trả trực tiếp nhiệt độ **cao hơn khoảng tham khảo chung** và không kèm bước tưới. Chăm sóc chung không kèm ứng viên bão; hỏi che mưa không liệt kê bức xạ/ET0 ngoài trọng tâm.

| Ca | Lượt kiểm và kết quả |
|---|---|
| A | “Hôm nay cần chăm sóc thế nào?” → ngày 16/11/2026, 24 slot, kiểm mật độ theo nguồn; các giờ forecast thiếu giữ thiếu |
| B | “Sáng mai 7–12 giờ có nên tưới không?” → đúng 5 interval, kết luận/lý do/citation và biểu đồ hoạt động |
| C | “Vậy chiều mai thì sao?” → 12–18 ngày 17/11; giữ cải xanh 15 DAS/vị trí/conversation ID |
| D | “Hôm nay nhiệt độ có phù hợp với cải xanh 15 ngày tuổi không?” → so sánh cụ thể, không nhận “tuổi” thành tưới |
| E | “Ngày mai có cần che mưa không?” → diễn biến mưa theo giờ và hướng dẫn che có điều kiện phương pháp/số lá; không tự thiết kế che mới |
| F | Ca A thật có thiếu giờ đầu ngày; hồi quy bỏ riêng interval 09–10 → `null`, tổng không đủ coverage và không chuyển thành mưa 0 |
| G | 23:00 ngày 17/11 đến 02:00 ngày 18/11 → đúng 3 interval, ghi rõ hai ngày; hồi quy còn kiểm 23h hôm nay đến 2h sáng mai |
| H | Ca D dùng nguồn crop-general → không tự gán threshold theo stage/giống hoặc kết luận stress |
| I | Đổi sang xà lách và vị trí 14°N/109°E bằng modal hiện có → lượt sau dùng context mới; lượt cũ không đổi |
| J | Cả bảy request/response không thêm input đất, bảng hỏi đất hoặc lịch sử tưới; không tạo Kc/ETc |

Năm ca A–E được gửi liên tiếp qua Chrome trong **cùng một Chat**, sau đó I và G vẫn cùng hội thoại. Chuyển Weather → Chat giữ đủ bảy lượt. Thành công không mock network. F có kiểm kỹ thuật riêng, không gọi dữ liệu giả là forecast thật.

### 6. Kết quả kiểm chứng và giới hạn

- **742 passed, 2 skipped** trên bản cuối; frontend typecheck/build và Docker backend/frontend build đạt. Không tăng điểm agronomy/human score từ các test kỹ thuật.
- Chrome thật ở 1440/1024/768/390, cả normal/reduced motion: không lỗi JS hoặc tràn ngang. Đã xem ảnh desktop/mobile, highlight, tooltip và bảng hourly. Các giá trị thiếu không được animate/interpolate thành dữ liệu mới.
- **7/7 response snapshot khớp DB**, **92/92 interval** giữ đúng lượng mưa từ mảng hourly hoặc `null` khi thiếu; **16 citation** đối chiếu chain/locator/hash; **7/7 có response Gemini**. Gemini chỉ sắp claim ID trong các nhóm được phép; server giữ quyết định, dữ liệu và nguồn.
- Phiếu ca B hai trang: text khớp toàn bộ sections của response đã lưu, ba link nguồn, font và bounding box đạt; đã render đọc kiểm tra. Lịch sử/PDF không gọi lại Weather hoặc Gemini.
- Tám bảng tri thức và toàn bộ **166.330 hàng Weather** có fingerprint toàn dòng bằng baseline trước công việc. Vẫn 47 nguồn, 51 version, 256 evidence, 309 facts; không thêm/sửa phê duyệt. Weather model/pipeline và release hiện hành giữ nguyên.

Artifact local/Git bỏ qua: `.runtime/hourly_reasoning/{browser_result,audit,pdf_qa}.json`, `answers.html`, `case-B.pdf`, ảnh responsive, `regression_final_verified.log`, `typecheck.log`, log Docker. Toàn văn bảy câu trả lời tại [answers.html](../../.runtime/hourly_reasoning/answers.html). Chưa có thẩm định chuyên gia riêng Gia Lai hoặc outcome ngoài ruộng; không công bố curated mới.

## Phân tích thời tiết theo giờ và kiến thức cây — lượt trước 16/11/2026

Đã sửa lời tư vấn trên runtime localhost để liên hệ diễn biến Weather với kiến thức cây có nguồn. Cách hỏi “ngày mai có nên tưới nước sáng không” trước đây bị nhận thành cả ngày; nay nhận 06:00–12:00. Khoảng được nêu rõ như 07:00–12:00 được ưu tiên. Câu tiếp “chiều mai thì sao?” giữ cây/tuổi/vị trí và đổi đúng cửa sổ trong cùng hội thoại.

### Kết quả thật cho ca người dùng báo lỗi

Cải xanh 15 DAS, tọa độ 13.795775/109.171601, Phường Quy Nhơn Bắc, Diêu Trì, Gia Lai; dự báo ngày 17/11/2026 tại thời điểm chạy kiểm tra:

| Nội dung | Trước sửa | Sau sửa |
|---|---|---|
| Cửa sổ | Cả ngày, dù hỏi sáng | 06:00–12:00; ca nêu giờ rõ dùng 07:00–12:00 |
| Mưa | 0,9 mm cả ngày, trả “chưa đủ căn cứ” | 0 mm buổi sáng; xác suất cao nhất 45% |
| Không khí | Khoảng nhiệt độ chung | 24,1°C lúc 06:00 → 29,9°C lúc 12:00; RH 99% → 71%; các mốc nhiệt độ dao động 24,1–30°C |
| Bức xạ/ET0 | Không giải thích | 96 W/m² ở 06:00–07:00 → 750 W/m² ở 11:00–12:00; ET0 cửa sổ 2,14 mm |
| Kiến thức cây | Không citation nông học | Ba nguồn về nhiệt độ sinh trưởng chung, giữ ẩm và mốc ươm/cấy |
| Lời đáp | Mẫu theo dõi forecast | Có thể bố trí tưới đầu buổi, giải thích bằng diễn biến nhiệt độ/bức xạ/giờ mưa và hướng dẫn chăm sóc |

Số liệu trên là đầu ra forecast đã lưu, không phải đo tại ruộng. ET0 không bị chuyển thành lượng tưới. Nguồn Hưng Yên QTSX25 I.1, trang in 201/PDF 210 nêu 18–22°C cho rau cải nói chung; câu trả lời giữ đúng phạm vi, không biến khoảng này thành nhiệt độ phải duy trì bằng tưới. Hà Nội mục 6 nêu “Tưới nước đủ ẩm từ sau khi trồng đến khi thu hoạch.” Đà Nẵng/Quảng Nam mục Trồng cây nêu mốc 15–17 DAS cho cải xanh ươm rồi cấy; lời đáp nêu điều kiện đó, không gán thành stage sinh học của gieo trực tiếp. Ca API có `planting_method=direct_sowing` loại mốc ươm/cấy này.

### Thay đổi xử lý và bằng chứng

`explanation.py` chọn phát biểu gốc đã qua cổng nguồn/hash/excerpt/locator, tách kiến thức giải thích khỏi thực hành được phép thực hiện. Engine giữ lại citation nền dù không có practice đủ điều kiện. Dữ liệu nhiệt độ/RH là mốc tức thời, gồm mốc cuối cửa sổ để mô tả xu hướng; mưa/bức xạ/ET0 dùng đúng khoảng tích lũy, không cộng thêm khoảng ngoài cửa sổ. Thiếu mưa thiết yếu vẫn chặn đề xuất lịch có hướng.

Gemini sắp thứ tự các claim bằng ID; server chỉ chấp nhận đủ ID, không trùng/không thêm. Provider lỗi hoặc ID sai dùng thứ tự mặc định. Không dùng văn bản tự sinh để đặt threshold, giai đoạn, citation hoặc lượng tưới. Final trace tái tạo cùng phân tích trước khi lưu response snapshot; Chat, lịch sử và phiếu đọc cùng kết quả. Giao diện dùng đoạn văn phân tích và nhãn tham khảo ngắn một lần.

- Năm ca API thật: đúng câu hỏi lỗi, giờ rõ 07:00–12:00, tiếp nối chiều mai, gieo trực tiếp và xà lách; thêm hai lượt gửi thật qua Chrome. **7/7 snapshot khớp DB**, **22 citation** đối chiếu fact/evidence/source/version/locator và hash snapshot; **7/7 có response Gemini**. Không mock network cho các lượt thành công.
- Chrome 1440/768/390 ở normal/reduced motion: không lỗi JavaScript/tràn ngang; đổi route Weather → Chat giữ hai lượt; tải phiếu từ lượt đã lưu. Hai PDF trích text khớp toàn bộ sections, mỗi phiếu giữ ba URL nguồn; đã render đọc kiểm tra.
- Tám bảng tri thức và 166.330 hàng Weather có fingerprint toàn dòng bằng baseline trước thay đổi; không nhập/duyệt nguồn mới, không thay model, pipeline hoặc giá trị Weather. Curated tiếp tục chưa active; chưa có thẩm định chuyên gia hoặc outcome ngoài ruộng.
- Hồi quy bản cuối: **733 passed, 2 skipped**; frontend typecheck/build và Docker backend/frontend build đạt. Kiểm thử mới bao gồm final snapshot không mất phân tích sau `_trace`, ID Gemini sai/thiếu/trùng bị loại, scope nhiệt độ/mốc tuổi và thiếu mưa thiết yếu không đề xuất giờ tưới.

Bằng chứng local, Git bỏ qua: `.runtime/advisory_explanation/{before,after,live_cases,browser_result,audit,pdf_qa}.json`, `after.pdf`, `browser.pdf`, ảnh responsive/render PDF và log hồi quy/build. File mới có trách nhiệm chính: `backend/app/services/agronomy/explanation.py`; kiểm thử tại `tests/test_advisory_explanation.py`. Các kết quả các mục dưới thuộc lượt trước.

## Chat đơn giản và hội thoại nhiều lượt — 16/11/2026

**USER_CHAT_MULTITURN_VERIFIED · NOT_EXPERT_VALIDATED.** Đã sửa trực tiếp các route `/weather` và `/chat`, build và triển khai backend/frontend localhost. Không thêm dependency, form canh tác mới, migration, crawler hoặc research agent; giữ các biểu đồ và pipeline Weather.

### Giao diện và nguồn state

Composer chỉ còn câu hỏi và nút **Gửi**. Đã bỏ dropdown mốc tuổi, date picker gieo/trồng/cắt, phương pháp trồng và hai radio mode. Hai trường Chọn rau/Tuổi cây của hồ sơ dùng cùng state; tuổi hồ sơ là DAS. Khi câu hỏi nêu rõ sau cấy hoặc sau cắt, backend dùng đúng DAT/DAC và số ngày được nêu, không chuyển đổi bằng suy đoán.

| State | Nguồn chuẩn và cách sử dụng |
|---|---|
| selectedCrop, cropAgeDays | `FarmProvider`; hồ sơ trên Weather và Chat đọc/ghi cùng giá trị |
| selectedLocation | `FarmProvider`, khởi tạo từ profile tài khoản; modal giữ bản nháp riêng, chỉ cập nhật vị trí chung sau khi lưu |
| selectedWeatherDay/Hour | `FarmProvider`; không sửa tuổi, cây hoặc tin nhắn khi chọn biểu đồ |
| conversationId, conversationMessages, draft, pending/error | `FarmProvider` bên ngoài route transition; `/weather` và `/chat` dùng chung, lượt cũ giữ snapshot riêng |
| Ngữ cảnh từng lượt | Request chụp profile; server kiểm chủ hội thoại, lưu raw question, resolved question, input profile, thời gian và exact response snapshot |

Không còn việc xóa kết quả khi context key đổi. `AgriculturalChat` render toàn bộ lượt hỏi–đáp; composer nằm ngoài vùng cuộn tin nhắn và luôn hiện trong DOM. Khóa gửi chống trùng được giữ ở provider, có `finally` giải phóng sau mọi nhánh; `AbortController` giới hạn 120 giây, không tự retry POST. Enter gửi, Shift+Enter xuống dòng; nhập tiếp không bị xóa khi request trước hoàn tất. Chuyển route trong phiên giữ hội thoại; reload xem lại các snapshot tại Lịch sử.

Luồng người dùng tự dùng policy tham khảo có kiểm chứng, ưu tiên nội dung đã duyệt trong nhóm phù hợp; nguồn pending chỉ qua cổng snapshot/excerpt/locator/assertion/scope/safety hiện có. API `published` vẫn giữ để tương thích, không đưa lựa chọn mode vào Chat. Nhãn tham khảo và trạng thái từng nguồn tiếp tục lấy từ response đã lưu. Các lượt chỉ đủ lập kế hoạch Weather có liên kết Open-Meteo từ snapshot và nêu rõ chưa có citation nông nghiệp phù hợp; không dựng citation để lấp chỗ trống.

### Sửa nguyên nhân nhảy trang và mất luồng

- Cũ: trợ lý Weather giữ một `result`, xóa khi context đổi, không gửi conversation ID; composer nằm trong panel cuộn bị giới hạn chiều cao. Mới: provider giữ chuỗi lượt và ID, vùng cuộn chỉ chứa tin nhắn, không remount state khi đổi route.
- Cũ: nút vị trí gọi `scrollIntoView` đến form phía trên. Mới: một nút Đổi vị trí cạnh location/ngày/range mở native dialog tại chỗ; không đổi route/URL, không có lệnh sửa cuộn. Vị trí mới tải lại Weather và context lượt tiếp theo; lịch sử và ngày/giờ chọn giữ nguyên.
- Câu nối tiếp dùng intent và cửa sổ đã lưu khi biểu đồ chưa được đổi; ngày/giờ nêu rõ trong câu hỏi được ưu tiên. Khi đổi mốc biểu đồ có chủ ý thì dùng mốc mới. Không dùng lại forecast hoặc citation cũ làm dữ liệu hiện tại. Khoảng đã qua được trả bằng hướng dẫn chọn lại, không thành lỗi server.
- Nhãn mốc giờ và trục giờ dùng formatter giờ Việt Nam riêng, tránh tách nhầm phần ngày từ chuỗi locale.

### Kết quả thực thi trên bản cuối

| Phạm vi | Kết quả |
|---|---|
| Chrome + API thật | 9 lượt trong cùng hội thoại, không mock các response thành công; 5 lượt đầu là cải xanh 15 DAS |
| Năm lượt đầu | Tưới sáng mai → Còn chiều mai → Nếu trời mưa → Che nắng ngày mai → Theo dõi sâu bệnh; cùng ID, giữ đủ 5 lượt và cùng DOM composer |
| Câu hỏi tiếp nối | Cửa sổ sáng khác chiều; câu giả định mưa giữ cửa sổ chiều và chủ đề tưới; không coi giả định là forecast |
| Đổi hồ sơ | Chuyển sang xà lách và vị trí mới dùng metadata mới; lời đáp đầu không đổi. Nêu rau muống 5 ngày sau cắt được lưu 5 DAC dù hồ sơ mặc định DAS |
| Phục hồi lỗi | Tiêm riêng 503 và request treo; clock trình duyệt chạy qua timeout 120 giây. Sau cả hai đều gửi lại thành công tới API thật, không mất nút hoặc lịch sử |
| Vị trí | Scroll **51 → 51 px**, URL không đổi; ngày/giờ chọn giữ nguyên, tọa độ map/Weather/request đồng bộ |
| Nguồn/PDF | Click nguồn mở đúng URL Đà Nẵng; tải PDF từ lượt đã lưu đạt. 9/9 snapshot khớp PostgreSQL; 24 citation và 13 liên kết practice đối chiếu DB/locator/hash/assertion đạt |
| Gemini | 9/9 lượt nhận response provider; engine giữ cổng và nội dung chuẩn |
| Responsive | Chat 1440/768/390 ở normal/reduced motion, Weather cả ba chiều rộng: 0 JS error, 0 tràn ngang; composer dùng được. Hover có thay đổi pixel, dialog ổn định, reduced motion không dịch nút |
| Weather/map | 5 biểu đồ; đường dữ liệu có path khác rỗng. Google Maps embed tải đúng tọa độ, nội dung Google và không lỗi network map ở lượt kiểm riêng |
| Build/tests | Typecheck, frontend build, Docker backend/frontend build đạt; **714 passed, 2 skipped** |
| Bảo toàn | Fingerprint cả tám bảng tri thức và 166.330 forecast values trước/sau giống nhau. Không sửa review status, không kích hoạt curated |

Skill design gate ghi **GATE: ERROR** do bộ kiểm tự động không đọc được nội dung route đăng nhập và timeout; không gọi kết quả đó là pass. Các ca UI ở trên được kiểm riêng bằng Chrome có đăng nhập với API dev thật. Hai ca tưới đầu chỉ đủ kế hoạch Weather, không có nguồn nông nghiệp phù hợp để gán practice; giới hạn này được hiển thị, không giả nguồn hoặc xác nhận cây thiếu nước. Phạm vi địa phương và các nội dung pending vẫn chưa được chuyên gia duyệt.

### File triển khai và bằng chứng

| File | Trách nhiệm thay đổi |
|---|---|
| `frontend/src/hooks/farm-context.tsx` | Provider hồ sơ/hội thoại, ID, draft, khóa gửi, timeout và snapshot lượt |
| `frontend/src/components/agricultural-chat.tsx` | Một conversation UI/composer dùng chung, bàn phím, loading/error, nguồn/phiếu |
| `frontend/src/app.tsx` | Provider bên ngoài route transition |
| `frontend/src/pages/chat-page.tsx` | Hồ sơ dùng chung hai trường và chat, bỏ form/mode trùng |
| `frontend/src/pages/weather-page.tsx` | Hồ sơ chung, vị trí cập nhật sau lưu, native dialog thay form/scroll jump |
| `frontend/src/components/weather-intelligence-dashboard.tsx` | Toolbar vị trí gần forecast, bỏ nút trên map; dùng chat chung, giữ lựa chọn ngày/giờ |
| `frontend/src/styles.css` | Vùng cuộn tin nhắn riêng, composer ngoài vùng cuộn và dialog responsive |
| `frontend/src/components/advisory-answer.tsx` | Bỏ mode picker; liên kết nguồn forecast từ snapshot |
| `frontend/src/components/source-list.tsx` | Nhãn nguồn dễ hiểu; tránh trùng DOM ID khi có nhiều lời đáp |
| `frontend/src/lib/weather-dashboard.ts` | Formatter riêng cho nhãn giờ/trục giờ |
| `frontend/src/services/api.ts` | Truyền AbortSignal cho Chat, giữ phân loại lỗi |
| `backend/app/services/chat/context.py` | Giải câu nối tiếp, tuổi/mốc và cửa sổ, không kế thừa forecast cũ |
| `backend/app/services/chat/service.py` | Kiểm quyền trước đọc history; context/Gemini/trace/snapshot từng lượt; khoảng quá khứ trả hướng dẫn |
| `backend/app/services/agronomy/{knowledge,planning}.py` | Ưu tiên bản ghi/practice đã duyệt trong scope phù hợp, giữ cổng tham khảo và nhãn nguồn |
| `tests/test_chat_followups.py`, `tests/test_reference_planning.py` | Tiếp nối, thay profile/time, DAS/DAT/DAC, quyền, khoảng quá khứ và thứ tự ưu tiên |
| `README.md`, báo cáo này | Luồng/state hiện tại, cách chạy và kết quả/giới hạn |

Bộ kiểm local: [Browser](../../.runtime/chat_ux/browser_result.json), [audit DB/nguồn](../../.runtime/chat_ux/audit.json), [regression](../../.runtime/chat_ux/regression.log), [typecheck](../../.runtime/chat_ux/typecheck.log), [build](../../.runtime/chat_ux/build.log), [visual](../../.runtime/chat_ux/visual_checks.json), [map/chart](../../.runtime/chat_ux/map_chart_checks.json), [design gate](../../.runtime/chat_ux/design_gate.log). Ảnh desktop/tablet/mobile và scripts kiểm trong `.runtime/chat_ux/`, bị Git bỏ qua.

## Tái kiểm chứng user-facing advisory — 16/11/2026

Lượt này chạy lại trên runtime localhost hiện có, không nhập tri thức, không đổi trạng thái review/release, không sửa code/pipeline/config Weather. Các thay đổi trước đã có đầy đủ trong implementation; kiểm hash tám file cốt lõi xác nhận backend đang phục vụ khớp workspace. Bằng chứng mới được giữ riêng tại `.runtime/reference_advisory/recheck_20261116/`, không dùng lại kết quả cũ để gọi là vừa chạy.

| Phạm vi kiểm lại | Kết quả mới |
|---|---|
| API có đăng nhập, forecast thật | 10 câu hỏi × reference/published = 20 response mới cho 17/11/2026; 10 PDF reference tải được |
| Nguồn và PostgreSQL | 20/20 response khớp exact snapshot; 35 citation và 17 liên kết practice kiểm DB/locator/hash/assertion; không có source bị từ chối lọt qua |
| Gemini | 10/10 reference nhận response provider, model/biểu đạt lưu trace; engine giữ lời đáp chuẩn |
| Frontend thực | Chat hai mode, giữ nhãn response cũ khi đổi radio, history tải PDF, trợ lý Weather; 1440/1024/768/390 px theo bộ kiểm, reduced motion; 0 lỗi JS/tràn ngang, năm biểu đồ |
| PDF và quyền | Năm phiếu kiểm text/sections/URL/font/bounding box và xem ảnh render chín trang; 401 anonymous, 404 người khác, chủ hội thoại tải PDF/HTML |
| URL gốc | 14/14 HTTP 200/206 khi đọc prefix; không lưu/phân phối lại tài liệu gốc |
| Hồi quy và frontend | 701 passed, 2 skipped; typecheck/build đạt |
| Bảo toàn | Tám bảng tri thức trước/sau giống nhau; 51 hash nguồn đạt; Qdrant 12.958/14; 166.330 Weather values giữ checksum toàn dòng `de64e8b29b8f1d995bfdeabad02bde46` |

Replay mới trên cùng 20 forecast lịch sử: hành động lệch intent/mâu thuẫn **126 → 0**; chỉ MONITOR_FORECAST **20 → 0**; kế hoạch có hướng, có điều kiện **0 → 20**. Có 17 tham khảo nguồn và 19 bước kiểm tra/lập kế hoạch trong replay. Ở lượt API mới có 17 tham khảo và 17 bước hiển thị; hai bộ dữ liệu được tách riêng.

Các input tối thiểu vẫn chưa xác minh mọi precondition nên **0 practice đủ điều kiện để tự thực hiện**; không đánh đồng 20 kế hoạch forecast với 20 thao tác nông học đã duyệt. Có hướng dẫn nguồn trong phần tham khảo có điều kiện; bản thân nguồn/candidate không được đổi PUBLISHED. 292 fact và 134 practice vẫn chờ review, curated tiếp tục DRAFT_REVIEW/chưa active; chưa thẩm định nông học riêng Gia Lai.

Phiếu mới: [cải xanh 12 DAS](../../.runtime/reference_advisory/recheck_20261116/mustard12.pdf), [xà lách 20 DAS](../../.runtime/reference_advisory/recheck_20261116/lettuce20.pdf), [rau muống 5 DAC](../../.runtime/reference_advisory/recheck_20261116/spinach5cut.pdf), [ngò 15 DAS](../../.runtime/reference_advisory/recheck_20261116/coriander15.pdf), [cải cúc 15 DAS](../../.runtime/reference_advisory/recheck_20261116/daisy15.pdf). Toàn văn [10 câu trả lời mới](../../.runtime/reference_advisory/recheck_20261116/answers.html); [result](../../.runtime/reference_advisory/recheck_20261116/result.json), [audit](../../.runtime/reference_advisory/recheck_20261116/audit.json), [browser](../../.runtime/reference_advisory/recheck_20261116/browser_result.json), [PDF QA](../../.runtime/reference_advisory/recheck_20261116/pdf_qa.json), [replay](../../.runtime/reference_advisory/recheck_20261116/replay.json), [runtime parity](../../.runtime/reference_advisory/recheck_20261116/runtime_parity.json), [regression](../../.runtime/reference_advisory/recheck_20261116/regression.log). Đây là artifact local bị Git bỏ qua.

Kiểm chốt đối chiếu cả 10 PDF reference với sections và tập URL trong response đã lưu; năm phiếu bàn giao được xem ảnh render đủ chín trang. [Completion audit](../../.runtime/reference_advisory/recheck_20261116/completion_audit.json) ánh xạ bảy mục yêu cầu và đầu ra cuối đến bằng chứng; [hash mã đang phục vụ](../../.runtime/reference_advisory/recheck_20261116/serving_hashes.json), [log typecheck](../../.runtime/reference_advisory/recheck_20261116/frontend_typecheck.log) và [log build](../../.runtime/reference_advisory/recheck_20261116/frontend_build.log) được lưu riêng. API và frontend trả HTTP 200 khi kiểm chốt; kiểm toán PostgreSQL chạy lại vẫn đạt 20 snapshot/35 citation/17 liên kết practice và giữ checksum Weather.

## 1. Kết quả bàn giao hiện tại

Người dùng đã đăng nhập có thể hỏi tại **`/chat`**, hỏi theo cửa sổ đang xem tại **`/weather`**, đọc lại tại **`/conversations`** và tải **phiếu tư vấn PDF/HTML từ đúng câu trả lời đã lưu**. Cả năm cây dùng V2 trên giao diện hiện tại. Weather tiếp tục cung cấp MOS và hourly riêng; pipeline, model và giá trị Weather không thay đổi trong lượt tư vấn này.

| Hạng mục | Kết quả | Giới hạn |
|---|---|---|
| Tham khảo có nguồn | Mode `reference`, mặc định của request V2 mới; candidate phải qua kiểm nguồn kỹ thuật | Chưa được thẩm định riêng tại Gia Lai; giữ trạng thái review gốc |
| Tri thức đã xuất bản | Mode `published`, giữ chuỗi phê duyệt và release gate | Chưa có stage sinh học/requirement/practice PUBLISHED |
| Lựa chọn nội dung | Lọc intent, loài/giống, hệ, tuổi/mốc, phương pháp, sự kiện và điều kiện | Thiếu điều kiện thiết yếu không thành RECOMMENDED |
| Lập lịch | Có thể giữ/dời/chưa lên lịch tưới hoặc chờ forecast, theo chất lượng cửa sổ | Không xác nhận nhu cầu nước, lượng hoặc thời gian tưới |
| Trình bày | Lời đáp tiếng Việt, việc cần kiểm tra, nguồn/locator, nhãn mode | Public response chỉ giữ ngữ cảnh được chọn; trace đầy đủ dành cho Admin |
| Phiếu tư vấn | Bản lưu nguyên response; PDF tiếng Việt, URL gốc, quyền chủ hội thoại/Admin | Không phân phối PDF nguồn hoặc dựng lời khuyên mới lúc tải |

## 2. Luồng chức năng đang chạy

```mermaid
flowchart TB
  U["Cây, tuổi, DAS/DAT/DAC, vị trí, câu hỏi, mode"] --> N["ChatService: xác thực, chuẩn hóa intent và thời gian"]
  N --> W["MOS PostgreSQL + hourly snapshot; giữ nguồn và coverage"]
  N --> K["Knowledge gate theo reference hoặc published"]
  K --> L["Lifecycle: observation, hình thái, stage, mốc công việc"]
  W --> E["Decision Engine: care matcher và forecast scheduling"]
  L --> E
  E --> A["Nội dung chính, tham khảo có điều kiện, bước kiểm tra và nguồn"]
  A --> G["Gemini biểu đạt có giới hạn theo nhánh; server kiểm soát kết quả"]
  G --> S["Lưu exact response_snapshot và full execution trace"]
  S --> C["Chat, trợ lý Weather, lịch sử"]
  S --> D["API kiểm quyền → PDF/HTML từ snapshot"]
```

**Reference:** engine dựng section và lời đáp chuẩn trước khi gọi Gemini. Biểu đạt/model của provider được lưu trace; câu trả lời cuối vẫn theo engine. **Published:** giữ tuyến retrieval và kiểm biểu đạt hiện có cùng publication gate. PDF không gọi lại Gemini hoặc Weather. Luồng request và sơ đồ xuất phiếu nằm ở [mục 5 và 7 của báo cáo tổng quan](../BAO_CAO_TONG_QUAN_DU_AN_2026-11-14.md#5-từ-câu-hỏi-người-dùng-đến-câu-trả-lời).

Input hiện tại không có đất, cảm biến hoặc lịch sử tưới. Quan sát thực tế, nếu được cung cấp, phải giữ nguồn là người trồng và có thời điểm; forecast không tự tạo triệu chứng, úng hoặc số lá.

## 3. Cổng nguồn và điều kiện tư vấn

### 3.1 Hai chế độ người dùng và Preview riêng

| Cổng | `reference` — Tham khảo có nguồn | `published` — Tri thức đã xuất bản |
|---|---|---|
| Trạng thái | Có thể đọc REVIEW_REQUIRED qua kiểm tra kỹ thuật | Source/version/evidence/fact đều PUBLISHED, có published_at và đúng release |
| Nguyên bản | Hash MinIO gốc, excerpt nguyên văn, trang PDF/anchor HTML phải kiểm được | Giữ publication/provenance gate và curated projection khi được active |
| Phạm vi | Đúng cây, hệ và assertion hỗ trợ practice; xét giống/tuổi/mốc/phương pháp/điều kiện | Các cổng tương ứng và nội dung cấu trúc đã được công bố |
| Loại trừ | REJECTED/SUPERSEDED ở bất kỳ cấp nào đều bị chặn | REJECTED/SUPERSEDED ở bất kỳ cấp nào đều bị chặn |
| Nhãn | Kiểm nguồn kỹ thuật, chưa thẩm định riêng địa phương | Đã công bố trong hệ thống; không là chứng nhận ngoài ruộng |

Nhãn reference xuất hiện một lần trong lời đáp: “Khuyến nghị tham khảo từ tài liệu nông nghiệp; chưa được thẩm định riêng cho địa phương.” Thay radio đầu vào không đổi nhãn của câu trả lời đã lưu.

**Admin Research Preview** tiếp tục dành cho nghiên cứu candidate, với nhãn chưa thẩm định/không áp dụng ngoài ruộng. Reference người dùng là luồng riêng. Các request V2 không fallback V1 khi thiếu fact công bố; V1 vẫn được giữ để tương thích client cũ.

### 3.2 Kết quả care matcher

| Nhóm nội bộ | Điều kiện | Cách hiển thị |
|---|---|---|
| `RECOMMENDED` | Đủ nguồn và các điều kiện thiết yếu, qua cổng an toàn | Thao tác trong giới hạn nguồn |
| `NEEDS_VERIFICATION` | Còn điều kiện phải xác minh | Hướng dẫn có điều kiện và việc cần kiểm tra |
| `RELATED_REFERENCE` | Nguồn liên quan nhưng chưa đủ để chọn thao tác | Tham khảo với phạm vi/giới hạn |
| Excluded | Sai intent, mâu thuẫn, sai scope hoặc bị chặn | Lý do giữ trong trace Admin |

Hướng dẫn thuốc/liều, lượng tưới chính xác, ngưỡng stress và thiết kế chịu bão chưa được duyệt không trở thành chỉ dẫn cụ thể. Không lấy mốc thu hoạch làm stage hoặc lấy tuổi cây để tự xác nhận sẵn sàng thu.

### 3.3 Chính sách forecast

`forecast-scheduling-v2` dùng heuristic lập lịch, không tạo ngưỡng sinh lý. Thiếu mưa **trong cửa sổ**, forecast cũ/chất lượng thấp hoặc bất đồng thiết yếu vẫn chặn kế hoạch có hướng. Thiếu mưa trước sáu giờ/sau mười hai giờ được giữ thiếu, không điền 0 và không tự chặn mọi hướng lập lịch.

Bốn trạng thái là `IRRIGATION_FAVORED`, `DEFER_IRRIGATION_FAVORED`, `NO_ADDITIONAL_IRRIGATION_PLANNED`, `MONITOR_FORECAST`. Chúng mô tả kế hoạch cần xem lại theo forecast; không là lệnh điều khiển tưới, xác nhận nước vùng rễ hoặc phép tính ETc. Ngày lịch dùng `[00:00, 00:00 ngày kế tiếp)`; lượng tích lũy không bị chia tỷ lệ để lấp khoảng thiếu.

## 4. Tồn kho tri thức và mức bao phủ

Đây là snapshot PostgreSQL dev được đối chiếu trong lượt triển khai 16/11, không phải truy vấn trực tiếp tại mọi thời điểm đọc báo cáo.

| Thành phần | Số lượng | Trạng thái |
|---|---:|---|
| Nguồn / phiên bản | 47 / 51 | Giữ trạng thái và lịch sử nguồn |
| Evidence | 256 | Gắn phiên bản, nguyên văn và locator |
| Facts | 309 | 14 PUBLISHED / 292 REVIEW_REQUIRED / 3 REJECTED |
| Crop profiles | 5 | Đúng năm cây trong phạm vi |
| Hàng stage draft | 2 | Là cửa sổ thu hoạch, không dùng làm khoảng stage sinh học |
| Environment requirements | 37 | Chưa có requirement PUBLISHED |
| Care practices | 134 | Toàn bộ REVIEW_REQUIRED |
| Stage sinh học / requirement / practice PUBLISHED | 0 / 0 / 0 | Chưa đủ dữ liệu công bố cho quyết định theo stage |
| Qdrant V1 / V2 | 12.958 / 14 | Không tăng trong lượt tư vấn mới |

| Cây | Fact PUBLISHED / chờ / REJECTED | Khả năng sử dụng hiện tại |
|---|---:|---|
| Cải xanh | 4 / 69 / 2 | Published hạn chế; reference có quan sát/hướng dẫn theo đúng scope; 12 DAS chỉ ước tính khi phù hợp nguồn |
| Xà lách | 6 / 70 / 1 | Có nguồn che nắng, tưới/chăm sóc; điều kiện vừa cấy/phương pháp phải giữ rõ |
| Rau muống cạn | 4 / 55 / 0 | Có nguồn tái sinh; không đổi sau lần cắt đầu thành mọi lần cắt |
| Ngò rí ăn lá | 0 / 43 / 0 | Reference có nguồn chăm sóc; 15 DAS chưa có ánh xạ stage phù hợp |
| Cải cúc ăn lá | 0 / 55 / 0 | Reference có nguồn chăm sóc; không lấy harvest window làm stage |

Không hiểu 292 fact chờ là 292 fact đủ điều kiện tham khảo: parent source bị từ chối, thiếu locator/scope hoặc sai assertion vẫn bị chặn. Ba fact cải xanh của lượt nghiên cứu trước tiếp tục bị chặn bởi nguồn PROTA đã REJECTED. 51 snapshot gốc khớp hash trong audit.

## 5. Kết quả kiểm tra ngày 16/11

### 5.1 Hồi quy, API, trình duyệt và PDF

| Phép kiểm đã thực hiện | Bằng chứng/kết quả |
|---|---|
| Hồi quy backend | **701 passed, 2 skipped**; log `regression_release_check.log` |
| Frontend và image | Typecheck/build và Docker backend/frontend build đạt |
| API thật, có đăng nhập | **20 ca**: 10 reference + 10 published; MOS PostgreSQL và Open-Meteo thật cho 17/11/2026 tại điểm thử Hoài Nhơn |
| Response và citation | 20/20 exact snapshot khớp API; 35 citation kiểm DB/locator/hash; 17 liên kết practice kiểm assertion; audit không lỗi |
| Gemini | 10/10 ca reference nhận response; biểu đạt và model lưu execution trace; engine giữ kết quả cuối |
| Browser không mock network | Chat, history, trợ lý Weather; 1440/1024/768/390 px và reduced motion theo bộ kiểm; không lỗi JS/tràn ngang; năm biểu đồ Weather giữ nguyên |
| PDF/HTML | Năm phiếu kiểm exact sections, text tiếng Việt, font, URL, bounding box, render PNG; HTML in được |
| Quyền tải | Anonymous 401, người khác 404, chủ hội thoại tải được; trace cũ thiếu snapshot 409 qua regression |
| URL nguồn | 14 URL gốc trả 200/206 khi kiểm phần đầu; không tái phân phối PDF nguồn |

Ở lượt API mới, có 17 tham khảo có điều kiện và 17 bước kiểm tra/lập kế hoạch được hiển thị. Các ca input tối thiểu chưa chứng minh số lá, phương pháp, lần cắt đầu, triệu chứng hoặc lịch phân nên **0 practice đủ mọi điều kiện để tự thực hiện**. Người dùng vẫn đọc được hướng dẫn kiểm tra/chăm sóc có nguồn. Câu hỏi giả định nóng/mưa lớn/gió mạnh không xác nhận forecast có hiện tượng ấy.

### 5.2 Replay công bằng trên 20 forecast cũ

Replay đọc đúng forecast đã lưu, không thay provider data hoặc gọi LLM để làm đẹp kết quả. Bộ này khác bộ API ngày 17/11 phía trên.

| Chỉ số kỹ thuật | Trước | Sau |
|---|---:|---:|
| Hành động lệch intent hoặc mâu thuẫn ngữ cảnh | 126 | 0 |
| Chỉ theo dõi forecast | 20 | 0 |
| Kế hoạch thời tiết có hướng, có điều kiện | 0 | 20 |
| Practice trong danh sách khuyến nghị chính, kể cả thiếu điều kiện | 182 | 0 |
| Tham khảo nguồn có điều kiện được hiển thị | Chưa tách | 17 |
| Bước kiểm tra/lập kế hoạch được hiển thị | Chưa tách | 19 |

Không gọi 20 kế hoạch là 20 practice đã duyệt hoặc xác nhận cây thiếu nước. “Lệch” được kiểm theo intent, tuổi/sự kiện, age basis, phương pháp và điều kiện đã biết; điều kiện thiếu không được coi là đã đúng. Đây là kiểm tra hành vi phần mềm, chưa phải action precision/coverage do chuyên gia chấm.

### 5.3 Các lỗi đã sửa và được giữ trong hồi quy

- Cải xanh 12 DAS loại bón lót/trước trồng; câu hỏi tưới không kéo theo phân bón/IPM ngoài ý định.
- Nhận diện dấu tiếng Việt tránh nhầm “dự báo” với “bão”, “sau gieo/cắt” với “sâu”, giờ với gió.
- Phân biệt mưa/gió giả định với forecast; phân biệt dữ liệu thiếu thiết yếu và bổ trợ.
- Cửa sổ ngày nửa mở giữ đủ khoảng hourly cuối, thay cách kết thúc `23:59:59.999999`.
- Public response ở cả hai mode không xuất toàn bộ candidate/corpus/lifecycle payload ngoài phạm vi; trace đầy đủ vẫn giữ cho Admin.
- PDF tải từ saved response, không gọi provider hoặc dựng citation mới; nhãn mode của kết quả cũ không đổi theo radio.

## 6. Năm phiếu tiêu biểu và cách đọc nguồn

Các phiếu lấy từ response PostgreSQL đã lưu. Liên kết `.runtime/` chỉ có trên máy chứa artifact local và bị Git bỏ qua.

| Ca | Phiếu | Nguồn/locator và giới hạn chính |
|---|---|---|
| Cải xanh 12 DAS, tưới sáng mai | [mustard12.pdf](../../.runtime/reference_advisory/delivery/mustard12.pdf) | Khuyến nông Việt Nam 06/2023, trang in 17/PDF 17, mục 6.a; quan sát nhóm rau cải, không là liều tưới |
| Xà lách 20 DAS, nắng nóng | [lettuce20.pdf](../../.runtime/reference_advisory/delivery/lettuce20.pdf) | VNUF trang in 31/PDF 32, mục 2.2.2.1; Đà Nẵng mục g; giữ điều kiện cây mới cấy |
| Rau muống cạn 5 DAC | [spinach5cut.pdf](../../.runtime/reference_advisory/delivery/spinach5cut.pdf) | Hà Tĩnh mục Rau muống (cạn) — Kỹ thuật cắt tái sinh; Hưng Yên trang in 200/PDF 209 IV.2; Đà Nẵng trang in 42/PDF 47 |
| Ngò rí 15 DAS | [coriander15.pdf](../../.runtime/reference_advisory/delivery/coriander15.pdf) | Hưng Yên trang in 411/PDF 420 IV.2; USU Soils/Water, phạm vi Utah, chưa chuyển liều sang Gia Lai |
| Cải cúc 15 DAS, mưa lớn giả định | [daisy15.pdf](../../.runtime/reference_advisory/delivery/daisy15.pdf) | Hưng Yên trang in 233/PDF 242 III.2; PROSEA record 2158 Agronomy; không suy ngưỡng mưa hoặc thiết kế che |

Toàn văn và các phiếu còn lại: [answers.html](../../.runtime/reference_advisory/delivery/answers.html). Trên giao diện người dùng, nguồn mở URL gốc; API phiếu chỉ xuất kết quả tư vấn của chủ hội thoại/Admin.

## 7. Bộ đánh giá và lịch sử triển khai

| Mốc | Kết quả ở thời điểm đó | Quan hệ với hiện tại |
|---|---|---|
| Đầu 15/11 | 266 tests; migration/review nền; 14 nguồn, 37 facts; API chủ yếu Weather/thiếu tri thức | Đã được thay thế bởi số tồn kho và luồng mới |
| Bổ sung tri thức 15/11 | 42 nguồn, 241 evidence, 239 facts, 134 practices; 307 tests | Candidate chờ duyệt, không phải approval |
| Chuẩn hóa/matcher 15/11 | 277 facts, 37 requirements; 520 tests | Chính sách cũ còn nhiều hành động không đúng intent và thường MONITOR_FORECAST |
| Lifecycle và evaluation 15–16/11 | 47 nguồn, 309 facts; 629 tests; **150 × 2 × 3 = 900 lượt** | Hai mode cũ là Admin Preview/published; ba baseline là Weather-only/RAG-only/full-engine |
| Tư vấn người dùng 16/11 | **701 tests**, 20 API thật, reference/published, exact snapshot và PDF | Trạng thái nghiệm thu hiện tại của báo cáo |

900 lượt evaluation dùng input/clock/code/DB cố định, transaction chỉ đọc; runner kiểm 14.640 citation chains, auditor đối chiếu 25.824 lần xuất hiện citation, 0 vi phạm cổng kỹ thuật. **0 ca do người chấm**; tám trục chất lượng, stage agreement và action precision/coverage giữ `null`. 10 tình huống hourly engineering × 2 mode = 20 lượt riêng, có nhãn giả lập, không thay 150 ca hoặc forecast thật.

[answers_comparison.html](../../.runtime/agronomy_eval/answers_comparison.html) là đối chiếu **Preview/published theo chính sách cũ**. Các câu “mọi ca MONITOR_FORECAST”, “0 hành động cấu trúc” trong file đó mô tả thời điểm cũ, không đại diện lời đáp reference hiện tại. Lượt `v1` từng phát hiện lỗi nguồn PROTA được giữ để audit; nghiệm thu evaluation dùng `v2`. Nguồn bị mở lại nhầm đã được phục hồi và có regression ngăn tái diễn.

## 8. Bảo toàn dữ liệu và release

Lượt tư vấn này **không thêm source/evidence/fact/observation/stage/practice**. Tám bảng tri thức trước/sau không đổi; source bị từ chối và review history được giữ nguyên. Dữ liệu phục vụ mới là hội thoại, messages, trace, response snapshot và tài khoản QA dev.

Weather có **166.330 forecast values**; checksum toàn dòng giống DB phục hồi trước nhiệm vụ: `de64e8b29b8f1d995bfdeabad02bde46`, tính bằng:

```sql
SELECT md5(string_agg(md5(row_to_json(f)::text), '' ORDER BY value_id))
FROM forecast_values f;
```

Không sửa pipeline, kiến trúc, release hoặc giá trị Weather trong lượt này. Các checksum ở biên bản cũ dùng phương pháp khác phải đọc cùng phương pháp, không so chuỗi hash trực tiếp.

Backup `.runtime/backups/agro_pre_functional_20261115_232204.dump` đã phục hồi thử vào `agro_lifecycle_restore_probe_20261115`. Qdrant V1/V2 và 51 hash nguồn giữ nguyên. Curated local `.runtime/agronomy_functional/canonical/agro_curated_v1/` có 11 fact phù hợp, năm danh tính, chín JSON/tám hash artifact hợp lệ, vẫn **DRAFT_REVIEW, chưa upload/chưa active**. Chat dùng `agro_v2_r1`. Quyền tái sử dụng chưa được xác nhận đầy đủ; không tự tạo release, expert score hoặc approval.

## 9. Tiêu chí nghiệm thu và bước tiếp theo

- [x] Weather và Agricultural RAG giữ vai trò riêng, tích hợp tại Decision Engine.
- [x] Reference người dùng và published có mode/cổng/nhãn rõ ràng; Preview Admin tách riêng.
- [x] Matcher, thời gian, nguồn/locator, precondition và an toàn được kiểm bằng hồi quy/API.
- [x] Lời đáp, nguồn, mode và exact snapshot lưu được; lịch sử/PDF dùng lại cùng kết quả.
- [x] Kiểm quyền tải và trình bày trên desktop/tablet/mobile; giữ năm biểu đồ Weather.
- [x] Bảo toàn tri thức, nguồn bị từ chối, review history và dữ liệu Weather.
- [ ] Người có chuyên môn duyệt nội dung/giống/hệ/lứa cắt và khả năng áp dụng Gia Lai.
- [ ] Xác nhận quyền sử dụng trước khi phát hành curated.
- [ ] Có stage interval và requirement với statistic/window phù hợp được duyệt khi có bằng chứng trực tiếp.
- [ ] Chấm mù bộ tình huống và baselines; đánh giá hiệu quả trên dữ liệu thực địa khi nghiên cứu yêu cầu.

**Phán định:** chức năng tư vấn tham khảo cho người dùng và xuất phiếu đã được kiểm chứng trong phạm vi bài kiểm. Chưa đạt nghiệm thu nông học hoặc nghiệm thu hiệu quả quyết định ngoài đồng. Việc dùng reference không tự nâng curated thành release đã duyệt.

## 10. Chỉ mục bằng chứng local

| Đường dẫn | Nội dung |
|---|---|
| `.runtime/reference_advisory/delivery/{result,audit,live_cases}.json` | Tổng hợp, 20 API, snapshot/citation/practice audit |
| `.runtime/reference_advisory/delivery/{browser_result,pdf_qa,source_url_checks}.json` | Browser, phiếu và kiểm URL gốc |
| `.runtime/reference_advisory/delivery/answers.html` | Câu trả lời reference mới và liên kết phiếu |
| `.runtime/reference_advisory/replay.json` | Replay đúng 20 forecast cũ |
| `.runtime/reference_advisory/regression_release_check.log` | 701 passed, 2 skipped |
| `.runtime/agronomy_eval/run_20261115_v2/` | Manifest/snapshot/results, human_review.csv, human_metrics và protocol của evaluation cũ |
| `.runtime/agronomy_functional/reference_{before,after}.json` | Đối chiếu các bảng tri thức, object hash và kho vector |

Artifact sinh ra, cache, tài liệu nguồn tải về và backup tiếp tục bị Git bỏ qua. Hướng dẫn chạy và trách nhiệm file: [README](../../README.md); cổng dữ liệu và thuật toán: [kiến trúc tri thức](AGRICULTURAL_KNOWLEDGE_ARCHITECTURE.md).

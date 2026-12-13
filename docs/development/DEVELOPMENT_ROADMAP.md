# Hướng phát triển thống nhất và bằng chứng nghiệm thu

**Đọc trạng thái mới nhất trước khi làm:** [nhật ký lý do và bằng chứng](DEVELOPMENT_EVIDENCE_LOG.md).
Các mục baseline và “tiếp theo” dưới đây ghi theo thời điểm của từng vòng;
không chạy lại chúng khi nhật ký hiện hành đã ghi hoàn tất hoặc thay hướng.

## Baseline offline và hồ sơ công việc đã có mã thực thi

05/12/2026. [Kết quả hồ sơ công việc](../../reports/development/20261205_work_dossier01/RESULTS.md).
Đã khóa hai nhóm 50 câu cũ và5 biến thể, dựng lại53 đáp án bằng assembler hiện
hành với Weather/Engine lưu, giữ2 cổng phạm vi. Module mới tính tuổi từng cửa
sổ, lấy mốc thu phụ thuộc và so mốc công việc theo nguồn; giữ thiếu Weather.
182 tests đạt, tái lập dossier byte-identical và hash đáp án55/55. Chưa tích hợp
chat hoặc chấm semantic mới. Giai đoạn này không tự chứng minh tư vấn tốt hơn.
Tiếp theo: nối điều kiện trước/sau công việc và nguồn kiểm Weather, sau đó đo
lời đáp cuối với baseline này. Không mở lại grid hoặc model đã chạy.

## Kế hoạch hiện hành về quyết định dựa trên bằng chứng

05/12/2026. [Kế hoạch sáu bước và điều kiện nghiệm thu](AGRO_WEATHER_DECISION_PLAN.md)
là đầu mối cho giai đoạn phát triển tiếp: khóa baseline; gói Weather đa biến;
bối cảnh cây/công việc; truy xuất theo nhu cầu; so phương án ngày giờ; lời đáp
và nghiệm thu tích hợp. Mỗi bước có đầu vào, phép đo, lỗi dự kiến, cách sửa và
hiện vật để chốt. Các gate mới đều PROPOSED, chưa phải kết quả đã chạy.
Giữ Weather, kho và kết quả E5/BGE/Top-K đã có. Việc đầu tiên là đối chiếu và
khóa baseline hiện hành, không mở training/grid hoặc sửa thêm từng nhãn chữ.
Các mục “tiếp theo” bên dưới là lịch sử trong phạm vi từng run, không phải
nhiều hàng đợi cùng phải thực hiện lại.

## Mốc hiện hành: có cải thiện từ chọn đúng công việc

05/12/2026. `reports/development/20261205_task_focus01/RESULTS.md`.
Nhận `future_rain_preparation_v1`:5 câu thay,7 khối nền/phục hồi được tách khỏi
câu hỏi rõ chuẩn bị ngày mai/trước mưa. Giữ nguyên toàn bộ khối chuẩn bị, điều
kiện/safety, forecast và Decision; có ngập/bệnh/hư hại ở câu hỏi hoặc quan sát
thì không cắt nhánh phục hồi. Không suy ruộng khô khi chưa được cung cấp.
Codex review5×6 tiêu chí=30 nhận xét mới,270 outcome kế thừa;42→44/50 dễ đọc,
cải xanh07 và rau muống07 lên,0 lùi.6 còn yếu. Không phải chuyên gia/held-out.
917 tests đạt,1 skip; backend cập nhật. Không gọi provider hoặc chạy model.

**Tiếp theo:** nhóm thu hoạch cần tổng hợp đúng tuổi và mục tiêu thu, với gốc
gieo/cấy/cắt tách biệt, giới hạn giống/dạng rau và nguồn mâu thuẫn luôn đi cùng.
Nhóm tưới cần giữ thông tin kiểm đất/cây ngay cả khi chưa tính được số lít.
Không mở rộng quy tắc pha mưa sang hai nhóm này khi chưa có phép đo phù hợp.

## Mốc hiện hành: rút lặp có đo, tám câu vẫn chưa đạt

05/12/2026. `reports/development/20261205_reference_compaction01/RESULTS.md`.
17 câu đổi,33 giữ nguyên;80.830→79.443 ký tự, riêng8 câu yếu giảm844 ký tự(3,28%).
Gộp nhãn nguồn giống hệt một lần với citation owners, rút12 câu khuôn đã duyệt;
không bỏ nhánh. Public inverse/nguồn/trạng thái giữ50/50. Raw literal29/45 và
public inverse45/45 ghi riêng; không gọi là tăng độ đúng. Codex chấm lại17 câu:
42→42/50 dễ đọc,8 vẫnFAIL,0 lùi;283 outcome kế thừa.915 tests đạt,1 skip;
backend cập nhật. Không gọi provider, SQL mới hoặc chạy model.

**Đóng vòng sửa nhãn/câu khuôn:** phép đo chưa chứng minh giải quyết8 câu dài.
Việc tiếp cần là lớp tổng hợp theo công việc: trả phần có ích và điều kiện quan
trọng trước, diễn đạt căn cứ theo nguồn; xử lý nhánh thật sự không áp dụng bằng
điều kiện đã biết. Phải giữ coverage thông tin/số liệu/giới hạn, chấm cả lùi và
còn thiếu trên cùng bộ. Không tiếp tục các sửa chữ nhỏ chỉ để báo đã làm tiếp.

## Mốc hiện hành: cung cấp thông tin trước khi nêu phần chưa thể chốt

05/12/2026. `reports/development/20261205_information_first01/RESULTS.md`.
Đã nhận `information_first_v1`:18/50 câu đổi thứ tự nguyên khối thông tin và phạm
vi nguồn trước phần chưa chốt,32 câu không đổi. Không xóa tham khảo, không tự
chấp thuận lịch/liều, không xác nhận cây bệnh/úng hoặc tuổi thu chỉ từ dự báo.
Số mưa thiếu giờ đi cùng cảnh báo phủ giờ. Tám bảo toàn đều50/50;45 câu có citation
vẫn45, năm câu không có claim phù hợp không được bù bằng dữ liệu giả.
Audit18 câu xác nhận0→18 phần thông tin cụ thể đứng trước phần chưa chốt; đây
là thay bố cục, không đo lợi ích ngoài ruộng. Dễ đọc42→42/50, không lùi;18 nhận
xét mới/282 outcome kế thừa có provenance.910 tests đạt,1 skip; backend cập nhật.

**Tiếp theo:** tám câu dài vẫn cần chọn phạm vi công việc theo điều kiện người
dùng đã cung cấp, ưu tiên giữ thông tin hữu ích và gắn giới hạn cục bộ. Khi chưa
biết điều kiện, không loại hàng loạt để chỉ còn lời từ chối. Không mở grid hoặc
chạy lại Weather/E5/BGE/API để giải quyết vấn đề thuộc ghép lời.

## Mốc hiện hành: thuật ngữ rõ hơn, phân riêng điều kiện tham khảo

05/12/2026. `reports/development/20261205_farmer_clarity01/RESULTS.md`.
Đã nhận `farmer_clarity_v1` và cập nhật backend. Mở rộng chữ viết tắt tiếng Việt,
phân nhánh tưới/cây bệnh/cây mới gieo-cấy, tách vườn ươm khỏi ruộng và chuyển
nền khí hậu ra sau công việc. Không biến tham khảo thành hành động đã chọn.
Cùng50 trường hợp:22 đổi,28 không đổi; số liệu/citation/nguồn/claim/trạng thái
và Engine giữ50/50. Raw literal contract40/45 và declared-vocabulary contract45/45
được lưu riêng; không gọi chênh lệch này là tăng độ đúng chuyên môn.
Codex đọc lại22 câu đổi:38→42/50 dễ đọc,4 lên,0 xuống,8 vẫn khó đọc;278 outcome
cũ được kế thừa có provenance. Không có chấm chuyên gia hoặc đánh giá ngoài ruộng.
905 tests đạt,1 skip; backend health/ready200, checksum khớp. Không chạy lại model/API.

**Tiếp theo:** trước khi viết thêm lời, cần chọn đúng nhánh tham khảo theo công
việc/điều kiện đã biết và ghi rõ lý do giữ hoặc không áp dụng từng khối. Tập trung
8 câu còn yếu: cải xanh07/08, xà lách05/08, rau muống07, cải cúc05/07/08. Không
đoán điều kiện chưa có, không bỏ giới hạn gắn với nội dung đã giữ; so lại đúng
bộ này và báo cả độ phủ, trường hợp loại/mất điều kiện, độ dài và dễ đọc.
Phần thuật ngữ và phân nhóm lần này đã đóng; các mốc dưới là lịch sử.

## Mốc hiện hành: đã sửa chung bố cục ba công việc và cập nhật backend

05/12/2026. `reports/development/20261205_work_reference_layout01/RESULTS.md`.
Giữ kết luận/thông tin thiếu ở đầu; nhóm bón đầu/bón tiếp/ngừng trước thu,
chuẩn bị trước mưa/xử lý sau ngập, mốc thu/dấu hiệu thu. Không thêm hành động,
ngưỡng/liều hoặc đổi gốc tuổi.50 câu giữ nguyên đoạn công khai/nguồn/claim,
Weather/Engine và trạng thái;15 đổi bố cục,35 không đổi. Codex chấm lại15 tiêu chí
dễ đọc,285 outcome còn lại kế thừa có nguồn gốc:32→38/50 dễ đọc,6 cải thiện,0 lùi.
12 câu còn yếu, không gọi là đã giải quyết hết. Toàn đáp án dài thêm724 ký tự
do tiêu đề, không nhận là rút ngắn hoặc tăng tốc.900 test đạt,1 skip symlink;
backend đã cập nhật, checksum khớp, health/readyHTTP200. Giữ Weather/K6/prompt.

**Tiếp theo:** ngôn ngữ kỹ thuật và nhánh tham khảo ngoài trọng tâm ở12 câu đã
liệt kê; không xóa điều kiện nguồn để làm điểm đẹp. Cùng bộ/clock/chứng cứ, chỉ
chấm lại câu đổi, ghi cả lùi và còn thiếu. Không mở khảo sát mới hoặc chạy lại
Weather/E5/BGE/API. Phần bố cục chung được đóng ở mốc này, các mốc dưới là lịch sử.

## Mốc mới: đã rà nội dung 50 lời đáp hiện tại

05/12/2026. `reports/development/20261205_answer_content_review01/RESULTS.md`.
Codex đã chấm50 lời đáp canonical hiện tại×6 tiêu chí=300 nhận xét, đủ từng câu,
có lý do/quote/hash và không gọiAPI. Đây là same-agent development review, không
phải chuyên gia/held-out.32/50 dễ đọc;18 chưa đạt, trong đó14 thuộc bón phân,
che mưa và thu hoạch.4 source-support và2 applicability chưa xác minh giữ riêng.
Không gọi các lời từ chối đúng căn cứ là công việc đã được giải quyết; đã tách
bảng task-disposition. Không gộp300 mục này với bộ281×10 lịch sử hoặc điểm Groq/GGUF.

**Việc kế tiếp:** một can thiệp chung vào lớp ghép lời đáp cho ba công việc trên,
ưu tiên kết luận/việc cần hỏi và phân nhóm theo điều kiện/gốc mốc. Dùng cùng50
câu/clock/nguồn/Weather, giữ claim và điều kiện; báo cả lùi/không đổi, không chỉ
giảm chữ. Chưa sửa ứng dụng trong lượt review. Giữ Weather baseline, kho/K6,
prompt, kết quả SQL/readiness và các thí nghiệm đã chốt; không mở grid hoặc thu
nhiệt nảy mầm chỉ vì chúng xuất hiện trong bộ kiểm thử. Không có quota phải chờ
để tính lại ledger; lệnh scorer và dẫn chứng nằm trong báo cáo.

## Mốc hiện hành: đã nghiệm thu SQL và cập nhật backend

05/12/2026. Đầu mối mới:
`reports/development/20261205_runtime_acceptance01/RESULTS.md`.
Đã khởi động dịch vụ dữ liệu cũ, chạy100 RAG+450 Decision trong PostgreSQL READ ONLY;
snapshot tri thức không đổi, không gọi provider hoặc chạy lại model. Lỗi môi trường
Docker/driver của mốc trước đã được xử lý bằng môi trường backend chuẩn.

Phép kiểm nguồn v3 đạt48/48 packet hợp lệ và không có lỗi kỹ thuật còn lại; hai ca
làm rõ phạm vi không nằm trong48. Giữ NO-GO v2 ban đầu (11 flag do yêu cầu đoạn liền),
recheck trên kết quả đã lưu,0 SQL mới, không sửa đáp án. Metric đổi nghĩa được loại
khi compare, không tính thành cải thiện. So cùng cohort04/12:46 metric không đổi,
28 không có nhãn,1 bị loại và5 p95 cao hơn. Không tuyên bố nhanh hơn/accuracy mới.

Backend đã build và recreate riêng, checksum code khớp workspace, `/health` và
`/ready` HTTP200 với PostgreSQL/Redis.51 test evaluator liên quan đạt. Giữ Weather
baseline/K6/prompt; không mở vòng grid, Kaggle, quota judge hoặc sửa lẻ để đóng mốc này.

**Đóng nghiệm thu thành phần SQL + readiness.** Không đồng nhất với HTTP chat/tải
sản xuất hoặc chất lượng chuyên gia chưa đo. Dẫn chứng và các giới hạn sẵn để gộp
vào báo cáo; Word chưa sửa trong lượt nghiệm thu. Các mốc dưới chỉ lưu lịch sử.

## Mốc trước: hoàn thiện development, chờ nghiệm thu môi trường

05/12/2026. **Đầu mối duy nhất:**
`reports/development/20261205_release_completion01/RESULTS.md`.
Không mở lại từng việc sửa nhỏ trong các kế hoạch lịch sử bên dưới.

Đã nhận bộ ghép v8: cùng50 câu development,20 đáp án đổi,30 giữ nguyên; điều kiện
trùng11→0, tổng ký tự80.718→79.504, không câu nào dài hơn. Các phép kiểm bảo toàn
điều kiện/citation, material words, nguồn/claim IDs, Weather/Engine và missing fields
đạt50/50;507 test đạt. Đây là gate phần mềm, không phải semantic/expert accuracy.
Giải thích stage hiện một lần; câu chỉ hỏi Weather giữ hành vi riêng.

| Hạng mục chốt | Cách xử lý |
| --- | --- |
| Weather | Giữ baseline; thí nghiệm loss mưa đã xong và không đạt điều kiện promote, không chạy Kaggle lại |
| Kho nguồn/stage/chăm sóc | Giữ chuỗi có nguồn, phạm vi và gốc mốc riêng; không tự chia tuổi sinh trưởng từ lịch bón |
| Chunking/E5/retrieval/BGE/Top-K | Giữ kết quả đã có; K6 phục vụ, K10 nghiên cứu; không gọi lại grid hoặc suy ưu thế đáp án cuối từ recall |
| Decision/prompt | Giữ Engine và prompt hiện hành; bảo toàn quyết định, không tạo action hoặc nhãn chuyên gia mới |
| Lời đáp | Nhận v8 theo gate đã đo, giữ các giới hạn tri thức và điểm AI cũ đúng phạm vi |
| Nghiệm thu môi trường | Local shared scorecard dừng NoSuchModuleError; backend chuẩn ở Docker nhưng daemon không kết nối được. Chỉ chạy lại trên môi trường chuẩn khi sẵn sàng, không thay bằng SQLite/offline |

**Đóng đợt sửa mã và đánh giá development.** Phần chưa đo vận hành, held-out và
chuyên môn được ghi là chưa đo; không biến thành backlog vô hạn hoặc xóa để tuyên bố
xong về khoa học. Báo cáo tổng hợp đã gom dẫn chứng bảy nhóm, chưa sửaWord trong đợt này.

## Mốc trước: hiện mốc tưới/bón; rút gọn có kiểm giữ thông tin

05/12/2026. `reports/development/20261205_care_timing_results01/RESULTS.md`.
Đã kiểm 58 dòng/51 evidence GENERAL tưới/bón, đối chiếu source chain/section hash;
đưa mốc đã có cấu trúc vào block nguồn, giữ sau lần bón/trước thu/DAS/DAT/DAC riêng.
Điều kiện tưới gắn cạnh nguồn; gộp bản chiếu action/citation/phạm vi trùng chính xác,
giữ mọi claim ID. Không tạo khoảng giai đoạn, lịch tuyệt đối hoặc lượng phân/nước.

Chín hợp đồng hiển thị mốc 1→9/9; dòng có điều kiện đúng block nguồn 33→53/53.
Protocol v2 công khai sửa một tiêu chí đếm quá chặt sau lần đo đầu, không nhận ca
cải cúc vốn đã đúng là cải thiện mới. Đây là kiểm phần mềm, không phải expert gold.
Cùng50: nguồn được chọn/nguồn công khai giữ50/50,10 đáp án đổi,Weather/Engine guards
giữ nguyên;484 test đạt. Nhóm đổi dài trung bình2.235,4→2.412 ký tự; chưa chứng minh
chất lượng nông học tăng hoặc lời đáp ngắn hơn. Không đo lại liveSQL/HTTP.

| Tiếp theo | Việc cần làm | Phép đo và điều kiện chốt |
| --- | --- | --- |
| 1 | Rà lớp ghép lời đáp trên chính 10 câu vừa đổi, cùng toàn bộ50 làm hồi quy; phân biệt thông tin mới với điều kiện lặp | Khóa baseline lời đáp/nguồn/clock; đo độ dài và lặp, giữ gốc mốc/citation/missing fields; ghi điều kiện mất hoặc gộp nhầm |
| 2 | Rút gọn chỉ phần đã xác định trùng; nguồn/mốc khác nhau giữ riêng | Chỉ giữ ứng viên giảm lặp mà không bỏ dữ kiện hoặc làm tăng quyền thao tác; kiểm hẹp và cùng50 trước/sau, không dùng số test làm accuracy |
| 3 | Khi DB sẵn sàng, kiểm đường phục vụ kết hợp | Shared scorecard/compare trên snapshot tương thích; không dùng replayoffline thay SQL/HTTP |

Giữ Weather baseline, K6, prompt; không mở thêm benchmark, Top-K, API hoặc huấn luyện.
Các mốc dưới là lịch sử; kế hoạch rà nguồn GENERAL đã hoàn tất ở lượt này, chưa sửaWord.

## Mốc trước: rà điều kiện nguồn; tưới/bón trong nguồn GENERAL

05/12/2026. `reports/development/20261205_stage_care_results01/RESULTS.md`.
Đã duyệt đủ 13 cặp ứng viên stage–chăm sóc trên 9 evidence đích, giữ phạm vi nguồn
và không tự duyệt tương đương stage. Sửa hai lỗi: dùng tuổi/stage thay sự kiện
mới trồng; dùng tiêu chí chọn cây giống thay chẩn đoán sâu bệnh. Tham khảo cho
cây mới trồng được giữ khi câu hỏi nêu đúng ngữ cảnh; không tạo quan sát hiện trường.

Năm hợp đồng phần mềm trên hai đoạn nguồn thật đạt 1→5/5; được soạn sau đọc nguồn
và triển khai, không phải expert gold hoặc benchmark độc lập. So cùng 50 câu với
mốc stage context: 50/50 nguồn/đáp án giữ nguyên, stage/citation 2→2 và Weather/Engine
guards giữ nguyên. 472 test đạt. Chưa có phép đo chứng minh chất lượng nông học tăng.

| Thứ tự tiếp | Làm gì và lý do | Phép đo/chốt |
| --- | --- | --- |
| 1 | Rà nguồn GENERAL tưới/bón đang có ở cả năm cây: những nhóm này chứa dữ liệu thực tế dù không nằm trong 13 cặp cùng nhãn stage | Lưu ID/locator/version, mốc sau gieo/cấy/lần bón/trước thu, điều kiện cây/đất/hệ trồng; phân biệt thiếu extraction với thiếu nguồn |
| 2 | Sửa đúng lỗi phạm vi hoặc mốc được tìm thấy; bổ sung nguồn chỉ khi thiếu thật | Khóa đoạn/context trước sửa, đo giữ/bỏ đúng điều kiện và sai mốc trước/sau; chạy lại cùng 50 câu, công bố hồi quy và trường hợp thiếu; không lấy số đoạn làm accuracy |
| 3 | Khi DB sẵn sàng, kiểm đường phục vụ kết hợp | Shared scorecard/compare trên snapshot tương thích; offline không thay live SQL/HTTP, không tự promote dữ liệu chưa duyệt |

Giữ Weather baseline đã chốt, K6 và system prompt. Không mở thêm Top-K, gọi API,
chạy lại E5/BGE hoặc huấn luyện từ cell Kaggle cũ. Chưa sửa Word. Các mốc dưới
là lịch sử; kế hoạch duyệt 13 cặp đã hoàn tất ở mốc này.

## Mốc trước: nối stage có nguồn vào truy xuất; duyệt liên kết chăm sóc

05/12/2026. `reports/development/20261205_stage_context_results01/RESULTS.md`.
Đã tái dùng resolver cho canonical reference, giữ source/status/certainty và
tách effective stage khỏi stage do người dùng nêu. Khi chưa suy được vẫn giữ
nguồn chăm sóc chung. Cùng nhãn giữa nguồn A và B chỉ là tham khảo liên quan,
không tự duyệt tương đương hay cấp quyền thao tác. Không buộc B có tuổi cây.

Cùng50 câu/clock/kho/Weather vàEngine lưu: hai ngữ cảnh có nguồn được truyền
stage 0→2, citation giữ2→2 sau đối chiếu alias định danh, cùng50 tập đoạn giữ
nguyên, hai đáp án thêm thông tin.
Các guard Weather/Engine giữ nguyên;460 test đạt. Đây là sửa đường truyền
ngữ cảnh, không phải accuracy hay kết quả canh tác tốt hơn. Hai ca cùng dựa
vào một quan sát cải xanh12DAS/nhóm rau cải; không suy được mọi tuổi.

| Thứ tự tiếp | Việc làm | Cách đo/chốt |
| --- | --- | --- |
| 1 | Duyệt liên kết stage–điều kiện/chăm sóc từ danh sách nguồn sẵn có, ưu tiên việc có ích theo tưới/bón/nóng/mưa/phun | Giữ hai citation và định nghĩa/phạm vi; đo nguồn giữ/bỏ, điều kiện đúng/sai, false refusal trên cùng input; không dùng nhãn trùng làm gold |
| 2 | Sửa extraction/mapping nếu nguồn đã có; thu mới khi thiếu thật tuổi–hình thái hoặc nội dung chăm sóc phù hợp | Discovery → relevance → source validation; giữ phương pháp, mốc tuổi, quan sát và hash; không chia giai đoạn từ lịch bón/thu hoạch/Kc |
| 3 | Nghiệm thu trên DB khi kết nối sẵn | Shared scorecard/compare snapshot tương thích; replayoffline không thay liveSQL, không tự đổi mã Engine từ dữ liệu chưa duyệt |

Giữ Weather baseline, router, K6 và systemprompt. Không mở thêm câu hỏi/TopK,
gọi API hoặc chạy E5/BGE/training. Các mốc dưới lưu lịch sử trước bản nối này.

## Mốc trước: đã kiểm chuỗi bằng chứng; phát hiện thiếu đường truyền stage

05/12/2026. `reports/development/20261205_stage_chain_results01/RESULTS.md`.
Đã kiểm kho hiện có của năm cây và 3.221 liên kết định danh; có 14 khai báo
tuổi–giai đoạn, 20 định nghĩa hình thái, chưa có khoảng tuổi được xác minh
để chia trọn chu kỳ. Bảng stage 22 dòng gồm 20 tiêu chí và hai cửa sổ thu hoạch.
Lặp riêng suy stage trên cùng 50 ngữ cảnh: 29 thiếu tuổi/mốc, 19 thiếu bằng
chứng phù hợp, hai ước tính từ cùng fact cải xanh 12 DAS. Đây là chẩn đoán
canonical nghiên cứu, không phải accuracy hoặc kiểm DB thật. 116 test đạt.

Phát hiện ở mã: canonical retrieval đọc stage người dùng nêu, chưa nhận kết
quả suy từ tuổi; Engine suy stage ở nhánh riêng sau lấy nguồn. Vì vậy ưu tiên
tiếp theo là nối đúng ngữ cảnh này, không thu thêm ngưỡng nảy mầm để lấp bảng.

| Bước tiếp | Thực hiện | Phép kiểm và điều kiện chốt |
| --- | --- | --- |
| 1. Truyền stage có nguồn | Tái dùng resolver, giữ estimated/confirmed/unconfirmed, mốc tuổi và citation; chưa suy được vẫn dùng chăm sóc chung đúng công việc | Cùng câu/clock/kho trước–sau; kiểm nguồn giữ/bỏ, stage/citation, DAS/DAT/DAC và lỗi phạm vi; không tự cấp quyền tưới/bón/phun |
| 2. Liên kết khác nguồn | Nguồn A về tuổi/hình thái, B về điều kiện/chăm sóc; không buộc B có ngày tuổi | Đối chiếu định nghĩa, cây/giống/hệ/mục tiêu/phương pháp và điều kiện; cùng nhãn stage chỉ là ứng viên, không phải mapping đã duyệt |
| 3. Bổ sung đúng gap | Có nguồn nhưng thiếu extraction/mapping thì sửa trước; thiếu thật mới discovery → relevance → source validation | Lưu provenance/locator/version/hash; không dùng lịch bón/thu hoạch/Kc để tự chia giai đoạn; không có cải thiện đo được thì chưa promote |
| 4. Nghiệm thu kết hợp | Shared scorecard và compare khi PostgreSQL sẵn sàng | Offline hiện tại không thay live SQL; ghi thiếu và hồi quy, không có số giả |

Lượt kiểm này không đổi phục vụ hoặc dữ liệu. Giữ router đã kiểm, K6 và Weather
baseline. Kết quả cuối `reports/development/20261205_stage_chain_audit02/`, lệnh
`python -m pipelines.development_evaluation stage-chain-audit --output <new-dir>`.
Các kế hoạch dưới là lịch sử; bước kiểm chuỗi đã hoàn tất ở mốc này.

## Mốc hiện hành: phân luồng đã sửa; tiếp theo kiểm chuỗi nguồn theo tuổi/giai đoạn

05/12/2026. `reports/development/20261205_task_router_results02/RESULTS.md`.
Đã hiện thực một `question_plan` tại canonicalreader và dùng chung ở predicate
tưới củaChatService; sửa tuổi/tưới, giờ/gió, thu rau, loại phân, gieo/cấy, mơ hồ
về chất phun và fallbackgieo. Câu làm rõ định phun gì giữ trong phần đáp án
sauWeatherformatter. Không đổi hàm suy giai đoạn, dữ liệu hoặcWeather/Decision.

Kết quả:34→48/48 hợp đồng development, không ca đang đạt bị hồi quy;50/50packet,
đáp án/nguồn/Weather/Engine lưu giữ nguyên sau lấy nguồn lại. 514test đạt.
Đây là kiểm phần mềm/routing, không phải expert hoặc held-outaccuracy. Shared
scorecardPostgreSQL cònINCOMPLETE_NOT_ACCEPTED: runtime driver không tương
thích, rồi mở kết nốiDB thất bại khi thửadapter tương thích trongprocess.
Không dùng kết quảoffline để thay số đo liveSQL/HTTP chưa có.

| Tiếp theo | Công việc cụ thể | Cách đo/chốt |
| --- | --- | --- |
|1 — kiểm chuỗi bằng chứng hiện có |Cho năm cây, lần từ tuổi+DAS/DAT/DAC sang stage có nguồn, rồi sang điều kiện/chăm sóc của nguồn khác. Giữ citation/định nghĩa/phạm vi từng mắt xích |Phân loại liên kết dùng được/một phần/thiếu/mâu thuẫn. Không đòi nguồn điều kiện phải có tuổi; không ghép chỉ vì cùng số thứ tự giai đoạn hoặc tự chia tuổi |
|2 — chọn can thiệp đúng mắt xích |Ưu tiên sửa extraction/mapping/filter nếu nguồn đã có; chỉ thu thêm khi thiếu thật cho công việc cần hỗ trợ |Khóa một ứng viên, cùng câu/clock/Weather, kho cóversion/hash; đo số task được hỗ trợ, giữ điều kiện, sai phạm vi/số và false refusal |
|3 — nghiệm thu kết hợp khiDBsẵn |Chạy sharedscorecard vàcompare run tương thích, đối chiếu tuổi/giai đoạn+việc+Weather trong đầu ra cuối |Báo cảregression/missing, không chuyển48routingPASS thành100%agronomicaccuracy |
|Weather — giữ nhánh chính |Giữ baseline theo ablationloss3seed/51epoch đã hoàn tất |Thí nghiệm mới chỉ sau chẩn đoán/protocol/validationguardrails; không chạy lại cellKaggle cũ |

Các phần“chưa sửa router” dưới đây ghi mốc lập kế hoạch cũ. Phần liên kết nguồn
giai đoạn ngay sau vẫn là yêu cầu hiện hành; lượt sửa này không tự tạo thêm
mapping hoặc khẳng định đã hoàn tất mọi liên kết. Không chấm lại mẫu cũ đúng
hash, khôngAPI/E5/BGE/training, không đổiTopK/systemprompt hayWord.


## Mốc lập kế hoạch trước bản sửa: hiểu công việc trước, rồi chọn dữ liệu cần bổ sung

05/12/2026. Báo cáo `reports/development/20261205_user_tasks_results01/RESULTS.md`.
Bộ50 trước đo hồi quy nguồn/điều kiện, không chứng minh bốn gap nảy mầm là
nhu cầu ưu tiên nhất. Đã rà16 nhóm farmer-answer,48 câu development có sẵn ở
9 nhóm công việc. Source-route có12 nhận xét cụ thể về intent/đối tượng/fallback;
không phải điểm sai12/48 hoặc chấm đáp án cuối. Không đo tần suất hỏi thực tế,
không tự coi nhóm người dùng vừa nhắc là phổ biến nhất. 29 test evaluator đạt.

| Thứ tự hiện hành | Làm gì / vì sao | Đo và điều kiện chốt |
| --- | --- | --- |
|1 — hiểu yêu cầu chung |Một ứng viên tách việc được hỏi, đối tượng/chất, kiểu quyết định, thời gian, ngữ cảnh/phủ định và unknown. Sửa lỗi tuổi/tưới, thu rau, loại phân, gieo/cấy và câu phun chưa rõ |Khóa nhãn development theo câu/đoạn trước sửa; precision/recall từng task, false positive, unknown cần hỏi; cùng48 và50 hồi quy. Không lấy family label làm ý định của mọi câu đứng riêng |
|2 — rà căn cứ theo việc |Tưới, bón, phun, gieo/cấy, thu, sau mưa, Weather/ảnh hưởng cây/kế hoạch; phân biệt không có dữ liệu với dữ liệu bị bỏ do router/filter/projection |Trace câu→task→nguồn→điều kiện→kết luận; dòng/chunk nhiều không chứng minh đủ căn cứ. Ghi phần thiếu thật và khả năng dùng lại trước chọn gói thu thập |
|3 — bổ sung đúng nguồn và đo đáp án |Discovery→relevance→source validation, dùng schema canonical có sẵn. Gieo hạt mới dùng nảy mầm; phun phải biết chất/mục đích; bón/tưới cần đúng căn cứ riêng |Cùng câu/clock/snapshotWeather, hai version kho cóhash; review ý được hỗ trợ, số/giờ/đơn vị, phạm vi, unsupported actions/false refusal; không tự tạo gold hoặc bỏ ca khó |
|Weather — giữ và phát triển có đối chứng |Ablationloss3seed/51epoch đã kết luận giữ baseline. Weather tiếp tục là nhánh cốt lõi cấp dữ liệu cho mọi task |Chỉ mở ứng viên sau chẩn đoán lỗi mưa/protocol; cùng validationcohort/metricguardrails, không chạy lại lượt cũ hoặc chọn theo test |

Không đổi mã phục vụ, prompt, K6, E5/BGE hoặc modelWeather trong lượt audit này.
Phần trước khuyên thu nảy mầm trước đã được thay bởi thứ tự này; các số liệu
review nguồn K vẫn giữ nguyên. Nảy mầm/RH là backlog hợp lệ theo đúng task,
không bỏ nhưng không tự xếp đầu chỉ để đủ ma trận50. Chưa sửa Word.


## Nguyên tắc dữ liệu: liên kết bằng chứng giữa các tài liệu

Bổ sung05/12/2026 theo làm rõ của người dùng. **Không yêu cầu một tài liệu có
đủ tuổi cây, toàn bộ giai đoạn và tất cả nhiệt độ/RH/hướng dẫn chăm sóc.** Mỗi
nguồn có thể đóng góp một phần. Tuổi là một cách hỗ trợ xác định giai đoạn,
không phải trường bắt buộc để tiếp nhận mọi tài liệu hoặc mọi tham khảo.

Ví dụ cấu trúc, không phải số liệu canh tác đã được xác minh:

```text
Thông tin cây tại ruộng
  → định nghĩa/tiêu chí giai đoạn trong tài liệu A
  → ánh xạ giai đoạn tương thích của cùng cây trong tài liệu B
  → điều kiện nhiệt độ/RH hoặc thực hành mà B thực sự nêu
  → đối chiếu Weather và yêu cầu công việc
```

A có thể nêu ba giai đoạn và cách nhận biết; B chỉ nêu điều kiện của một trong
các giai đoạn đó, không ghi ngày tuổi. Vẫn kết hợp được nếu định nghĩa phù hợp.
Nhận giai đoạn bằng dấu hiệu thực tế có nguồn cũng không đòi ngày tuổi. Nếu
chỉ biết tuổi thì dùng nguồn thật sự có ánh xạ tuổi–giai đoạn, giữ đúngDAS/DAT/DAC;
không tự chia đều chu kỳ thành ba khoảng để điền tuổi. Người dùng hỏi tham
khảo về một giai đoạn có thể được trả lời bằng nguồn giai đoạn đó, không cần
xác nhận cây của họ đang ở giai đoạn đó mới cho xem kiến thức tham khảo.

Ánh xạ dựa trên định nghĩa/dấu hiệu và phạm vi, không dựa riêng vào số thứ tự
“giai đoạn1/2/3”. Một giai đoạn rộng ởA có thể chỉ bao phủ một phần giai đoạnB;
không ép thành tương đương hoàn toàn. Giữ đúng loài, mục tiêu lấy lá/hạt, hệ trồng
và điều kiện giống/môi trường liên quan. Khác giống/vùng không tự động vứt nguồn:
giữ được làm tham khảo với phạm vi, đánh dấu mức chuyển giao chưa xác minh;
không tự nâng thành ngưỡng thao tác đã áp dụng cho ruộng.

Mỗi kết luận ghép phải truy được hai mắt xích: fact/evidence/locator/version của
A cho phần nhận giai đoạn và củaB cho phần điều kiện. Bản ánh xạ riêng lưu lý do,
phạm vi, trạng thái review và quan hệ tương đương/một phần/chưa rõ. Không chép
mốc tuổi củaA vào phát biểu gốc củaB rồi ghi nhưB đã công bố. Không suy độ ẩm
không khí từ ẩm đất, hoặc coi nhiệt độ cố định của một xử lý là khoảng tối ưu.

**Repo đã có nền tảng:** `fact_semantic_mappings` và stage projection trong
`pipelines/knowledge/crop_knowledge.py`; định nghĩa hình thái, quan sát tuổi và
điều kiện môi trường được tách trong `backend/app/services/agronomy/lifecycle.py`.
`resolve_lifecycle` kiểm hình thái trước, có đường không cần tuổi khi có bằng
chứng hình thái phù hợp. Điều này chưa chứng minh mọi liên kết liên tài liệu
đã được xây/kiểm đúng; đường so sánh môi trường củaDecision còn dùng stageID và
điều kiện nguồn nên cần kiểm đúng liên kết khi tích hợp.

**Cách đo khi hiện thực:** cùng câu hỏi, nguồn và quan sát ruộng; bộ ca gồm nguồn
A/B khác nhau, B không có tuổi nhưng có giai đoạn, A/B chia giai đoạn khác độ
chi tiết, thiếu ánh xạ và mâu thuẫn. Kiểm đúng nguồn/đơn vị/phạm vi, giữ hai
citation, không tạo tuổi/ngưỡng và không từ chối nguồn hợp lệ chỉ vì thiếu tuổi.
Đây là bổ sung yêu cầu dữ liệu cho luồng hiện hành, chưa phải một lần thay mã
hoặc tuyên bố đã hoàn tất đối chiếu liên tài liệu. Thứ tự hiểu công việc người
dùng → rà bằng chứng → chọn can thiệp dữ liệu vẫn giữ nguyên.

## Mốc đã hoàn tất: audit vai trò nguồn K; thứ tự dữ liệu bên dưới đã được điều chỉnh

05/12/2026. Báo cáo: `reports/development/20261205_cutoff_roles_results01/RESULTS.md`.
Đã dùng lại500 packet, tái dùng50 baseline và ghép64 đầu vào khác bằng mã hiện
hành;109/109 lượt claim có review nguồn theo câu. Không API/E5/BGE/retrieval mới.
K1–3 mất căn cứ trực tiếp; K4 giữ29/29 nhưng thiếu một tham khảo có điều kiện;
K5–10 cùng đầu vào/đáp án trong50 câu. **Giữ K6, không khẳng định tối ưu.**
Đây là audit vai trò nguồn của cùng agent, không phải điểm chuyên gia/chín tiêu
chí đáp án cuối. Không dùng phần review còn chưa đo làm lý do mở thêm grid K.
Đã đọc11 đáp án liên quan lệch tác vụ/phép đo: giới hạn đang hiển thị, chưa thành
đáp án đầy đủ. 27 test evaluator đạt. Vòng đọc hiểu trước50/50 đã đóng, không chấm lại.

| Thứ tự tiếp theo | Lỗi/căn cứ đã quan sát | Làm gì | Đo và chốt thế nào |
| --- | --- | --- | --- |
|1 — nguồn nảy mầm |4 câu xà lách/rau muống cạn/ngò/cải cúc chỉ có nguồn sinh trưởng chung |Discovery không khóa domain; relevance rồi source validation; giữ loài, hệ, giai đoạn, đơn vị, locator/hash và điều kiện |Chỉ nhập nguồn đã qua kiểm; replay cùng50, đếm căn cứ đúng câu hỏi mới, số/đơn vị/phạm vi sai và hồi quy; chưa có thì giữ thiếu |
|2 — RH cây con |5 câu chưa có căn cứ riêng giai đoạn; nguồn chung không lấp gap |Tìm đúngRH không khí và cây con; không đổi%ẩm đất thànhRH |Cùng bộ50 và snapshot phiên bản mới; báo cả missing/nguồn xung đột, không tự sinh ngưỡng |
|3 — đo tác động cuối khi dữ liệu đã đổi |Role nguồn không tự chứng minh chất lượng đáp án |Chấm rubric đã khóa trên các đáp án thay đổi, giữ nhãn cũ chỉ khi đúng hash/phạm vi |Nêu mẫu số, win/tie/loss/unknown, lỗi nghiêm trọng; không nhân114 nhóm thành500 câu |
|Weather — giữ kết quả đã chốt |Ablation3seed/51epoch: RMSE−0,48%,MAE+10,38%,CI chứa0 |Giữ baseline; chỉ mở thí nghiệm mới sau chẩn đoán lỗi mưa và protocol riêng |Không huấn luyện lại lượt cũ; mọi ứng viên dùng validation cùng cohort và guardrails, không chọn bằng test |

Queue chi tiết10 câu: `reports/development/20261205_cutoff_roles_results01/data_gap_queue.csv`.
Các dòng “review K pending” ở mốc cũ vẫn phản ánh chưa đo đủ chất lượng cuối;
không phải audit nguồn còn chưa làm. Các bảng kế hoạch phía dưới là lịch sử;
bảng hiện hành này chốt thứ tự mới. Chưa sửa Word, không đổi phục vụ.


Chốt phạm vi ngày **05/12/2026**, Asia/Saigon. Luồng hệ thống là **Weather + Agricultural RAG + Farm Context → Decision → diễn đạt → giao diện**. Mục tiêu là đầu ra đúng căn cứ, phù hợp tác vụ và người dùng hiểu được; không phải thay mọi công nghệ hoặc tối đa một chỉ số truy xuất.

**Cập nhật mới nhất:** xem `reports/development/20261205_task_groups_results01/RESULTS.md`.
Đã hoàn tất sửa5ca khó đọc của vòng v6: tách dự báo/chăm sóc/số liệu/nhánh đã
quan sát ngập, gắn điều kiện nguồn đúng hướng dẫn, nhóm riêng dạng rau thu hoạch
và sửa nhãn hiển thị đúng PDF tổng hợp Hưng Yên. Cùng50 development,45→50 dễ đọc
theo cùng Codex;9 thân đổi,27 chỉ đổi tên nguồn,14 toàn văn giữ nguyên; không hồi quy.
305 kiểm thử đạt. Số/citation/canonical nguồn/Weather/Engine giữ nguyên, không API/E5/BGE.
`closed_cases.csv` đóng cả5ca; không còn hàng đợi đọc hiểu của bộ50 này. Đây là
nghiệm thu trên dữ liệu đã dùng để sửa, không phải độ chính xác chuyên môn hay
held-out. Tổng thân tăng61ký tự; không khẳng định mọi câu ngắn hơn.

Luồng Weather + RAG + Farm Context → Decision giữ nguyên. Weather vẫn giữ baseline,
không chạy lại ablation. Phần test độc lập/nhãn chuyên môn và review nội dung K
đã lưu là các giai đoạn riêng trong kế hoạch nghiên cứu, chưa được hoàn tất bởi
phép đo đọc hiểu này. Không tự mở thêm grid hoặc chạy vector. Chưa cập nhật Word.

**Mốc v5:** xem `reports/development/20261205_source_scope_results01/RESULTS.md`.
V5 sửa đúng phần review bón phân, phân biệt dạng cải trong nguồn thu và dịch metadata;
cùng50 câu,43→44 dễ đọc theo cùng Codex,3 đáp án đổi,47 giữ nguyên, còn6 FAIL.
295 kiểm thử liên quan đạt; nguồn/Weather/Engine/K giữ nguyên, không API/E5/BGE.
`remaining_case_triage.csv` nêu lỗi và bước xử lý của từng ca; queue riêng ghi4 claim
cần kiểm tiêu đề/chương tài liệu. Ưu tiên vòng sau là câu hỏi tưới: ưu tiên thông tin
ruộng cần bổ sung, không tự bổ sung phép đo ẩm/ET thiếu trong nguồn. Nhóm che chắn
cần projection đúng tác vụ, giữ điều kiện trước mưa khác với đã quan sát ngập.
Giữ các kết quả và unknown chuyên môn cũ; không gọi44/50 là accuracy nông nghiệp.

**Kết quả Weather và mốc v4:** xem `reports/development/20261205_fertilizer_weather_results01/RESULTS.md`.
Đã nhận đủ3seed/51epoch Weather: RMSE mưa primary giảm0,48% nhưng MAE tăng10,38%,
CI chứa0 và các guardrail xấu đi; giữ baseline, không chạy lại lượt này. Nông nghiệp
v4 cùng50 câu:40→43 dễ đọc theo Codex,5 câu đổi,45 giữ nguyên, còn7 FAIL; không đổi
nguồn/Weather/Decision/K. Ưu tiên tiếp là nội dung lệch tác vụ và review K nhỏ đã lưu.

**Mốc chuẩn bị trước khi nhận kết quả:** xem `reports/development/20261205_round3_handoff01/RESULTS.md`.
Điều kiện thu hoạch/lịch bón đã gắn theo nguồn; cùng50 câu, dễ đọc38→40 theo Codex,
còn10 FAIL, thân câu dài thêm1.720 ký tự. Một runner ablation loss mưa đã hiện thực,
đóng gói Kaggle và kiểm thử fixture; chưa có training/sai số ứng viên. Cohort đối
chứng common-L28 train9.274/validation1.404, model history8 và scalerL28_H60.
Hướng dẫn chạy ở `reports/development/20261205_round3_handoff01/RUN_VI.md`.

**Mốc trước đó:** xem `reports/development/20261205_continuation01/RESULTS.md`.
Đã triage13 ca, sửa3 câu, dễ đọc37→38/50 và còn12 FAIL; không đổi nguồn/Weather/Engine.
Đã audit mưa train/validation trên **common cohort L28/H60** của model gốc:9.274/1.404
origins, scaler L28_H60, QC/split qua gate. Xác nhận đầu ra mưa softplus và loss Huber,
không log-transform target mưa; chưa training hoặc cải thiện dự báo. Các số13 FAIL và
native-L8 train9.334 phía dưới ghi trạng thái/kế hoạch ban đầu, không phải cohort để
đối chứng training gốc. Bước tiếp vẫn là context/content review và một thí nghiệm
mưa đã khóa, không mở lại grid hoặc chạy lại vector.

Đây là kế hoạch hiện hành thay cho phần “bước tiếp theo” trong các báo cáo cũ. Kết quả cũ bất biến. Hồ sơ kiểm tra lần này: `reports/development/20261205_project_checkpoint01/`; kết quả và phương pháp tổng hợp: `reports/development/20261205_project_plan01/RESULTS.md`.

## Quy trình chung cho mọi thay đổi

1. **Nêu lỗi quan sát được:** mã câu/origin, dữ liệu nguồn, đầu ra thực, phạm vi lỗi. Chưa biết nguyên nhân phải ghi giả thuyết, không mặc định do embedding, chunk hay model nhỏ.
2. **Định vị tầng gây lỗi:** dữ liệu có chưa → nguồn và điều kiện đúng không → có qua lọc không → thứ hạng nào → còn đủ ngữ cảnh không → Decision xử lý đúng không → lời đáp có làm sai nghĩa không. Weather kiểm dữ liệu/interval/mask, rồi phân rã lỗi theo biến và lead riêng.
3. **Khóa phép đo trước sửa:** input/hash, cohort, clock, source/model/code, baseline, một ứng viên, metric chính và chiều tốt, tiêu chí an toàn, giới hạn tài nguyên và đầu ra. Chỉ loại K/cấu hình khi có lý do ghi trong bảng quyết định.
4. **Chỉ thay tầng có bằng chứng lỗi.** Giữ các tầng còn lại. Cache theo toàn bộ input có ý nghĩa; lưu mỗi kết quả ngay, không gọi lại để lấy điểm đẹp.
5. **Đo và giải thích cả chiều xấu:** cùng mẫu, metric chính và guardrails, thắng/hòa/thua, excluded, unknown, chi phí/độ trễ đúng tuyến. Không cộng MAE, Recall và PASS thành một “accuracy hệ thống”.
6. **Quyết định GO/NO-GO/giữ baseline:** nêu cụ thể điều đã tốt hơn và điều chưa chứng minh. Đẹp văn không bù lỗi liều lượng, số liệu, nguồn hoặc phạm vi.
7. **Chạy tích hợp sau khi khóa ứng viên.** Development dùng sửa lỗi không trở thành held-out mới. Nếu không có bộ nghiệm thu độc lập, công bố đúng giới hạn; không tự đặt lại tên để có test đẹp.

## Thứ tự thực hiện từ bằng chứng hiện có

| Thứ tự | Công việc và lý do làm lúc này | Phép đo / đầu ra | Điều kiện hoàn thành và quyết định |
| --- | --- | --- | --- |
| **0 — đã làm** | Khóa trạng thái toàn dự án, giữ kết quả cũ; đo mọi K1–10, kiểm khả năng dữ liệu Weather | Hai audit K riêng; 500 tổ hợp hiện hành; snapshot/checksum, `weather_readiness.json`, `data_task_gaps.csv` | Có bằng chứng xác định việc đã đo/chưa đo; không chọn K hoặc train theo phỏng đoán |
| **1 — làm tiếp ở nhánh nông nghiệp** | Đọc/chấm các đầu ra khác biệt đã lưu, gắn lỗi với nguồn/Decision/cách diễn đạt; ưu tiên 13 câu vẫn khó đọc và 10 câu có gap điều kiện số/giai đoạn. Đây là lỗi đang đo được, tăng K không tự chữa | Gói chấm có nguồn + rubric chín tiêu chí; verdict/quote/reason/hash; bảng nguyên nhân theo case; bản sửa nhỏ nhất ở đúng tầng | Chấm hết phần phạm vi đã khóa hoặc công bố đầy đủ missing; không coi thiếu nhãn là âm. Các lỗi nghiêm trọng phải được xử lý trước khi promote |
| **2A — nông nghiệp** | Sửa nguồn/projection khi làm mất điều kiện; bổ sung đúng khoảng kiến thức còn thiếu nếu có nguồn phù hợp; sửa 13 câu dài ở tầng trình bày nếu bằng chứng đã đủ | Cùng 50 câu, source-condition retention, task evidence sufficiency, unsupported actions và readability; giữ raw quote | Có thêm task được hỗ trợ hoặc lỗi được sửa, không sinh ngưỡng/liều mới. Chưa tìm được nguồn vẫn trả lời thiếu, không ép đủ ma trận |
| **2B — Weather, tiến hành song song với 1/2A** | Phân tích train/validation về đuôi mưa, biến đổi đầu ra, QC và interval; chuẩn bị một can thiệp cho hạn mưa yếu. Không chờ đủ các ngày ERA5 mới | Train/validation lịch sử có 9.334/1.404 origins L8/H60; audit dữ liệu + metric theo lead; khóa một giả thuyết và metric trước chạy | Chọn ứng viên bằng validation; không chọn loss/threshold từ test đã xem. Nếu không xác định được can thiệp có căn cứ, giữ model và ghi nguyên nhân |
| **3A — RAG/context** | Với dữ liệu đúng, kiểm đủ bằng chứng và nhiễu rồi chọn context/K cho tuyến cụ thể; nếu mất nguồn do filter/routing thì sửa filter trước | K1–10; Recall/nDCG trên cùng qrels; chấm đáp án cuối: đủ căn cứ, đúng phạm vi, mâu thuẫn, lặp, độ hiểu; tài nguyên | Không tăng lỗi nghiêm trọng; lợi ích trên task cuối phải có bằng chứng. Các K tạo cùng đầu ra dùng chung một nhận xét, không nhân số mẫu |
| **3B — Weather** | Chạy một ứng viên mưa đã khóa sau 2B; so với baseline cùng cohort | RMSE lead đích ↓; MAE ↓, abs(Bias) ↓; POD/CSI/FAR; kiểm lead ngắn/các biến khác, coverage. Có xác suất thật mới tính Brier/pinball/PICP/width | Không promote chỉ vì MAE trung bình tốt. Nếu fail guardrail hoặc chưa có cải thiện đủ rõ trong phạm vi đo thì giữ baseline |
| **4 — công nghệ có điều kiện** | Chỉ thử chunking, embedding, reranking hoặc model/prompt mới khi có lỗi được truy tới đúng tầng | Ablation đúng một tầng, giữ documents/questions/snapshot/budget; metric tầng + câu trả lời cuối | Tầng nào chưa có bằng chứng gây lỗi thì tạm giữ. Không chạy lại E5/BGE chỉ để có lượt mới |
| **5 — tích hợp và sử dụng** | Kiểm cả đường truyền Weather → Decision → lời đáp và người dùng hiểu kết quả | Shared component run + matched compare; tác vụ có căn cứ, false refusal, API error/latency, đơn vị thời gian, fresh/stale/missing, nguồn; UI trên desktop/mobile nếu có thay UI | Phần mềm pass tách riêng chất lượng nông học. Khóa phiên bản, thông tin rollback và bộ nghiệm thu; chưa có đánh giá sử dụng thật thì không gọi là farmer usefulness đã chứng minh |

Thứ tự 1/2A không bị chặn bởi 2B, và Weather không bị hạ ưu tiên do các lần chấm RAG. Phép so K hiện tại đã đóng snapshot; sửa 13 câu ở run khác sẽ không làm mất phép so trước đó.

## Mỗi thành phần đang giữ gì và chỉ đổi khi nào?

| Thành phần | Bằng chứng / trạng thái hiện tại | Đánh giá khi đổi | Quyết định hiện hành |
| --- | --- | --- | --- |
| Weather điểm | Có thực nghiệm lịch sử; mưa MAE tốt hơn đối chứng nhưng RMSE yếu ở một số lead; ssr cũng không thắng mọi chỉ số | MAE/RMSE/Bias theo biến, lead, cùng mask, event counts; kiểm interval và split | Giữ kết quả thật; ưu tiên chẩn đoán mưa, không thay cả TCN |
| Xác suất | Có phân vị/xác suất lịch sử, hạn chế mưa lớn | Brier, reliability/coverage, pinball, PICP80 cùng width; không tối đa coverage bằng khoảng vô hạn | Không lấy forecast point hoặc ba quantile giả làm toàn distribution; chỉ dùng score có đầu ra thật |
| Data nông nghiệp | 92 dòng gap toàn kho trong hồ sơ cũ; trên frozen50 hiện có 10 câu có gap điều kiện, không phải 92 câu mới cần chạy | Hợp lệ nguồn, giữ loài/hệ/giai đoạn/đơn vị/điều kiện, đủ căn cứ cho task; nhãn người/AI ghi rõ | Discovery → relevance validation → source validation, không whitelist miền cứng; không crawl đại trà để tăng số tài liệu |
| Chunking | Chín cấu hình cũ có coverage nguồn/section khác nhau; chưa kết luận phương án tốt nhất | Source-span containment và condition retention; retrieval/answer quality cùng corpus, tokenizer/model, budget | Chỉ đổi khi thấy mất điều kiện/bảng/quan hệ do cắt hoặc truncation; không chọn từ số chunk |
| Embedding | E5 đã chạy và lưu vector | So mô hình trên cùng text/pool/questions với Recall/nDCG, chi phí và ngôn ngữ thực | Giữ; không encode lại nếu text/model không đổi |
| Retrieval/K | Đã đo mọi K1–10 ở snapshot cũ A–E; hiện hành 50 câu K5–10 cho đáp án giống nhau | Đủ căn cứ, đúng phạm vi, nhiễu/mâu thuẫn, task cuối cùng; K là trần | K10 chỉ là lựa chọn retrieval nghiên cứu cũ. Không tự đổi serving; K5 bằng K10 trên frozen50 không chứng minh K5 tối ưu toàn corpus |
| Reranking | D/E đã có scores; tại K6 nDCG của E không cao hơn D, MRR thấp hơn, Recall hơi cao hơn | Cùng candidate set, before/after ranks; MRR/nDCG, ca kém đi, câu trả lời và latency | Không tự promote BGE do đã chạy GPU hoặc tên công nghệ; không chạy lại cặp đã có |
| Ghép ngữ cảnh | Có nguồn/điều kiện được giữ nhưng một số câu dồn quá nhiều nội dung | Required evidence, loài/hệ/giai đoạn, loại trùng, xử lý mâu thuẫn, không làm rơi giới hạn; token thật theo tuyến LLM | Ưu tiên đủ bằng chứng và xếp thông tin đúng task, không bắt đủ số K |
| Decision | Ablation lịch sử 150/150 quyết định full giống weather-only; có bổ sung lời giải thích nhưng chưa có independent agronomic accuracy | Supported action, false permission/refusal, thiếu đầu vào, mốc DAS/DAT/DAC, ablation câu trả lời cuối | Không gọi “RAG làm quyết định chính xác hơn” từ số câu có thêm giải thích; giữ gate, truy nguyên lỗi trước |
| Diễn đạt / system prompt | Cách diễn đạt quy tắc 17→37/50 dễ đọc theo Codex; 13 FAIL. Prompt cũ có 16 tốt/38 hòa/13 kém trong subset 67, chưa promote | Chín tiêu chí có nguồn, trước/sau, severe errors riêng; readability không thay correctness | Giữ bản sửa quy tắc đã đo; không nhầm với đổi system prompt. Không dùng model mạnh hơn để lấp dữ liệu thiếu |
| Vận hành | Có monitoring/code, chưa có phép đo mới chứng minh hiệu quả phục vụ trong checkpoint này | API p50/p95, lỗi, freshness, missing, failover identity, log/trace; đo cùng máy/tải | Không ghi có Prometheus là đã có model monitoring; giữ dự báo–tham chiếu để đo khi phù hợp |

## Quy tắc chấm câu trả lời và tránh nhiễu do nhiều nguồn

Gói chấm chứa câu hỏi, câu trả lời, nguồn nguyên văn, điều kiện áp dụng, Weather và clock. Chín tiêu chí gồm đúng trọng tâm, đủ căn cứ, số/thời gian/đơn vị, citation support, đúng cây/giai đoạn/hệ trồng, nhiễu/lặp, mâu thuẫn chưa xử lý, hành động vượt căn cứ và dễ hiểu. Mỗi tiêu chí dùng PASS/FAIL/NOT_VERIFIABLE/NOT_APPLICABLE với quote và lý do; chưa có chứng cứ không tự chấm FAIL hoặc 0.

Mã gói không ghi K; bảng nối K/source/hash lưu riêng. Đây chỉ là che nhãn cấu hình, không bảo đảm người chấm không suy ra K từ văn bản. Codex cùng agent phát triển không trở thành reviewer độc lập chỉ nhờ đổi mã. Exact model snapshot không biết thì ghi `NOT_AVAILABLE`; điểm AI không gọi là độ đúng chuyên gia. Có thể chấm offline bằng nội dung đã lưu, không bắt buộc API hoặc tài khoản mới.

Chỉ số task chính tổng hợp theo từng câu sau review: PASS khi đáp án đáp ứng yêu cầu có thể đáp ứng từ bằng chứng, đúng phạm vi và không thêm hành động/số liệu vô căn cứ; FAIL khi có lỗi được chứng minh; còn thiếu chứng cứ để kết luận thì NOT_VERIFIABLE. Báo rõ mẫu số có thể so trên cả hai phía và số unknown, không chỉ lấy những câu thuận lợi. Không biến một câu có giới hạn hợp lý thành sai vì nó chưa thể khuyến nghị tưới/bón; đồng thời kiểm false refusal khi thực sự có đủ bằng chứng.

Lỗi nghiêm trọng là sai số liệu/đơn vị/thời gian trọng yếu, liều/hành động không có căn cứ, sai cây/hệ/giai đoạn hoặc làm rơi điều kiện quyết định. Không bù lỗi nghiêm trọng bằng văn phong. Chưa có margin chi phí hoặc non-inferiority được xác lập nên không tự đặt mức % sau khi xem kết quả. Nếu không có lợi ích rõ về task, giữ baseline; nếu nhiều K cho đúng cùng đáp án thì ghi tương đương trên cohort, không tuyên bố một K thắng.

## Bằng chứng cần lưu sau mỗi bước

- Protocol và thời điểm khóa, input/code/config/model/source SHA256, môi trường và seed policy; không lưu `.env` hay secrets.
- Raw answer/prediction/source packet hoặc đường dẫn đã khóa; trường hợp cache dùng lại phải đối chiếu đủ input, không chỉ câu hỏi.
- Từng nhận xét/quote/verdict và provenance của giám khảo; lỗi/timeout/chưa chấm vẫn lưu, không âm thầm retry.
- CSV chỉ số, mẫu số/excluded/unknown, paired delta và cases xấu đi; hình khoa học màu từ số thật khi cần.
- GO/NO-GO và lý do, phần chưa chứng minh, thay đổi serving hay chỉ nghiên cứu; README cập nhật trách nhiệm và cách chạy.
- Weather tuân thủ thêm `docs/weather/WEATHER_AI_RESEARCH_REPORTING.md`; data-only không chạy training để lấp báo cáo, test không dùng chọn tham số.

Một checkpoint hoàn tất nghĩa là **công việc trong phạm vi đó có đủ hiện vật và kết luận**, không phải mọi thành phần của toàn dự án đã đạt. Việc kế tiếp cụ thể sau checkpoint này: **review các đầu ra khác biệt và nguyên nhân lỗi nông nghiệp; audit đuôi mưa/biến đổi trên train–validation lịch sử**, sau đó mới quyết định một thay đổi ở mỗi nhánh.

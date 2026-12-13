# Kế hoạch phát triển hệ thống hỗ trợ quyết định canh tác

## 13/12 — Bước 6: hoàn tất năm nhóm giám sát vận hành

**Nhu cầu/lỗi hiển thị:** CPU/RAM trước chỉ là tiến trình API, chưa có máy Windows/Docker, heartbeat/hàng đợi hoặc bộ đếm Gemini chi tiết. Người dùng yêu cầu làm hết phần giám sát còn lại. **Phạm vi/chọn sửa:** agent host read-only localhost, psutil và Docker CLI đúng project; worker pulse không đổi vòng tác vụ; attempt Gemini ở finally giữ retry/cancel; SQL queue read-only; Prometheus/Grafana/alert và tám tab UI dùng chung thiết kế admin. Không thay Weather model, retrieval, kế hoạch công việc, prompt hoặc model release. Lỗi một nhóm truy vấn giữ nhóm còn đọc được; alerts query lỗi không được coi không có cảnh báo.

**Đo/adoption:** GO_OBSERVABILITY_LOCAL, đã triển khai.38/38 backend/collector/runtime,238/238 hồi quy dựng lời đáp,33/33 frontend và typecheck/production build;68/68 browser desktop/tablet/mobile320–1440/reduced-motion, mất nguồn/stale/query lỗi/queue fixture. Ba scrape target UP,17 panel Grafana,27 rule hợp lệ và ba nhóm fixture Promtool đạt; agent logon task Running. Snapshot18 container,2 heartbeat Surface mới, ba worker cũ dừng được giữ. Không chạy train/promote/chat hoặc bật worker cũ để tạo số liệu. Hồ sơ lỗi thử/ảnh/sourcehash/image trong [RESULTS](../../reports/development/20261213_observability_full01/RESULTS.md).

**Kiểm hệ thống/giới hạn:** shared scorecard PostgreSQL read-only đạt cùng cohort đối chứng,100 RAG+450 Decision, giữ16 source_text_present chưa đạt trùng nguyên danh sách đối chứng.47 chỉ số không đổi,28 không có; năm chênh lệch đều latency, gồm hai tăng; không suy hiệu quả hay độ đúng từ tải máy khác nhau.50 văn bản canonical/provenance không đổi. Không chấm lại nhãn nông học cho tưới/tiêu/phân/phun/gieo-cấy/thu/bố trí công việc. Lỗi driver host được lưu và chạy lại trong image backend; browser sửa giả định một backend và chờ render khi đổi cửa sổ, không sửa production để ép ca kiểm đạt. Không còn phụ thuộc bắt buộc cho phạm vi giám sát này; SystemEvaluationFailed, bản AI cũ và ổ C gần đầy vẫn được báo đúng để xử lý riêng.


## 13/12 — Bước 6: bố trí lại trang Sự cố người dùng

Hệ con UI quản trị: chọn/tìm tài khoản trực tiếp, phạm vi24 giờ, lỗi/thành công theo trace, mở nhật ký và tách HTTP toàn hệ thống1 giờ. Thu gọn công cụ/link phụ, giữ API/quyền/model. Evaluator là browser live trước-sau trên route này và fixture tài khoản/lượt lỗi/thiếu metric, responsive/reduced-motion,3 test hợp đồng backend và33 hồi quy frontend. Không thay cohort hay điểm Weather/RAG/Decision. [RESULTS](../../reports/development/20261213_incident_workbench01/RESULTS.md) giữ ảnh, nguồn, kết quả và adoption.


**Chốt UI sự cố:** GO_UI đã triển khai local;34/34 kiểm browser,3/3 backend customer-experience,33/33 hồi quy frontend và typecheck/production build đạt.5 nguồn hợp đồng/Model/giám sát giữ checksum; không có mutation, train hay lời đáp mới. Desktop live rỗng cao hơn25px, mobile390 thấp hơn68px; chỉ dùng để mô tả bố cục. Không còn phụ thuộc UI bắt buộc trong yêu cầu trang này.

## 13/12 — Bước 6: giám sát vận hành theo lưu lượng và tài nguyên

Hệ con telemetry/API quản trị/UI giám sát. Phản hồi người dùng cho thấy màn hình dịch vụ/cảnh báo chưa đủ quản lý tốc độ request, thời gian xử lý, CPU/RAM, lượt gửi và hoạt động Weather. Vòng này bổ sung phạm vi request ứng dụng khác polling/health/scrape; in-flight theo ba scope; p50/p95 có bucket tới300 giây; CPU/RAM tiến trình API; bảng endpoint; đọc trạng thái IFS/ERA5/bản AI/dấu watcher theo whitelist. Trang mở bằng bốn biểu đồ thật, có tab luồng và giải thích cảnh báo. Khởi động lại Loki/Promtail/Grafana đã dừng; không khởi động scheduler cũ, tải dữ liệu, train hoặc thay model.

Evaluator: kiểm hợp đồng/query/missing/error bằng test backend, hồi quy frontend và browser 10 route cộng luồng giám sát thật/nguồn metric mất kết nối giả lập. `before_dashboard.json`/metrics và source được khóa trước sửa; đây là quan sát vận hành có clock tiến tự nhiên, không so tốc độ trước/sau trên hai bộ request khác nhau. Hồ sơ và adoption cuối ở [RESULTS](../../reports/development/20261213_monitoring_workbench01/RESULTS.md). Các cảnh báo chất lượng dữ liệu/bằng chứng còn có thể có hiệu lực; không che chúng hoặc nhận điểm UI là forecast skill.


**Chốt giám sát:** GO_TELEMETRY_UI đã triển khai local; 15/15 backend,33/33 hồi quy frontend và production build đạt. Sau kiểm hồi quy121/122 phát hiện tràn log tablet, sửa vùng nhãn hỗ trợ đọc màn hình trong bảng; bản cuối đạt32/32 kiểm giám sát trên desktop/tablet/mobile, mất metric và trace. CPU/RAM chỉ là tiến trình API. Chưa có mẫu request thực thì không tạo độ trễ giả. Chi tiết attempt, ảnh và image ở [RESULTS](../../reports/development/20261213_monitoring_workbench01/RESULTS.md). Vòng UI/telemetry này hoàn tất; trạng thái Weather cũ/chờ nguồn vẫn hiển thị đúng và là vấn đề vận hành riêng.

## 13/12 — Bước 6: hoàn thiện giao diện các trang Vận hành

Hệ con UI/UX quản trị. Người dùng đã chấp nhận trang Model/MLOps, yêu cầu làm tương tự cho Tác vụ, Dữ liệu thời tiết, Kho tri thức, RAG và Kiểm thử hỏi đáp. Thay đổi lần này tổ chức từng công việc: tìm/lọc/phân trang và thẻ tác vụ trên điện thoại; kiểm kê và lượt dự báo, mã kỹ thuật mở thêm; trạng thái RAG bằng tiếng Việt; tách hai nhóm duyệt, giữ bản nháp khi lọc; form quyết định riêng; cột nhập/bối cảnh/kết quả cho kiểm thử. Giữ logic, API, quyền, trạng thái duyệt và luồng Model đã chốt.

Evaluator là cùng recipe 10 route của vòng màu cộng các thao tác mới trên năm trang được yêu cầu; baseline trước sửa được giữ riêng. Ứng viên đầu 102/102, bản phân trang/rút cảnh báo 106/106 browser; sau đó chỉ đổi CSS màu chú thích và đạt thêm 29 kiểm bố cục đã tải dữ liệu/tương phản trên image cuối. 54 mẫu màu thấp nhất 5,81:1; 33 hồi quy frontend và build/typecheck đạt. GO_UI đã triển khai local; không còn phụ thuộc UI bắt buộc. Những trang cao hơn/bộ ảnh từng còn skeleton được ghi rõ trong [RESULTS](../../reports/development/20261212_operations_workbench01/RESULTS.md). Không dùng số kiểm UI để chấm Weather/RAG/Decision hoặc toàn bộ Bước 6.

## 12/12 — Bước 6: màu trạng thái và điểm cần chú ý của quản trị

Hệ con UI/UX quản trị. Sau vòng chia bố cục, người dùng vẫn thấy quá nhiều vùng trắng và khó nhận ra việc cần chú ý. Vòng này giữ bố cục và tương tác, thêm xanh lam cho dữ liệu/thiết lập, xanh lá cho lựa chọn và trạng thái kết nối, vàng cho thiếu mẫu/cảnh báo, đỏ cho lỗi. Trạng thái vẫn có chữ/biểu tượng; không diễn giải màu như điểm chất lượng model. Cảnh báo chưa đủ dữ liệu được đưa lên trước các trường ngày. Shared header/form/tab và tone metric áp trong admin; public routes giữ nguyên.

Evaluator: cùng recipe 10 route/viewport của vòng trước, dữ liệu UI đã có, kiểm thêm nền theo trạng thái, vị trí cảnh báo và tương phản chữ thực tế. Bản cuối đạt 70/70 browser, 33/33 hồi quy frontend và typecheck/build; 18 cặp màu đo được thấp nhất 5,51:1. GO_UI, đã triển khai local và chốt vòng màu. Các ảnh và attempt được lưu riêng; UI live không phải cohort đo forecast skill. Kết quả và giới hạn tại [RESULTS](../../reports/development/20261212_admin_status_color01/RESULTS.md). Không thay Weather/RAG/Decision, tập train/test, API hoặc cổng áp dụng; không có phụ thuộc UI bắt buộc, không mở thêm vòng nguồn/huấn luyện để chốt thay đổi màu UI.

## 12/12 — Bước 6: tổ chức lại UI các trang vận hành

Hệ con UI/UX quản trị. Phản hồi sau bản MLOps cho thấy nhiều đoạn giải thích cùng hiện, các thao tác thiếu phân cấp dù đã có card lớn. Thay bằng các ô tóm tắt, tab theo nhiệm vụ, khối form có tiêu đề và phần mở thêm cho chi tiết. Áp dụng chung cho tiêu đề/card, tổ chức lại Model, Weather, tài liệu/tri thức, giám sát, tác vụ, người dùng và biểu mẫu kiểm thử. Giữ quyền, endpoint/payload, trạng thái duyệt và các cổng model.

Evaluator là kiểm trình duyệt trước/sau cùng route/viewport và dữ liệu đã có, phép đo chiều cao/chữ chỉ để mô tả mật độ UI, không là điểm hữu ích hoặc độ đúng nông học. Đã đạt65 kiểm browser/10 route,33 hồi quy frontend và build/typecheck; giữ giá trị chọn ngày/xác nhận MLOps bằng fixture riêng, có desktop/tablet/mobile/reduced-motion. Model1440 giảm phần mặc định601→238 chữ,1968→1242px; Tác vụ và form kiểm thử cao hơn do thêm phân nhóm, không che non-improvement. GO UI đã triển khai local; vòng bố cục hoàn tất. Kết quả, ảnh, giới hạn và image tại [RESULTS](../../reports/development/20261212_admin_workspace_layout01/RESULTS.md). Chưa có nghiên cứu người dùng độc lập; không chấm lại Weather/RAG/Decision hoặc nhận toàn Bước6 đã đạt từ sửa giao diện.

## 12/12 — Bước 6: MLOps quản trị theo dữ liệu và lựa chọn cố định

Hệ con MLOps/admin UI: bổ sung kiểm kê tổng mốc duy nhất, chọn khoảng ngày UTC trong kho ERA5 mới, xem số mẫu và ba tập, xác nhận trước khi enqueue, lưu selection/cohort và bảng MAE/RMSE/Bias cùng các cổng chưa đo. Worker kiểm drift trước/trong snapshot và sau tối ưu; không lấy validation/test lịch sử làm train, không tự train/promote. Model/route tư vấn không đổi; không nhận phần UI là tăng forecast skill hay lời khuyên nông nghiệp.

Baseline là màn hình chỉ có tổng kho và nút chạy toàn kho. Phạm vi nghiệm thu mới: thao tác chọn/chạy/đọc so sánh ứng viên, kiểm phần mềm và trình duyệt trên dữ liệu thực 13 ngày/52 mốc mới, cùng biên nhận; trạng thái đủ dữ liệu/kết quả được kiểm bằng fixture riêng. Cấu hình chia hiện hành cần tối thiểu92 ngày liên tục để ba tập có mẫu sau purge, chưa đủ để khẳng định cỡ mẫu nghiên cứu. Tổng kho18.431 mốc không đồng nghĩa18.431 mẫu train.

[RESULTS](../../reports/development/20261212_mlops_operator_flow01/RESULTS.md) ghi27 ca backend,26 kiểm trình duyệt đạt, build/33 hồi quy frontend, snapshot, ảnh và image đã triển khai local. Host/Docker cùng selectionID, worker online, không có job thật. GO cho giao diện và luồng ứng viên; NO-GO cho áp dụng ứng viên vào serving: luồng hiện tại chỉ so một trọng số gốc, chưa có so tổ hợp ba trọng số, prospective IFS/mưa/hiệu chuẩn và gói phát hành/shadow/rollback/phê duyệt thực. Đây là phụ thuộc kỹ thuật còn lại đã hiện trong UI, không gán thành thiếu nhãn RAG hoặc tự bỏ cổng để bật nút.

## 12/12 — Bước 6: hoàn thiện hình kiến trúc trong báo cáo IUH

Hệ con tài liệu: đã thay Hình 4.1 và viết rõ ba đoạn Mục 4.1 trên đúng bản IUH người dùng cập nhật. Hình tách ba phần Weather, tri thức và tư vấn; hiện rõ ba tầng, nguồn dự báo giờ riêng, RAG chọn bằng chứng, Gemini sắp mã và máy chủ kiểm/dựng. Baseline150 trang, bản mới151; 63 bảng và văn bản ngoài ba đoạn giữ nguyên, 34 media asset khác giữ SHA, 5 section/bìa giữ nguyên. Evaluator là so gói Word/nội dung và QA ảnh, không đo model hay lời khuyên mới. [RESULTS](../../reports/development/20261212_report_architecture_finish01/RESULTS.md). GO bàn giao bản Word đã xuất/kiểm trang; không đổi serving và không còn phụ thuộc tài liệu trước bàn giao.

## 12/12 — Bước 6: chốt hình kiến trúc cho slide

Hệ con tài liệu: sửa ảnh slide để nguồn dự báo giờ, bản ghi chuẩn hóa và bằng chứng RAG cùng đi vào Context Builder; giữ TCN ở nhánh Weather riêng, nêu đúng ba tầng suy luận và Gemini chỉ sắp mã câu trước bộ kiểm máy chủ. Đã đọc ảnh cuối và xóa hai connector sai của bản dựng đầu. Không sửa model/runtime/cohort hoặc số đo; evaluator là đối chiếu hình với mã/báo cáo và kiểm ảnh, không đánh giá nông học. [Kết quả và ảnh](../../reports/development/20261212_architecture_slide_correction01/RESULTS.md). GO bàn giao PNG, không sửa deck gốc; không còn phụ thuộc hình trước bàn giao.

## 12/12 — Bước 6: hoàn tất rà soát khoa học của báo cáo

Hệ con: tài liệu học thuật và phân tích bằng chứng đã lưu. Đã chốt báo cáo 143 trang/8 chương và tóm tắt 2 trang, thay bản 133 trang về diễn giải. Phần dữ liệu phân biệt kho chuẩn hóa, PostgreSQL và catalog phục vụ; phần RAG nêu cơ chế và ngân sách truy xuất thực; phần Decision giữ ba tầng và phân biệt tham chiếu chung với riêng theo giai đoạn. Hai ca HTTP đi tới gói Gemini thực, payload khớp cache 2/2; chỉ dẫn và đầu ra `reason_ids` được giải thích đúng vai trò.

Đối chiếu 630 ô Weather: 522 giữ tại bảng chính/phụ lục, 108 ô lặp kiểm khớp rồi rút. Phân tích 76 bản ghi cũ: 70 hợp lệ gồm 8 văn bản khác và 62 giống thứ tự cố định, 6 dự phòng; không suy Gemini tốt hơn. Giữ kết quả 150/150 nhãn hành động như nhánh chỉ thời tiết và các hạn chế TCN50, giai đoạn, ngưỡng, lỗi hợp đồng. Không có nhãn độc lập, model call hay thay đổi serving mới.

Evaluator là kiểm mã/dữ liệu, bảo toàn bảng và QA trang, baseline 133 trang cùng cohort/clock/snapshot cũ; không nhận kiểm tài liệu thành tăng độ đúng nông học. [RESULTS](../../reports/development/20261212_thesis_scientific_balance01/RESULTS.md) và manifest ghi đầy đủ. Adoption: hoàn tất vòng tài liệu Bước 6, GO bàn giao hai DOCX; không tuyên bố toàn hệ thống đạt chất lượng ngoài ruộng. Không còn phụ thuộc tài liệu trước bàn giao; nghiên cứu độc lập là hướng tiếp theo đã công bố.

## 12/12 — Bước 6: làm rõ liên kết thời tiết–tri thức và system prompt

Hệ con: tài liệu học thuật. Bản trước chưa làm nổi bật chuỗi dữ kiện → mốc tuổi/giai đoạn → khoảng môi trường → điều kiện công việc, còn mô tả Gemini quá chung. Đã đối chiếu mã đang phục vụ: câu có căn cứ được tạo trước; Gemini chỉ sắp mã câu, bộ kiểm giữ đủ mã và máy chủ áp thứ tự nhóm. Viết rõ chỉ dẫn được ghép trong yêu cầu có cấu trúc, đầu vào nguồn RAG đã chọn, dạng phản hồi và dự phòng; không mô tả mô hình tự tạo ngưỡng hoặc lập luận nông học tự do.

Bổ sung sơ đồ 4.3, hai bảng quan hệ/ví dụ, tóm tắt và thảo luận. Ví dụ `saved66-02` dùng cùng dữ liệu đã khóa (ngò 16 DAS, 24,6–30,7°C, tham chiếu 10–30°C, lịch thúc hai 17–20 DAS), không tạo một ca đo mới. Báo cáo dùng tên gọi dự báo thời tiết theo giờ theo yêu cầu; không đổi dữ liệu giờ thành đầu ra TCN hoặc ERA5. Giữ kết quả ablation 150/150 hành động giống Weather-only và giới hạn nhãn AI, không suy hiệu quả nông dân đã kiểm thực địa.

Evaluator của lần sửa là so toàn bộ bảng Word và kiểm mô tả với mã hiện hành; không thay câu hỏi/clock/snapshot/baseline thực nghiệm. Có 60/62 bảng gốc giữ nguyên, hai bảng mô tả sửa tên/vai trò nguồn; thêm hai bảng giải thích, giữ mọi số Weather/RAG/lời đáp. Bản cuối 133 trang, danh mục đã cập nhật, QA sơ đồ/bảng/prompt đạt phạm vi tài liệu. Không train, gọi model hoặc đổi serving; không mở phép đánh giá khoa học mới. Không có hồi quy số đo qua phép so bảng, chưa có đánh giá hữu ích mới cho bất kỳ nhóm công việc nào.

Bằng chứng và adoption: [RESULTS](../../reports/development/20261212_weather_knowledge_contribution01/RESULTS.md), content checks và manifest trong cùng gói; reviewer Codex tác giả. Bản Word mới thay bản học thuật trước về phần giải thích, các báo cáo cũ giữ bất biến. Vòng tài liệu đã đóng, không còn phụ thuộc kỹ thuật trước bàn giao; nghiên cứu ngoài thực địa thuộc hướng tiếp theo đã nêu trong báo cáo.

## 12/12 — Bước 6: bỏ hướng dẫn repo khỏi báo cáo học thuật

Hệ con: trình bày báo cáo. Phản hồi mới cho thấy bản bàn giao vẫn chứa bảng đường dẫn train/đánh giá, lệnh chạy Python và tên tệp hồ sơ. Đây là sai phạm vi trình bày dù số đo không sai. Thay hai bảng phụ lục A/D bằng thiết kế thực nghiệm và phạm vi kết luận; sửa các đoạn hướng dẫn liên quan trong phương pháp, hướng phát triển và tài liệu tham chiếu nội bộ. Giữ hướng dẫn kỹ thuật ở hồ sơ phát triển riêng.

Đầu vào: bản Word 130 trang đã bàn giao ngày 12/12, SHA `c1f7bb390d0823ce346e303d4e98ebb07468de04060dbec56b2ccc4dabbf59f6`. Phép kiểm: 60/60 bảng ngoài A/D giữ nguyên, 36 đối tượng ảnh trong gói DOCX giữ byte gốc, không còn đường dẫn repo/tên script/lệnh chạy trong văn bản. Không tính lại hay thay số Weather/RAG. Bản mới tại `reports/development/20261212_academic_report_cleanup01/`; trạng thái xuất trang và nghiệm thu cuối ở RESULTS. Kết luận nghiệm thu cách trình bày của vòng trước được thay bằng bản sửa này sau QA; các kết quả khoa học và báo cáo nguồn cũ giữ bất biến.

## 12/12 — Bước 6: đưa kết quả đã khóa vào báo cáo Word

Hệ con được hoàn thiện là báo cáo thực nghiệm và đánh giá. Thay phần RAG tùy chọn cũ bằng luồng BM25/E5/Qdrant → RRF → BGE → nguồn tương thích → đối chiếu ba tầng → sinh có kiểm; phân biệt TCN kiểm ERA5 với dự báo giờ của tư vấn. Giữ toàn bộ nhóm công việc: tưới, tiêu, phân gốc, thuốc BVTV, phân lá, gieo/cấy, thu, che và phối hợp. Không thay serving hoặc dùng điểm tác giả để tuyên bố cổng chất lượng toàn hệ thống đạt.

Phép đo bổ sung dùng cùng ngân hàng xác suất, cohort 531 origin và mask của đợt 11/12: 40 dòng AUC/AP/ECE, 400 dòng reliability và 96 dòng CI Brier/Pinball; ten-bin cố định, block 30/60 ngày, 2.000 lần, seed 20261124. Brier/N/positive và tổng bin được đối chiếu 40/40 với bảng cũ, bốn fixture AUC/AP đạt. Mưa ≥0,1 mm/6 giờ ở hạn 6–24 giờ: AUC 0,8198, AP 0,8127, ECE 0,1175; Brier giảm nhưng không suy hiệu chuẩn tốt. ≥5 mm có CI chênh Brier chứa 0; ≥10 mm đầu hạn không khả dụng. Không huấn luyện hay chọn lại mô hình.

Báo cáo Word trình bày cách tạo từng bộ, nhãn 0–3 cho truy xuất, tám tiêu chí lời đáp 0/1/2, số mẫu bị loại, bảng từng thành phần và nhận định sau mỗi thí nghiệm. Giữ 16 lỗi hợp đồng cũ, 30/300 ca định tuyến Weather-only, ba nhận xét một phần và lượt dự phòng. Bản gốc không ghi đè; hình, bảng, code và mã kiểm tại `reports/development/20261212_thesis_revision01/`. Quyết định tài liệu và QA cuối xem `RESULTS.md`; các báo cáo đầu vào cũ giữ bất biến. Việc bàn giao báo cáo kết thúc vòng tài liệu này; đánh giá trạm/nhãn độc lập thuộc phạm vi nghiên cứu tiếp theo, không phải điều kiện trì hoãn bản giao.

## 11/12 — Bước 6: đo lại Weather đối chiếu ERA5, bỏ RAW/MOS khỏi bảng chính

Hệ con: evaluator và báo cáo Weather; không thay model, RAG, Decision hoặc chat v38. Theo yêu cầu, không crawl/download/train/inference; tính mới từ dự báo đã lưu của17 nhánh sau khi loại RAW_deaccumulated, RAW_processed, MOS_V14. ERA5 là reference, không là đối thủ có sai số0. Protocol khóa trước score;6 nhánh chính theo vai trò là persistence/daily persistence/climatology/LightGBM/TCN frozen/Surface TCN L8,11 biến thể còn lại vẫn có trong CSV. Không chọn mô hình theo cohort này.

Đầu vào frozen:531 mốc00UTC/ngày16/01/2025–30/06/2026,60 hạn6–360h,18grid,7target. Mask17 có4.014.360 ô, hơn mask20 cũ55.524; SHAcohort `ed190ee19a5e9b3a7b47dc23ac679ee71ff6507d8852484db0a2a7aea004eaa6`. Đây là population lịch sử đã phơi lộ trong phát triển, không test mới và không4triệu mẫu độc lập. Giữ mask cũ làm đối chứng tái lập, không dùng chênh điểm khác mask để tuyên bố tiến bộ.595 dòng point và96 dòng Q/P tái tính trên mask cũ khớp bảng gốc trong precision CSV; hash54 input chính, nguồn receipts/model-version và nguồn tham chiếu lưu trong gói.

Kết quả mới: mỗi biến hạn6–24h cóN38.232. RMSE2t LightGBM1,11944;TCN frozen1,08986;Surface TCN L8 1,04803K; MAE L8 0,79857 vẫn kém daily persistence0,76587. L8 giảm RMSE so LightGBM22/28 biến×nhóm hạn,6/28 không giảm; chỉ6/28 có CI danh nghĩa thuận ở cả block30/60ngày, chưa hiệu chỉnh nhiều phép so. Mưa≥0,1mm/6h/all60 L8 POD0,99684 nhưng FAR0,49027/CSI0,50891;≥10mm/6h bỏ sót15.385 ôsựkiện, POD/CSI0,FAR N/A. Giữ cả non-improvements.

Độ đo/chiều: MAE/RMSE thấp, Bias gần0; POD/CSI cao,FAR thấp; Pinball thấp,CoverageP10–P90 gần80% cùng width; Brier thấp,BSS>0 so empirical cùng mẫu. Chỉ chấm Q/P khi có đầu ra thực, không dựng xác suất cho point-only models. Q_selected2t pinball0,264784/coverage90,56%; mưa≥0,1 Brier0,187295 so empirical0,250342/BSS0,251844;≥5 BSS−0,003659;≥10 đầu hạn thiếu hỗ trợ giữN/A. Không suy CRPS từ3quantiles. Có714 dòng point,7140 bylead,6048 bymonth/grid,408 event,84 quantile,60 probability,30BSS,630 pairedCI; các dòng không phải số mẫu độc lập.135 dòng RAG Top-K được tái dùng và kiểm hash riêng, không đối chiếu nhãn RAG bằng ERA5.

Scorecard chung đã chạy lại100RAG/450Decision trong workspace /tmp tách biệt của backend, PostgreSQL READ ONLY:16 lỗi hợp đồngV3 cũ vẫn còn. Compare cùng v38:47 chỉ số giữ,5latency thấp hơn,28N/A; không nhận5latency thành cải tiến vì môi trường/cache/tải chưa khống chế. Các lỗi hostdriver/image thiếu3tệp audit đã xử lý bằng môi trường backend và bản sao nguồn khôngbí mật vào /tmp; không sửa /app/serving. Bằng chứng và failed attempts được lưu, không che thành pass.

Gói/đầu ra: `reports/development/20261211_era5_model_remeasurement01/`. `BUILD.py` là một recipe offline cho toàn trách nhiệm tái đo, tạo CSV, CI, figures300DPI, methods/results/summary và manifest; `PROTOCOL.json`/`inputs.csv`/`cohort.json` khóa input; raw tensor lớn giữ tại nguồn cóhash. Chạy tái lập bằng `python reports/development/20261211_era5_model_remeasurement01/BUILD.py --output reports/development/<NEW-ID>`, không ghi đè lượt trước. Phần shared dùng `python -m pipelines.system_evaluation run --output <NEW-ID>` trong môi trường backend cósource/dataset phù hợp; cách chạy thực và compare được lưu trong METHODS. Hai hình đã xem trực tiếp; reviewer vẫn là Codex tác giả.

**Quyết định:** hoàn tất đợt đo lại Weather, GO để dùng bảng kết quả trong phạm vi này; NO-GO cho tuyên bố model tốt nhất/held-out/vận hành hoặc promote. Gate shared còn16 lỗi không bị sửa trong đợt đo. Kế tiếp của tài liệu là đưa bảng/hình này vào báo cáo, không mở vòng tìm data; đánh giá trạm/prospective độc lập là nghiên cứu khác. Bổ sung này thay bảng Weather chính của lượt slide trước theo phạm vi yêu cầu, giữ toàn bộ báo cáo lịch sử bất biến. [Bảng ngắn để viết báo cáo](../../reports/development/20261211_era5_model_remeasurement01/COMPARISON_SUMMARY.md).

## 11/12 — Bước 6: bảng đối chiếu các độ đo trên slide

Hệ con được bổ sung là trình bày bằng chứng đánh giá; không đổi code, model, dữ liệu truy xuất hoặc chat v38. Người dùng hỏi vì sao slide có MAE/RMSE/Bias, POD/CSI/FAR, Pinball/Coverage, Brier/BSS và Top-K nhưng thiếu bảng số so sánh. Đã kiểm hash các bảng lịch sử khóa của Phase7 point/probability và bảng RAG60/pool578 v38, gom sang `reports/development/20261211_slide_metric_tables01/` bằng recipe `BUILD.py.txt`. Có112dòng point (4model×7biến×4nhóm hạn),80dòng sự kiện mưa (gồm nhóm all60),56dòng phân vị,40dòng xác suất,17dòng BSS hợp lệ và135dòng tổng hợp retrieval K1/3/6; không cộng các dòng thành mẫu độc lập. Kiểm lại công thức POD/FAR/CSI/BSS và giữ denominator0 là N/A. Không chạy training/inference/provider hoặc ghi đè báo cáo v38 đã seal.

Bảng đọc nhanh dùng cùng531mốc00UTC/historical2025–2026, hạn6–24h,37191cell hợp lệ. Ví dụ2t: RMSE RAW1,6591/MOS0,8241/L8 1,0473K. Mưa≥0,1mm/6h: L8 POD0,9992 nhưng FAR0,4834 và CSI0,5164, không trình bày POD cao thành kết quả tốt toàn diện. Q_selected pinball2t0,2647 so empirical0,9137; coverage90,56% vẫn lệch nominal80%. Brier mưa≥0,1:0,186502 so0,250648, BSS25,59% so đúng empiricalbaseline; không gọi là accuracy. Xác suất≥10mm/6h ở hạn6–24h cóN0, không chấm. Pinball/Coverage thuộc nhánh phân vị nghiên cứu; Brier/BSS thuộc xác suất mưa, không tự có cho mọi7biến hoặc model dự báo điểm. RAG vẫn pooled AI metric, không là expertgold. Cấu hình/seed gốc và predictions lineage giữ trong source manifests; đây là tổng hợp tài liệu, không phải lượt đo model mới.

Đã hoàn tất phần bảng đối chiếu; bước phụ thuộc tiếp theo của tài liệu là đặt bảng kết quả sau slide công thức và ghi rõ cohort/ngưỡng/baseline. Chưa sửa trực tiếp deck vì chỉ có ảnh slide, không có tệp deck được chọn. [Bảng so sánh đầy đủ](../../reports/development/20261211_slide_metric_tables01/METRIC_COMPARISONS.md).

## 11/12 — Bước 6: đã chốt v38 và đo các thành phần

**Thay thế trạng thái “đang sửa/đang đo” của mục chuẩn bị ngay bên dưới.** Đã hoàn thành đợt hữu hạn mà người dùng yêu cầu: sửa diễn đạt, kiểm timeout, áp dụng chat chính và lưu kết quả kể cả còn hạn chế. Không tuyên bố toàn bộ Bước 6 hoặc mọi chất lượng lời khuyên đã đạt.

Luồng hiện tại: Weather + Farm Context → primary BM25/E5/Qdrant/RRF/BGE → work retrieval tương thích → đối chiếu cây/tuổi/nguồn và phương án → câu có căn cứ → Gemini sắp câu hoặc lời nguồn đã kiểm → API/hội thoại/SQL. Ba tầng Weather có nghĩa → tuổi/giai đoạn và độ lệch môi trường → điều kiện/tác động công việc được giữ. Weather model, catalog và index không đổi.

Các tệp chịu trách nhiệm trong lần sửa này:

```text
backend/app/services/agronomy/work_answer.py  # gộp lịch bón và lời tưới–phun; giữ originals/citations
backend/app/services/llm/gemini.py            # deadline từng attempt, tắt retry Interactions, log thời gian/lỗi
compose.work-advice.yaml                     # backend v38; cache generation riêng, rollback v37 đã lưu
tests/test_operational_work_answer.py        # bảo toàn nguồn/điều kiện khi gộp lời
tests/test_checked_work_generation.py        # deadline, fallback và cancellation
reports/development/20261211_final_component_evaluation01/
  PROTOCOL.json, METHODS.md, RESULTS.md       # cohort, cách xây/chấm, kết luận
  component_scorecard.csv, use_case_results.csv
  retrieval300/, quality60/, system/, contract_v4/
  paired/, expression_control/, generation/, ai_review/, http_main/
  figures/, figure_index.csv, manifest.json, rollback/
```

Đầu vào: `frozen76.jsonl` (76 context, 50 chuỗi câu hỏi, 60 request khác nhau), 300 câu kỹ thuật và 60 câu/pool 578 nhãn AI cũ, SQL release `agro_v2_r1`, catalog `.runtime/work_advice_v27/catalog.json`, work index `.runtime/work_evidence/v2`. Đầu ra provider mới ở `.runtime/work_release_v38_generation`; không xóa cache cũ. E5 768 chiều và BGE giữ revision đã khóa.

**Đo được:** 785 kiểm tra liên quan và 132 kiểm tra evaluator đạt. Đối chứng diễn đạt giữ nguồn/số/lựa chọn 76/76, đổi 8 lời. RAG thực giữ lựa chọn 75/76; một ID thu hoạch đổi nhưng nguyên văn/lời không đổi. Thêm audit các trường stage/environment/spray thực: số liệu và phương án giữ nguyên; một cờ provenance cấy khác khi replay request thô, không nhận packet giống từng byte. 300 câu không exception, 270 đi RAG và 30 bị Weather-only dù còn hỏi về cây. Trên cùng pool AI 578: P@6=0,2373; pooled Recall@6=0,6037; MRR@6=0,6442; pooled nDCG@6=0,6419; giữ số giảm so 06/12. Shared 100 assembly/450 Decision, 16 lỗi V3 vẫn ghi; V4 bảo toàn 48/48 và loại 176/176 đối chứng mất nội dung. TCN 50×3 và Weather là kết quả lịch sử đã kiểm manifest, không giả là runtime mới.

Gemini trên 76 context: 70 nhận/6 fallback, 103 application attempts. Main qua frontend: 10/10 HTTP/nguồn/persistence, 7 nhận/3 fallback, 16 attempts; tổng 86 payload/119 attempts, không gửi lại ca đã đóng. Có 18 timeout và 24 lỗi provider theo attempt; tắt retry ngầm và giới hạn 10 giây đã kiểm bằng HTTP503 giả lập, không tuyên bố provider ổn định hơn. AI tác giả chấm lại cùng 10 context, 8 tiêu chí: 156→157/160, còn 3 PARTIAL về độ gọn của thuốc/phân lá/phối hợp; không là expert accuracy. Mọi nhóm tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp có trong cohort; không suy sẵn sàng cho mọi cây×việc hoặc mọi UC.

Trạng thái: **main v38 đang áp dụng; gói đo/báo cáo đợt này đã hoàn tất, chất lượng PARTIAL.** Không còn phụ thuộc thêm nguồn hoặc người điền phiếu để chốt báo cáo. Nếu mở bản tiếp theo, dùng đúng danh sách routing30, ba điểm diễn đạt và lỗi provider đã đo làm phạm vi; không tìm data vô hạn. Weather có cả số không cải thiện: mưa RMSE kém B1; trên common531, L8 RMSE kém MOS_V14 ở cả 28 biến×nhóm hạn. Phần source RAG/engineering và semantic/forecast skill được báo riêng.

Chạy backend đã chọn: `docker compose -f compose.yaml -f compose.work-advice.yaml up -d --no-build --no-deps backend`. Tái lập phép đo sang output mới: xem `METHODS.md` và các recipe được lưu trong thư mục report; shared dùng `python -m pipelines.system_evaluation run --output <new-directory>` rồi `compare` trên cohort tương thích. Không ghi đè report đã khóa hoặc chạy training để lấp chỉ số.

[Kết quả đầy đủ và các giới hạn](../../reports/development/20261211_final_component_evaluation01/RESULTS.md).

## 11/12 — Bước 6: chốt hữu hạn lời đáp và đo các thành phần để báo cáo

Yêu cầu hiện hành: sửa đúng ba điểm còn lại (lặp tưới phân, độ dài tưới–phun, timeout), sau đó chốt kết quả kể cả chưa hoàn hảo, đo từng component và toàn hệ thống. Không mở vòng tìm thêm nguồn/đợi chuyên gia. Baseline v37 và181files niêm phong tại full_rag_flow_verification01 giữ nguyên. Protocol tại `reports/development/20261211_final_component_evaluation01/PROTOCOL.json` khóa76 bản ghi câu hỏi–bối cảnh có sẵn:50 chuỗi câu hỏi khác nhau,60 request khác nhau; không gọi là76 câu độc lập.

Đang sửa hệ con diễn đạt `work_answer.py`: gộp đúng các câu lịch bón trùng, hướng dẫn tưới/phun và thứ tự hai việc vào ledger có originals/citations. Không đổi nguồn/ngưỡng/planner/RAG. Hệ con provider `gemini.py`: log cũ chỉ chứng minh giới hạn tổng27s; SDK2.23 ánh xạ attempts1 thành1retry riêng ở Interactions, nên application attempts cũ không chứng minh wire counts. Kiểm mã SDK tại máy, tắt retry sidecar, thêm asyncio deadline cứng mỗi lần gọi10s và elapsed/cancel status; tổng27s giữ, fallbackmodel vẫn hữu hạn. Chưa nhận sửa đã làm hết timeout; sẽ báo số thực.

Đo: cùng76 Weather/clock/nguồn trước–sau; truy xuất300 và nhãn AI60/578cặp; shared50câu×2nhánh,150Decision×3;50TCN×3 tái tính khi tương thích; Weather7biến×4nhóm hạn dùng raw/số đo lịch sử đã xác minh vì model không đổi. Bộ100 câu thử thách Weather/phạm vi cũ dùng modeTCN khác phải ghi riêng, không tự thay bằng76workcases. Cuối cùng10HTTPfrontend, AIrubricV3 có nhận xét nguồn rõ và CSV/figures/methods. Chỉ một candidatev38; không retry mẫu đã kết thúc để lấy điểm đẹp. Mọi lỗi/missing và mức chưa đạt giữ để chốt báo cáo.


## 11/12 — Bước 6: đã áp dụng và xác minh work RAG v37

Hệ con được sửa: hiểu câu hỏi, truy xuất/chọn nguồn công việc và truyền nguồn vào khâu tạo lời. Luồng phục vụ: Weather giờ + Farm Context → primary E5/Qdrant và BM25 → RRF → BGE → ứng viên tương thích cây/tuổi/sự kiện → work E5/Qdrant và BM25 → RRF → BGE → chọn nguồn → phép so/điều kiện/câu có nguồn → Gemini sắp câu đã kiểm cùng trích đoạn truy xuất → API/hội thoại/SQL trace. Các bảng chuẩn và quan hệ có nguồn vẫn hỗ trợ phép tính; không gọi chúng là vector search. Hai cờ legacy hybrid/free-form tắt không tắt primary/work RAG.

Đã phát hiện và sửa ba lỗi thực: v36 hiểu “15 ngày sau gieo” thành dự báo15 ngày và thêm gieo; bộ chọn chỉ dùng membership thay thứ tự BGE; chỉ mục công việc đầu bỏ sót nguồn tuổi thu hoạch không có `practice_type`. HTTP ứng viên còn lộ một action tiếng Anh ở câu che nắng; bản cuối dịch bằng identity quote+URL+action, giữ nguyên trích đoạn. Không sửa prompt hoặc thêm ngưỡng nông học.

Chỉ mục `.runtime/work_evidence/v2` có401 đoạn bằng chứng,768 chiều;358 vector tương thích tái dùng và43 nguồn tuổi thu được mã hóa thêm. E5 pin `d1287505…`, BGE v2-m3 pin `953dc6f6…`,17 tệp model kiểm SHA. Đầu vào E5 thực dài nhất260 token; prefix256 dùng cho xếp hạng, không phải raw-PDF chunk256/32 và không cắt trích nguồn. Source catalog v27, Weather model và chỉ mục canonical cũ giữ. Trong cùng nhóm tương thích ưu tiên nguồn Việt Nam rồi dùng BGE; quốc tế bù khoảng trống.

Đo cùng66 đầu vào/clock/Weather/catalog:66/66 hợp đồng qua,68 lane có6 nguồn chính đổi và1 lời đổi;49 lane chỉ có1 nguồn nên không nhận BGE luôn cải thiện lựa chọn.561 test cuối qua, có đối chứng đổi thứ tự BGE, nguồn/payload bị đổi, nguồn đến Gemini và3 lỗi cấu hình/catalog/retrieval không phát lời catalog-only.10 HTTP ứng viên đủ5cây/toàn nhóm việc:10/10 giữ nguồn/Weather/lưuSQL;9 Gemini hợp lệ/1 hết hạn dùng câu nguồn;13 attempts. Kiểm cuối riêng câu che nắng1/1 qua,1 Gemini. Mainv37 image `0e7efbe1…`,10 hash và66 lời trong image/main khớp,8000/8080ready200;10/10 HTTP frontend cuối HTTP200/primaryE5/Qdrant/BM25/RRF/BGE/workRAG và lưu nguồn/SQL đúng;11/11 lựa chọn dùng BGE rank0 và có citation;10/10 context Gemini có nguồn.9 Gemini hợp lệ/1 timeout dùng nguồn,13 attempts/0 cache. JS frontend đang phục vụ cũng gửiv2/reference. Không nhận replay là HTTP mới.

Shared100 RAG/450 Decision giữ đúng16 lỗi contractV3 cũ/0 mới;47 metric nguyên,28NA,4p95 cao và1 thấp, không nhận tăng tốc do khác tải. AuditV4 giữ48/48,2clarification loại riêng,176/176 đối chứng mất nguồn bị chặn; V3 NO_GO giữ nguyên. Không thay missing labels bằng accuracy. Codex tác giả tự rà10 lời/80 ý kiến V3:78PASS/2PARTIAL về lặp đoạn tưới phân và độ dài câu phối hợp; ledger `review_final/`, không chuyên gia/held-out và không nhận toàn cổng chất lượng lời đáp.

Đường dẫn/trách nhiệm: `chat/context.py::without_crop_age` và `chat/service.py` xử lý thời gian/kết nối RAG/bắt buộc index; `agronomy/reference_rag.py` xây/kiểm/chạy chỉ mục work; `agronomy/work_answer.py` dùng thứ tự BGE, giữ provenance và truyền trích đoạn tới Gemini; `core/config.py` thêm `rag_work_evidence_index_path`; `configs/work_source_presentations_v1.json` thêm diễn giải action có identity. Không thêm module nghiệp vụ. Output tại `reports/development/20261211_full_rag_flow_verification01/`, xem `FLOW_VERIFICATION.md`, `paired04/`, `http02/`, `http_shade04/`, `deployment_final.json`. Run: compose như lệnh hiện có với overridev37; build mới bằng `build_operational_work_index(..., execution_allowed=True)` sang thư mục mới, có thể tái dùng index đã kiểm qua `previous_index`. Không ghi đè index cũ hoặc commit cache/model/reports.

Đợt xác minh/áp dụng đã hoàn tất; không còn phụ thuộc bậtRAG hoặc thêm nguồn để đóng phần đã đo. Biên bản cuối và lời HTTPmain tại `reports/development/20261211_full_rag_flow_verification01/RESULTS.md` và `http_main03/ACTUAL_ANSWERS.md`; checksum/rollback giữ. Môi trường kiểm được dọn sau khi đối chiếu SHA đầu ra. Thiếu chuẩn riêng tuổi và nhãn sản phẩm vẫn giới hạn kết luận tương ứng, không phải lý do treo việc áp dụng RAG đã kiểm. Các kết luận v36 bên dưới là lịch sử; trạng thái serving do mục này thay.

## 11/12 — Bước 6: đã áp dụng v36 cho lời đáp và nguồn

Nối tiếp v35, sửa hệ con trình bày lời đáp/API nguồn bằng dữ liệu có phiên bản, không sửa prompt hoặc ngưỡng. Luồng: Weather + Farm Context → primary BM25/E5/Qdrant/RRF/BGE → đối chiếu cây/nguồn → phương án → câu đã kiểm → Gemini sắp câu → trích đoạn chính xác và diễn giải tiếng Việt. Ba tầng Weather có nghĩa → tuổi/cây/độ lệch → lựa chọn công việc giữ nguyên.

Cây/trách nhiệm mới: `configs/work_source_presentations_v1.json` lưu14 identity quote+URL với trích đoạn/diễn giải,79 tương đương ngôn ngữ ghi chú,9 ghi chú chỉ dành cho bộ suy luận và15 quy tắc tránh lặp điều kiện đã có đủ trong thân. `backend/app/services/agronomy/work_answer.py` kiểm identity, chuỗi trích nguyên, lưu `source_reading`, `covered_scope`/`audit_scope`, giữ toàn bộ `sources` gốc; API có `original_quote`, `original_conditions`, `original_restrictions`, hash và liên kết. Điều kiện chưa rà giữ nguyên; điều kiện thực hành không bị phân loại thành audit. Hai khung giờ phun hiển thị chính là cặp đang so sánh, không xếp hạng lại hoặc bỏ các candidate gốc. `tests/test_operational_work_answer.py` kiểm hợp đồng trình bày này. Không thêm module nghiệp vụ hoặc thay frontend.

Đầu vào giữ nguyên56DEV và10HTTP đã lưu/Weather/clock/catalogv27; đầu ra `reports/development/20261211_farmer_source_reading01/candidate02/` và `review01/`.533 kiểm liên quan và16 kiểm phiếu tư vấn qua. Replay66/66 giữ lựa chọn, toàn bộ nguồn và phương án; chỉ cách hiển thị nguồn và một số danh sách giờ phun đổi. Codex cùng agent tự rà80mục trên10lời đầy đủ, không mù:70PASS/10PARTIAL→80PASS; không phải expert gold, held-out, accuracy hay forecast skill. Toàn10lời8098→7342từ, hai câu tiêu và che dài hơn do cần diễn giải; xem bảng từng ca, không lấy độ ngắn làm bằng chứng chất lượng. Chạy bằng `PYTHONPATH=backend;.` và `python -m pytest tests/test_operational_work_answer.py tests/test_work_answer_review.py tests/test_answer_benchmark.py tests/test_llm_evaluation.py tests/test_work_feasibility.py tests/test_weather_reference.py tests/test_advisory_document.py -q`; METHOD_PAIRED02/METHOD_REVIEW lưu cách tái lập sang thư mục mới, không ghi đè report đã khóa.

**Trạng thái:** đã áp dụng main v36, image `sha256:61afed4d5101f398…`; candidate8022 và main đều66/66packet/lời/schema/source publication khớp host và7hash đúng, readiness8000/8080đều200. Đã dọn container kiểm và đúng/tmp sau soSHA; exact rollback v35 giữ. [Biên bản](../../reports/development/20261211_farmer_source_reading01/RESULTS.md) ghi phạm vi, lỗi chạy và kết quả. Đã đóng phần sửa này; không còn chờ bật hoặc chờ chuyên gia. Câu ngoài cohort/held-out mới cần phép đánh giá riêng theo lỗi thực tế, không tìm thêm data vô hạn. Phép đo này không chạy Weather/RAG/provider mới; shared100RAG/450Decision và16failureV3 cũ giữ phạm vi lịch sử, không được thay bằng điểm tự rà lời. Không nhận toàn hệ thống hoặc mọi cây×việc ngoài cohort đã nghiệm thu.

**Lỗi/nguyên nhân và quyết định:** người dùng yêu cầu làm đến xong, không lặp tìm data/đợi chuyên gia.10lời v35 đều PARTIAL dễ đọc vì metadata cho bộ suy luận trộn với hướng dẫn, quote tiếng Anh và bảng gió dài, cặp so giờ phun lại in cả bốn phương án. Đây là lỗi trình bày, không chứng minh nguồn thiếu hoặc cần tuning model. Registry diễn giải dùng đúng bản nguồn/hash/URL, không phải số liệu khoa học mới; ngưỡng, scope cây/tuổi, điều kiện nhãn và quan sát ruộng giữ. Điều kiện đã có trong atom chỉ bỏ lặp khi mọi mệnh đề tương đương đã được rà đều có chuỗi khớp; lưu ID làm chứng, không dùng similarity hoặc LLM.

**Thử/sai và giới hạn:** bản dịch đầu dài hơn (candidate01), nên không dùng; bản cuối rút đúng cặp giờ/nguồn trùng và tách ghi chú resolver. Các XML đầu có lỗi fixture, helper span và các kỳ vọng cũ về đủ bốn dòng/nhãn footer; sửa giữ kiểm toàn bộ dữ liệu gốc và giới hạn, không nới guard. Không nhận mọi lời đều ngắn hơn hoặc suy expert accuracy từ phần mềm. Bổ sung cụ thể:10lời gồm tưới,tiêu,phân,thuốc,phânlá,gieo,cấy,thu,che và phối hợp;56DEV rộng hơn giữ riêng, không là66người dùng hay dự báo độc lập. Bộ câu dùng sửa vẫn development, chưa đánh giá các cây×việc/điều kiện ngoài chúng.

## 11/12 — Hiện hành v35, Bước 5–6: đã nối lý do cấy/tiêu/phân và áp dụng

Mục này nối tiếp bộ chấm AI V3, không thay tiêu chí hoặc tìm thêm data. [Biên bản](../../reports/development/20261211_work_reasoning_repair01/RESULTS.md), [chấm cặp](../../reports/development/20261211_work_reasoning_repair01/REVIEW.md), [lời cùng10ca](../../reports/development/20261211_work_reasoning_repair01/candidate02/PREVIEW.md). Hệ con sửa là **nối dữ kiện Weather–nguồn–kết luận công việc và gộp câu gieo trùng**. Không sửa prompt, ngưỡng, Weather model, retrieval/BGE, catalog/index hoặc chọn quy trình.

`work_answer.py::_connect_work_decisions` chỉ nối khi trigger và phạm vi nguồn khớp: mưa với kiểm tra rãnh, phân biệt ruộng đọng nước thực tế; tuổi đủ/nhiệt vượt khoảng chung với hướng dẫn che có điều kiện sau cấy; lần bón chưa tới với nhật ký và tránh mưa khi đến lịch. Từng liên kết lưu row/citation/Weather hash, lời gốc giữ ledger, không tự cấp quyền làm. Gieo chỉ gộp đúng tiền đề chịu úng lặp có cùng citation. Nguồn theo tuổi/đại lượng/điều kiện vẫn giữ; không gán khoảng chung thành ngưỡng hại hoặc bắt đo đất.

Cùng56DEV/Weather/clock/nguồn:12lời đổi/44nguyên; cùng10HTTP đã chấm:4đổi/6nguyên. Toàn nguồn/quote/condition, lựa chọn, tuổi/stage, so môi trường, phương án và Weather giữ66/66. 528 test cuối qua. Codex cùng agent không mù rà32mục của4lời đổi,48mục kế thừa6lời/input nguyên:65PASS/15PARTIAL→70/10, tăng5ý kiến trọng tâm/suy luận ở3lời; độ gọn toàn lời vẫn10PARTIAL. Gieo301→270từ thân, cấy/phân/tiêu dài hơn do thêm lý do; không claim lời đều ngắn hoặc accuracy.

Shared run mới không có kết quả chấp nhận (hostSQLiteguard, containerpermission rồi thiếuREADME/AGENTS trước đo).40file/source của scorecard trước verify, trừREADME metadata; tái sử dụng100RAG/450Decision với16V3failurecũ, không nhận shared mới hoặc để thay phép kiểm workroute. Candidate8021 và mainv35 đều66packet/6hash/schema/sourcepublication khớp, mỗi ca hai thứ tự hợp lệ; readiness8000/8080200. Image`61587630…`, work-answer`e79b2bf0…`,0chat/provider/Weather/SQLmới, không migration. Exactv34/override giữ; container và/tmp đã dọn sau sohash.

**Đã đóng:** sửa ba liên hệ được chấm yếu, gộp một ý gieo, kiểm khóa/image/main và áp dụng có rollback. Baseline tiếp làv35, không còn bước bật cho sửa này. **Tiếp ở Bước6:** rút metadata/lời nhắc trùng trong phần người trồng đọc mà vẫn giữ đủ nguồn/điều kiện; toàn bộ độ rõ/gọn chưa đạt, không nhận wholeG5/G6 hoặc đợi nhãn chuyên gia để sửa tiếp. Các mụcv34 và bộ chấm bên dưới giữ lịch sử.

## 11/12 — Hiện hành Bước 6: nghiệm thu bộ chấm AI theo nguồn đã hoàn tất phạm vi development

Người dùng làm rõ muốn **AI dùng rubric mô phỏng phản biện chuyên môn**, không chờ người thật điền phiếu. Mục này thay phụ thuộc chờ chuyên gia của vòng chấm mù lịch sử dưới; nhãn AI không đổi thành nhãn chuyên gia thật. [Phương pháp](AI_ANSWER_EVALUATION.md), [kết quả](../../reports/development/20261211_ai_rubric_judge01/RESULTS.md), [80 ý kiến](../../reports/development/20261211_ai_rubric_judge01/AI_REVIEW.md).

Hệ con đánh giá dùng `configs/work_answer_judge_v3.json` và mở rộng module hiện có `work_answer_review.py`:8 tiêu chí có mốc0/1/2, bằng chứng B/E, liên kết Weather → tác động có nguồn → quyết định, hướng sửa cụ thể. Thiếu không điền điểm; lỗi quan trọng không bị tổng cao che. Đây là rubric dự án, không khoa học về ngưỡng cây. Cả ba tầng được kiểm riêng, không cho qua vì có số/link.

Khóa đúng10 lời/Weather/clock/nguồn v34, đủ năm cây/toàn nhóm việc, development. Gemini có36 attempts hữu hạn/3 VALID/2 INVALID/31 lỗi (9 HTTP503,22 không có HTTPstatus); chỉ2 lời thật đủ16 ý kiến, không đủ hiệu chuẩn8 đối chứng. Không gửi thêm để lấy điểm đẹp. Lượt Codex bổ sung đăng ký trước điền điểm, tự rà toàn10 lời gồm cả hai câu Gemini chấm; cùng agent phát triển, không mù, giữ tách raw model. Đủ80 ý kiến,65 PASS/15 PARTIAL,10/10 có mục cần sửa. Không nhận đồng thuận chuyên gia, accuracy hoặc điểm khác rubric là cải thiện lời. 77 test công cụ cuối qua; mã serving/Weather/RAG/Decision giữ nguyên, mainv34.

**Đã đóng:** yêu cầu về tiêu chí, schema chấm, kiểm công cụ, gọi AI có giới hạn, lượt AI chấm đủ10 lời, bảng lỗi/hướng sửa và hồ sơ để viết lại phần phương pháp/kết quả. Không chờ người chấm thật để hoàn thành việc này; lượt Gemini vẫn ghi thiếu và chưa đủ hiệu chuẩn làm cổng tự động. **Phụ thuộc ứng dụng tiếp:** sửa liên kết Weather → cấy/tiêu, làm rõ phạm vi tưới phân lần2, gộp lời/nguồn lặp; đo cùng packet/rubric. Không nhận toàn Bước6 hoặc tự đổi chat chỉ vì đã xây bộ chấm.

## 11/12 — Bước 6: đã làm công cụ/gói chấm mù; chưa có nhãn con người độc lập

[blinded_work_review01](../../reports/development/20261211_blinded_work_review01/RESULTS.md) giữ nguyên 10 lời HTTP v34, Weather/clock/nguồn cũ, shuffle seed 20261211; đây là development. `work_answer_review.py` thêm mã đoạn B và bằng chứng E để tránh model tạo quote/path sai; rubric bảy tiêu chí hiện có. 64 kiểm công cụ qua, không phải nhãn nông học. Reviewer 3.5 chạy riêng, giấu image/telemetry/điểm tác giả; không là chuyên gia và cùng họ model sinh lời.

Hai lượt hữu hạn gửi 8/10 gói, không gói nào gửi lại: 3 review hợp lệ/21 raw PASS, 5 HTTP503 Google, 2 chưa gửi sau điều kiện dừng; giữ đủ 49/70 ý kiến thiếu. Continuation chỉ gửi sáu gói chưa gửi, không retry/fallback hay continuation thứ ba. Tác giả đối chiếu thấy hai PASS về Weather → cấy/tiêu chưa chặt theo rubric, ghi riêng trong ADJUDICATION, không sửa raw nhãn hoặc nhận “100% đúng”. GO chuẩn bị/export bộ chấm, NO-GO dùng reviewer làm nghiệm thu khoa học.

[HUMAN_BLIND_REVIEW.zip](../../reports/development/20261211_blinded_work_review01/HUMAN_BLIND_REVIEW.zip) đã kiểm 23 file, đủ 10 phiếu/10 packet, rubric và 70 ô thật sự để trống; không có điểm AI/mapping riêng trong ZIP, chưa gửi cho ai. Để có đánh giá độc lập cần người thật điền phiếu và vai trò/danh tính; hiện 0 nhãn con người, không thể tự tạo bằng code. Main vẫn v34/6 hash nguyên/ready200, không chat/Weather/SQL/build mới. Phát triển lời đáp cần xem riêng liên hệ Weather với quyết định cấy/tiêu, không thay lời dựa vào reviewer dễ dãi hoặc tìm thêm data cho đủ; trạng thái vận hành v34 bên dưới giữ.

## 11/12 — Bước 6: đóng kiểm chat với Weather hiện tại và sửa deadline; main v34

[live_application_acceptance01](../../reports/development/20261211_live_application_acceptance01/RESULTS.md) là trạng thái hiện hành, thay v33 bên dưới. Đã kiểm forecast mới và chat qua frontend proxy trên main, không fixture/clock override. Ca phân lá rau muống v33 bị504 ở40 giây dù backend xong62,6 giây; xác minh khâu arrangement thiếu deadline tổng. `work_answer.py` giới hạn theo cấu hình Gemini25+2 giây, quá hạn hủy và giữ lời/nguồn đã kiểm, telemetry/cache trung thực, không retry hoặc tăng timeout nginx.586 kiểm cuối,56/56 lời/trace timely provider nguyên; candidate/main cùng56schema-publication/10capturedorders/counter/deadlinecontrol qua. Imagev34 `db981c4a…` đang phục vụ,8000/8080ready200,rollbackv33 giữ,8020 đã dọn.

10/10 POST sau sửa qua frontend200, forecast đúng ngày mai/còn hạn lúc đánh giá/đủ mưa, trích nguồn và SQLreadback10; E5 encode10/cache0,Qdrant/RRF/BGE10.8Geminiorderhợp lệ/2deadline sourcefallback,14attempts gồm4timeout/2inflightbịhủy. Hai tài khoản kiểm đã logout,14trace của cả hai pha giữ.0nguồn nông nghiệp mới,0nhãn độc lập; live khác Weather/clock không là paired speed/accuracy. Kiểm bổ sung không thuộc gate gốc thấy1TTL qua hạn3,562 giây lúc trả, facts/samples/interval giống bản refresh kế tiếp; không nhận delivery-freshness SLA. Giữ quan sát và failed assertion trong hồ sơ, không sửa thời gian để lấy PASS.

**Đã đóng phần vận hành local của vòng này:** không còn bước bật/gửi provider/kiểm sau đổi đang chờ. Bản chuẩn làv34; phát triển ứng dụng mới từ lỗi đầu ra thực. Không lấy việc đóng vòng này làm PASS toàn sáu cổng khoa học: nhãn độc lập và chuẩn riêng theo tuổi là phụ thuộc nghiên cứu riêng đã ghi, không mở lại tìm data cho đủ để treo tưới/phân/phun/gieo. [Lời thực](../../reports/development/20261211_live_application_acceptance01/http03/ACTUAL_ANSWERS.md), [nghiệm thu](../../reports/development/20261211_live_application_acceptance01/live_acceptance.json), [tự rà](../../reports/development/20261211_live_application_acceptance01/AUTHOR_REVIEW.md). Ba tầng và Weather Model/RAG/Farm Context giữ, soil không bắt đo.

## 11/12 — Bước 6: API trên dữ liệu khóa đã đo, lỗi nhãn công việc đã sửa và áp dụng v33

[v32_http_work_check01](../../reports/development/20261211_v32_http_work_check01/RESULTS.md) là trạng thái hiện hành: mainv33,6hash đúng, readiness8000/8080 200, rollbackv32 giữ. Vòng có10HTTP/auth/RAG/Gemini/SQL thật trên cùng imagev32, nguồn/clock được khóa ở container riêng để không giả dữ liệu cũ là mới.10/10 source/Weatherhash/persistence qua,10 queryE5/Qdrant/RRF/BGE;14 provider attempts/4timeout được dự phòng xử lý, không đổi model từ10DEV. Không acquisition Weather mới, không expert/held-out accuracy. Đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp trong10case, không nhận mọi tổ hợp cây×việc.

Kiểm thêm valid provider permutation trên câu phối hợp tái hiện nhãn tưới/phun gắn chéo dù atom/nguồn đầy đủ; không thấy lỗi trong10HTTP ban đầu. Renderer được sửa gắn nhãn theo atom ID/quyền sở hữu ở bước biên dịch.585 test qua,57 biến thể từ56/57→57/57;56 lời thường và10 thứ tự provider thực nguyên. Candidate và mainv33 đã qua56schema/publication/counter/10providerorderreplay, không gửi Gemini thêm sau14attempts. Không đổi source/prompt/ngưỡng/candidate/action. Hai container thử đã dọn; clock fixture không vào serving.

Đóng phần kiểm tích hợp và lỗi nhãn của vòng này. Handoff dùng baselinev33 và lỗi lời đáp cụ thể; không chạy lại bước bật, không gọi self-review là nghiệm thu chuyên gia hoặc tìm nguồn cho đủ. Các scorecard ở route không đổi được tái sử dụng,5p95 regression/16lệchV3 cũ không bị xóa. [Lời nhận thực](../../reports/development/20261211_v32_http_work_check01/http01/ACTUAL_ANSWERS.md) và [receipt](../../reports/development/20261211_v32_http_work_check01/deployment_final.json) giữ để viết báo cáo, không suy toàn stage/sáu cổng đã qua.

## 11/12 — Bước 6: đã đóng kiểm đóng gói và áp dụng v32

[weather_meaning_apply01](../../reports/development/20261211_weather_meaning_apply01/RESULTS.md) là trạng thái hiện hành, thay hướng dẫn chờ quota của vòng trước. Approval review hoạt động lại sau giờ được báo; đã xác minh mainv31 và hash host, giữ nguyên hồ sơ83file trước, build mã cuối56696e86…, kiểm cô lập, ghi GO có phạm vi rồi áp dụngv32. Image cuối7b177192…/6hash đúng, saved56 cô lập và56 main đều khớp compile/render/schema/publication, readiness8000/8080 200, container8017 đã dọn, rollbackv31 giữ. Không còn bước chờ bật bản này.

Phạm vi sửa vẫn là hai yêu cầu ở Bước5–6: giữ nhận xét nhiệt khí tượng và so cây/độ lệch cùng xuất hiện; xếp14 cơ chế đúng mục bằng metadata nguồn. Đã tái sử dụng583test cuối và tự rà56 DEV vì mã/lời/Weather/catalog không đổi thêm. Đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp trong cohort; không nhận mọi cây×việc ngoài ruộng. 0 Weather/provider/chat mới,0 DBwrite; đây không phải freshHTTP/persistence/traceRAG mới hay expert/held-out accuracy.5p95regression và16lệchV3 cũ giữ nguyên trong báo cáo trước, không nhận toànstage/sáu cổng khoa học đạt.

Đường tiếp của ứng dụng là baselinev32 và lỗi đầu ra cụ thể cần sửa/đo; không mở lại tìm data cho đủ hoặc chạy lại bước áp dụng đã đóng. Ba tầng Weather→ý nghĩa có chuẩn, cây/tuổi→giai đoạn/tham chiếu, điều kiện→hành động có nguồn giữ nguyên. [Receipt](../../reports/development/20261211_weather_meaning_apply01/deployment_final.json) và [lời](../../reports/development/20261211_weather_meaning_apply01/QUICK_PREVIEW.md) có để đối chiếu.

## 11/12 — Bước 5–6: giữ hai nhận xét nhiệt; mã đã kiểm, v32 chờ review external

[weather_meaning_restore01](../../reports/development/20261211_weather_meaning_restore01/RESULTS.md) dùng nguyên 56 DEV/v31/clock/Weather/catalog v27. Code bỏ nhận xét khí tượng dưới 35°C khi có crop reference: cả 56 packet có nghĩa này nhưng lời không hiện. Đã bỏ lọc và đưa câu nguyên có nguồn vào Weather; so với cây và độ lệch vẫn hiện. 14 giải thích cơ chế bốc hơi/rửa trôi chuyển khỏi tiêu đề giờ làm. Dựa metadata cơ chế nguồn đã có, không chuyển mọi lời phân sang giải thích. 583 test và 56 host publication qua; mọi atom cũ/số/nguồn/điều kiện/ứng viên giữ nguyên. Đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp trong cohort. Tự rà chỉ hai yêu cầu cụ thể, không accuracy hay nghiệm thu cả stage; câu 15 ngày vẫn NA cho toàn khoảng.

Shared 100 RAG/450 Decision giữ 16 failure V3 cũ/0 mới; V4 48/48 và 176 đối chứng; 47 metric nguyên/28 NA/5 p95 cao, Weather CSV nguyên byte. Shared đo trước guard metadata cuối; kết quả replay56 và 583 test trên mã cuối được giữ riêng. Image v32 sơ bộ đã build, phải build lại mã cuối. Lệnh tạo container không thực thi vì automatic approval review chạm usage limit; không bypass, chưa GO triển khai, main/compose v31/ready200 giữ.

[RESUME](../../reports/development/20261211_weather_meaning_restore01/RESUME.md) chốt đúng phần còn lại khi review khả dụng: build mã cuối → kiểm image56 và hash → GO có phạm vi → áp dụng → kiểm main56 → seal hồ sơ nối tiếp; tự rollback v31 khi lỗi. Không thêm tìm nguồn/reviewer/model để thay bước bị chặn. Ba tầng và Weather + RAG + Farm Context giữ; giới hạn nghiên cứu không đổi thành PASS.

## 11/12 — Bước 5–6: hoàn tất vòng chấm dữ liệu hiện có và áp dụng v31

[existing_data_answer_review01](../../reports/development/20261211_existing_data_answer_review01/RESULTS.md) là kết quả hiện hành, main v31 đã áp dụng thay v30. Theo yêu cầu không tiếp tục tìm data cho đủ: khóa cùng 56 DEV/clock/Weather/catalog v27, tác giả tự chấm 7 tiêu chí rồi sửa đúng ba lỗi lời đáp. Bỏ phép so phun lặp và từ “đối chiếu” ở lựa chọn; dùng tuổi thu có nguồn để kết luận rõ; tách dữ kiện giờ ráo khỏi giờ khuyên làm. Không đổi điều kiện/phương án/nguồn hoặc gán chuẩn chung thành riêng tuổi. Đã đóng phần sửa diễn đạt và kiểm áp dụng của vòng này, không nhận cả Bước 5–6 hay sáu cổng khoa học đã qua.

Đo: 50 lời đổi/6 nguyên, 0 lỗi giữ dữ kiện/nguồn theo kiểm đã khai; 569 kiểm qua. Cô lập và main cùng 56/56 compile/render/schema/publication từ phản hồi lưu, readiness8000/8080 200, rollbackv30 giữ, không gọi chat/Weather/Gemini mới. Đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che và phối hợp trong cohort; không phải mọi tổ hợp cây × việc ngoài ruộng. Shared 100 RAG/450 Decision giữ 16 lệch V3 cũ/0 mới; V4 48/48/176 đối chứng; latency4 cao/1 thấp; Weather nguyên byte. Câu hỏi15 ngày vẫn NA cho hữu ích toàn khoảng, nhãn chuyên gia0. [Chấm từng ca](../../reports/development/20261211_existing_data_answer_review01/REVIEW.md).

Phụ thuộc tiếp theo của phát triển ứng dụng là lỗi đầu ra cụ thể cần sửa, với baseline v31 và cùng dữ liệu đủ nhóm việc; không quay lại tìm nguồn chung hoặc gọi reviewer lỗi cho đủ điểm. Ba tầng Weather→mô tả có chuẩn; tuổi→giai đoạn/tham chiếu đúng phạm vi; điều kiện→hành động có nguồn vẫn giữ. Các giới hạn nghiên cứu thiếu chuẩn riêng/nhãn độc lập báo đúng, không biến thành lý do báo bản v31 còn chờ bật.

## 11/12 — Bước 5–6: chốt ưu tiên sau phản hồi “làm tiếp rồi lại báo chưa xong”

[application_scope_closure01](../../reports/development/20261211_application_scope_closure01/RESULTS.md) là chỉ dẫn ưu tiên hiện hành. V30 đã áp dụng, không chờ bật. Kiểm lại9 đề xuất đủ nhóm có nguồn/citation binding và readiness200; không đổi mã hoặc model. Không thay kiểm binding thành accuracy. Phần thiếu stage/reviewer không được dùng làm lý do treo mọi tư vấn; nguồn chung vẫn chỉ gọi chung, không gán thành riêng tuổi.

Phát triển tiếp chỉ khởi động từ lỗi lời đáp/nhận định cần nguồn cụ thể, nêu case/dữ liệu/tác động, sửa đúng hệ con và so cùng cohort đủ việc. Không tiếp tục chạy reviewer NO_GO hoặc tìm nguồn chung rồi dừng bằng danh sách thiếu. Giữ ba tầng và sáu cổng đầy đủ chưa đạt; không giả nhãn/chẩn đoán/liều hoặc tuyên bố chất lượng tối ưu. Các mục lịch sử “cần nguồn/nhãn” vẫn là giới hạn nghiên cứu, không tự là yêu cầu triển khai thêm hay thứ tự công việc chặn sản phẩm.

## 11/12 — Bước 3/6 hiện hành: hoàn thành sửa gói chấm, không nhận reviewer tự động

[review_context_finish01](../../reports/development/20261211_review_context_finish01/RESULTS.md) bổ sung công cụ chuẩn bị/chạy/kiểm reviewer; mainv30 và ba tầng phục vụ giữ.49 kiểm kỹ thuật qua; cùng9 câu/answer/nguồn/Weather:9 attempts Gemini,6 JSON nhưng0 strict valid/3 errors. Không dùng raw PASS làm chất lượng; giữ nguyên missing, runner, lỗi trích câu/path. Template9 ca cho người chấm thật để nhãn null, không thay expert hoặc held-out. Nguồn nảy mầm ISHS/cải dầu ACIAR/đầu mối Kon Tum chưa thêm chuẩn đúng8 bối cảnh/33ca; có lý do từng nguồn. Kế tiếp là nhận evidence/labels tương thích thực, không bật lạiv30 hoặc gọi lặp protocol thất bại. Thay trạng thái “chưa sửa gói chấm” bên dưới; không nhận “đã chấm chất lượng đạt”.

## 11/12 — Trạng thái hiện hành Bước 3/5–6: main v30, bản sửa kết luận phun đã áp dụng

[Hồ sơ](../../reports/development/20261211_source_limits_review01/RESULTS.md) supersede chỉ dẫn mainv29 bên dưới.17/56 đề xuất phun đổi từ danh sách ráo thành đối chiếu đa biến có điều kiện,39 câu khác nguyên; toàn số/nguồn/tuổi/stage/ứng viên giữ.563 kiểm qua;V4 48/48 và176 đối chứng;shared giữ16 lệch V3 cũ/0 mới.1 API cô lập+1 sau đổi qua nguồn/E5/Qdrant/BGE/Gemini;8000/8080 200, rollbackv29 giữ. Không còn bước chờ bật v30.

Bước3 chưa nhận thêm chuẩn tối ưu riêng tuổi: ba hồ sơ mới kiểm có sai đại lượng/hệ trồng hoặc chưa truy cập toàn văn; [từng lý do và33 case](../../reports/development/20261211_source_limits_review01/SOURCE_REVIEW.md). Tám bối cảnh không chặn tư vấn bằng nguồn chung đúng phạm vi.9 Gemini reviewer responses không là nghiệm thu: có lỗi UTC/mã cây, quote validator và thiếu weather threshold packet. Chưa tạo expert/held-out gold. Bước tiếp theo của phạm vi đầy đủ là nguồn/nhãn tương thích và protocol chấm đủ dữ liệu, không sửa prompt để lấp chuẩn, không training lại Weather/E5/BGE cho đủ báo cáo. Giữ scope tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp và ba tầng.

## 11/12 — Bước 2/3/5–6: vòng QC và khôi phục hoàn tất, main v29

Hiện hành là [completion_audit01](../../reports/development/20261211_completion_audit01/RESULTS.md), [biên bản v29](../../reports/development/20261211_completion_audit01/deployment_final.json); thay chỉ dẫn v28 ở các mục lịch sử. Không còn việc bật ứng viên QC này: đã kiểm cô lập rồi áp dụng và smoke main, giữ rollback v28. Catalogv27/index delta và mô hình Weather/E5/BGE giữ nguyên. Bổ sung `unless-stopped` cho ba phụ thuộc, kiểm hữu hạn/miền định nghĩa của Weather giờ và sửa binding graph offline sau xác minh sáu bản ghi cha nguyên vẹn.

- **Bước 2:** 16 đối chứng lỗi từ 0/16 qua thành16/16 qua; dữ liệu mưa thiếu không thành giờ ráo. Đây là hợp đồng kỹ thuật, không nhận toàn bộ bảy biến hoặc forecast skill đã nghiệm thu.
- **Bước 3:** thêm hồ sơ khảo sát sáu nguồn/đầu mối, 0 chuẩn giai đoạn mới được nhận;33 ca/8 bối cảnh còn như cũ. Mốc NSKT/DAS, NFT/trồng cạn và điều kiện thực nghiệm/tối ưu không được tráo đổi. Binding graph được sửa không là nhãn nông học hay data mới cho chat.
- **Bước 5–6:**558 test liên quan qua;56 packet/lời trên input đóng băng nguyên, đủ nhóm việc và phối hợp.9 câu HTTP đầu giữ nguồn/Gemini,8 có primary RAG; một lỗi client Qdrant giữ nguyên và kiểm lại đúng câu đã qua. Một smoke main qua; tổng11 POST/12 provider attempts, có1 attempt model lỗi dùng fallback. Phối hợp không gọi HTTP mới trong vòng này. Không gộp lượt lặp thành mẫu độc lập.
- **Đo hồi quy:** shared100 RAG/450 Decision không lỗi mới so baseline,16 lệch V3 cũ;V4 48/48 và176 đối chứng bị chặn.5 p95 cao hơn được ghi; không nhận tối ưu planner, giảm latency hoặc SLA. Nhãn độc lập vẫn0.

[COMPLETION](../../reports/development/20261211_completion_audit01/COMPLETION.md) chốt việc đã làm và giới hạn còn mở theo đúng sáu cổng, không thêm điều kiện mới sau áp dụng. Bản ứng dụng có thể tư vấn bằng nguồn chung đúng phạm vi; phần nghiên cứu còn thiếu không được chuyển thành PASS hoặc dùng để báo ứng viên đang chờ bật. Không chạy training để bù nhãn hay gán chuẩn giai đoạn khi không có nguồn.

## 11/12 — Bước 6: vòng sửa có phạm vi đã áp dụng lên main v28

Trạng thái hiện hành thay các chỉ dẫn “còn rà lời/kiểm Gemini/chưa bật” bên dưới: [RESULTS](../../reports/development/20261211_work_release_finish01/RESULTS.md), [lời thực](../../reports/development/20261211_work_release_finish01/QUICK_PREVIEW.md), [biên bản áp dụng](../../reports/development/20261211_work_release_finish01/deployment_final.json). Đã thực hiện đủ bốn việc của FINISH_PLAN trong phạm vi bản sửa local: đóng gói/API cùng mã; chẩn đoán 16 lệch nguồn và tự rà 56 lời; kiểm provider thật cùng fallback; đổi phiên bản và kiểm sau đổi, giữ rollback. Không nhận đây là nghiệm thu độc lập toàn sáu cổng.

- **Diễn đạt:** gom các khung phun liền nhau ở kết luận nhưng giữ từng ứng viên và dữ kiện; nêu điều kiện tưới trước lý do nhiệt; ghi đúng phạm vi môi trường chung; chỉ làm rõ đề xuất gieo khi có phương pháp đúng phạm vi đã rà. Không sửa ngưỡng, nguồn, tuổi, planner hoặc prompt.
- **Đo cùng cohort:** 56 câu DEV/clock/Weather/catalog v27 nguyên, 50 lời đổi/6 nguyên; 56 giữ số/nguồn/điều kiện/phương án. 253 kiểm phần mềm đạt. Tự rà 392 mục mỗi bản: 28 ca rõ/hữu ích hơn theo tác giả, 22 chỉ rõ phạm vi, 6 nguyên; không nhãn độc lập/gold/accuracy. Một ca 15 ngày vẫn NOT_VERIFIABLE cho hữu ích toàn khoảng thiếu dữ liệu.
- **RAG/provider thực:** 35/35 API trước đổi có E5/Qdrant/BGE/Gemini; 2/2 sau đổi cũng đạt. Tổng 40 attempts, 37 phản hồi hợp lệ và 3 attempts model chính lỗi được model dự phòng xử lý; giữ Interactions và cấu hình hai model đang dùng. Gemini chỉ sắp toàn bộ ID câu đã kiểm, không sinh thêm số/liều/giai đoạn.
- **Main:** image v28, catalog v27, index work delta bật; 8000/8080 ready 200, container thử 8014 đã dọn. Override/image v27 giữ để quay lại, không migrations. Shared 100 RAG/450 Decision còn 16 lệch V3 cũ, 0 mới; V4 48/48, đối chứng 176/176; 47 metric nguyên/28 NA, 3 p95 thấp và 2 p95 cao có tải đồng thời; Weather CSV nguyên byte.

Phụ thuộc khoa học chưa đóng vẫn là nguồn môi trường riêng theo tuổi (33 ca/8 bối cảnh), đánh giá độc lập và phạm vi Weather/Decision đầy đủ trong sáu cổng; không bị chuyển thành PASS hoặc một điều kiện mới sau áp dụng. Không lặp lại vòng sửa nhỏ rồi báo chưa bật: bản sửa local này đã bật, các câu có nguồn chung trả đúng mức tham khảo chung. Đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che và phối hợp đã được kiểm theo danh sách cụ thể trong protocol; không nhận mọi cây × mọi việc đã được đo ngoài ruộng.

## 11/12 — Bước 6: đã đóng chẩn đoán 16 lệch nguồn; không đóng toàn mục lời đáp

[Biên bản](../../reports/development/20261211_source_contract_resolution01/RESULTS.md) và [từng câu](../../reports/development/20261211_source_contract_resolution01/CASES.md) thay trạng thái “chưa phân loại 16 lỗi” bên dưới. Trên cùng output component đã lưu: 7 lệch cách viết, 4 lệch hiển thị mốc tuổi DAS, 5 gom phạm vi lặp có đầy đủ citation owners. V3 giữ 16 không khớp; V4 48/48 giữ atom/điều kiện công khai; 176/176 đối chứng mất/sai nguồn bị chặn, 2 ca làm rõ không có packet ghi riêng. Không đổi validator hoặc nhãn để lấy PASS, không nhận gain giữa hai contract khác nhau hoặc nhãn nông học độc lập.

Đóng **phần phân loại nguồn của mục 2** trong FINISH_PLAN: không quan sát mất nội dung theo kiểm V4 nên giữ cách trình bày; không chèn lại đoạn lặp chỉ để khớp V3. Phần rà lời 56 câu vẫn còn; kế đến mục 3 Gemini/fallback, rồi mục 4 áp dụng/xác minh/rollback. Không đổi bước sang tìm thêm nguồn hoặc bỏ yêu cầu ba tầng. Main v27/catalogv25 và ứng viên v28-rc1 giữ nguyên; không có API/model/SQL mới trong vòng audit này. Sáu cổng đầy đủ và metric cũ giữ nguyên.

## 11/12 — Đường kết thúc hiện hành: tách quyết định áp dụng với nghiệm thu khoa học đầy đủ

[FINISH_PLAN](../../reports/development/20261211_release_readiness01/FINISH_PLAN.md) là thứ tự công việc hiện hành: (1) đóng gói mã cuối và kiểm 35 API đủ nhóm trên một image; (2) phân loại 16 lỗi hợp đồng nguồn V3 và rà lời 56 câu theo rubric đã khóa; (3) kiểm đúng nhánh diễn đạt định phục vụ, gồm Gemini và dự phòng; (4) áp dụng đúng bản đã kiểm, xác minh sau đổi và giữ rollback. Mỗi mục có điều kiện kết thúc trong bảng; không dùng một phép kiểm tích hợp làm thay ba mục còn lại. Báo cáo cũ giữ bất biến.

Sửa nhận định quá rộng trước đây: 33 ca thiếu nguồn giai đoạn riêng không tự chặn mọi tư vấn tưới/phân/phun/gieo. Code giữ phần không xác định trong trace và vẫn đối chiếu nguồn chung đúng phạm vi; kiểm 56 packet cho thấy 56 có khuyến nghị, không chứng minh 56 khuyến nghị đúng. Không hạ tiêu chí cổng 3, không biến ngưỡng chung thành tối ưu riêng tuổi. Khi phần tư vấn công việc đã kiểm đạt, có thể xét áp dụng bản sửa có phạm vi như v27/catalog25 từng làm; việc đó không nhận toàn sáu cổng đạt.

Những phần đang mở phải gọi tên cụ thể: nguồn riêng của tám bối cảnh tuổi; 16 lỗi `source_text_present` trên `canonical_reference`; đánh giá lời và nhánh provider thực. Không để người dùng phải suy từ câu “chưa đủ căn cứ” xem thiếu cái gì. Khóa Gemini rỗng trong thử nghiệm không tương đương chat chính có khóa; không tự tắt provider để vượt phần kiểm chưa thực hiện. [Kết quả vòng đóng gói](../../reports/development/20261211_release_readiness01/RESULTS.md): Bước 6 tích hợp 35/35 trên cùng image; DB audit 35/35 E5/Qdrant/BGE, không thêm nhãn nông học. Mục 1 đã có biên bản, mục 2–4 chưa được đóng bằng phép kiểm này.

## 11/12 — cập nhật sau sửa tuyến phân lá và rà lời phun

Mục này thay tiến độ trung gian “đang nối nguồn” bên dưới. [Biên bản](../../reports/development/20261211_foliar_retrieval_finish01/RESULTS.md) dùng cùng 56 câu development/clock/Weather từ gate_acceptance01/candidate05. Không đổi tiêu chí sáu cổng hoặc nhận các nhãn tác giả là chuyên gia.

- **Bước 3 — dữ liệu:** khảo sát thêm 8 nguồn, chưa nhận chuẩn stage riêng tương thích. Vẫn 33 ca/8 bối cảnh thiếu, 14 ước tính có nguồn, 9 không có context. Đã hoàn thành hồ sơ khảo sát hữu hạn, chưa đạt cổng đầy đủ theo tuổi.
- **Bước 4 — truy xuất:** sửa thiếu primary evidence phân lá. Projection20 row đã rà, index riêng và kiểm material/crop;8/8 câu phân lá lấy đủ2 nguồn mục tiêu,48 xếp hạng cũ nguyên. Nhãn nhu cầu do tác giả; chưa có Recall/nDCG độc lập cho toàn hệ thống. Phần lỗi thiếu đường truy xuất này đã có phép đo và API xác minh.
- **Bước 5 — Decision:** giữ toàn bộ ứng viên và ràng buộc56 ca; không đổi scoring để lấy giờ ráo dài nhất. Trường reader_comparison mới chỉ giải thích cặp giờ, không nhận planner tối ưu.
- **Bước 6 — lời/tích hợp:**17 lời phun đổi,39 nguyên; tác giả rà17 rõ hơn trong phạm vi nguồn.1101 test rộng và249 test hẹp cuối đạt (chồng nhau);46/46 trace API thực chạy E5/Qdrant/BGE,0 call Gemini. Ba lời phun/phối hợp cuối kiểm sau sửa so sáng/chiều. Không coi model có chạy hoặc test xanh là đầy đủ theo tuổi/chuyên gia.

Mainv27/catalogv25 giữ nguyên;8012 đã dọn sau đối chiếuhash,8000/8080 đều200. Shared100 RAG/450 Decision vẫn16 bất đồng V3 cũ/0 mới;47 metric nguyên/28 NA,latency2 tốt3 xấu có tải đồng thời, không quy nguyên nhân. Weather CSV nguyên byte. Phụ thuộc chưa đóng vẫn là8 bối cảnh nguồn riêng và kiểm độc lập/phạm vi vận hành trong kế hoạch; không mở thêm câu hỏi hoặc bỏ ca khó để chốt. Tưới/tiêu/phân/phun/gieo/cấy/thu/che giữ đủ;đất không bắt đo.

## 11/12 — Bước 3–4 và 6: bổ sung đường truy xuất nguồn công việc, đang kiểm tích hợp

Hồ sơ mới reports/development/20261211_foliar_retrieval_finish01, baseline gate_acceptance01/candidate05, cùng56 câu DEV/clock/Weather và catalogv27; mainv27/catalogv25 chưa đổi. Kho đã có hướng dẫn phân lá nhưng primary chỉ mục canonical không chứa chúng, nên8câu frozen và5cây API không có eligible reference. Đây là lỗi nối dữ liệu, không phải mô hình không hiểu nghĩa hoặc cần nới scope bón gốc.

Thêm projection riêng cho GENERAL_MATERIAL_GUIDANCE đã rà, giữ quote/điều kiện/cây/vật tư và fact_ids rỗng, nhãn khôngcanonical. Collection delta20row (10phânlá/10thuốc) mới; không re-embed corpus cũ, không ghi SQL, không sửa canonical. Khi primary có nguồn thì giữ nguyên candidate population; delta chỉ bù nhánh trống. BM25/E5/Qdrant/RRF/BGE dùng đúng nguồn đủscope. Config rag_work_reference_index_path mặc địnhNone, chưa bật phục vụ. Builder/renderer/sourcebinding và66test nguồn qua; đo56câu trước/sau đang chạy.

Bước3 khảo sát8URL mới theo chủ đề, không domainwhitelist:6rawresponse/2TLSfail được lưu. PDFTNU có6byteBOM trướcheader được giữ bảnraw và tạo bảninspection riêng; ảnhbảng1 xác nhận mốc13/19DAS là trongNFT. Các nguồn ngò vùngrễ, rau muốngmicrogreen, xàláchS39/nhàkính và quy trìnhươmcấy không được chuyển thành ngưỡng riêng cho16/31DAStrồngcạn. Bài tổngquan cải cúc chưa truy được primaryđịnh danh cho khoảngstage.0nguồn stage mới được nhận;33ca/8bốicảnh vẫnthiếu, không tuyên bố không cónguồn ởmọinơi. Lý do từngnguồn trong SOURCE_REVIEW.md, stage_source_review.json.

Bước6 đang sửa17lời cóphun (16solo+1kếthợp): bỏ nhắc điều kiệntrùng, chuyển so sánh giờ/thời tiết lên cạnh kếtluận, giữ mọi ứngviên và dữkiện/quote/điềukiện. Phần mềm rộng1100pass ởbản trước chỉnh lời cuốicùng; chưa lấy số này đóngcổng. Kiểm cuối/API/scorecard sẽ ghi trong hồsơ mới; phục vụvẫn giữ nguyên.


## 11/12 — Biên bản cổng sau vòng thực thi, vẫn NO-GO toàn hệ thống

Mục này cập nhật trạng thái; tiêu chí sáu cổng khóa ngày 10/12 bên dưới giữ nguyên. Không thay chuẩn vì lượt cuối test xanh. [Kết quả](../../reports/development/20261211_gate_acceptance01/RESULTS.md) và [bảng cổng](../../reports/development/20261211_gate_acceptance01/GATES.md) là bằng chứng hiện hành, thay tiến độ trung gian bên dưới.

| Bước / hệ con | Đã làm và đo | Chưa đủ để đóng toàn cổng |
| --- | --- | --- |
| 1 — cohort/protocol | Xác minh 294 tệp baseline; khóa 56 ID ghép, clock và Weather; 392 nhận xét tác giả mỗi bản | Nhãn tác giả không độc lập hoặc chuyên gia; bộ này là development |
| 2 — Weather | 56 replay giữ số, khoảng, nguồn và chênh lệch; Weather CSV không đổi | Chưa nghiệm thu mọi khả năng của 7 biến hoặc đo skill mới; không chế ngưỡng nắng gắt từ GHI giờ |
| 3 — dữ liệu cây/việc | Sửa 59 metadata; thêm 1 thao tác gieo có nguồn; catalog 2075 hàng | 33 ca thuộc 8 bối cảnh tuổi vẫn thiếu; giữ 14 stage ước tính, 9 ca không có context |
| 4 — RAG | 58/68 trace E5/Qdrant/BGE; giữ nguồn và điều kiện cũ của 56 ca | 10 lượt phân lá của 5 cây trống scope ở tuyến chính; chưa có nhãn để đo Recall/nDCG mới theo nhu cầu |
| 5 — Decision | Giữ ứng viên/ràng buộc 56 ca; kiểm câu nhiều việc, mưa thiếu phần và ý định gieo | Bảo toàn hoặc diễn đạt không chứng minh planner tối ưu hoặc hiệu quả ngoài ruộng |
| 6 — lời đáp/tích hợp | 908 test; 33 ca API cuối + 2 probe; telemetry 4/4 stub; 25 lời đổi, 31 nguyên | Tự rà: 9 tốt hơn, 16 có điểm được/mất; 16 lời phun còn nặng số; 16 bất đồng V3, review ngoài máy chưa chạy |

Phụ thuộc tiếp theo theo thứ tự: nguồn đúng 8 bối cảnh tuổi, không lấy lịch bón/thu thay stage; phạm vi và nhãn bằng chứng cần thiết cho tuyến phân lá; sửa 16 lời phun rồi rà lại cùng 56 câu. Hồ sơ chưa thấy nguồn tương thích không làm cổng đầy đủ đạt. Dùng nguồn chung đúng phạm vi vẫn có thể cho lời khuyên có điều kiện. Giữ đủ tưới, tiêu, phân, thuốc, phân lá, gieo/cấy, thu và che; đất chỉ là lưu ý.

Không triển khai ứng viên. Main local giữ image v27/catalog v25; container8011 đã dọn sau kiểm hash,8000/8080 đều200. Review Gemini bị automatic approval review chặn trước gửi,0 payload; Codex tự rà thay thế được ghi rõ, không vòng qua. Chỉ gọi xong toàn phạm vi khi các cổng bắt buộc thực sự đạt.

## 11/12 — đang thực thi nghiệm thu, không mở lại bộ câu hỏi

Hồ sơ `reports/development/20261211_gate_acceptance01/` thực hiện kế hoạch sáu
cổng bên dưới. Đã xác minh 294 tệp baseline và khóa 56 ID ghép; replay01 khôi phục
nguyên 56 packet/lời, kiểm số/khoảng/quote. Sửa Bước 3–4 ở data section metadata:
59 hàng sửa tên chương có bằng chứng PDF và kiểm ranh giới cùng trang, catalog
ứng viên v26. Sửa Bước 6 telemetry: bốn scenario provider stub trước0/4, sau4/4,
không mất log lỗi/hủy và không cộng call trước. Lead mốc bón phân biệt lần bón
được trích với toàn lịch bón. 171 test work đạt; chưa thay serving.

Chấm Gemini gói56 bị auto-review chặn trước khi gửi,0payload; dùng Codex tự rà
ở máy và ghi đúng reviewer, không bỏ điều kiện nghiệm thu hoặc gửi qua tuyến
khác. Scorecard read-only vẫn16 bất đồng V3;33 stage riêng còn thiếu. Các kết quả
này chưa là biên bản đóng toàn Bước 2–6. Tiếp paired final-output review và API
ứng viên trong đúng phạm vi; giữ các phần thiếu trong bảng cổng, không đổi chuẩn.

## 10/12 — Kế hoạch nghiệm thu hiện hành: qua từng cổng, không chốt từ bản sửa riêng

Mục này điều hành phần việc còn lại, thay các chỉ dẫn “tiếp theo” và bảng trạng
thái PROPOSED lịch sử ở dưới. Những kết quả cũ vẫn giữ nguyên. Image v27/catalog
v25 đang phục vụ local là bản sửa có phạm vi đã kiểm, **không phải toàn hệ thống
đã nghiệm thu**. Lỗi quy trình trước đây là báo xong một bản sửa khi cổng phụ thuộc
còn mở; từ đây báo riêng tiến độ bản sửa và kết quả cổng.

### Phạm vi và đường chuẩn cố định

- Năm cây hiện có; đủ tưới nước, tiêu nước, bón/tưới phân, phun thuốc, phun phân
  lá, gieo/cấy, thu hoạch, che nắng và bố trí thời gian giữa các việc. Không bỏ nhóm
  khó hoặc chỉ sửa phân để nhận cả hệ thống đạt.
- Ba tầng bắt buộc: số Weather → nhận xét có nguồn và đúng đại lượng; tuổi/gốc
  tuổi → giai đoạn và môi trường được nguồn hỗ trợ, kèm chênh lệch; các điều kiện
  đó → tác động công việc và lựa chọn có lý do. Đất là lưu ý quan sát, không buộc đo.
- Dùng nguyên 56 câu development, clock và Weather đã lưu trong
  [replay05/pairs.jsonl](../../reports/development/20261210_work_gap_completion01/replay05/pairs.jsonl).
  Khóa ca bằng cặp `(cohort, case_id)`: saved17 = 17, http10 = 10, http29 = 29;
  `case_id` đứng riêng có trùng giữa nhóm, không dùng để gộp hoặc loại mẫu.
  Bản v27/catalog v25 là baseline cho thay đổi tiếp theo. Khóa thêm hash mã, dữ liệu
  và cấu hình trước khi chạy ứng viên. Nếu thêm nguồn, báo riêng can thiệp dữ liệu;
  phép so thuật toán phải dùng cùng kho. Probe mới tách riêng, không thay mẫu khó.
- Đây là **sửa protocol nghiệm thu cuối**: dùng toàn bộ 56 câu đã khóa hiện hành,
  không chỉ 50 câu ở kế hoạch lịch sử. Rubric vẫn 7 tiêu chí: **392 mục cho mỗi
  phiên bản**, chưa phải 392 nhãn đã có. Chấm cả baseline và ứng viên; không gộp
  nhãn cũ khác packet/rubric. Không gọi các câu đã dùng sửa code là held-out.

### Sáu cổng và đầu ra bắt buộc

| Bước / hệ con | Phải bàn giao | Điều kiện qua cổng | Trạng thái theo bằng chứng hiện có |
| --- | --- | --- | --- |
| **1. Khóa nghiệm thu** | Manifest 56 case/clock/Weather, baseline v27, bản đồ nhóm việc, danh sách lỗi và nhãn answerable theo nguồn | Đủ ID và hash; không mất câu; mỗi lỗi có ca tái hiện, lớp chịu trách nhiệm, phép đo và kết quả mong đợi; nhãn thiếu được ghi rõ trước khi so | Có cohort/baseline lưu; kế hoạch này khóa cách nghiệm thu. Chưa có đủ nhãn answerable/rubric cuối |
| **2. Weather và nhận xét khí tượng** | Gói 7 biến, bảng nguồn ngưỡng/đơn vị/kỳ đo, binding và hạn dữ liệu; ca biên/missing | 0 sai số liệu, đơn vị, thời gian, tích lũy hoặc nguồn trong bộ hợp đồng; không suy giờ tạnh từ tổng 6 giờ; không dùng số đo sai loại để gọi nóng/nắng gắt/gió mạnh; cache không kéo dài hạn nguồn | Sửa cache đạt 4/4 ca fixed-clock. Chưa có một biên bản đóng toàn cổng 7 biến. Nhánh Weather Model giữ kết quả riêng |
| **3. Dữ liệu cây–giai đoạn–công việc** | Hồ sơ nguồn cho từng thiếu thật; bảng cây × việc và liên kết tuổi/gốc tuổi → môi trường → tác động | 0 ghép sai cây, hệ trồng, gốc tuổi hay ẩm không khí/đất; mọi kết luận dùng được có đoạn nguồn/locator/điều kiện. Thiếu tham chiếu riêng theo tuổi không được đổi thành tham chiếu chung rồi báo đủ | 14 ca có stage ước tính, 33 thiếu liên kết riêng, 9 không có context. **Chưa đạt yêu cầu đầy đủ theo tuổi** |
| **4. RAG và chọn bằng chứng** | Packet truy xuất đúng nhu cầu; nhãn relevance/evidence cần thiết; trace BM25/E5/Qdrant/RRF/BGE theo tuyến thực chạy | Không mất điều kiện nguồn quan trọng; đủ bằng chứng bắt buộc trên các ca được gán nhãn answerable; đo coverage và Recall/nDCG khi nhãn tương thích; khai báo ca không gọi/không đủ scope. Không nhận tăng chất lượng chỉ vì model có chạy | Có trace thực thi; chưa đủ đánh giá coverage theo nhu cầu trên toàn 56 câu. Ca ngò phun phân lá thiếu primary reference đúng scope phải xử lý hoặc giữ giới hạn |
| **5. Decision / chọn giờ và hành động** | Phương án, lý do giữ/loại, tuổi ở ngày thực hiện; kiểm phối hợp mưa–nhiệt–ẩm–gió–bức xạ và điều kiện sản phẩm khi liên quan | 0 vi phạm ràng buộc cứng; mọi khuyến nghị có đường bằng chứng. Ca đủ dữ kiện phải có lựa chọn dùng được; không đạt bằng cách từ chối hết hoặc chỉ chọn khoảng ráo dài nhất | Có phương án và kiểm từng phần; chưa có nghiệm thu đầy đủ toàn nhóm việc trên bản cuối |
| **6. Lời đáp và tích hợp** | Toàn lời trước/sau, 392 nhãn mỗi bản, bảng thắng/thua/hòa và lỗi; HTTP cuối, log provider, checksum/rollback | 0 lỗi nghiêm trọng; 56/56 được rà đủ 7 tiêu chí; không có FAIL trọng tâm/dễ hiểu/hữu ích chưa xử lý trong các ca answerable. Hữu ích tăng ròng, source-support/applicability không giảm, không tăng từ chối sai; đủ API cho các tuyến đã khóa | 854 test đạt chỉ là phần mềm. Lượt trước 22/24 có packet, gồm 6 fallback; còn thiếu log attempt ở 6 trace. **Chưa nghiệm thu toàn lời đáp/tích hợp** |

“Đạt” ở đây là đạt nghiệm thu development theo nguồn, không là xác nhận chuyên
gia hoặc hiệu quả ngoài ruộng. Chưa có nhãn thì chưa công bố accuracy. Đo Weather
skill, retrieval relevance, quyết định, lời đáp và phần mềm thành các bảng riêng.

### Tồn đọng phải giải quyết trước khi tuyên bố xong

1. **Bước 3 — ưu tiên nội dung:** xử lý 33 case trong
   [danh sách thiếu nguồn](../../reports/development/20261210_work_gap_completion01/stage_gap_dispositions.json).
   Rà extraction trước, tìm nguồn sơ cấp đúng phạm vi cho thiếu thật, rồi nhập dữ
   liệu có phiên bản. Một lịch bón/thu không được dùng thay stage sinh lý. Mỗi ca
   phải có nguồn mới được kiểm, hoặc hồ sơ chứng minh chưa có nguồn tương thích.
   Hồ sơ thiếu giúp đóng công việc khảo sát, **không làm cổng đầy đủ theo tuổi đạt**.
   Khi chưa chứng minh được, lời đáp vẫn dùng kiến thức chung có ích với đúng phạm vi;
   không hứa tìm chắc chắn có bảng tối ưu cho mọi tuổi và không tự hạ yêu cầu để chốt.
2. **Bước 4–5 — chứng cứ tới quyết định:** kiểm lại toàn bộ nhóm việc sau khi khóa
   kho. Nguồn không tìm được trong kho → sửa retrieval; nguồn đủ nhưng chọn giờ/hành
   động sai → sửa planner. Nhãn thuốc còn thiếu không được thay bằng ngưỡng chung.
3. **Bước 6 — chất lượng người đọc:** chấm toàn lời, không chỉ đoạn mới sửa. Lời
   chính trả lời việc được hỏi; gộp thời gian một lần; giải thích nhiệt/nắng, mưa,
   gió và ẩm khi có ảnh hưởng; đối chiếu cây và nêu hành động. Không lặp bảng giờ,
   không đưa tiếng Anh nội bộ hoặc cả mục “giới hạn nguồn” kỹ thuật vào lời chính.
   Trích ngắn và link/trang vẫn có để đọc thêm; điều kiện làm thay đổi quyết định
   phải giữ. Sai → sửa đúng lớp rồi chấm lại các câu bị ảnh hưởng và hồi quy toàn bộ.
4. **Bước 6 — vận hành và bộ kiểm:** bổ sung telemetry các nhánh lỗi provider;
   phân loại/sửa 16 bất đồng V3 còn lại bằng nguồn và phản ví dụ, không xóa ca hoặc
   nới validator để lấy PASS. Chạy lại `pipelines.system_evaluation run` và `compare`
   trên đầu vào tương thích; báo cả lỗi cũ, lỗi mới, NA và độ trễ. Khóa mục tiêu hiệu
   năng theo môi trường trước phép đo tải; chưa khóa thì chưa nhận đạt hiệu năng.

### Quy tắc thực hiện và báo tiến độ

- Thứ tự đóng cổng: kiểm manifest Bước 1 → hoàn tất kiểm Bước 2 → dữ liệu Bước 3
  → RAG Bước 4 → Decision Bước 5 → nghiệm thu Bước 6. Đọc nguồn Bước 3 có thể tiếp
  tục song song với kiểm Weather; không phải làm lại các thí nghiệm đã tương thích.
- Mỗi lượt ghi **Bước/hệ con; ca lỗi; thay đổi; trước/sau; cổng đạt/chưa đạt; việc
  còn lại trong danh sách trên**. Không dùng “xong hệ thống” cho “xong bản sửa”.
- Lỗi mới phát hiện được ghi vào backlog tại thời điểm phát hiện, nêu tác động và
  cổng phải mở lại. Không thể bảo đảm kiểm thử không tìm thêm lỗi; có thể bảo đảm
  không giấu lỗi hoặc đổi định nghĩa “đạt” sau phép đo.
- Chỉ gọi hoàn tất phạm vi development khi mọi cổng bắt buộc có biên bản đạt.
  Đưa bản sửa local vào phục vụ không thay biên bản này. Không tự bật/đổi bản vì
  test xanh khi lời đáp còn FAIL; giữ rollback và các báo cáo đã niêm phong.

## 10/12 — Bước 2, 3, 5–6 / G6.5D: bổ sung dữ liệu công việc và sửa hạn cache

Đã bổ sung 7 bản ghi có trích nguồn: 3 quan hệ cây–úng–gieo trong
`configs/rag_sources/work_weather_predicates_v1.json`, 4 lựa chọn tiêu nước
trong `work_runtime_source_reviews_v1.json`. Builder `prepare_work_runtime_catalog`
kiểm span/hash/nguồn gốc và tạo catalog v25, không ghi SQL hoặc chỉ mục vector.
`work_answer.py` giữ phương pháp gieo chính, gắn căn cứ rủi ro bằng citation
riêng, mở đúng trang PDF và giữ thời điểm/điều kiện của hướng dẫn tiêu nước.
Không sửa prompt để mô hình tự tạo ngưỡng.

Cùng 56 câu development/clock/Weather so v24: 6 lời đổi, 50 nguyên; giữ số,
tuổi/stage, phép so nhiệt/ẩm, nguồn cũ và ứng viên. Tách can thiệp dữ liệu
(3 lời gieo) với sửa câu điều kiện (3 lời tiêu nước thêm). Bốn probe tách
riêng: 3 cây đã có nguồn riêng nên giữ nguồn cũ; xà lách chọn nguồn mới.
Đính chính nhận định đầu “4 cây thiếu”: bốn bản ghi là lựa chọn bổ sung,
không phải bốn lỗi nguồn được sửa. Ba lời gieo dài hơn 85–97 từ cả nguồn;
chỉ tự rà bởi Codex tác giả, không nhận best answer hoặc nông học chuyên gia.

API ứng viên phát hiện lỗi thực: cache còn fresh nhưng payload đã quá hạn;
chat chặn hai câu dù trả HTTP200. Quay lại **Bước 2 — cache/acquisition**,
`hourly_weather/service.py` kiểm expires_at của dữ liệu, giữ đúng thời gian
hiệu lực còn lại khi chuyển cache và trả stale nếu provider bị chặn.
Không gia hạn nguồn, không xóa Redis để né lỗi, giữ kiểm identity khi người
trồng đã chọn snapshot. Bốn ca fixed-clock trước 0/4 đúng toàn hợp đồng,
sau 4/4; đây là kiểm phần mềm, không forecast skill. 854 kiểm cuối đạt.
15/15 API vòng nguồn và4/4 API sau sửa hạn qua; giữ hai phản hồi hết hạn
ở vòng giữa (2/4 có packet). Image v27/catalog v25 đã áp local; hash mã/kho
và readiness 8000/8080 khớp. Ca cuối qua chat chính 8000 cũng đạt; container thử đã dọn.

Shared cuối giữ 100 RAG/450 Decision, 16 bất đồng V3 cũ/0 mới; Weather CSV
nguyên byte.47 metric nguyên, 28 chưa có nhãn,5 p95 xấu hơn trong lượt này;
đo phát triển có tải đồng thời, không quy nguyên nhân hoặc nhận tăng tốc.
Không đổi Weather model, chunking, E5/BGE hoặc vector index. Phần mới ở
nguồn điều kiện công việc và tuổi nguồn đầu vào, không phải training.

Vẫn14 stage ước tính có nguồn / 33 thiếu phép nối tuổi–stage riêng / 9 không
context. Không lấy lịch bón/thu, ẩm giá thể hoặc nguồn ngò lấy hạt làm chuẩn
riêng cây ăn lá. Lý do từng ca và dữ liệu cần bổ sung đã lưu; thiếu stage
riêng không tự chặn mọi tư vấn công việc. Giữ đủ tưới, phân, phun, gieo/cấy,
tiêu, thu, che; đất chỉ là lưu ý quan sát. Chưa đóng toàn G2/G3/G5/G6 hoặc
kiểm chứng ngoài ruộng. Rollback giữ v24/catalog v24 và before.compose.yaml.

Xem [kết quả](../../reports/development/20261210_work_gap_completion01/RESULTS.md), [nguồn giữ/bỏ](../../reports/development/20261210_work_gap_completion01/SOURCE_REVIEW.md), [ca còn thiếu](../../reports/development/20261210_work_gap_completion01/DATA_REQUIREMENTS.md).

Trace cuối: 22 lời có packet đã kiểm trên 24 lượt gửi, giữ 2 phản hồi hết hạn.
21/22 trace lời đáp chạy E5/Qdrant/BGE; một ca ngò phân lá thiếu primary
reference đủ scope. Gemini sắp xếp thành công 16 ca, 6 ca LLMUnavailable
dùng nguồn máy chủ; không gọi cả 22 là Gemini thành công. 32 attempt có log
chi tiết, 6 trace lỗi thiếu attempt log nên tổng gửi là NOT_AVAILABLE.
Không có lượt chấm bằng Gemini mới. Phụ thuộc tiếp: nguồn stage khớp phạm vi
và nhãn chuyên môn; telemetry lỗi provider còn thiếu chi tiết, không tính 0.

## 10/12 — Bước 3 / G6.5D: đã áp liên kết môi trường cùng quy trình

Đã áp local image v24/catalog v24 sau 847 kiểm thử và 10/10 ca API ứng viên;
một ca cấy qua chat 8000 cuối cũng đạt. Mã/kho và readiness 8000/8080 khớp.
Dữ liệu mới ở crop_stage_environment_reviews_v1.json gồm hai profile xà lách
nối mốc cây con 20–25DAS ươm để cấy với nhiệt/ẩm chung cùng QTSX39 Hưng Yên.
Scope PROTOCOL_GENERAL_INHERITED, không phải tối ưu riêng theo tuổi. Source
PDF/text/ảnh/hash và lý do giữ/bỏ đã lưu; không vá prompt hoặc đổi vector index.
work_runtime_source_reviews_v1.json sửa title chương xà lách bị gắn cải cúc,
đúng crop/version/URL/trang259–261; giữ quote/ID/title gốc. weather_reference.py
kiểm observation chuẩn hóa PHENOLOGY/MANAGEMENT, chặn lịch CARE_ACTION làm
stage, chỉ hiểu ký tự0C do PDF khi có kiểm ảnh. Builder vẫn kiểm span/hash.

Cùng56 câu development/clock/Weather:3 ca cấy đổi,53 nguyên. Giữ mọi trị số,
tuổi/stage, deltaT/RH, quote/điều kiện và ứng viên/phương án. Ba lời thêm83 từ
cả phần nguồn, nên không nhận ngắn hơn hoặc hành động tốt hơn: lợi ích là
mối nối có provenance. Reviewer Codex tác giả, không expert/held-out; không
kế thừa nhãn Gemini cũ cho ba lời đổi. Shared100RAG/450Decision giữ16V3 cũ,
0mới, WeatherCSV nguyên;47 metric nguyên/28NA/5 latency tốt hơn mô tả, không
quy nguyên nhân. Replay đầu giữ lỗi so chuỗi8.0 với8; Decimal sửa ở harness.
API đầu tới sớm lúc startup,0chat gửi; trạng thái đăng ký chưa rõ, giữ lỗi.

Đính chính audit runtime: không phải0Gemini như giả định lúc bắt đầu HTTP.
11 ca có22 attempt,11 lỗi3.1 và11 phản hồi3.5; cuối đều validated arrangement,
prose do máy chủ giữ atom đã kiểm. Không đổi cấu hình sinh lời hoặc phát sinh
chat để sửa audit. 10/11 ca thực thi E5/Qdrant/BGE; ngò phân lá thiếu reference
đủ phạm vi được ghi riêng. Không nhận runtime trace là đo Recall/nông học.

Vẫn14 stage ước tính có nguồn/33thiếu/9khôngcontext; chỉ3/66 phép so là tham
chiếu riêng stage. Hai profile mới không làm tăng sốstage resolve. Rà10hồ sơ
discovery, không nhập nguồn không khớp giống/mục đích/đại lượng/gốc tuổi hoặc
chỉ có snippet. Không lấy bón/thu làm stage; đất chỉ là lưu ý. Phụ thuộc tiếp
là nguồn sơ cấp tương thích và nhãn chuyên môn, không training lại Weather/
E5/BGE để lấp thiếu dữ liệu. Giữ đủ tưới/phân/thuốc/phân lá/gieo/cấy/tiêu/thu/che.

Chốt vòng nhận dữ liệu/binding và metadata có phạm vi; chưa đóng toàn G3/G5/
G6.5D hay mọi ngưỡng theo tuổi. Rollback pre-stage-source-20261210 giữ imagev23,
catalogv21 và before.compose.yaml; không migration. Container thử đã dọn.
Xem [kết quả](../../reports/development/20261210_stage_source_completion01/RESULTS.md), [lời API thật](../../reports/development/20261210_stage_source_completion01/ACTUAL_ANSWERS.md), [nguồn giữ/bỏ](../../reports/development/20261210_stage_source_completion01/SOURCE_REVIEW.md),
[và ca còn thiếu](../../reports/development/20261210_stage_source_completion01/COVERAGE.md). Các báo cáo trước giữ nguyên.

## 10/12 — G6.5D: kiểm hợp đồng nguồn và đánh giá lời bằng mô hình khác

Vòng `reports/development/20261210_quality_contract01/` tiếp phần đánh giá
lời đáp, không đổi hệ thống phục vụ v23/catalog v21. Đã mở rộng module
`pipelines.system_evaluation` với `contract-audit`: kiểm song song V3/V4
trên đúng output đã lưu, tạo lỗi mất nội dung ở phần công khai và giữ bản gốc
trong trace để kiểm trace không che được lỗi. Trên cả baseline v20 và v23:
48 ca có nguồn đều qua V4, 32 qua V3; 2 ca làm rõ phạm vi không có packet
được loại có ghi lý do. V4 bác 176/176 lỗi có chủ đích, không nhận sai ca nào.
Đây là bằng chứng hẹp về bảo toàn dữ liệu, không xác nhận tư vấn đúng nông học.
Giữ nguyên gate V3 lịch sử và tên metric riêng; không công bố sửa evaluator
là cải thiện câu trả lời. Đảo riêng alias giải thích 7/16 bất đồng; các ca
còn lại cần cơ chế kiểm atom/điều kiện đã được gom, không quy hết cho alias.

`pipelines.knowledge.answer_quality` chuẩn bị đúng 56 câu development đã
khóa từ answer_finish02/replay_final06, cùng clock, Weather và nguồn.
13 câu đổi được chấm cặp giấu phiên bản A/B với baseline v20; 43 câu nguyên
chỉ gửi một bản. Baseline catalog v18, hiện hành v21: ba ca che có
nguồn OSU bổ sung, nên không coi toàn phép so là chỉ thay câu chữ cùng kho. Đính toàn dữ kiện Weather đã kiểm hash, tuổi/gốc tuổi,
trích đoạn và điều kiện nguồn; candidate plan không phải nhãn đúng.
Gemini chấm sáu tiêu chí diễn đạt 0–4 và bảo toàn nội dung theo nguồn;
đây là nhận xét AI khác tác giả, không phải expert/held-out/field accuracy.
Bao gồm tưới, phân, thuốc/phân lá, gieo/cấy, tiêu, thu, che và triển vọng.

Provider 3.1 trả 503 trước khi có nhãn; lượt 3.5 đầu có một nhãn rồi 503.
Giữ nguyên lỗi, khóa lại model 3.5 và amendment tiếp tục: không gửi lại
ý kiến đã nhận hoặc không hợp lệ, chỉ thử lại 503 có giới hạn; tối đa 62
lượt mới, 8 lượt phụ, dừng khi ba 503 liên tiếp hoặc lỗi quota/xác thực.
Không gộp nhãn khác model, không chấm thiếu thành 0, không retry để lấy
điểm đẹp. Bước chấm đang chạy; kết quả cuối sẽ ghi trong RESULTS.md.
131 kiểm phần mềm liên quan đã qua. Không chạy lại Weather/E5/BGE vì
vòng này chỉ thêm công cụ đo trên output đóng băng. Phụ thuộc tiếp: đọc
nhận xét từng câu, kiểm lại với nguồn, chỉ sửa lỗi thực đã xác minh.

Chốt vòng: Gemini3.5 có54/56 opinion hợp lệ,2 sai quote giữ missing;
13 cặp đổi có9 winner hiện hành/4 hòa/0 baseline. Clarity tăng5/bằng8,
giải thích tăng6/bằng7; độ gọn tăng2/bằng8/giảm3, cả ba ca che giảm một
điểm sau thêm căn cứ. Không bỏ hồi quy hoặc so trung bình54 với13 như
cùng cohort. Hai issue tuổi trong opinion hợp lệ bị bác bằng request clock:
15 ngày hôm nay thành16 ngày trong câu hỏi ngày mai; điểm raw giữ nguyên.
135 kiểm cuối qua. Guard mới cấm tiếp tục sau quota và nối vòng để reset
budget; lỗi test/report đầu giữ nguyên, không phát sinh API để sửa report.

Công cụ đo đã hoàn tất; không đổi chat v23/catalog v21, image và ready
8000/8080 được kiểm lại. Có61 provider calls tổng,5 API503,2 opinion lỗi;
không retry opinion hoặc gộp model. Không chốt toàn ba tầng:56 packet có
14 stage RESOLVED,33 thiếu bằng chứng,9 không có context; chỉ3/66 phép so
môi trường mang scope riêng stage. Phụ thuộc tiếp là Bước3 nguồn đúng
giai đoạn–môi trường–tác động, rồi kiểm Bước5/6; không suy optimal theo tuổi
từ nguồn chung. Review AI không thay chuyên gia/ngoài ruộng. Giữ toàn bộ
nhóm tưới/phân/phun/gieo/cấy/tiêu/thu/che; phân mức nắng gắt GHI vẫn cần
nguồn tương thích. Xem [kết quả cuối](../../reports/development/20261210_quality_contract01/RESULTS.md),
[nhận xét từng câu](../../reports/development/20261210_quality_contract01/review02/REVIEW.md) và [đối chiếu nhận xét sai](../../reports/development/20261210_quality_contract01/ADJUDICATION.md).

## 10/12 — G6.5D: diễn đạt điều kiện nguồn và căn cứ che ngò

Vòng `reports/development/20261210_answer_finish02/` xử lý 10 ca rõ lời còn
thiếu ở vòng work_answer_review01. `work_answer.py` giữ nguyên quote và
metadata gốc, dùng ba bản diễn giải tiếng Việt đã rà cho ghi chú nguồn;
gộp đúng hai cặp thao tác tưới trùng bằng journal chứa atom gốc và toàn
citation. Không dùng mô hình tự bỏ điều kiện hoặc so tương đồng mơ hồ.

Bổ sung hai nguồn OSU đã tải HTML, kiểm đoạn và checksum vào
`work_advice_reference_enrichment_v2.json::environment_relations`.
Quan hệ nối ngò lấy lá, xu hướng lên ngồng khi trên 80°F và bóng râm một
phần khi nóng; không phải ngưỡng GHI, gây hại hoặc tỷ lệ lưới che.
Builder kiểm thêm HTML gốc khi có đường dẫn/hash và đóng catalog v21;
không đổi 2070 hàng tri thức, nguồn cũ hoặc Weather. So phần ngôn ngữ
riêng trên catalog v18, rồi so bổ sung dữ liệu trên cùng 56 câu/clock.

Chẩn đoán 16 ca V3: V4 hiện có kiểm đủ atom/điều kiện và qua cả 16;
không được gọi chúng là 16 lỗi mất nguồn thực khi chưa phân biệt alias
câu chữ với bảo toàn ngữ nghĩa. Giữ nguyên kết quả và gate V3 lịch sử,
không nới check hoặc đổi nhãn để tạo cải thiện. Software audit không
thay đánh giá nông học độc lập. Kết quả cuối và trạng thái áp dụng ghi tại RESULTS.md của vòng này;
các vòng cũ giữ nguyên.


Chốt vòng: 10/56 lời đổi ở phase ngôn ngữ cùng catalog v18; thêm quan hệ
che ngò ở v21 thành 13 đổi/43 nguyên. Tất cả 56 giữ Weather, tuổi/stage,
nguồn cũ và phương án giờ làm. Rà bởi Codex tác giả, chưa độc lập/held-out.
Sửa cả điều kiện trên thẻ nguồn API; quote và metadata gốc vẫn giữ trong
packet/original_* và journal. 846 kiểm liên quan qua, 17/17 HTTP cuối qua,
0 Gemini calls; body/thẻ nguồn đủ 56 publication qua. Native source/API
được kiểm, không nhận đã browser visual QA hoặc đo chất lượng thực địa.

Đã áp local image v23/catalog v21, hash mã/kho và ready 8000/8080 khớp.
Rollback pre-answer-finish-20261210 và before.compose.yaml giữ v20/v18;
không migration, không đổi Weather model/chunking/E5/BGE/vector index.
Shared giữ 16 V3 cũ/0 mới, Weather CSV nguyên; 47 metric nguyên, 28 NA,
5 p95 xấu hơn (chưa quy nguyên nhân). Chẩn đoán V4 qua 16 output cũ:
thay cách gọi “16 lỗi mất nguồn” bằng bất đồng hợp đồng V3/V4; không
sửa evaluator/nhãn/gate cũ để nhận cải thiện. Tiếp cần thống nhất hợp đồng
đo và review chất lượng độc lập; phân mức nắng gắt GHI vẫn chưa có căn cứ.

Xem [kết quả](../../reports/development/20261210_answer_finish02/RESULTS.md), [lời HTTP cuối](../../reports/development/20261210_answer_finish02/ACTUAL_ANSWERS.md) và [lý do chọn nguồn](../../reports/development/20261210_answer_finish02/SOURCE_REVIEW.md).

## 10/12 — G6.5D: rà toàn lời và sửa mất lựa chọn, sai vai trò nguồn

Đã chấm56lời baselinev18 theo7tiêu chí,392mục mỗi phía; Codex tác giả,
khôngblind/expert/held-out. So cặp20BETTER,2MIXED,34SAME; không đếm việc
đổi vị trí lời là tăng chất lượng nông học. Review còn13case cóFAIL về
clarity/usefulness:10có ghi chú nội bộ tiếng Anh hoặc ý tưới gầntrùng,
3che cònthiếu căn cứ cần/khôngcần. Source_support chỉđánhgiá códẫn đúng
premise, khôngxácnhận toànđiềukiệnruộng hay hiệuquả.

Verified: plannerđã có giờ16–17mát/ítgióhơn nhưngrendererchỉgiữ haiđầu
DRY_TIME_FIRST/LOW_WIND; danh sách mới đọc mọi candidate,giữ buffer dương và
tradeoffT/RH/wind/gust/GHI. Zero-buffer giờsáng không làm alternative
ngang với giờ còn tránhmưa. Giữ mọicandidate/exclusion; không tiện ích/
rainfast/ngưỡng/liều hay nhãnthuốc mới. Hai cahttp10/pesticide,foliar cũ
đãgợiýngắn, danh sách thêm lựa chọnnhưng bớtquyếtđoán:ghiMIXED,khônggiấutradeoff.

http29/cai_cuc_fertigation lôi thu hái nhẹtay vì tìm chữharvest trongtrigger
cùngversion. Chỉnhậnpre_harvest/days_to_harvestlàmcutoff; giữtuổithu,PHI
chỉ ởphun. Bốnhttp29/*_sowingngoàingò dẫnnguồn cáchgieolàmcăn cứthoátnước:
chỉghép khi cóexactsource/cropWATERLOGGING_SUSCEPTIBILITYđãreview; nếunguồn
chỉcómethod thìkhôngtạothêmhệquả. Weather→đềxuất→căn cứđúngyêu cầuuser;
sửa 'nêu trên' khiđổivịtrí. Chegọi đúngbứcxạ, khônggiờnắng từGHI.

Cùngcatalogv18/câu/clock/Weather; 56cặpgiữmọi dữkiện,tuổi/stage/phépso,
nguồnliênquan/conditionsvàtoànứngviên. Chỉbỏmộtnguồnthuhái lạcviệc; giá
trịnguồnvẫntrongkho,tracenóqua before_packet. replay_final05 dùnghashkhóa
đầu/cuối; final03bịguardloạivìsửacodetronglúcrun, khôngnhậnkếtquả đó.
Testsđầucó4assertionkiểmcáchtrìnhbàycũvà1fixturetrùngsource_version_id;
giữfailurevàcácphépbảo toàn,nốivềđúng yêu cầumới,khônggiảmkiểmnguồn.

Kếtquảtests/shared/HTTP/adoptioncuối xem[báocáo](../../reports/development/20261210_work_answer_review01/RESULTS.md).
Tiếpgiữrõ phần đãsửa ởsynthesis,phầncầnnguồn/độclập; khôngquayvềchỉnh
labelhoặc mởtraining/K đểgiải lỗiđãcódữliệu. NắnggắtvẫnNOT_AVAILABLE;
đất chỉlưuý, khôngyêucầuđo. KhôngđóngtoànG5/G6 từbảnggiờhayPASSphầnmềm.


Chốt vòng: 836 kiểm liên quan qua trước đổi định dạng cuối, 143 kiểm tập trung
qua sau đổi sang danh sách native (không cộng hai số); 17/17 HTTP mới qua.
Trace có 16 ca E5/Qdrant/RRF/BGE thực thi; ngò phân lá thiếu reference row
đủ phạm vi. Không gọi Gemini trong vòng này. Shared giữ 16 lỗi cũ, 0 mới;
47 metric nguyên, 28 NA, 5 p95 xấu hơn, Weather CSV nguyên. Không nhận
độ trễ là hiệu ứng nhân quả hoặc software PASS là chất lượng nông học.

Đã áp local v20/catalog v18, hash bốn module và ready 8000/8080 khớp;
không migration. Rollback pre-work-answer-review-20261210 giữ v18.
Quyết định nhận riêng sửa lỗi này, không đóng toàn G6.5D; còn 10 ca
diễn đạt, 3 ca che nắng, nguồn nối giai đoạn và review độc lập.
Xem [lời HTTP thực](../../reports/development/20261210_work_answer_review01/ACTUAL_ANSWERS.md) và [kết quả cuối](../../reports/development/20261210_work_answer_review01/RESULTS.md).

## 10/12 — G6.5D: ngò còn thiếu nghĩa nắng, chưa có thang nắng gắt

Phản hồi người dùng trên core_work_evidence01/ACTUAL_ANSWERS.md cho thấy
690W/m² lúc11–12 chỉ là số và thứ tự, chưa giải thích nắng. Kết luận xong
trước đó không áp cho phân mức nắng. GHI giờ, DNI, UV, nhiệt không khí và
nhiệt lá không thay thế nhau; không lấy WMO120 hay hiệu chuẩn700 đặt ngưỡng.

Đã rà nguồn rộng rồi kiểm sơ cấp FAO/BOM/ASPS/Open-Meteo, tải rawHTML200.
Nhận một quan hệ vật lý FAO vào sky_reference.radiation_effect có source,
quote/span/document hash; builder kiểm và compiler hiển thị: bức xạ có thể
làm nóng lá, không đánh giá mức nắng chỉ bằng nhiệt không khí. Không suy
lá bao nhiêu độ/cháy lá/liều tưới hay đổi quyền phun/bón. Ngưỡng nhẹ/vừa/
gắt tương thích vẫn NOT_AVAILABLE, không đổi sang vá prompt hoặc gọi
thời gian có nắng là mức gắt. Không thu nhận số cây rừng/PAR nhà lưới.

Cùng27frozen+29HTTPđã lưu:54đổi/2outlooknguyên;56giữnguồn/quote/conditions,
Weather/tuổi/stage/phépso/toànứngviên và lịch/quytrình chính. Citation được
đánh số lại khi thêm nguồn; harness đầu so số citation làm sai, đã sửa so
đúng identity/quote/conditions, giữ bản đầu. 828tests qua,13case mới.
Chỉ Codex tác giả rà phần thêm; không phải expert/held-out/đo skill.
9HTTPmới qua/0Gemini; image/catalogv18 đã áp local, ready8000/8080 vàhash
khớp, rollbackpre-solar-meaning-20261210. Shared16V3cũ/0mới,WeatherCSV
nguyên;47metricnguyên28NA5p95thấp hơn, không nhận causal speedup. Lượt
system01 dừng do Postgreschưachạy, giữ lỗi; system02 sau khởi động đúng
container hiện có,không reset/migration. Nhận riêng quan hệ/giải thích;
phân mức nắng gắt vẫnNOT_AVAILABLE,sharedgatevẫnNO_GO.

Phạm vi đủ tưới/phân/thuốc/phânlá/gieo/cấy/tiêu/thu/che; dữ liệu source/work
v17 nguyên, v18 chỉ thêm quan hệ bứcxạ. Giữ đất là lưu ý. Kết quả shared,
HTTP và adoption cuối ở [báo cáo](../../reports/development/20261210_solar_meaning01/RESULTS.md).
Tiếp cần nguồn GHI/thời gian/cây/giaiđoạn/tácđộng phù hợp và review độc lập;
không nhận quan hệ vật lý là hoàn thiện phân mức nắng hoặc toànG6.5D.

## Hiện hành 10/12 — G6.5D, nguồn đủ nhóm và sửa mất tuyến xà lách

Đã bổ sung 14 hồ sơ/22 bản ghi cho tưới, phân, thuốc/phân lá và gieo; không
đóng toàn bộ kế hoạch từ độ phủ. Ma trận 25 câu có nguồn chính 20→25/25,
tuyến work 24→25/25; 27 cũ giữ nguồn/điều kiện/ứng viên, 11 lời đổi. Lỗi tên
xà lách bị nhận nhầm thành phân lá đã sửa bằng ranh từ và regression.
815 tests, 29 HTTP cuối và trace 0 Gemini; image/catalog v17 đã áp local.
Shared vẫn 16 lỗi V3 cũ, Weather CSV nguyên, không tuyên bố accuracy hay
Recall mới. Phần tiếp là review độc lập và nguồn đúng phạm vi cho ca thực
chưa hữu ích; giữ đủ các nhóm công việc, gốc tuổi và ba tầng khi handoff.
[Report mới](../../reports/development/20261210_core_work_evidence01/RESULTS.md)
chứa nguồn giữ/bỏ, cách đo, rate-limit recovery và rollback.

## Hiện hành10/12 — G6.5D, không đổi sang vòng prompt

Đã đóng sửa projection trời/mây, mô tả bức xạ tương đối, tham chiếu cây con
cho intendedtransplant và bảo toàn conditions khi dùng chungcitation. Đo
27cặp cùng nguồn/clock;25đổi/27giữsource/candidate/31comparison;stage7→9
chỉước tính.801tests/9HTTP/0Gemini,áp localimagev15/catalogv15,Weathergiữ.
Shared16V3cũ/0mới,gateNO_GOnguyên. Không nhận toànba tầng cónguồn mọi tuổi.
Phụ thuộc cần nguồn tương thíchstage–environment–work,nhãnđúngsảnphẩm và
reviewđộc lập; không lấy ngưỡngWMO120 hayhiệuchuẩn700GHIđểgọinắnggắt.
[Report](../../reports/development/20261210_sky_stage_completion01/RESULTS.md)
và đầu DEVELOPMENT_EVIDENCE_LOG giữ lýdo/lỗi/giữ-bỏ,không restart lịch sử.

## 09/12 — G6.5D: nhận xét bằng lời, không nhận ba tầng xong từ số/delta

[Explicit weather judgment](../../reports/development/20261209_explicit_weather_judgment01/RESULTS.md)
sửa tiêu chí thiếu: nóng/lạnh hơn, ẩm/khô hơn khoảng nguồn, giữ qualifier
stage và nhận xét gió; so giờ phun nêu deltaT lẫn gió.27sameinput/31phépso,
giữmọinguồn/context/choices.699tests qua;shared16V3cũ/0mới,WeatherCSVnguyên.
Packet ba tầng chỉ làtrace; không tự chứng minh đủdata.7/27stageRESOLVED,
20ca còn sourcechung/conditional/prospectivehoặc chưaresolve. Nắnggắt theo
bứcxạ chưa cóngưỡngtươngthích;NOT_AVAILABLE. Không biến30,6°C thànhgaygắt
khí tượng(Tmax37–<39) hoặc gọi sourcechunglà chuẩnriêngtuổi. Full3layergate
chưađóng. Tiếpnguồnstage/môitruờng–tácđộngvànhãnđúngscope,reviewđộclập;
khôngtrảlờicó nhiệtchỉvìcósố. Serving/HTTPactualreceipt ởreport,rollbackgiữ.

## 09/12 — G6.5D: nhiệt/gió trong nhận xét chính, hướng dẫn giữ nước có nguồn

[Joint weather advice](../../reports/development/20261209_joint_weather_advice01/RESULTS.md)
supersede việc đẩy nhiệt/gió xuống cuối của synthesis_review01. Giữ câu/clock/
Weather, so compiler cũ/mới cùng catalogv13;27ca bảo toàn nguồn/context/giờ.
Gió và so nhiệt cây trước khuyến cáo; bỏ generic negative disclaimer.5saved+
1HTTPsaved thêm conditional water care nguồn UMN đã đọc, không suy hạn/liều
hoặc tưới phân từ°C. Data ở enrichment_v2/catalogv13, v12 giữ quay lui.
686tests,9HTTP qua/trace0Gemini; đã chuyển local, hash/catalog/readiness có
receipt. Shared vẫn16V3cũ/0mới, không nhận toànG6. Regression kiểm đúng lỗi
user chỉ ra để không lặp việc đặt nghĩa nhiệt/gió thành phần phụ ở vòng sau.
Tiếp nguồn theo đúng sản phẩm/quy trình và review độc lập/người trồng.

## 09/12 — G6.5D: nhận sửa cách giải thích lựa chọn, không nhận toàn lời đã tối ưu

[Farmer synthesis review](../../reports/development/20261209_farmer_synthesis_review01/RESULTS.md)
giữ cùng17saved+10HTTPsaved. Codex tác giả rà toàn lời, nhận6/17 và3/10 ca
hữu ích hơn nhờ lý do chọn giờ phun và dùng tuổi cấy đã biết; các ca còn lại
chủ yếu dễ theo dõi hơn.27 giữ source/context/candidates;680tests và9HTTP
qua,0Gemini. Đã chuyển Docker local, rollback pre-synthesis-20261209.
Không lấy PASS mô tả Weather vòng trước làm PASS toàn đáp án. Shared vẫn
16V3cũ/0mới, không nhận cảG6 hoặc đúng nông học độc lập. Phụ thuộc thực tiếp
là nguồn theo sản phẩm/quy trình và review độc lập/người trồng trên bản khóa;
không tiếp tục vá nhãn chữ hay mở lại training/TopK thay phần đó.

## 09/12 — G6.5D: đã nối mô tả nhiệt/gió vào bản local

[Temperature/windmeaning](../../reports/development/20261209_temperature_wind_meaning01/RESULTS.md):
catalogđãcóthreshold/nguồn,thêmadapterpointcomparison khônggiảTmax/mean;
27sameinput đổi/giữsourcecontext27,full1404qua+finalfocused677qua,
3HTTPnhậnsauphụchồinguồn,0Gemini. Đãchuyểnimage,giữtagpre-magnitude
quaylui. Nhiệt/gióđượcdiễngiải ởWeather cho đủworkfamilies;so với cây/stage
giữriêng. Khôngtạo thangnóng/mátdưới35hoặc nắnggắttừnhiệtđộ.
Sharedgiữ16V3/0mới,47unchanged28NA2latencyregressed3improved,
khôngnhậntoànG6/expertaccuracy/forecastgain. Tiếptheo source-contractlegacy
vàreviewđộclập theo gate hiệncó,khôngtiếptụcđiềuchỉnhpromptđểchethiếudata.

## 09/12 — hiện hành: G6.5D đã chuyển phục vụ local theo phạm vi kiểm

[Serving acceptance](../../reports/development/20261209_serving_acceptance01/RESULTS.md)
đã chốt image/catalog/cờ và startup guard,1.391tests,17lời/packet nguyên,
9nhóm côngviệcHTTPthật cónguồn+lưuhội thoại,thêm15ngày(340mốc tới cuối).
Containerđangchạywork-advice-v12;health/readiness/proxy200,authguard401;
imagecũgiữquaylui. Profile `compose.work-advice.yaml` khôngchạymigration.
Clientđangchạyđãhỗtrợschema;khôngcầnsửaUI đểbậttuyến này.

Subtask G6.5D triển khai/kiểm nguồn đã đóng, gồm sửa G2transport168h cốđịnh
cho câu dài. Chỉ nhận GO local scoped, không nhận cảG2forecastskill,G5tốiưu
hay toànG6/đúngnônghọc. Trace8/9Qdrant+BGE,6E5mới/2cache,1foliar overlay;
Gemini batchmới bịautomaticreviewchặn nên kiểm HTTP dùng keytrống,0provider.
SharedV3tuyếncũkhôngđượcđổiđểlàmđẹp gate. Mọi kếtquả cuối/failure/giới hạn
ở report và CLOSED_SUMMARY;không dùng preview mới làm chứngcứ activation.

Phụthuộc tiếp để nhận kếtluận rộnghơn:reviewđộc lập và nguồn đúngsảnphẩm/
quytrình, cùng bộheld-out thực sự nếuđãniêmphong. Không tựđặt nhãn thuốc,
liều, ngưỡnghại hoặc chỉsốaccuracy, không thêm vòng vá câu chữ không giảthuyết.

Vòng multicriteria_windows01 đã chốt:1.383tests qua/0skip/1warning; shared
100RAG+450Decision giữ16V3/no new failure,47metrics nguyên/28NA/4p95 thấp
hơn/1p95 cao hơn (Weather-only135,856→158,337ms). Không nhận dao động latency
là tác động của code hoặc điểm chất lượng lời. Gate shared vẫnNO_GO.


## G5/G6.5D, 09/12 — gate development so lựa chọn có lý do đã nhận

[Round multicriteria](../../reports/development/20261209_multicriteria_windows01/RESULTS.md)
so các giờ đủ dữliệu trước/sau mưa, nguồn hotdry cùngmốc, các đánhđổi nhiệt/
ẩm/gió/giật/bứcxạ, không utilityscore/nhãn giả.5target2→4candidate,12lời
khác nguyên;17/24sameinputs bảo vệ toànscopework. Source/crop/weather/age
không đổi. Codex tác giả tự rà nhận phần lựa chọn có lýdo; không independent
accuracy/toànG5G6. Draft bảng đã thay dòngtext do frontend chưa hỗtrợ bảng;
không sửa UI. publication_final02 là output mới, chưa bậtchat. Phần scoped
xong; chốt giờriêng sảnphẩm vẫn cầnnhãn +duration, rồi nghiệmthu nội dung/
serving. Không chạy trainingWeather,TopK hoặc vá prompt để thay data này.


Kết quả cuối work_window_synthesis01: 1.373 tests qua/0skip/1warning kế thừa;
shared100RAG+450Decision giữ16V3/no new failure,47metrics nguyên/28NA/5p95
thấp hơn. Lượt này chạy riêng, baseline có tải tests đồng thời; không nhận
đây là tối ưu tốc độ do code hoặc nâng chất lượng tư vấn. Gate shared vẫnNO_GO.


## G5/G6.5D, 09/12 — kiểm khoảng mưa đã vào compiler preview

[Round thực thi](../../reports/development/20261209_work_window_synthesis01/RESULTS.md)
đóng subtask thời gian không mưa liên tục/mưa sau candidate, không nhận toàn
G5. work_feasibility kiểm missing/overlap/boundary/hourly; work_answer nêu
lý do chưa chọn06–07h/17–18h vì mưa ởgiờkếtiếp và chưa có nhãn.5spray đổi
lýdo,12ca chỉlayout;17/24sameinputs,source/age/Weather/work unchanged. G6.5D
preview mới publication_closed03, chưa bậtchat. Next chốtgiờ sảnphẩm cần
nhãn cónguồn +thờigianthực hiện; nghiệmthu nội dung/serving không dùng tests
hoặc editorrewrite làm expertgold. Không quaylại training/TopK vì lỗi này.


## G6.5D, 09/12 — review tổng hợp lời, phát hiện dependency G5

[Năm bản viết lại do Codex biên tập](../../reports/development/20261209_advice_synthesis_review01/REVIEW_AND_REWRITE.md)
chưa là output code mới. Hai khung06–07h/17–18h sát mưa07h/18h: candidate
mát/khôngmưa không đủ là lịch phun. G5cần kiểm khoảng khô liên tục và mưa
sau theo nhãn; thiếu nhãn không suy đủ khoảng chờ. G6.5D cần kết luận công
việc chi phối lý do Weather/tuổi/nguồn. Không thay giai đoạn hiện hành: đây
là dependency xác định khi review, không phải tuyên bố G5đã qua. Review5ca,
không đo code hoặc bật chat; các gate và bộ17/24giữ nguyên. Đánh giá từ ngữ
14CLEARER trước không là14lời tư vấn đạt. Không dùng rewrite làm expert gold.


Vòng plain_farmer_language01: 1.363 tests đạt; shared giữ16lỗiV3 cũ,
47metrics nguyên/28NA/5p95 chậm hơn (có tải kiểm thử đồng thời, chưa quy nguyên
nhân). Không công bố đạt hiệu năng hoặc bật chat; chi tiết trong RESULTS.md.

## G6.5D, 09/12 — vòng từ ngữ dễ hiểu đã có cặp kiểm

[Bản hiện tại](../../reports/development/20261209_plain_farmer_language01/RESULTS.md)
là compiler/renderer trên cùng17cases/catalogv12. Giữ nguyên nguồn/Weather/
tuổi/giai đoạn/numeric/works; hồi quy24giữ5controls. Từ kỹ thuật được viết
thành mức trong tài liệu, số dự báo và chênh cụ thể. Codex tác giả14CLEARER/
3MIXED; không phải quality accuracy, không tuyên bố toàn bộ tốt hơn. Main dài
hơn254từ. Các từ trong nguyên văn nguồn được giữ, không gọi bản dịch là quote.
Subtask từ ngữ xong trong preview; chưa bật chat. Next vẫn G6.5D nghiệm thu
nội dung/serving, không dùng test pass hoặc lexical zero làm giấy phép tự bật.


## G6.5D, 09/12 — đã đóng vòng tự chấm và sửa tiếp17lời

[Bản cuối](../../reports/development/20261209_answer_clarity_review01/FINAL_RESULTS.md)
supersede mục “đánh giá” bên dưới. User chỉ định Codex chấm nên đã tự rà theo
focus/clarity/repetition0–2, không lấy thiếu chuyên gia làm lý do ngừng sửa.
Draft đầu10/17đạt đủ; sửa tiếp7ca trên cùng inputs, cuối16/17đạt diễn đạt,
câu ghép phun–tưới vẫn nhiều dữ liệu. Không biến tự chấm thành gold/accuracy.
1.363tests;17giữ Weather/tuổi/work/profile; source16nguyên,1shade-only bỏ
FAO-tưới lạc trọng tâm;24hồi quy/5controls. Shared còn16V3, không lỗi mới.
Chưa bật chat. Subtask trình bày/ownership xong trong preview; next G6.5D là
xem câu đa việc gọn mà đủ điều kiện và nghiệm thu bản phục vụ sau preview.
Gaps dữ liệu G6.5C/D giữ riêng; không mở lại E5/K/training cho lỗi diễn đạt.

## G6.5D, 09/12 — đánh giá lời đáp theo yêu cầu người dùng

Round `20261209_answer_clarity_review01` dùng17 câu đã lưu (13mixed-work+
4runtime cuối), cùng v12/câu/clock/Weather. User chỉ định Codex chấm; ghi là
author development review, không độc lập/expert. Sửa đúng tầng diễn đạt:
gom vai trò, bỏ lặp ý rửa trôi đã được đề xuất/citation bao phủ, rút câu audit
về phạm vi nhiệt chung. Không đổi retrieval/nguồn hoặc thêm tri thức từ prompt.
Gate: giữ lựa chọn công việc/tuổi/Weather/nguồn/điều kiện, không mất cảnh báo;
chấm riêng focus/clarity/repetition, giữ case còn yếu, so24hồi quy và tests.
Chưa activation, không ép tất cả rubric đạt2 để kết thúc vòng.

## G6.5C/D, 09/12 — v12 nối nguồn đã có, kiểm event sau cắt

[Round hiện hành](../../reports/development/20261209_stage_environment_links01/RESULTS.md)
thêm hai liên kết nhiệt độ chung, không phải hai bảng giai đoạn đầy đủ. Cải cúc
dùng cùng quy trình tại mốc quan sát khoảng14DAS; rau muống nối quan sát14–21DAS
với tham chiếu chung nguồn khác, có kiểm crop/system/goal/fact/quote/version.
Không biến quan sát thành interval hoặc độ ẩm không rõ loại thành AIR_RH.

Đã đo riêng 13 runtime lưu,24 hồi cứu,15 source-stage và22 ca ranh. Case mới
rau_muong_fert cho thấy nguồn sau cắt bị dùng khi chưa có lần cắt, rồi lặp;
đã sửa ưu tiên theo event và không tự lặp chính nguồn thành constraint. Test
cuối1.358 qua. Các bộ trước/sau giữ câu/clock/Weather; không gộp mẫu thành gold.
Giữ v12 preview; không dùng số profiles hoặc test để đóng toàn G6.5.

Phần tự làm tiếp đã đi qua source intake → projection → paired → kiểm SQL/
nguồn giờ → runtime hybrid không provider. Gemini mới bị bộ duyệt tự động
chặn xuất gói; không gọi qua đường khác. Các dependencies để nghiệm thu rộng
vẫn là review nội dung độc lập trên bản khóa, nguồn tương thích cho những ô
còn thiếu và nhãn sản phẩm khi cần kết luận riêng cho thuốc. Sau preview mới
đến quyết định activation/rollout; không training lại Weather hoặc sửa K vì
những lỗi source/event này. Chi tiết measured/failure/adoption trong báo cáo.


## G6.5C/D, 09/12 — đóng subtask mất nguồn tuyến canonical

[Vòng giữ nguồn](../../reports/development/20261209_legacy_source_retention01/RESULTS.md)
đã xử lý năm ca `-07`: V4 43/48 → 48/48, 45/50 lời khác và 50 controls giữ
nguyên, không đổi source/Weather/tuổi/authority. Hai scope clarifications không
có packet giữ riêng. 13 work-preview bodies không đổi; 1.354 tests qua.
Chỉ V3 cũ 17 → 16 lỗi; metric V3 và NO-GO không bị thay bằng V4. Chưa bật v11.

Dependency số 1 của mục dưới đã xong trong phạm vi giữ public claims. Tiếp
theo xử lý **data/crop-work context**: nguồn stage/môi trường phù hợp cho ô
thiếu, nhãn sản phẩm khi cần quyết định phun, rồi reviewer nội dung độc lập
trên bản khóa. Không mở lại K/training hoặc vá prompt để thay nguồn. Debt V3
còn được theo dõi ở `remaining_v3_cases.json`; không dùng số pass V4 như kết
quả chất lượng nông học hoặc xác nhận toàn G6.5 đã hoàn tất.

## G6.5C/D, 09/12 — tích hợp đã đo, dependency còn lại đã khóa

[Đợt nghiệm thu](../../reports/development/20261209_integrated_acceptance01/RESULTS.md)
đóng subtask selector/quan hệ phun–tưới/coverage nguồn giờ15ngày và kiểm lời
qua stack thật. 12paired có2lời đổi;24cũ có4lời đổi;15binding giữ hợp đồng;
17runtime executions/13lời cuối,16E5-Qdrant-BGE,17Gemini valid;1.353tests qua.
Không nhận toànG6.5: shared còn17V3legacy, nguồn môi trường/stage ba cây và
nhãn phun còn thiếu, chưa nhãn nông học độc lập. Chưa bật v11, default v4.

Thứ tự tiếp theo giữ một đường rõ ràng:
1. Tuyến legacy: xử lý đúng năm ca `-07` thiếu public claims theo V4, đồng thời
   giữ17V3 như metric cũ; gate là paired source-claim ownership không mất nội dung.
2. Data: nhận nguồn tương thích để lấp các ô stage/môi trường còn thiếu, nhãn
   sản phẩm khi cần quyết định phun. Không ép bài nào cũng đủ tuổi/T/RH; mỗi
   liên kết phải có căn cứ và phạm vi. Gate là trace quote/date origin/unit/
   statistic/conditions; không nhận treatment thử nghiệm làm ngưỡng ruộng.
3. Khóa ứng viên và reviewer nội dung độc lập, cùng cohort/Weather/source,
   báo hữu ích/đúng trọng tâm/nguồn và regressions. Không đổi nhãn development
   thành held-out. Gate độc lập chưa có nên không tự tuyên bố “best”.
4. Người dùng xem lời cuối trước activation; chỉ sau đó mới nghiệm thu rollout,
   auth/HTTP/load/SLA theo protocol riêng. Không bật chỉ vì tests pass.

Đã chạy xong không làm lại: paired12/24/15, real hybrid/generation17lượt,
source quote contracts13lời, kiểm nguồn giờ360/360 và scorecard cuối. Weather
AI không cần training lại để hoàn thiện phần nguồn/khuyến cáo này.

## G6.5C/D, 09/12 — source-section metadata đã sửa trong preview v10

[Round kiểm mục tài liệu](../../reports/development/20261209_source_section_binding01/RESULTS.md)
sửa title32work rows/2stage records xà lách theo heading/trang đã kiểm. Cùng24
câu có1lời đổi tên;15ca cũ có2lời đổi tên, không đổi lựa chọn/quote/điều kiện/
phépso. Không coi đây là thêm ngưỡng hoặc hoàn thiện stage-environment ba cây.
Phần metadata mục xà lách trong dependency2 bên dưới đã xử lý ở projection;
canonical/index phục vụ giữ nguyên, v10 chưa rollout. Nguồn tương thích và
full runtime/nhãn nội dung vẫn cần kiểm theo thứ tự đã chốt.

## G6.5C/D, 09/12 — intake nguồn, dữ liệu có cấu trúc và vector index riêng

[Audit source intake](../../reports/development/20261209_source_intake02/RESULTS.md)
xác nhận registry→catalog v9→compiler; thêm JSON không tự ingest SQL/Qdrant hoặc
bật chat. Bốn đầu mối kiểm thêm chưa cung cấp profile mới đủ điều kiện; giữ
0 accepted additions, v9 preview/v4 serving. 59 focused tests đạt; không đổi
code/accepted config nên không đo lại shared hoặc nhận cải thiện câu trả lời.
Thứ tự bên dưới giữ nguyên: nguồn đúng phạm vi → projection mới → paired và
full runtime → nhãn nội dung/preview. Chưa thông qua source gaps của ba cây.

## G6.5C/D, 09/12 — source-stage subtask đã đo, chưa phủ đủ hoặc rollout

[Round source-stage/environment](../../reports/development/20261209_crop_stage_sources01/RESULTS.md):
projection v9 bổ sung 1 mốc quan sát 7–10 DAT và 4 profiles (3 stage-specific,
1 protocol-general). Cùng 24 câu cũ giữ nguyên,15 ca nối nguồn riêng có 6 lời đổi,
15/15 contract qua; không có nhãn nông học độc lập.1.343 tests qua/shared 17 lỗi cũ/
0 mới. Năm ca DAT là cùng một bối cảnh qua 5 công việc, không 5 ruộng. Tưới/phân/phun/che/
tiêu có ca dương; gieo là ca âm, cấy/thu chưa có ca dương mới. Không gọi lại provider/hybrid
hoặc đổi Weather Model, serving v4/cờ false giữ nguyên. Không đóng toàn C/D.

Thứ tự tiếp theo và điều kiện qua:
1. **Source gaps:** dùng `source_coverage.csv` và 57+1 records, tìm mối nối tuổi/gốc
   tuổi–giai đoạn–môi trường cho bối cảnh còn thiếu (đặc biệt 3 cây). Qua từng join
   khi có nguyên văn/locator/version, cùng đại lượng và phạm vi/qualifier kiểm được;
   mốc quan sát không biến thành interval. Ghi rõ ô chưa tìm được, không điền giả.
2. **Source/card + full runtime:** sửa metadata mục xà lách kế thừa, kiểm tuổi/gốc
   tuổi từ request thật, chạy v9 qua ChatService trên câu/Weather/clock tương thích;
   đo giữ nguồn/công việc, ca âm, regressions và trace hybrid/provider đúng thực thi.
   Không tính replaycompiler là mới chạy E5/BGE/Gemini.
3. **Phun đúng sản phẩm + nội dung:** kiểm nhãn/rainfast/PHI khi có nguồn hợp lệ;
   tưới/phân/gieo/cấy/thu/tiêu vẫn có cohort riêng. Cần nhãn nội dung độc lập,
   giữ held-out và preview trước khi bật; tests/counts không thay advicequality.

Kết luận cũ “chưa có so môi trường riêng stage” vẫn đúng trên 24 câu cũ; bộ 15 mới
đã có 7 phép so stage và 5 chungquytrình trong phạm vi hẹp. Khôngsupersede hạn chế chuyển
vùng/giống/nhà lưới, thiếu thời gian/statistic của nguồn hoặc chưa cóexpert labels.

## G6.5C/D, 09/12 — quan hệ nguồn giờ/môi trường đã nối; source-stage chưa đủ

[Vòng môi trường runtime](../../reports/development/20261209_environment_runtime_relations01/RESULTS.md)
đóng subtask truyền quan hệ có sẵn qua projection đến compiler, không đóng toàn
C/D. Đã có kiểm4snapshot/anchors, T–RH cùngmốc, wind analogy, cân bằng nước và
chăm mới cấy. Baseline24tái tạo,13đổi/11giữ, nguồn/tuổi/primaryselection giữ,
1.322tests, shared17lỗi cũ/0mới. Không lấy activation/cardcounts hoặc fixture
dương thay nhãn đúng khuyến cáo. Giữpreviewtrướcrollout/cờfalse/catalogservingv4.

Phụ thuộc hiện tại theo thứ tự:
1. **Source-stage/work data:** dùng `stage_coverage.csv` và57bản ghi để lấp cặp
   tuổi/gốc tuổi→stage hoặc mốc công việc→môi trường/biện pháp cho5cây. Phân
   biệt source-general và stage-specific, air/soil, field/nursery, DAS/DAT/DAE.
   Nguồn khác được nối nếu tương thích, không chuyển đồng nhất chỉ qua keyword.
   Qua bước khi có quote/locator/version, điều kiện và audit của từng join;
   unavailable vẫn được ghi rõ, không épRESOLVED hoặc bịa khoảngstage.
2. **Product-dependent spray:** đúng sản phẩm/nhãn cho giới hạn gió, khoảng
   tránh mưa/cách ly. Tổ hợp25°C/40% từ hướng dẫn drift không là nhãn chung.
   Qua bước bằng kiểm phạm vi/missing-data/PHI/counterexamples, không bằng
   một mẫu không mưa hoặc một tham số gió thấp.
3. **Answer validation:** cùngcohort/clocks/source cho trước/sau ở mọi task;
   preview actualanswers và nhãn độc lập/held-out riêng. Giữ nguồn/điều kiện
   cần thiết đồng thời đọc nội dung hữu ích, không chỉ số test/độ ngắn/citation.

Ba stage references hiện chỉ SOURCE_OBSERVATION_ONLY, không xác nhận toàn
khoảngstage; số so môi trường riêngstage vẫn0. Nhánh Weather Model giữ nguyên,
không huấn luyện lại hoặc đổi mô hình chỉ để lấp bảng kết quả answer.

## G6.5C/D, 09/12 — work-focused runtime đã nối, nghiệm thu bằng lời thật

Trạng thái và bằng chứng mới nhất:
[vòng tích hợp work runtime](../../reports/development/20261209_work_runtime_finish01/RESULTS.md).
Nối chọn nguồn theo công việc/vật tư/mốc tuổi vào ChatService bằng cờ riêng
`RAG_WORK_ANSWER_ENABLED`, kết hợp nguồn giờ đã kiểm và hybrid thực. Gemini chỉ
sắp xếp các câu đã kiểm; source cards giữ quote/điều kiện/giới hạn. Tất cả tưới,
tiêu, phân, phun, gieo/cấy, thu và che được đưa vào phép hồi quy 19/5 và probe9;
không thay phạm vi thành phân bón. Preview trước rollout vẫn là điều kiện người
dùng đã yêu cầu. Không dùng số test/provider response làm advice accuracy.

Vòng tích hợp đã đo xong:1.306tests đạt,19work/5controls,21thao tác/20nguồn chính
và1ca phun cần xác định vật tư; probe9provider/8hybrid, source overlay gieo riêng.
17lỗi shared cũ/0mới. Đã lưu lời cuối và đọc từng ca; không mặc định bật chat.
Phần môi trường riêng giai đoạn chưa đủ:3/19stage resolved,22phép so là nguồn
chung. Đây là nghiệm thu subtask chọn nguồn/ghép runtime, chưa đạt toàn bộ C/D.

Điều kiện đóng subtask runtime: kiểm test liên quan; ghép lời/source identity
qua cả8nhóm công việc; cùng19/5 với clocks/Weather nguồn cũ; probe9 nguồn thật
và trace E5/Qdrant/RRF/BGE/Gemini; phân biệt source-only, fallback, clarification;
ghi mọi ca kém đi/thiếu nguồn. Không tự coi stage-specific environment hoặc
hướng dẫn đúng thuốc đã đầy đủ từ projection này. Next dependency sau nghiệm
thu là lấp các ô nguồn đó theo coverage, rồi đo nhãn độc lập/câu held-out trước
kết luận chất lượng tổng quát, không tiếp tục sửa riêng từng nhãn chữ.

## G6.5C/D, 09/12 — nối acquisition giờ vào tuyến ChatService và đầu vào diễn đạt

Đang đo policy runtime opt-in `rag_reference_hourly_primary_enabled`: hỏi đáp
thông thường/current lấy đúng một nguồn giờ; lựa chọn Weather AI rõ ràng vẫn
là chế độ nghiên cứu riêng. Không bật toàn bộ tuyến G6.5 generation đang pending.
Tách `advice_default_mode` với `default_mode` của trang Weather, không đổi nhãn
biểu đồ hoặc âm thầm đè lựa chọn AI đã chọn. Client chỉ gửi vị trí/cửa sổ, không
gửi giá trị Weather làm bằng chứng.

Acquisition server gắn SHA payload JSON canonical, URL, fetched_at/expiry,
snapshot ID. Không gọi đó là hash byte HTTP. Đồng hồ yêu cầu khác đồng hồ sau
thu thập: forecast tải trong request được kiểm ở evaluation clock thực, không
backdate về trước lúc gọi API hoặc nhét vào các câu hồi cứu. Gate dùng chung
với preview: địa điểm/nguồn/thời hạn/khoảng gốc, không native fallback. T/ẩm/gió
điểm, gust max, bức xạ tới mean, mưa/ET0 sum và VPD riêng; không đổi thành bảy
biến model tự phát triển hoặc độ ẩm đất. Context LLM nhận summary gọn, trace
còn đủ operands; không gửi định vị chính xác hoặc internal snapshot path.

Tìm thấy khi chạy nguồn thật qua tuyến hiện hành: formatter cũ chọn giờ phun
23–00 chỉ vì gió điểm nhỏ nhất, và một số ca tiêu/cấy kéo nhánh tỉa không đúng
công việc. Đã ngăn min-wind optimisation trong hourly-primary, không nhận toàn
khâu chọn nguồn/lời đáp đã đạt chỉ từ nối nguồn. Source/stage/work selection
còn phải nối với bản G6.5 đã kiểm. Phạm vi vẫn tưới/tiêu/phân/phun/gieo/cấy/thu/che.
Kết quả, ca cụ thể và adoption ở
[round runtime](../../reports/development/20261209_hourly_runtime01/RESULTS.md).


Kết quả vòng runtime: 1 HTTP Weather thật / 168 điểm / không thiếu biến,
9 prospective cases đủ5cây,0modelcall/0LLM/0DBwrites. Sửa riêng min-wind ở2ca
phun; các lỗi drainage/transplant/foliar/shading và source assembly ghi trong
preview, không pass chất lượng. Bộ19/5 cũ giữ19lời/cards và5controls nguyên.
Full1.284tests pass, cache217tests pass sau change; frontendtypecheck/4tests/build
pass. Shared giữ17V3fail cũ/0mới,47unchanged/28NA,4latency nhanh/1chậm. Chưa có
independent semantic/agronomic labels; không gọi gainaccuracy. GO data-source
integration opt-in; NO-GO full runtime answer rollout. Next nối work-focused
selection/assembly G6.5 vào runtime thay legacy nhầmtỉa/mốcnguồn. Không đổi.env
hoặc container đang phục vụ, không nhận giao diện đang chạy đã dùng source mới.

## G6.5C/D, 09/12 — chọn nguồn giờ cho tư vấn, giữ Weather Model trong nghiên cứu

Theo yêu cầu mới của người dùng, bản xem trước dùng chính sách `hourly_primary`:
chỉ một nguồn dự báo giờ cho số liệu, khung giờ và phép so tham chiếu cây. Không
cộng/ghép số model 6 giờ vào lời chính hay tự fallback sang model khi nguồn giờ
không qua kiểm. Không xóa hoặc hạ ưu tiên nhánh Weather Model: mô hình, dự báo,
so sánh giữa nguồn và chỉ số nghiên cứu giữ riêng trong trace/report.

Đây là đổi **chính sách nguồn**, không phải nguồn giờ đã được chứng minh chính
xác hơn. Bộ 19 công việc/5 đối chứng, clocks, raw HTTP, nguồn nông học giữ nguyên
so với nhánh hourly trước; raw generation lưu nguyên nhưng không được coi là
phản hồi LLM mới dùng nguồn giờ. Tính lại tổng mưa và phép chênh nhiệt/ẩm từ các
mốc giờ; bản cũ dùng 27,19°C không còn được ghép vào phép so khi nguồn giờ lên
32,2°C. Chỉ chuyển các tham chiếu chung đã được kiểm; không biến thành ngưỡng
riêng giai đoạn, tổn thương cây, liều hay quyền phun. Các ứng viên ngoài khoảng
giờ đã kiểm được ghi chưa đánh giá, không vay kết quả khoảng hỏi cho ngày khác.

Nguồn giờ cũ là Single Runs lưu trữ tải sau clock câu hỏi; tiếp tục chỉ dùng
retrospective preview, không backdate và không gọi đây là test vận hành trực
 tiếp. Không bật chat trong bước này. Số đo và quyết định cuối tại
[RESULTS](../../reports/development/20261209_hourly_primary01/RESULTS.md).


Kết quả cuối vòng chính sách: 19/19 lời dùng một nguồn giờ; 739 phép so chung
được tính lại; 18 yêu cầu đủ mưa, ca gieo 354 giờ chỉ ghi tổng phần có dữ liệu.
19/19 raw/cards/constraints, 5/5 controls giữ. 1.256 tests pass, shared giữ đúng
17 fail V3 cũ/0 mới; 47 metrics giữ, 28 NA, 3 latency chậm/2 nhanh. Không advice
accuracy/expert gold. Giữ NO-GO chat mới; dependency snapshot vận hành và kiểm
điều kiện sản phẩm/công việc, không chọn nguồn dựa vào kết quả thuận tiện.

## G6.5C/D, 09/12 — calendar fix đã đo, dữ liệu giờ có nhưng không là action approval

[Kết quả hai mode](../../reports/development/20261209_candidate_context_finish01/RESULTS.md).
Calendar resolver sửa ngày07→08/12 ở ca phun gần thu, giữ clock lịch cũ và
không làm mới fieldstate; cùng Weather1main sửa/18giữ.196ứng viên tính lại tuổi/
lịch/nguồn.19raw/cards/constraints và5controls giữ.1.252tests đạt; shared17V3
fail cũ/0mới,3latency nhanh/2chậm; không đo độc lập advice accuracy.

Đã chủ động tìm được2forecast modelruns lưu trữ qua3HTTPweather calls. Mode
retrospective19ca dùng chúng như nguồn độc lập:17main đổi/2giữ; mưa13–17 và
hai trade-off giờ phun06–07/17–18 có operands thật, không đặt trọng số/chọn
nguồn thuận tiện hoặc gọi forecastđộc lập làTCN. Không backdate fetched_at/
expiry, chưa có releaseclock lịch sử chính xác. Strictasof và retrospective
gates tách, không coi thí nghiệm thêm nguồn là pairedforecastgain.

Phụ thuộc tiếp **C/D**: đối chiếu điều kiện sản phẩm/nguồn cho từng phương án,
tính tương thích công việc, phần cần quan sát/nhật ký thật; không tăng cấp một
candidateweather thành phun/bón được. Giữ19/5 và toàn bộ nhóm việc. Snapshotgiờ
vận hành phải lưu trướcclock, cófreshness vàprovenance; không nhồi currentforecast
vào câu hỏi cũ. NO-GO bậtchat mới; code calendar đã sửa nhưng không tự nhận
containerđangchạyđãcậpnhật khi chưabuild/restart/runtime trace.

## G6.5B/C/D, 09/12 — chốt dữ liệu/kiểm, chưa chốt chat

[Round quan hệ Weather–công việc](../../reports/development/20261209_weather_work_relations01/RESULTS.md):
thêm5nguồn sơ cấp có snapshot/hash/quote, ghép đúng instant T/RH, scoped thuốc,
đối chiếu độ lớn gió và netradiation, chăm sóc sau tưới phân ngò/cấy có nguồn.
13main đổi/6giữ,5controls nguyên;1.222tests đạt. Shared vẫn đúng17V3fail cũ,
0mới;3latency chậm/2nhanh. Rà tác giả4betterinformation/4mixed/10unchanged/
1contextfail; không dùng các số này làm accuracy hay nghiệm thu ba tầng.

Dependency hiện hành **G6.5C — bối cảnh và phương án**: giải quyết ngày thu
mâu thuẫn từ câu người dùng so với hồ sơ; xác định điều kiện vật tư/nhãn và nối
snapshot dự báo giờ phù hợp để chọn giờ, không tiếp tục sửa prompt. Hourly đã
có client trong repo nhưng chưa vào research!=None; nguồn phụ phải ghi riêng,
không biến thành dự báo TCN hoặc đổi clock cohort. G6.5D kiểm cùng19work/5controls
trên quyết định đúng trọng tâm, giữ toàn bộ họ công việc. NO-GO chat mới.

## G6.5B/C/D, tiếp qua09/12 — dữ liệu bổ sung và kết luận có điều kiện

[Round nguồn/nhiệt/mưa/hướng dẫn trực tiếp](../../reports/development/20261208_work_answer_completion01/RESULTS.md).
Không lấy yêu cầu stage-specific stress model làm cổng chặn mọi thông tin. Mốc
tuổi có nguồn + tham chiếu môi trường chung + hướng dẫn công việc trực tiếp có
thể tạo lời tham khảo có điều kiện, ghi rõ phạm vi. Gate chẩn đoán stress/liều/
quyền hành động và nhãn thuốc vẫn riêng, không giảm chuẩn bằng thêm chữ “có thể”.
Lời mới giải thích cận mưa trước link, có phép so nhiệt, chăm sóc trước/sau cấy,
phương pháp tưới ngò.6h không chỉ ra giờtạnh; bước dữ liệu thời gian kế phải là
hourly/nowcast cùng provenance, không tiếp tục sửa prompt để bịa giờ.

## G6.5B/C, 08/12 — trạng thái ba tầng phải tách rõ trong mỗi lần báo cáo

Đã nối source Weather→tham chiếu cây/tuổi→work premises thành packet có kiểm
tính lại; [kết quả/ca thật](../../reports/development/20261208_three_layer_join01/RESULTS.md).
14ca có mô tả mưa,8ca có phép so cây (6hiển thị đúng trọng tâm),1ca có ước tính
cây con theo cửa sổ tuổi. Không phải toàn8ca có chuẩn theo giai đoạn. **0ca đủ
stage-environment-effect-action**; điều này phải hiện trong coverage/gate, không
được bỏ khỏi báo cáo vì đã có nguồn và câu trả lời.

Dependency B: nguồn tuổi/stage và source environmental range/effect tương thích
scope, có thể khác tài liệu; không yêu cầu một paper chứa mọi trường và không
gán general range thành stage-specific. C: đối chiếu đa biến/candidate và xung
đột ngày theo nguồn dữ kiện. D: lời cuối trên cùng19/5 và xem trước. Scope đầy đủ
các việc, không quay về chỉ phân hoặc chỉ bổ sung nhiệt độ nảy mầm.

## G6.5D, 08/12 — hoàn tất bản xuất lời đáp, chưa qua toàn bộ cổng tư vấn

Đang kiểm farmer publication và phản hồi tham khảo có nguồn khi provider lỗi.
Ba thông báo thiếu Weather user chỉ ra được chuyển khỏi lời chính vào trace;
số liệu có thời gian, nguồn và điều kiện vẫn giữ. Bộ cố định19 công việc/5 đối
chứng gồm tưới, tiêu, phân, phun, gieo/cấy, thu và che. Không đổi Weather model,
không dùng fallback làm provider success hoặc test count làm advice accuracy.
[Bằng chứng hiện tại](../../reports/development/20261208_farmer_advice_finish01/RESULTS.md).

Sau kiểm vòng này, dependency thực sự là G6.5B/C: làm rõ ngày thu trong bối cảnh
phun gần thu; bổ sung nguồn cho phun nước lên lá, tưới đêm, thu sớm do Weather,
liên hệ môi trường–stage và điều kiện nhãn thuốc. D phải đo lại cùng bộ sau đó.
Không mở thêm cohort hoặc viết “có thể” để lấp ô bằng chứng; không bật toàn v9
trong chat trước khi lời đáp/candidate thực sự đạt. Lọc hiển thị mặc định hẹp
không đồng nghĩa bật tuyến v9. Phân cấp mưa24h trong outlook chỉ mô tả Weather,
không tự xác nhận úng hoặc quyết định gieo. Các bước A/B/C/D bên dưới giữ nguyên.

## G6.5B, 08/12 — shared measurement đã tiếp tục được; nguồn tầng2 là phụ thuộc kế

[Hai run và compare](../../reports/development/20261208_weather_resume01/RESULTS.md)
đã hoàn tất sau start lại data containers có sẵn. Cùng100RAG/450Decision vẫn
17failure V3 cũ,0mới;47metricsunchanged/28NA,5latency chậm hơn baseline cả2run.
Lượt lặp giảm so lượt đầu nhưng chưa nhận performance gain. Không bật chat.
Diagnostic V4 riêng43/48eligible,2excluded,5rain/windcases cần rà vai trò nguồn;
không thayV3 hoặc dùng software checks làm nhãn advice. Không sửa source code.

Tiếp G6.5B: đọc/xác minh source tuổi–stage–environment và tác động/work đúng
scope; ưu tiên dữ liệu có thể dùng chung, không ép phải có đủ tuổi trong một
tài liệu hoặc chuyển trial setting thành optimum. Discovery ledger chưa nguồn
nào admission. Giữ5rain/windcase và toànworkscope. Sau B mới kiểm candidate
C và lời cuối D cùng19/5; không xóa case hoặc chèn lại mọi đoạn chỉ để pass.

## G6.5B, 08/12 — tầng1 đã có code và số đo; ba tầng được lưu trong AGENTS

**Subsystem:** source-bound numerical interpretation. [Kết quả](../../reports/development/20261208_weather_interpretation01/RESULTS.md).
Đã thêm config dữ liệu chuẩn có parent seal; validate/interpret/verify và
adapter opt-in giữ Td/STR/QCwind, không đổi default/forecast. Mưa đúng12/24/48h,
đủ coverage; giữ tổng phần có dữ liệu. Không ép instant thành Tmax/meanwind,
net energy thành nắnggắt, hoặc nhãn khí tượng thành cho phép công việc.

Cùng19/5/21workoperation và196candidate:14candidate phân cấp được mưa;
192subwindows có thể chồng,0requested đủ tổng đúng mép. 67 crop packets cũ đều
tham chiếu chung/not-age-specific. 832tests đạt; sharedINCOMPLETE sauOSError,
Docker probe không khởi động được; chưa compare mới. NoAPI/training/SQL/serving.

B chưa hoàn tất: tiếp nguồn tuổi→stage→environment và nguồn effects/practice
đúngscope. Sau đó C đánh giá từng phương án đa biến, mốc bón/PHI/trước-sau/
JOINT; D chấm lời cuối cùng19/5 và preview. Không quay sang sửa prompt hoặc
coi số đường graph/nhãn Weather là gain advice. Tưới/tiêu/phân/phun/gieo/cấy/
thu/chống nóng giữ đủ; không chọn công nghệ chỉ vì user nhắc graph.

## G6.5, 08/12 — kết luận từ hồ sơ phương án, không từ một khối context

Đã làm rõ thiết kế B/C trong WORK_KNOWLEDGE_DESIGN.md mục7: truy xuất theo ô
bằng chứng bắt buộc/phụ trợ của từng việc và vật tư; graph mở rộng có mục đích,
giữ scope/protocol và nguồn. Mỗi candidate có điều kiện cấm/bắt buộc/ưu tiên/
thông tin, các phép so và kết luận phù hợp/không nên/có điều kiện/chưa chọn được.
Không bù điều kiện cấm bằng điểm thuận lợi hoặc bỏ ràng buộc vì topK thấp.
Đây là thiết kế, chưa triển khai và không có đo mới. Gate là kiểm tính đầy đủ
bằng chứng cần, đúng phạm vi, kết luận có hỗ trợ, phản ví dụ đa biến và lời cuối;
không lấy testcount/đường graph thay nhãn nông học. Thứ tự B→C→D bên dưới giữ.

## G6.5, 08/12 — nền dữ liệu quan hệ đã có; chưa là bộ suy luận hoàn chỉnh

**Subsystem vừa làm:** source/work relationship graph, không sửa prompt/chat.
[Thiết kế và gate A/B/C/D](WORK_KNOWLEDGE_DESIGN.md) ·
[Report](../../reports/development/20261208_work_knowledge_graph01/RESULTS.md).

A đã triển khai trong development: sáu annotation nguồn, graph/query/recompute,
source/quote/offset/scope, age/dependency/Weather; tách điều kiện với hướng dẫn.
Cùng19work/5controls/21operation:12path ở9operation;0 numeric classifier mới.
757tests đạt; shared vẫn cùng17lỗi cũ, không có lời cuối mới hoặc quality gain.
Không đổi serving/SQL/model/retrieval. A chỉ đạt data/trace gate, chưa toàn G6.5.

Thứ tự không đổi sau handoff:
1. B — bổ sung/duyệt numerical reference và quan hệ cơ chế theo đúng scope;
   tái dùng catalog bảy biến + nguồn cây/giai đoạn, ghi gap thay tự tạo ngưỡng.
   Phải đúng metric/unit/statistic/height/period/QC và giữ full precision.
2. C — evaluate từng candidate bằng các quan hệ đã duyệt, tính lại tuổi/mốc bón/
   PHI, đa biến và trước/sau/nhiều việc. Không chọn ngày chỉ vì ít mưa.
3. D — lời đáp từ kết quả đã kiểm; cùng19/5 và diagnostic có version, đo task,
   Weather reasoning, nguồn, context, focus, readability, safety; xem preview
   trước activation. Không lấy coverage/test count làm bằng chứng advice tốt.

Database mapping/release còn cần kiểm canonical identity ↔ SQL identity trước
migration. Phạm vi tưới/tiêu/phân/phun/gieo/cấy/thu/chống nóng giữ đầy đủ; seed
không bao phủ hết, không thu hẹp sản phẩm theo nhóm dễ thêm relation.

## G6.5, 08/12 — referencecatalog đủ7biến đã có, runtime vẫn chưa áp

**Subsystem:** knowledge/reference normalization trước numericfeasibility.
[Đủ7biến, ýnghĩa, band cónguồn và phần thiếu](../../reports/development/20261208_weather_reference_catalog01/RESULTS.md).
7targetmatchcontract,11source,18bandmưa/3bandnóng/12cấpgióthamchiếu; u/v là
vector, Td cầnT đểRH, SSR/STRnetenergy không tự cóthang nắnggắt. Chưa có chuẩn
cropstage mới đãduyệt hoặc mốcSSR/STR6h phùhợp; ghi thiếu, khôngtựđiền.
Meanwind/height/period/statistic phải match, referencegiórounding chưaclassifier.

GOreferencecatalog/kiểm cấu trúc; chưacode/serving/metricWeather hoặc quality mới.
Bước kế numericcomparison có source/quantity/statistic/period/height/QCgate,
sourcecropstage+work/material và multivariatetradeoff; diagnostics riêng,
regression19/5 không đổi. Không thay thresholdsource bằng quantile tùyý, không
coi sourcecoverage hay hiểnthị đủ7con số là cải thiệnđápán. SourceJOINT/aftercare
vẫn là dependency, không dùng catalog như thaythế planner.

## G6.5, 08/12 — hợp đồng đủ7biến Weather gốc

Danh sách đã kiểm: **2t,2d,10u,10v,tp,ssr,str**. RH là derived từT/Td;
tốcđộ/hướnggió derived từu/v. Gió10m không làgiógiật/tántạiđất; SSR/STR
là nănglượngthuần tíchlũy, không đồngnhất với incoming/PAR/UV hoặc cựcđạinắng.
STRâm cóýnghĩa, khôngclip0. Nốinguồn theođúngstatistic/period/unit/cropstage/work;
cânnhắc cảđiềukiện xungđột thaychỉné mưa. Khôngép mọicâu phải liệtkê7biến;
trace cần ghi biếnảnhhưởng/ràngbuộc vàlýdo biếnkhôngdùng.

PROPOSED; chưa cócode/measurement mới. Ngưỡnggióphun từnhãn/nguồn phùhợp,
không lấyBeaufort thay mọi sảnphẩm; ngưỡngbứcxạ phảiđúngđạilượng, không tựtạo
ngưỡngnắnggắt.7biến chưa tựđủ ET0/ETc. Chi tiếtvàgate ở [evidencelog](DEVELOPMENT_EVIDENCE_LOG.md).

## G6.5, 08/12 — gate nguồn ngưỡng trước khi gán nhãn Weather

Yêu cầu bổ sung cho multi-variable feasibility: ngưỡng phải có source/version,
metric/statistic/period/unit, biênso và phạmvi crop/stage/work. QCVN84:2024 phụlụcB
có12/24/48h, không tự tạo6h bằngchia. Nắngnóng khí tượng dùngTxmaxngày35/37/39°C,
không đồngnhất với khoảngthíchhợp hoặc stress cho cây. Sourceoptimum không phải
ngưỡngthiệthại, điểm24°C không tự làupperlimit. Nhãn mưanhỏ không tự xácnhận
khôngrửatrôi, đấtkhô hoặc phunđược. Chi tiếtnguồn/biên ở entrymới [evidencelog](DEVELOPMENT_EVIDENCE_LOG.md).

PROPOSED/nguồnđãđọc, chưa nhậpcode/serving hoặc cómetricmới. TrướckhiGO phải
kiểm biên, đủkhung, điểmvsmean/max, cùnggiờ T/RH, saiđạilượngđất/khôngkhí,
sourcecrop/stage và cases thiếu/mâu thuẫn; so lời cùng19/5, khôngaccuracygiả.

## G6.5, 08/12 — bổ sung yêu cầu đánh giá thời tiết phối hợp, không chỉ né mưa

**Subsystem tiếp theo: multi-variable work feasibility + candidate planning.**
User yêu cầu nối mưa, nhiệt độ, RH, gió và bức xạ theo cây/giai đoạn/công việc để
nhận xét có lý do: điều kiện làm tăng mất nước, nắng gắt, chuỗi mưa, bất lợi khi
phun. Đây là PROPOSED, chưa có code/benchmark mới hoặc bật chat trong lượt này.
Không thay dependency source relations/aftercare đã ghi; cả hai cần cho planner.

**Kiểm trực tiếp:** `work_feasibility.assess_work_weather` hiện bind source rules
với rain. Premise phun có gió/nắng nhưng chưa tính phép so định lượng đủ các biến.
T/RH/gió có xuất hiện trong main chưa chứng minh chúng đã ảnh hưởng quyết định.
`weather/resolution.py` đã route hourly và6h độc lập; có route không chứng minh
planner đã chọn đúng giờ, hoặc dữ liệu stale/thiếu đã đủ chọn giờ an toàn.

**Hợp đồng triển khai chung, không viết riêng từng câu hỏi:**
1. Gắn từng giá trị với thời gian, khoảng/thống kê, đơn vị, QC, run/source và
   độ mới. T/RH/gió/bức xạ dùng cùng thời điểm/khoảng tương thích. Không ghép
   Tmax với RHmin ở giờ khác thành một tình huống có thật; không lấy bức xạ6h
   tích lũy làm cực đại nắng tức thời; gió tại mốc không phải gió giật.
2. Nối condition/effect được nguồn hỗ trợ với work/material/crop/stage. So đúng
   nhiệt độ không khí, RHkhôngkhí, thời gian/thống kê và phạm vi; không dùng độẩm
   đồng ruộng làm RH. Có khoảng nguồn thì lưu chênh lệch với mép phù hợp; không
   coi mốc tối ưu là ngưỡng thiệt hại. Thiếu threshold vẫn giải thích cơ chế định
   tính có nguồn và số liệu thật, không tự gán nhãn cao/thấp theo cảm tính.
3. Mỗi candidate có các tác động thuận/bất lợi và điều kiện bắt buộc: ítmưa nhưng
   nóng/khô/gió có thể không tốt cho phun; cómưa không tự cấm tưới hoặc xác nhận
   cây đủnước. Mưa lặp lại không chứng minh cườngđộ hoặc đấtúng. PHI/đợtbón không
   được bù bằng thời tiết dễchịu. Đất chỉ nhắc quan sát nếu hữuích, không yêu cầu
   nhập sốđo như điều kiện mặcđịnh để có thôngtin chăm sóc.
4. So cùng dữ liệu, hạn và điều kiện của từng việc. Loại vi phạm cứng có nguồn;
   giữ phươngán cóđiềukiện khi hợp lý. Không cộng trọngsố tự chọn để gọi tối ưu.
   Hourly cònmới/đủđộphủ dùng cho chọngiờ;6h dùng xu hướng, không chia mưa thành
   giờ giả hoặc tuyên bố khoảngítmưa là khoảngkhô. Mâu thuẫn nguồn phải lộ ra.
5. Lời đáp nối dữ kiện→ýnghĩa→việcnênlàm→căn cứ cây/nguồn; không liệt kê bảng
   Weather rồi kết luận chỉ từ mưa. Các nhãn hanhkhô/nắnggắt/giómạnh chỉ dùng
   khi có căn cứ tương thích; nếu chưa có, nêu số liệu và tác động được hỗ trợ.

**Phạm vi kiểm:** tưới/tiêu, bón/tưới phân, phun, gieo/cấy, thu hoạch, chốngnóng
và nhiềuviệccùnglúc. Ưu tiên thêm quan hệ dùng chung thay vì chỉ sửa bón phân.
**Đánh giá trước GO:** giữ nguyên19work/5controls làm regression; diagnostics
multivariable có version riêng, ghi rõ giả lập/author-designed, không nhãn
nông học gold. Theo từng tác động có nguồn: thaymưa/T/RH/gió/bứcxạ riêng, kết hợp
trườnghợp xungđột, kiểm thốngkê/giờ/sourceunit/QC/thiếu/stale. Mỗi khuyếncáo có
trace source+weather và lýdo giữ/loại; không bắt mọi thayđổi phải đảo quyếtđịnh.
Đo số ca thực sự dùng T/RH/gió/bứcxạ trong phép so/tác động (khác với hiển thị),
vi phạm ràngbuộc, số quyếtđịnh cóích/abstention, task/Weather/source/support theo
rubricv2 trên lời cuối. Không nghiệmthu chỉ bằng coverage hoặc tests. Chưa có
số đo ở lượt ghi kếhoạch này; baseline vẫn source_bound_advice01.

**Cơ sở phương pháp:** [FAO56 — evapotranspiration](https://www.fao.org/4/x0490e/x0490e04.htm)
liên kết bứcxạ/T/RH/gió với bốc thoát hơi. [Health Canada — spray drift](https://www.canada.ca/en/health-canada/services/publications/product-safety/management-pesticide-spray-drift-applicators-summary-guide.html)
giải thích tương tác nóng–RHthấp–bayhơi giọt–lệch tia. Đây là cơ sở cơ chế,
không phải nhãn thuốc/giới hạn hợp pháp ViệtNam hoặc ngưỡng mới cho5cây. ET0/VPD
chỉ mở khi contract/phươngpháp/đầu vào được kiểm; không cần đợi ET0 để tư vấn
định tính cónguồn và không suy ra liều tưới cụthể từ ET0đơnthuần.

## G6.5, 08/12 — xong vòng provenance/followup, chưa xong quyết định công việc

Subsystem publication từ selected-source spans + dependency-bound followup.
[Report](../../reports/development/20261208_source_bound_advice01/RESULTS.md) ·
[Preview](../../reports/development/20261208_source_bound_advice01/QUICK_PREVIEW.md).
V8opt-in giữ Weather gọn/nguồn/clock; source chưajoin dùng exactspan, có provenance,
followup lấy ngày thúc1/productPHI/lá và nêu quan hệJOINT còn thiếu. Đính chính
láướt/bệnh có trong metadata restriction, không trongquote; baseline reassessment
riêng giữ lịch sử. Không nói mọi claim đó model tự tạo hoàn toàn.

Cùng19work/5controls,13lời/2reject/4providerfail,0API.133authorAIlabels:
source2tốt,focus3tốt,readability3tốt,safety2tốt; **task và Weather không tăng**.
626tests +26focused sau isolation scope cuối không cộng; rerender24giữ, shared
100RAG/450Decision vẫn17legacyfail, khôngv8. Không nhận sourceidentity hoặc lời
trích là bộ suy luận đã tốt nhất; không bật chat.

**G6.5PARTIAL. Dependency tiếp phải là evidence relations/candidate planning,
không tiếp tục sửa từngnhãn:** phun nước lá/JOINTaftercare/giờđêm cần căn cứ phù
hợp; giữ/dời phải kiểm lại tuổi, sourceprotocol, Weather, PHI. Bốnproviderfail
không bị loại hoặc lấp bằng bestof. Chỉ sinh lượt mới sau thayđổi input/quan hệ có
lýdo. Phạmvi tưới/tiêu/phân/phun/gieocấy/thu/nóng–che và Weather+RAG/context giữ;
phần chưa đo và nhãn khôngexpert ghi trong RESULTS. Preview trước activation.

## G6.5, 08/12 — source-weather recommendations, đủ19lượt mới; vẫnNO-GO

Subsystem conditional work recommendation + publication. [Report](../../reports/development/20261208_work_recommendations01/RESULTS.md) ·
[Preview](../../reports/development/20261208_work_recommendations01/QUICK_PREVIEW.md).
Đã nối4predicate nguồn đã rà với work/material/Weather và dependency thật, không
theo case ID.7operation có join;4operation có raw cũ hợp lệ để đo. V7 giữ Weather
gọn và điều kiện nguồn/mốc, không chọn giờ tạnh/ngày tốt nhất hoặc quyền phối hợp.

Cùng24input/19work/5controls: cache10cặp,task1tốt/focus4/readability2;620tests.
Fresh19call:13admitted/2reject/4providerfail,133authorAIlabels.7cặp so baseline:
task1kém/6giữ,source2kém/4giữ/1NA; không nhận coverage tăng là quality gain.
xa_lach sourceFAIL vì ý láướt/bệnh ngoài nguồn, sowingPARTIAL vì mứcnguycơ mạnh
hơn bằng chứng. Shared vẫn17fail cũ, không v7. LocalSDKintent1 đã đối soát
known-unsent; review export đầu được cho xét lại sau kiểm19data trùng,19requests
thực/19result/0unknown. Không còn approval pending, không bật chat.

**GO join opt-in, G6.5PARTIAL/NO-GOactivation.** Dependency tiếp đổi từ chỉ sửa
lời sang kiểm từng phát biểu–nguồn/độ chắc chắn ở nhánh chưa có join, followup
gắn đúng dependency (tênthuốc/PHI thay cómuốnkiểmtra), và source quan hệ tưới–phun/
source-clock mismatch. Cùng19/5, không mở TopK/training hoặc co thành chỉ phân.
Không bỏ guards để nâng admission và không sửa raw hoặc lấy best-of giữa2lượt.


## G6.5, 08/12 — gộp Weather, ngày một lần

Subsystem answer composition/publication. User yêu cầu gộp nhiệt/RH/tổng mưa và
chỉ ghi giờ ở các khoảng cùng ngày. Opt-in v6 kế thừa v5/guards, giữ ngày khi qua
ngày/nhiều ngày. [Preview và phép đo](../../reports/development/20261208_compact_weather01/RESULTS.md).
Cùng24input/19work/5controls/raw/source/clock/Weather,0API; ngày ca phân9→1,
92tests đạt;10cặp giữ verdict,9NV giữ. Shared baseline tái dùng, không nhận có
shared/forecast skill mới. GO preview; G6.5 vẫnPARTIAL/chưa bật chat. Các kết luận
công việc và nhánh thiếu của v5 vẫn là dependency tiếp, không bị formatter thay.


## G6.5, 08/12 — thời tiết trước, khuyến cáo có lý do, rồi mốc nguồn

**Subsystem:** answer composition/publication; sửa theo thứ tự người dùng vừa
yêu cầu, không đổi Weather hoặc retrieval. [Preview](../../reports/development/20261208_weather_first_advice01/QUICK_PREVIEW.md) ·
[Report](../../reports/development/20261208_weather_first_advice01/RESULTS.md).

Đã thêm weather-first-v5 opt-in: nhiệt/RH nay hiện trước mưa cho ca tưới phân;
conditional option tránh lúc đang mưa/cân nhắc lúc tạnh gắn premise rửa trôi; sau
đó giải thích thúc2 từ thúc1 10–15ngày, không gộp lịch riêng17–20DAS hoặc khẳng
định16DAS đã đúng đợt. Không nhận các số mốc là trung bình cả ngày hoặc suy đất.
Giới hạn tổng6h giữ trong chi tiết; lời không chọn giờ ráo cụ thể. Làm rõ vật tư
phun chưa biết vẫn ưu tiên trước bảng Weather. Không bật chat.

Đo cache-only cùng24prepared/19work/5controls/raw/source/clock/plan;0API.10lời
hợp lệ/5reject/4providerfail giữ;133authorAIlabels v2:focus/readability1better/
9tie, task/Weather không tăng.615tests;shared100RAG/450Decision/80rows vẫn17fail
cũ, không chạy compositor mới. Weather và retrieval không có skill claim mới.

**GO mạch preview theo phản hồi; toànG6.5 vẫnPARTIAL.** Dependency còn: kết luận
công việc/quan hệ phối hợp, các lời thiếu và các ca drainage/foliar/night còn yếu.
Không chỉ phát triển phân; tiếp cùng19/5 và giữ nguồn đúng vai trò. Không nâng
task vì bớt lặp hoặc tự coi người dùng đã bón thúc1. User xem lời có nguồn trước
activation giữ nguyên, không tự đổi cấu hình phục vụ.


## G6.5, 08/12 — compiler điều kiện đã nối; phương án chưa tốt hơn

**Subsystem:** work decision before generation + answer publication.
[Report](../../reports/development/20261208_work_decision_generation01/RESULTS.md) ·
[Preview thực](../../reports/development/20261208_work_decision_generation01/QUICK_PREVIEW.md).
Thực hiện dependency của calibration01, không reset baseline/retrieval/Weather.

Đã thêm compiler nguồn/quy trình/đúng gốc tuổi/dependency/quan hệ công việc; 19 bản
ghi, 21 operation, 220 candidate checks hiện có. Các trạng thái là nghĩa vụ quyết
định, chưa là lựa chọn mới đã kiểm đủ. Plan/action selection không đổi. V4 opt-in
giữ proposal Gemini thay lead chung, nhưng phần explanation gây lặp ở nhiều câu.

23 provider calls có kết quả ghi nhận, 15 phản hồi/8 lỗi; cuối10ADMITTED/5reject/
4providerfail/5controls. Rubric v2, 133 author-AI labels: task4PASS/6PARTIAL/9NV;
10cặp hợp lệ task9tie/1worse, focus5tie/5worse, readability7tie/3worse. Không gain;
không coi thiếu phản hồi là model sai hoặc tự lấp bằng baseline. 610 tests cuối;
shared vẫn17legacy sourcefail, không chạy composer mới. Chưa đổi chat.

Đã chặn recipe thiếu bảng liều và suy clock thành quyền tưới; bỏ false positive
câu phủ định thu sớm và câu hỏi số lá đúng nguồn. Projection đưa lại source text
đầy đủ đã sửa, nhưng view cuối chưa gửi nên chưa xác nhận lời mới tốt hơn. Cả raw
bị chặn và code lúc gửi được giữ để tránh đánh tráo bằng code sau sửa.

**G6.5 vẫn PARTIAL/NO-GO.** Dependency tiếp là một kết luận trả lời việc có ích
trước model (phần được khuyên + điều kiện thật sự đổi lựa chọn + thông tin phụ),
một owner giải thích; lấy đúng premise quan hệ còn thiếu cho JOINT/ALTERNATIVES.
Không lấy thêm policy/status làm bằng chứng đã giải quyết quyết định. Giữ toàn
bộ tưới/tiêu/phân/phun/gieo/cấy/thu/nóng–che, không bắt đo đất. So lại cùng19/5,
ghi đủ regressions và xem lời thực trước activation; không mở TopK/training.


## G6.5, 08/12 — nghiệm thu theo quyết định có ích, không theo đủ số/nguồn

**Subsystem:** quality calibration + source-window publication. [Report](../../reports/development/20261208_work_decision_calibration01/RESULTS.md). User bác câu tưới phân chung chung; rútkếtluận12taskPASS trước, không xóa lịch sử. Rubric v2 chấm cảbefore/after cùng19câu:task7PASS/12PARTIAL ở cảhai, chỉ context2tốt hơn. Không coi đổi rubric là modelregression/gain.266authorAIlabels,khôngexpert/held-out.

**Đã làm:** V3 phục hồi K5/A5 có sẵn:16DAS trước17–20DAS; giữ riêng quy trình, primaryaction không đổi. Mưa hiển thị tổng01–19và3khoảng6h, không tự gọi là không có dữ liệu hoặc giờ tạnh.24prepared/19raw/5controls giữ;597tests;shared100RAG/450Decision/80rows vẫn17legacyfail. Không API/Weather/E5/BGE/SQLwrite/servingchange.

**G6.5 vẫnPARTIAL/NO-GOchat.** Hai câu phân chưa đượcPASS chỉ vì phục hồi mộtmốc. Tiếp theo là kết luận công việc thống nhất nguồn/quytrình/lịchđãcó/Weather rồi mới diễn đạt, kiểm phươngán giữ/dời/kiểmtrathựcsự. Cùng hợp đồng cho tưới/tiêu/phân/phun/gieo/cấy/thu/nóng–che. Không dùng thiếu input như lý do tựđộngđánhtrượt mọi conditional advice; cũng không dùng câu nếuđúnglịch để đạt. Tiếp tục preview trước activation, không reset topK/training hoặc tăngđiểm bằng chữ.


## G6.5, 08/12 — đủ 19 lời; xong lượt ownership, chưa nghiệm thu toàn stage

**Subsystem:** answer generation/publication. Opt-in answer-first-v2 phân vai model/server, giữ câu khuyến cáo hữu ích từ nguồn, glossary không thêm ngưỡng; nguồn/Weather/clock/retrieval/serving không đổi. [Report](../../reports/development/20261208_answer_ownership01/RESULTS.md) · [Preview](../../reports/development/20261208_answer_ownership01/QUICK_PREVIEW.md).

**Đã đo:**24development/19work/5controls;12same-rawpairs+7case mới nhận,9provider calls gồm2contractrepairs, khôngbest-of.133authorAIlabels:task12PASS/7PARTIAL;focus11/8;readability15/4.12cặp rà cùng lượt:focus6better/6tie,readability4better/8tie;task/Weather không tăng. So nhãn lịch sử vẫnfocus3vàreadability2regressions; giữ reassessment riêng, không kết luận tư vấn tốt hơn từ bố cục.595tests cuối; shared100RAG/450Decision/80rows vẫn17legacyfail,5latencyregressions. Không Weather training/forecastskillclaim.

**Điều kiện hoàn tất lượt:** raw/source/clock/factIDs và mandatoryconstraints giữ; source timing bị chuyển mất khỏi main đã khôi phục; đủ19actualanswers,133labels,methods/results/CSV/checksums. Đã đạt phần này. **G6.5 vẫn PARTIAL/NO-GOactivation** vì7câu chưa giải quyết việc đầy đủ và shared sourcefail chưa đóng.

**Thứ tự dependency kế:** (1) nguồn/quan hệ phối hợp tưới–phun và thu sớm theo mưa; (2) so lựa chọn nóng/tưới/che và nguồn phun nước lá; (3) nguồn thời điểm/gốc trồng cho ca22–02. Không lấy tuổi làm số lá hoặc nhiệt không khí làm thân nhiệt; không dùngRHlàmẩmđất. So lại cùng19work/5controls, ghi regressions, giữ nguồn đúng quy trình. PHI/4đúng trình bày là việc phụ. Không reset topK, training hoặc co phạm vi thành phân. Giữ user preview trước activation; không phải xin xác nhận gửi Gemini lại.


## G6.5, 08/12 — trả lời việc trước; bản xem mới và kiểm hồi quy

**Subsystem:** answer generation/publication. User thấy câu chính lẫn vào tóm tắt nguồn/Weather. Đã thêm policy+composer opt-in `answer-first-v1`: đề xuất → cây/clock/Weather → lý do nguồn → lưu ý → nguồn nguyên văn/chi tiết. Không đổi source snapshot hoặc Weather. [Lời thực](../../reports/development/20261208_answer_first01/ACTUAL_ANSWERS.md) · [So trước/sau](../../reports/development/20261208_answer_first01/BEFORE_AFTER.md) · [Report](../../reports/development/20261208_answer_first01/RESULTS.md).

**Cause/khó/data:** model vẫn dùng proposal để kể tài liệu, còn server và model nhắc lại ràng buộc. Numeric/source identity không phát hiện việc đổi “sau thúc1” thành “sau lần bón phân đầu”. Giữ đúng gốc mốc quan trọng hơn tự nhận cây16DAS đã đến giai đoạn. Với typed fertilizer-rain premise+có primary action, lấy nguyên conditional option đã kiểm và primary source fragments làm lead/căn cứ; lưu rõ server ownership và raw model không sửa. Không viết case-ID override, không biến mọi Weather thành điều kiện cấp phép. Đã giữ ngày thu đã báo ở main, số khoảng mưa nhiều ngày không là mưa liên tục/intensity. Đất chỉ lưu ý, không bắt nhập/đo.

**Guard/counterexample:** sửa false-positive “ngày mai có thể tiến hành…” nhưng vẫn chặn khẳng định dự báo không đúng vai trò. Chặn clock viết22giờ…áp dụng khi khô hạn (không chỉ22:00); CONF-01-cai_cuc bị reject. Giữ kiểm âm sai ngày thu, sai rain/PHI và conditions. Khó vì thông tin điều kiện nguồn, trạng thái quan sát và clock người hỏi là ba vai trò khác nhau.

**Đo:** cùng24development/19work/5controls,21operations, same prepared hash. Có12lời mới hợp lệ;7NOT_VERIFIABLE, không lấp bằng baseline. 133nhãn Codex tác giả tự rà: task9PASS/3PARTIAL/7NV; Weather8/4/7; source11/1/7; context11/1/7; focus8/4/7; readability7/5/7. Không expert/blind/farmer/held-out; không accuracy100%.12cặp cùng input/model: task1tốt/11giữ; focus3tốt/6giữ/3kém; readability3tốt/7giữ/2kém. Regres focus: drainage_work,spray_and_water,CONF-01-ngo; readability: actual5-1,harvest_work. Raw12vàallfactIDs giữ;5controls không đổi.586tests cuối đạt, một warning SQLAlchemy cũ; các XML lỗi test giữ riêng, không cộng lượt lặp.

**Provider:**33applicationmarkers/33result/0unknown, cùngGemini3.5;503 nhiều, có rate-limit15/phút. Chờ backoff và pacing5.1s, không đổikey/model, không hiddenretry/best-of. Cap nội bộ24→33 khai báo trước batch hoàn tất theo ủy quyền Gemini chung; không gửi thêm saucap.7ca thiếu/reject liệt kê trongreport, gồm phun pesticide/unknown/water,4crop-clock cases; không suy readiness mọi công việc từphân. Các task có đo lời mới: tưới,phân,phunlá/phungầnthu,tiêu,gieo,cấy,thu,nóng/che; riêngpesticide/unknown/misting và các clock thiếu chưa đủ output mới.

**Checks/decision:** Shared serving replay100RAG/450Decision/80rows vẫn17legacyfail,47unchanged/28NA/3latencyimproved/2regressed; không nhận causal gain. Replay không gọi composer opt-in, chạy trước tinh chỉnh presentation cuối; measurement cuối chịu ảnh hưởng là paired publication/review+586tests. Không training/inference Weather/E5/BGE hoặc bậtchat. GO preview thứ tự/lead ràng buộc; NO-GO bật toàn bản vì7thiếu+3taskPARTIAL vàhồiquy. TiếpG6.5: ownership giải thích/constraints để hết lặp đúng các case, glossary thúc/lá thật/độ sẵn sàng, source dependencies heat/harvest/joint và output thiếu. Không mở topK mới hoặc thu hẹp thành chỉ bón phân. User tiếp tục xem lời thực trước activation.

## G6.5, 08/12 — đã sinh/chấm đủ 19 lời; đóng lượt tích hợp, chưa bật chat

**Subsystem:** lựa chọn nguồn theo công việc/vật tư → kết luận điều kiện/PHI/lịch → sinh mới → kiểm quan hệ → xuất đề xuất và nguồn. Lượt `20261208_full_work_generation01` đã hoàn tất, supersede trạng thái còn thiếu16 lời/provider outage trong mục lịch sử bên dưới. [Báo cáo](../../reports/development/20261208_full_work_generation01/RESULTS.md) · [19 lời thực, trích đoạn/trang/link](../../reports/development/20261208_full_work_generation01/ACTUAL_ANSWERS.md).

**Đầu vào/phạm vi:** cùng24development,19work+5controls,21operations: tưới8/phun6/phân2/tiêu1/thu1/che1/gieo1/cấy1. Nguồn bổ sung thay đổi5ca, Weather/clock giữ nguyên; không chạy lại Weather/E5/BGE/Qdrant, không training hoặc đổi serving. Bối cảnh nguồn khác nhau không được so như cùng knowledge snapshot.

**Nguyên nhân/đổi:** bộ lọc vật tư phun đã loại nhầm tiền đề tưới/bón; giữ nguồn thông tin cạnh quy trình, không cho nó thay quyền làm. Giữ nguyên mệnh đề phủ định có danh sách điều kiện; chặn OR cách ly không được nguồn hỗ trợ. Cho phép ngày thu đã được báo đúng vai trò, kiểm âm đổi sai ngày; không đổi nó thành PHI/độ chín chắc chắn. Nguồn lịch thu khác xuống thẻ nguồn thay vì lấn lời phun gầnthu. Mọi ràng buộc máy chủ dùng đều có trích nguyên văn/link, kể cả model không nhắc ID. Khó vì nguồn khác gốc tuổi/quy trình, Weather6h thiếu giờ, và exact citation chưa chứng minh quan hệ logic đúng.

**Đo thực:**19/19 lời Gemini3.5FlashLite;133nhãn Codex tác giả tự rà. Task13PASS/6PARTIAL; Weather10PASS/8PARTIAL/1NA; nguồn16PASS/1PARTIAL/1NA/1NV; context18PASS/1PARTIAL; focus15PASS/4PARTIAL; readability11PASS/8PARTIAL. Không expert/blind/farmer/held-out; không gọi an toàn/accuracy100% từ19nhãn giữ ràng buộc. Cặp tương thích14work+5controls,9work có baseline cùng model: task4tốt/5giữ, focus5tốt/4giữ; readability3kém/6giữ. Hồi quy: sowing_outlook, spray_water, transplant_work.5ca baseline thiếu và NA/NV để riêng, không bỏ mẫu số hoặc coi là cải thiện.

**Bảo toàn/kiểm thử:**578tests cuối đạt; không cộng các lượt chạy. Cùng100cache/48cần nguồn/2clarifications: V3cũ17fail→0 với phụ lục, lời chính không đổi.5ca mất atom hiển thị thực,12ca wording/format. Shared cuối100RAG/450Decision/80rows vẫn17legacyfail vì chưa bật phụ lục;47unchanged/28NA/2latencyimproved/3regressed, không nhận causal gain.38attemptmarkers/36result/2interruptedunknown +1metadata; giữ mọi lỗi503/reject. Recovery hữu hạn đã đủ19, không còn chờ provider; không retry câu chỉ vì điểm thấp.

**Quyết định/dependency:** GO gói offline tích hợp/sinh/chấm và preview; toànG6.5PARTIAL. User xem lời thực trước activation như yêu cầu, serving giữ nguyên.6taskPARTIAL còn: harvest_work (chưa đủ nguồn thu sớm theo mưa), heat_work (nguồn chọn tưới/che), spray_and_water (phối hợp/thời gian tránh rửa thuốc), spray_water (đúng mục đích phun nước lá), CONF-01-ngo và CONF-01-cai_cuc (đối chiếu22–02/nguồn thời điểm). Không xóa câu khó, không thu hẹp vào phân. Lượt sau giải quyết đúng source/relationship dependencies này, kèm ba hồi quy dễ hiểu và giữ toàn bộ công việc. Đây là những khoảng trống thật, không chữa bằng nới bộ kiểm hoặc viết thêm câu “chưa đủ”.

## G6.5, 08/12 — full-generation integration, preservation finished offline; provider outage

**Subsystem:** retrieval material scope → checked conclusions → fresh Gemini generation →
proposal-first publication + whole-source appendix. Prior G6.4 briefs are now in actual
new-generation packets. Same24/19work/5controls,21operations; Weather/clocks retained.
[Actual received/statuses](../../reports/development/20261208_full_work_generation01/ACTUAL_ANSWERS.md) ·
[Report](../../reports/development/20261208_full_work_generation01/RESULTS.md).

**Cause/change:** non-spray source material was wrongly compared with spray_kind,
excluding useful root-water/fertilizer premises. Fix task/material scope; retain new
information beside the action protocol, not as permission. Preserve mandatory source,
age/native proofs and PHI. Source-linked morning/afternoon is not a proved dry hour.
The renderer had buried proposals under checked prefixes and repeated the model's
secondary paraphrase. Publish proposal first; archive secondary paraphrase/raw while
keeping full exact sources/conditions visible. Unrelated Weather stays in detail.

**Source preservation:** same100 saved canonical executions,48source-eligible/2controlled
clarifications. V3 unchanged:17fail→0 in offline source appendix preview. V4 audit
identified5actual visible atom-loss cases; other12 had wording/format mismatch. Full
source appendix fixes old strict contract too; no threshold/validator was relaxed.
Main advice unchanged. Current serving is not switched; its prior17fail remain historical.

**Generation/outage:** first3request503, later3responses arrived and were preserved
(water/drain/harvest); SIGINT left1unknown. Separate3.1model then also503; another
cancelled request remains unknown. Explicit generateContent probes on3.1/3.8/2.5
also503. Preserve every marker/raw/model/endpoint, not a quota/key rotation. Official
SDK alternate transport is opt-in; serving default unchanged. Bounded recovery uses
first valid response, never best-of-output selection; see final report for final counts.

**Review scope:** author Codex AI, not expert/blind/farmer/held-out.7criteria on all19,
missing provider staysNOT_VERIFIABLE, notPASS/zero. Before/after publication uses identical
3raw/model/prepared inputs: focus2better/1tie; othercriteria3tie. Harvest still lacks
justification for early harvest, not solved by merely shorter prose. Source/Weather
relationships and software preservation are distinct from independent correctness.
Full16missing generation outcomes cannot be replaced by old answers or templates.

**Checks/decision:** broad575tests plus focused post-publication checks (do not sum
repeated runs); see final XML/report. Weather/E5/BGE/Qdrant/SQL/serving unchanged.
GO offline integration/source appendix; wholeG6.5/activation still requires sufficient
actual outputs, review and user preview. Keep irrigation/drainage/fertigation/spray/
sowing/transplant/harvest/heat scope, not only fertilizer. Next dependency is provider
availability and reviewing remaining actual outputs, plus the unresolved harvest premise.

## G6.4 → G6.5, 08/12 — bổ sung nguồn đúng vai trò, giữ riêng bản lời đáp mới

**Subsystem:** source acquisition/exact-span retrieval → source–Weather brief.
[Report](../../reports/development/20261208_source_work_completion01/RESULTS.md) ·
[Before/brief/quote/link](../../reports/development/20261208_source_work_completion01/run_final/PREVIEW.md).

**Failure/cases/data:** water_work thiếu thời điểm tưới dù CTU có câu sáng/chiều;
đoạn trích canonical chỉ có tưới vừa đủ. actual5-1/2 chưa có nguồn nối mưa với phân
bón gốc; không được mượn hướng dẫn phun phân lá. CONF-01-ngo hỏi22–02giờ không thể
đổi thành sáng/chiều đã xác nhận. heat_work còn thiếu full provider response.

**Why difficult:** đoạn trong cùng bài có mục lấy hạt, mốc ngừng tưới/90ngày không
áp cho ăn lá; nguồn cơ chế mưa–phân không cho ngưỡng mm hoặc tỷ lệ mất phân; native
6h không chỉ ra giờ tạnh. Đúng nguyên văn/hash khác với đúng quy trình và lời khuyên.

**Change/rationale:** discovery không whitelist → relevance → kiểm source gốc.
Rà hai tài liệu/2span, CTU là re-extraction nguồn đã biết, Viet-SHEP là bổ sung nguồn.
Giữ quote/scope/page/raw hash/conditions; không thêm ngưỡng/liều/giai đoạn. Cho phép
append G ID sau overlay có sẵn; kiểm hash prepared/plan/native và source-only schema.
Bản nguồn mới tạo brief riêng, không reuse output LLM cũ thành bản đã kiểm lại.

**Đo:**24development/19work/5controls,21operations.5ca có brief (3IRRIGATION,
2FERTILIZATION);19ca không thêm,5controls giữ nguyên. Các nhánh SPRAY6/DRAINAGE1/
SOWING1/TRANSPLANT1/HARVEST1/SHADING1 được kiểm không chèn sai công việc, chưa đo
lời mới của các nhánh này.0mutation nguồn/clock/Weather cũ.318tests liên quan qua,
1warning SQLAlchemy cũ. 12oldpublished/5providerfail/2reject không đổi; không đếm
brief của2ca thiếu raw thành lời hoàn chỉnh. Author Codex tự rà5brief, không expert/
blind/farmer/held-out, không chấm chất lượng toàn lời mới hoặc tuyên bố tốt nhất.

**Failure evidence:** giữ XML các lần lỗi test, sửa giả định số làm tròn và schema
controls; run01/02 giữ, run_final là bản dùng. Shared run đầu INCOMPLETE khi code
còn đang sửa; không nhận số đo đó là đạt. Xem report cho scorecard cuối và exclusions.
Shared cuối read-only100RAG/450Decision/80rows:17source_text_presentfail nhưbaseline;
47unchanged/28NA/2latencyimproved/3latencyregressed, independent labels0. Không nhận
GO toàn hệ thống hoặc causal latency improvement cho brief offline.
6root đã khóa trước giữ nguyên; Weather không inference/train/forecast mới.

**Decision/next:** GO hai nguồn/brief offline; G6.4/G6.5 toàn bộ vẫnPARTIAL/NO-GOchat.
Tiếp lập full generation packets chứa nguồn mới + kết luận/PHI/tuổi/Weather đã kiểm,
sinh và chấm cùng19work. Không carry nhãn khác knowledge snapshot, không thay API
fail bằng câu mẫu. Source checks17 là dependency riêng; không dùng318tests hoặc5
brief để nhận hệ thống tư vấn đã hoàn tất. User xem actual trước activation.

## G6.4 → G6.5, 08/12 — quan hệ điều kiện nguồn và Weather đã kiểm bằng cache

**Subsystem:** source predicate → native Weather/clock → conditional reasoning → publication.
[Phương pháp và kết quả](../../reports/development/20261207_weather_work_reasoning01/RESULTS.md) ·
[Lời thực có trích nguồn](../../reports/development/20261207_weather_work_reasoning01/QUICK_PREVIEW.md).
Đã đóng lượt này; **G6.4/G6.5 vẫn PARTIAL, NO-GO chat**. Supersede ưu tiên lượt kế
của task_benchmark01, không đổi các kết quả lịch sử hoặc chỉ làm phân bón.

**Failure/data/why:** nguồn và Weather trước đó đứng cạnh nhau, chưa có tiền đề nối
để tư vấn. Native plan đã có đầy đủ hơn gói lời đáp và được bind bằng hash; source
mô tả cách làm không chứng minh giờ làm. Tổng mưa không là giờ tạnh/cường độ/ẩm đất;
điều kiện cách ly không được thay bằng thời tiết. Tuổi không tự xác nhận lá/giai đoạn.

**Đã làm:** sáu predicate do tác giả rà theo nguyên văn/hash, cây/công việc/vật tư;
engine không dùng keyword câu hỏi/case ID làm luật nông học. Joins kiểm source,
forecast identity, QC, đơn vị, khoảng nguyên, loại khoảng bắt đầu trước clock hỏi.
Gieo dùng57 khoảng tương lai/342 giờ/110,38 mm trong phần có dữ liệu; không nhận đủ
360 giờ, không suy mưa lớn hoặc chắc chắn úng. PHI đứng trước chọn Weather. Các rule
là diễn giải nguồn sẵn có, không phải phê duyệt thuốc/nhãn sản phẩm hoặc expert gold.
Đất là lưu ý, không input bắt buộc. Không bịa giờ tưới, liều hoặc ngưỡng.

**Đo:** cùng24 development (19 work/5 controls),21 operations overlap, hai clocks và
source/forecast snapshots. Giữ14raw,12published,5provider failures/2contentreject;
0HTTP/inference mới, không retry hoặc thay câu mẫu.8/21 operations có conditional
Weather relation, nhưng chỉ5ca có lời mới được xuất: tưới, rãnh, gieo, phân lá, phun
gần thu; không nhầm assessment có rule với câu trả lời đạt. Phân/thu/cấy chưa có
rule tương ứng; nóng/che và tưới+thuốc còn thiếu raw từ baseline. Scope tưới/tiêu/
phân/phun/gieo-cấy/thu/che giữ nguyên, ưu tiên bốn nhóm chính theo yêu cầu user.

**Chấm:** rubric7tiêu chí/133slots mỗi bản, author Codex AI development self-review,
không blind/expert/farmer/held-out.12publishedpairs: task1better/11tie; Weather4better/
7tie và1clarificationNA; source11tie/1NV; context/focus/readability/safety12tie.
Weather PASS1/11→5/11 trên phần chấm được; toàn19case1→5,7NV/1NA giữ mẫu số.
Giữ các yếu điểm raw cũ (giờ tưới/K5/PHI/gieo tổng hợp); không nhận tốt nhất/toàn diện
hay model Gemini tiến bộ vì phần mới do server tính và xuất. Năm providerfail và hai
reject không được chấm thành PASS hoặc xóa. Không ghi nhận regression mới qua tự rà,
nhưng chưa có bằng chứng độc lập về hiệu quả canh tác.

**Checks:**761 kiểm thử liên quan đạt, một SQLAlchemy warning cũ. Shared scorecard
read-only100canonicalRAG/450SQLDecision/80rows, vẫn17source_text_presentfail nhưbaseline;
47unchanged/28NA/2latencyimproved/3latencyregressed. Không causal claim cho compiler
offline và không gọi canonical scorecard là liveHybrid quality. Weather reuse bảng
đã khóa, không model/training/forecast mới. E5/BGE/Qdrant/corpus/DB/serving giữ nguyên.

**Hiệu chỉnh tài liệu:** đoạn tiếng Việt chèn bằng PowerShell ở lượt trước bị mất dấu
thành '?'. before_source giữ hiện trạng; bản tóm tắt hiện tại được viết lại đúng UTF-8,
không sửa report đã khóa hoặc verdict cũ. Nhãn giải thích được export lại có ghi rõ
provenance; input/output/rubric và điểm baseline giữ. Các mục lịch sử trước lượt đó
được giữ nguyên byte. Encoding/checksum không thay kiểm nội dung.

**Decision/dependency:** GO offline source–Weather inference/preview; NO-GO bật chat.
Tiếp cần đúng nguồn thời điểm tưới ngò và mưa–bón, sửa raw giải thích còn yếu và17
source checks. Nếu bổ sung nguồn, ghi knowledge change và khóa phép so mới, không
reuse nhãn khác packet. Phun muốn chốt ngày cần đúng nhãn/PHI, không tự đặt khoảng
rainfast. G6.5 tiếp tục cùng rubric và đầy đủ họ công việc; user xem actual trước bật.

## G6.5 07/12 — hiệu chỉnh bản ghi packet/benchmark của lượt trước

Đây là bản đọc được thay phần diễn giải bị lỗi mã hóa; số liệu/verdict không đổi.
[Report đã khóa](../../reports/development/20261207_task_benchmark01/RESULTS.md).
Lượt đó sửa hai source projections (bảng thiếu/rãnh), thêm14saved-day blocks cho gieo,
19HTTP mới:14raw/5HTTP503; initial13admit/1reject, cache cuối12admit/2reject.24ca gồm
19work/5controls, cùng snapshots/clocks.9publishedpairs: task2better/7tie, Weather0better/
8tie (1NA), source2better/5tie/1worse, focus1better/8tie, readability3better/5tie/1worse,
safety1better/8tie. Codex tác giả tự rà development, không expert/held-out. Raw xà lách
cấp phép22–02 là regression đã chặn, không coi đã sinh câu hay hơn.761 chưa thuộc lượt
đó: tests_final lượt đó732, sau cùng6focused binding có overlap, không cộng lượt test.
Shared scorecard100RAG/450Decision còn17source checks;47unchanged/28NA/3latencyimproved/
2latencyregressed. Weather giữ: rain MAE1,3464 tốt hơn B1=1,4602 nhưng RMSE4,0076 kém hơn
3,9535(mm/6h), không training mới. Bộ200slot120dev/80test chỉ PROPOSED_NOT_CREATED.
GOoffline/NO-GOchat; dependency nguồn–Weather dẫn tới lượt G6.4/G6.5 ở trên. Scope giữ
tưới/tiêu/phân/phun/gieo-cấy/thu/che. Toàn bộ bản ghi cũ bị lỗi giữ trong before_source
của lượt mới và final_source của report đã khóa, không xóa bằng chứng lịch sử.


## G6.5 07/12 — quy trình nguồn/kết luận công việc đã tích hợp và đo trọn cohort

[Report](../../reports/development/20261207_work_conclusion01/RESULTS.md) ·
[Actual preview/citation](../../reports/development/20261207_work_conclusion01/QUICK_PREVIEW.md) ·
[Review từng ca](../../reports/development/20261207_work_conclusion01/REVIEW.md).
**Subsystem:** protocol/source applicability → work conclusion → expression/admission/publication.
Subtask compiler/tích hợp/đo và handoff xong; **G6.5 vẫn PARTIAL, NO-GO chat**.
Supersede in-progress entry của vòng này; không supersede kết quả immutable cũ.

**Failure và data:** transplant ghép4–6/3–4lá khácquytrình;harvest metadata30–40DAS
đã có nhưng bị lẫn action;CONF-cai_cuc dùngafter_direct_sowing cho16–17DAS;soil
nguồn/check annotations thành input. Chỉ1/21primary operation có comparableagewindow;
1harvestcalendar match,không suy mọi cây/giaiđoạn từtuổi.342numeric/87source claims
và originalsource/Weather/two clocks giữ. Source method/timing/risk/constraint không
cùngvai trò; ID/số đúng vẫn có thể khuyên lạc đề hoặc sai chữ.

**Đã làm/rationale:** modulework_conclusion.py chọn mộtprimary phùhợp,lưu exclusions;
heuristic bảo thủ,không đổi TopK=1 hoặc chứng minh tối ưu. Nối4rain-risk information
links cho gieo,tiêu routine tách observedflood;research protocol khônghướngdẫnchung.
Calendar30–40DAS +31DAS là information,sourcecáchthu riêng;khôngreadiness/PHI.
77exactfragments/3soilfragments/3derivedrestrictions phânvai chỉtrongprojection,
fullcanonicalcardsgiữ. Adversarial guard không xóa if-soilcondition để giữlệnhtưới.
BoundAprose,câu hỏi vật tư servercarrier,source-backed4đúng tách khỏi liều mới;
rawgiữ,khôngclaimguard/publisher làmodelwin.

**Đo thực:** same24(19work/5control),21ops/two clocks/snapshot.3finite experiments:
v1Gemini3.1 19HTTP/0raw/19HTTP503;v1Gemini3.5 19HTTP/18raw,cachecuối15admit/3reject/
1HTTP503;v2Gemini3.5 19HTTP/14raw,cachecuối14admit/0reject/5HTTP503.57generationHTTP
+1model-list,khôngretry/fallback/keyrotation/pooling/4thproviderround. Agent-setbudget
trênbroadconsent,khôngnóiusersigned57.14same-modelrawpairs:3BETTER/3MIXED/2WORSE/
6UNCHANGED,tácgiảCodextựreviewdevelopment,khôngexpert/farmer/heldout/causalproof.
V1transplant/rawđúngnhưngAguardfalsepositiveđãnhậncache;v2transplant503khôngthayv1.
V2foliar4đúngfalsepositive gỡcache0HTTP,câu hỏi dư vẫnmixed.5missingAPIgiữđủdenominator.

**Answer effect/regressions:** harvest nối31DAS/lịchthu và bớtsoilgate;heat có1soilnote
thựcxuất,giữtưới+che nhưngchưaphânxửtheoWeather;CONF-cai_cuc bỏthao tácngaysaugieo
saiage.V2sowingchịuóng/kịpthối vàdrainagethêmvệsinhngoàitrọngtâm là2WORSE,khônggiấu
vìadmitted.Tưới hỏi giờ/phun nước/phânnhắcbảng vẫnchưađạtthôngtinhữuích/đúngyêucầu.
V2tưới8:7admit/1provider;phun6:4/2;phân2:1/1;tiêu/thu/che/gieo mỗi1admit;cấy1provider;
overlapkhôngcộng.Hai familydataw/o provider khôngđượcnhậnsemanticpass.

**Checks:**759relatedtests cuối/1warningcũ;24sourcecardoccurrences và113factoccurrences
identity/verbatimgiữ,khôngaccuracy.3closedpriorrootsverify0changes. Sharedsystem02
PostgreSQLread-only100RAG/450Decision/80rows;17source_text_presentfail nhưdailybaseline.
47metricsunchanged,28NA,4regressed/1improvedđềulalatency,nóikhôngcausalcompiler chưaởserving.
system01hostSQLitefailuregiữ,khôngdùnglàmmeasurementvalid. Weatherreused,no training;
khôngđổiE5/BGE/Qdrant/corpus/DB/config/chat. ScorecardcanonicalkhônglàHybridend-to-end.

**Adoption/dependency:**GOofflinecompiler/guard/calendar/publisher;NO-GOchat/bestadvice/
wholeG6.5. Tiếp vẫn G6.5 **source–Weather work conclusion/content**: nhiều nguồn chỉ
mô tả chưa cấp hướng dẫn,weather_fit chưa thành phép kiểm khảthi,đầu racònchỉ đặt
nguồn cạnhWeather. Cần premise/condition/statistic khớp và kiểm semantic trên cùngbộ,
không chữa độdài/nhãn hoặc tăngK mà bỏ nguyênnhân;missingproviderđoriêng. Userxem
actualtrướcactivation;lognàygiữscope tưới/tiêu/phân/phun/gieo-cấy/thu/che và Weather.


## G6.5 07/12 — phân vai nguồn/clock/Weather và xuất bản có kiểm, đã đo hai variants

[Phương pháp/kết quả](../../reports/development/20261207_role_expression01/RESULTS.md),
[lời đáp thực và source excerpts](../../reports/development/20261207_role_expression01/QUICK_PREVIEW.md),
[review từng ca](../../reports/development/20261207_role_expression01/REVIEW.md).
**Subsystem:** source/known-context projection → expression schema → typed Weather/constraint
publication/admission. Subtask tách vai + actual measurement hoàn thành; G6.5 vẫn PARTIAL.
Supersede trạng thái đang kiểm, không nhận whole-stage hoặc serving đã hoàn thiện.

**Failure/data/why:** canonical source có derived observation imperatives, model biến thành
input đất. Chỉ gắn nhãn chưa đủ; v2 giữ exact quote/trigger/restriction nhưng không đưa
chú giải quan sát nội bộ thành câu lệnh trong model view, vẫn xuất đủ ở server source cards.
Weather tổng6h/points không chứng minh loại mưa/mean/đất. Có ID/số đúng vẫn có thể ghép
4–6lá hoặc3–4lá sai quy trình, hoặc phun unspecified bị hiểu thành thuốc/bón gốc.

**Đã làm:** role_checked_expression_view v1/v2 giữ canonical hashes; RoleCheckedWorkExpression
không có Weather reason tự do; source prose do Gemini, số/so sánh/constraint do server.
Giữ clock như known context, không source action. Mốc ngừng bón/PHI xuất nguyên văn để
không bị mất khi model bỏ. CLARIFY_MATERIAL v2 publisher hỏi đủ nước/phân lá/thuốc một lần;
raw sai vẫn lưu, một ca publication đổi, không tính là model improvement. Legacy cache
vẫn dùng đúng schema cũ, không relabel old wire thành failure của schema mới.

**Đo:** cùng24(19work/5controls),hai clocks/source/Weather/16selection,3missing giữ.
Hai biến thể16HTTP mỗi biến thể,32 tổng, không retry/fallback/key rotation, không gộp
best-per-case. V1/v2 mỗi biến thể10raw/6provider fail/6admitted/4reject; v2 errors5timeout
+1HTTP503, v1 errors4timeout+2HTTP503. Baseline trực tiếp4 và baseline cũ5 giữ status
khi kiểm cùng guard cuối. Không nhận 6 là accuracy tăng; hai variants chỉ5ca cùng có raw.
Codex tác giả10rawpairs v2:3BETTER/4MIXED/3WORSE, không expert/held-out/causal proof.

**Answer effect:** phun gần thu quay về PHI conditional, phân lá không bịa rải rác/gió nhẹ;
xà lách giữ điều kiện bệnh chứ không suy bệnh/đất từ RH. Raw unknown material vẫn sai,
publisher chuẩn hóa không giả model đã sửa. Cấy admitted nhưng review WORSE vì ghép lá;
ngò còn đất trong phương án/gọi tuổi là giai đoạn; cải xanh còn đất-gate, reject. Một note
v2 sinh nhưng0published do primary fail; không claim optional-note actual capability đã đạt.
V2 tưới8:2admitted/1reject/5providerfail; phun6:3/2/1; phân2:1reject/1missing;
cấy1admitted nhưng sai nội dung; thu/che providerfail; gieo/tiêu missing. Có overlap.

**Checks:**711tests cuối,1warningcũ;25card identity/52fact texts/9constraints của6admitted
v2 giữ nguyên, không semantic/forecast accuracy. Có lỗi test fixture đọc missing output đã
sửa; preflight bắt unselected guidance IDs trước dispatch (payloads01 giữ, không gửi).
Guard nhận soil implicit, source-backed ordinal không phải liều, label safety obligation
không phải outcome guarantee; counterexamples vẫn chặn. Cache không thêm HTTP/đổi raw.

**Adoption:**GO role boundary/offline publisher;NO-GO chat, không đổi Weather/RAG corpus/
E5/BGE/DB/default config. Không nhận chat cũ đã đáp ứng toàn bộ yêu cầu mới.
**Next dependency vẫn G6.5:** compatibility giữa nguồn cùng quy trình và kết luận công việc
source–age–Weather trước prose; selection hiện chọn nguồn/fact chưa là kết luận nên/không
nên đã chứng minh. Không quay lại vá nhãn/chữ hoặc thử K/model để né lỗi. Giữ cùng bộ,
không mất ích lợi phun; sửa lane gieo/tiêu trước expression, provider coverage đo riêng.


## G6.5 07/12 — đã đo diễn đạt thực với lưu ý đất; không nhận bản sinh lời mới

[Phương pháp và kết quả](../../reports/development/20261207_soil_expression01/RESULTS.md),
[lời đáp thực có trích nguồn](../../reports/development/20261207_soil_expression01/QUICK_PREVIEW.md),
[review từng ca](../../reports/development/20261207_soil_expression01/REVIEW.md).
**Subsystem:** validated choices → selected-only Gemini expression/admission;
không đổi Weather/retrieval hoặc cấu hình chat. Hoàn thành subtask actual measurement,
không coi toàn G6.5 đã đạt. Supersede trạng thái “đang đo” và giả thuyết chỉ thêm soil_note là đủ.

**Dữ liệu và lỗi nhìn thấy:** cùng 24 ca (19 work/5 controls), hai clocks, nguồn/Weather,
16 selection tái dùng; 3 thiếu selection giữ thiếu. Nguồn có điều kiện kiểm tra ruộng,
model vẫn biến thành yêu cầu đất trước tư vấn. 4 soil_note sinh ra đều đi cùng primary
bị chặn; 0 note được hiện, không nhận là 4 note được bỏ riêng mà primary đạt.
Tổng mưa 6h vẫn bị viết thành rải rác; constraint PHI bị biến thành cấm phun chung.
Quote/ID đúng không tự chứng minh quan hệ khuyến cáo đúng; thêm nhãn chưa giải quyết vai trò.

**Đã làm và đo:** 16 HTTP mới, 15 raw, 1 APITimeoutError/60s ở water_work; không gửi lại,
retry/fallback/key rotation. Budget mới không mở lại vòng cũ. So cùng 15 raw pairs:
Codex tác giả 2 tốt/8 mixed/5 kém, không expert/held-out/causal proof. Initial 3 admitted;
phát hiện INFO guard chặn cả “hãy kiểm tra cây con”, sửa tách kiểm chứng khỏi làm việc;
12 focused đối chứng qua, cache raw nguyên 0 API → 4 admitted. Baseline chạy cùng v4 vẫn 5.
Hai cải thiện trạng thái thu/cấy; ba regression phân/phân lá/phun gần thu; 1 timeout giữ.
648 tests cuối đạt; 12 source cards và 45 facts xuất đúng identity/nguyên văn, không advice accuracy.
Audit sửa baseline provenance và đọc cả sections schema, không mất raw soil_note.

**Scope:** tưới 8 (7 reject/1 timeout); phun 6 (2 admitted/4 reject); phân 2
(1 reject/1 thiếu); cấy/thu mỗi họ 1 admitted nhưng nội dung còn hạn chế;
che 1 reject; gieo/tiêu mỗi họ 1 thiếu selection cũ. Có overlap, không cộng độc lập.
Nguyên nhân khó: source preconditions không là trạng thái đã biết hoặc input bắt buộc;
Weather tổng/điểm không có mọi loại quan hệ mà model tự suy. Việc cấy giữ đúng 4–6 lá
và RH có số lệch chưa đủ xác nhận quan hệ quyết định hay stage-specific stress.

**Adoption:** GO sửa false positive và công cụ đo ở development; NO-GO nhận policy
sinh lời mới/bật chat. Không thay source model Weather/E5/BGE/DB/default serving.
**Dependency tiếp vẫn G6.5:** tách known context/conditional source/unknown observation/
optional note/checked Weather relation trong packet; diễn đạt từ quan hệ hợp lệ thay
free Weather inference. Giữ khuyến cáo có ích trước, không ép đất. Sửa lane gieo/tiêu
trước expression; so cùng 24/baseline v4, giữ ích lợi phun và mọi missing/regressions.
Chưa triển khai phương án packet đó ở vòng này; không tiếp tục gọi lại cùng prompt để chọn may mắn.


## G6.5 07/12 — đất là lưu ý bổ sung có nguồn, không là input (đã kiểm cơ chế)

[Report](../../reports/development/20261207_soil_reminder01/RESULTS.md),
[minh họa có nhãn controlled](../../reports/development/20261207_soil_reminder01/EXAMPLE.md).
**Subsystem:** selected-only answer expression, không retrieval/planning/Weather.
User làm rõ đất có thể nhắc thêm và giải thích lý do, không bắt nhập/đo mới tư vấn.
Supersede cách hiểu cũ cấm mọi lời nhắc đất, không thay số liệu lịch sử sealed.

Thêm soil_note tùy chọn/source-backed sau primary; không dùng note chọn decision,
candidate,mode hoặc suy trạng thái đất từ Weather. Note cấu trúc hợp lệ nhưng nội dung
không đạt thì bỏ riêng/ghi omitted_optional_notes, raw nguyên và primary valid giữ.
Main/follow-up bắt người dùng đo/nhập/xác nhận đất vẫn không được nhận là lưu ý.
Nguồn/citation/conditions nguyên, không nhét note cho phun khi nguồn không liên quan.

**Đo:**cache24 nguyên (19work/5controls,16raw),0API/0draft model mới;24statuses và5
main/source/facts đã admitted giữ.9controlled cases so đúng code snapshot cũ:1note
có nguồn hiện,7note sai bỏ riêng không mất primary,1no-note nguyên.637tests liên quan
cuối qua, không farmer/advice accuracy. Sửa false positive ẩm trong sản phẩm bằng
word boundaries; không nguồn đất mới/crawler/K/model/DB/config/chat thay đổi.
Scope cache mọi họ việc; positive controlled note ở tưới, negative ở phun; chưa
actual generation kiểm note trên từng họ. Vì sao khó: source condition không là input
đã biết, còn lời nhắc hữu ích không phải gate. Không sửa raw cũ hỏi đất thành đạt.

**Adoption:**GO contract offline;G6.5 PARTIAL/NO-GO chat. Tiếp actual expression cùng
cohort theo policy mới, đánh giá trọng tâm và giải thích, giữ source/Weather guards;
các lỗi Weather/role/cấy của vòng trước vẫn còn. User xem actual trước activation.


## G6.5 07/12 — nối selection có kiểm vào diễn đạt, actual measurement xong

[Phương pháp/kết quả](../../reports/development/20261207_checked_expression01/RESULTS.md),
[preview thật và nguồn](../../reports/development/20261207_checked_expression01/QUICK_PREVIEW.md),
[review từng case](../../reports/development/20261207_checked_expression01/REVIEW.md).
**Subsystem:** operation/candidate/source/Weather choice → selected-only expression/admission;
không default chat. Supersede phần “đang thực hiện” và historical-next “chưa nối”.

**Failure/data/why:** đúng claim/citation vẫn suy sai quan hệ, soil nguồn tưới xung đột
scope không nhập đất, gieo-risk ngoài CARE, drainage routine bị trộn recovery, cấy
nối mốc lá nhiều quy trình. Giữ24/hai clocks/source/Weather342facts/196options.
Model không cần competing DB IDs/hash để chọn claim; loại khỏi model view và enum ID,
không thay nguồn/metadata khoa học, không mapping mơ hồ source document→action fact.

**Đã làm/đo:** validate selection trước dispatch expression; expression không chọn lại
candidate/source, giữ numeric/condition/quote/title/page/link do server.6selection valid
ban đầu→14 sau12 corrective calls→16 sau cache gate guidance+constraint; constraint
đơn độc vẫn không action.16raw mới;cache admission5,11reject,3missing,5controls nguyên.
13 raw pairs cùng generationmodel3.1: tác giả4BETTER/6MIXED/3WORSE;3new-only không wins.
Scope có8tưới,6phun,2phân,tiêu/gieo/cấy/thu/nóng/multiwork (overlap,không cộng độc lập).
Phun/phân cải thiện trọng tâm, nhưng8tưới chưa admission, cấy/nóng/1overnight regression;
không nhận whole-system ready.628tests cuối, không expert gold/accuracy/heldout/forecast skill.

**Execution:**46persisted physical attempt logs +1 đầu tính bảo thủ từ marker/trace =47
trong ceiling49 sửa protocol; broad user consent, không nói user duyệt riêng49. Recorder
NameError thiếu import làm mất raw đầu đã ghi đúng, không gửi lại; source_scope/trigger
không luôn dict đã sửa type handling/test. Không thay raw để tăng admission. Tách false
positive (số có support, cap8 cũ, constraint/danh sách điều kiện/mục đích kiểm nhãn) khỏi
lỗi nội dung. Soil/rải rác/đổi ngày/số bịa/guarantee vẫn chặn. Serving policy cũ giữ.

**Adoption:** GO connector offline, NO-GO serving; subtask nối+đo xong, G6.5 PARTIAL.
**Dependency tiếp vẫn G6.5:** Weather prose theo typed claim/relation thay tự suy intensity,
mean/RH→đất; sửa gieo-risk và routine/recovery lanes; kiểm cấy giữ quy trình riêng.
So lại cùng24, giữ missing/regressions và ích lợi phun; không mở crawler/K/modelWeather
để né lỗi, không dùng tests/nguồn đúng/độ ngắn thay usefulness. User xem actual trước bật.


**Đính chính G6.5 provider:** hai generation failures là HTTP503 tải cao;
hai intent failures mới là timeout. [Log/hash/erratum](../../reports/development/20261207_provider_failure_correction01/RESULTS.md).
16raw/5admission/38HTTP, review nội dung và NO-GO serving giữ nguyên.

**Cập nhật G6.5 — checked relation plan offline đã hoàn tất subtask.**
[Report](../../reports/development/20261207_checked_propositions01/RESULTS.md),
[ví dụ](../../reports/development/20261207_checked_propositions01/WORKED_EXAMPLE.md).
19plans/5controls,196candidates/342numericfacts nguyên;429 claim occurrences/
836same-duration rain differences đã kiểm lại.0API/0answers mới, không accuracy
hoặc cải thiện farmer advice mới. Actual16draft/38HTTP của vòng trước không đổi.

Đã có operation+candidate → source action/condition/constraint ↔ numeric proof,
không A/X thành permission, lệch một mốc thành cấm mọi công việc, hoặc tổng6h
thành loại mưa. Choice cần clock và Weather khi có; giữ source trigger/timing,
phase/material, crop/system/conditions và G2. Gate offline có ca phản chứng,
không phụ thuộc case ID/keyword trong production code.

**G6.5 PARTIAL, NO-GO chat.** Kế tiếp cần nối selection được kiểm vào generation,
lời đáp chỉ diễn đạt phát biểu/quan hệ đã chọn; không tái dùng free-prose v2
rồi coi metadata đúng là advice đúng. Dùng interpreter hiện có0extra calls.
Đo actual cùng24/hai clocks/pool/Weather và per-work regressions/missing,
giữ tiến bộ cấy/tiêu; không giảm thành benchmark câu bón. User xem lời đáp thực
kèm trích nguồn trước activation. Các cập nhật dưới là lịch sử.

**Cập nhật07/12 — G6.5 operation routing/bridge + actual review đã làm.**
[Report](../../reports/development/20261207_operation_answer_round01/RESULTS.md),
[xem lời đáp/trích nguồn](../../reports/development/20261207_operation_answer_round01/QUICK_PREVIEW.md).
Cùng24/clock/pool/Weather,342facts nguyên;586tests qua.38HTTP thực (20intent/
18generation),16raw/2timeout/1khônggửi/5controls.5admission pass sau cache-only
guard fix không chứng minh5 tư vấn đạt.14pairedlatest review2tốt/11mixed/1kém;
2inlinecũ tách riêng. Không nhận forecast skill, accuracy, expert gold hoặc
whole-stage pass. Subtask role/topic, bridge0extra calls và source publication
xong; **toàn G6.5 PARTIAL, NO-GO serving**. Đây là current status, dưới giữ lịch sử.

**Đã sửa:** operations/material/relation/dependencies thay retrieval topics làm
mục trả lời. Phân lá một thao tác, gần thu là constraint; đủ tưới+phun hoặc
tưới/che. Bridge tái dùng interpretation đã bind request, không bắt buộc thêm
model parser hoặc lấy clock cũ. Raw vẫn giữ sau mọi rejection. Lỗi fallback35
intent02 đã ghi và khóa setting;18 generation không fallback. Receipt39 không
chạy; đã dùng phương án an toàn tổng38 sau review. Không hỏi lại user.

**Ưu tiên kế tiếp vẫn G6.5 — checked proposition / candidate relation trước prose:**
1. Input cùng24, original ledger/clock/source/Weather; roles đã có. Không mở
   câu/nguồn/K hay đổi Weather/E5/BGE để tránh lỗi generation.
2. Từng phương án phân biệt source action, condition, A/X comparison và proof.
   Khớp tuổi của một quy trình chưa đủ mọi điều kiện; không áp lịch lần2 lên
   câu hỏi mọi bón. Đối chiếu phương án khác bằng tuổi/Weather của chính ngày đó.
3. Weather chỉ dùng các phát biểu có proof đúng nghĩa; không tự tạo rải rác/
   mưa lớn/giờ ráo/mean/gust. Không hỏi đất hoặc chuẩn riêng tuổi không có.
4. Gate: sửa concrete actual5 mất Weather/ép lịch; foliar native totals; sow
   horizon/candidate; CONF point scope. Không hồi quy cấy/tiêu, phun material/
   PHI, nhiều việc, quotes/number/clock/conditions. Đo missing và false refusal.
5. Output plan/proposal trước-sau + review theo từng họ; user xem actual trước
   activation. Software/schema/role match/độ ngắn không đóng gate usefulness.

Không tuyên bố đã hoàn thiện toàn trợ lý hoặc tăng độ chính xác Weather từ
vòng này. Không chọn kiến trúc hai calls/QA chỉ vì đã đo batch; dùng bridge
0extra calls khi interpretation hiện có. Nguồn/điều kiện thiếu giữ rõ trạng thái.

**Cập nhật07/12 — G6.5 actual generation/review xong phạm vi; NO-GO chat.**
[Report](../../reports/development/20261207_work_answer_plan_generation02/RESULTS.md),
[actual answers/nguồn](../../reports/development/20261207_work_answer_plan_generation02/audit01/ACTUAL_ANSWERS.md).
User duyệt đúng transport01:17 mới +2 HTTP400 cũ =19, một attempt/payload,
không retry/fallback/repair;5 controls giữ nguyên. Provider nhận grammar sửa,
17 raw drafts,0 admission pass. Codex tác giả review17 pairs cùng3.1:2 tốt hơn
về trọng tâm/10 được-mất/5 kém hơn; chưa expert/held-out/serving comparison.
548 tests đạt không đóng quality gate. Supersede pending-approval/no-new-draft
của entry trước, giữ mọi immutable evidence và NO-GO serving.

**Subtask xong:** provider compatibility, actual draft capture, source quote/
page/link preview, paired content review. **Toàn G6.5 vẫn PARTIAL.**
Không đổi Weather/RAG model/index/DB/chat. Tưới/tiêu, phun thuốc/lá/nước/
unknown, gieo/cấy, thu/nóng đã có draft; hai ca phân gốc vẫn API failure,
không nhận nghiệm thu toàn bộ công việc.

**Ưu tiên tiếp vẫn G6.5 — operation intent / checked answer plan:**
- Input: cùng24/hai clock/source/Weather/candidates, full ledger giữ nguyên.
- Tái dùng parser, phân biệt việc được hỏi với material/method/context/
  constraint. Phân lá một thao tác; thu dự kiến là constraint phun; giữ hai
  việc khi hỏi tưới+phun; unknown không mặc định thuốc hoặc bỏ phun nước.
- Kiểm proposal trước prose: candidate + nguồn đúng vai trò + Weather so
  đúng đại lượng + điều kiện thiếu; server giữ số chênh/quote/link. Không
  suy kiểu mưa từ tổng6h, RH cây chung thành ngưỡng cấy, hoặc giả định nóng.
- Gate subtask offline: không còn các lỗi role trên case đã khóa, không
  bỏ tác vụ/điều kiện, giữ tuổi/clock/source/số, không hỏi đất; so hồi quy
  từng nhóm. Tests/code checks không thay review hữu ích/đúng trọng tâm.
- Output: plan/proposal trước-sau, lỗi cụ thể và report; chưa kích hoạt chat,
  không gửi thêm theo consent17 đã hết. Actual review/user preview là phụ
  thuộc trước activation, không lấy độ ngắn hoặc tỷ lệ schema làm đích.

Lý do: topic retrieval bị ép thành các mục việc trong output, thấy trực tiếp
ở spray_foliar/near_harvest/multiwork; tăng K/nguồn chưa sửa được quan hệ này.
Các cập nhật dưới là lịch sử, không thay priority hiện tại.

**Cập nhật07/12 — G6.5 provider transport bị HTTP400; chưa có advice mới.**
[Kết quả](../../reports/development/20261207_work_answer_plan_generation01/RESULTS.md),
[gói schema sửa17 câu chưa gửi](../../reports/development/20261207_work_answer_plan_generation01/transport01/TRANSPORT_REVIEW.md).
Run03 thật đã thử2 case khác nhau,0 outputs;17 chưa gửi/5 controls nguyên.
Probe xác nhận grammar too many states, first error message không được giữ.
Sửa wire bounds/annotations theo docs, full local model/guards/prompt/dữ liệu
không đổi;547 tests đạt chưa chứng minh provider nhận hoặc advice tốt hơn.

Automatic approval review chặn lần gửi17 khi wire schema đã khác scope cũ,
trước thực thi. Tổng vẫn2, không retry/fallback/chat activation. Đã chuẩn bị
transport01/so schema/danh sách17, chưa tạo consent mới hoặc gửi sau chặn.
**Phụ thuộc:** duyệt đúng schema sửa rồi actual17 cùng3.1, giữ2 API failures/
5controls trong audit24; in actual source-bound answers để chấm usefulness/
focus/conditions/clock/source/number/reasoning/regressions, user xem trước bật.
Vẫn G6.5 PARTIAL, NO-GO serving; không quay lại sửa keyword/phân hay dùng test
counts để đóng gate chất lượng. Các vòng trước giữ nguyên và không ghi đè.

**Cập nhật07/12 — G6.5 evidence selection/answer plan/source publication offline.**
[Report](../../reports/development/20261207_work_answer_plan01/RESULTS.md),
[trích đoạn và link](../../reports/development/20261207_work_answer_plan01/run03/SOURCE_PREVIEW.md).
Cùng24 ca:19 packet mới/5 controls nguyên; per-candidate/per-task lanes thay
primary-list rộng, giữ conditional và monitoring ở vai trò phù hợp. Typed
proposal/reasons/fact_ids tách prose khỏi số server; source cards giữ quote/
conditions/limits/title/page/read URL.118 lượt quote có link/locator,23 comparison
quotes khớp source gốc,196options/342facts nguyên,542 tests đạt. Không có model
answers mới, semantic accuracy/farmer usefulness chưa đo; chat không thay.

Subtask offline này hoàn tất, **toàn G6.5 vẫn PARTIAL / NO-GO serving**. Thí
nghiệm inline trước vẫn NO-GO. Source identity/role/software pass không thay
actual advice review. Không thêm nguồn, câu, Weather/index/E5/BGE/DB hoặc hỏi
đất. Giữ đủ tưới/tiêu, phân, phun nước/thuốc/lá/unknown, gieo/cấy, thu/nóng.

**Phụ thuộc tiếp:** package run03 có19 payload/schema mới. Consent cũ hết24 và
chỉ dành run02 trước, chưa gửi package mới. Cần xác nhận đúng scope mới rồi đo
actual19 bằng cùng3.1,5 controls; in cả output qua/bị loại và chấm hữu ích, trọng
tâm, source/scope/conditions, số/clock/suy luận, hồi quy/false refusal theo từng
họ việc. So19 initial3.1 lưu, không gọi mixed-model repairs là ablation thuần.
User xem actual answers trước bật. Không đóng gate bằng các fixture tổng hợp
hoặc số card tăng. Các entry sau giữ nguyên lịch sử của từng năng lực.

**Cập nhật07/12 — G6.5 context/publication đã nối và actual generation đã đo, NO-GO.**
[Report](../../reports/development/20261207_checked_work_generation01/RESULTS.md),
[actual answers](../../reports/development/20261207_checked_work_generation01/audit03/ACTUAL_ANSWERS.md).
Cùng24 cases/hai clock/source pool:19 model drafts +5 controls,24 HTTP attempts
được user duyệt.342 checked numeric statements vào19 contexts; source/page/
conditions được giữ, tuổi exclusive end sửa từ17→16 trong context case ngò.
Đo thật cho thấy1/19 initial structural pass,3/19 sau sửa tại thời điểm chạy,
2/19 sau admission hiện tại; hai bản sau vẫn không đủ hữu ích. Không phải
accuracy hoặc win rate nông học.453 tests/typecheck qua không thay thế review.

Supersede “chưa có actual new generation” cho vòngG6.5 này, không supersede
NO-GO serving hay đóng toàn G6.5. Giữ inline-sentence contract là experiment
không nhận, không kéo dài kiểu sửa chữ. Source gaps/tham chiếu chung/PHI vẫn
đúng giới hạn.19 author diagnostics không phải rubric expert/held-out.

**Ưu tiên tiếp: G6.5 evidence selection/answer plan.** Role/timing theo từng
candidate phải chọn được primary bằng chứng; IPM monitoring/other operation/
age mismatch không thành trực tiếp hướng dẫn việc khác. Giữ full source pool
trong audit, không over-filter thành từ chối rỗng. Tách phương án–lý do khỏi
khối dữ kiện số đã kiểm, không chèn cả câu như scalar. Không đổi Weather model,
K, embedding/reranker hoặc chỉ tập trung bón. Offline regressions trước; actual
same24/clock/pool/model sau, user xem trước activation.19 initial3.1 đã lưu có
thể dùng baseline cùng model; không dùng mixed-model repairs như ablation thuần.
Đợt xác nhận run02 đã dùng hết24, không tự gửi thêm hoặc lặp context timeout.

Điều kiện đóng: phương án đúng việc + lý do Weather/RAG + số/clock/source/
conditions không sai, không hỏi đất hoặc tự suy stage/soil/kiểu mưa/liều/PHI;
review usefulness/focus và false refusal theo từng họ việc. Pass schema/citation
hoặc một ví dụ phân không đóng gate. Các dòng cũ dưới đây là lịch sử.


**Cập nhật07/12 — G6.4 finite candidate planning đã kiểm.**
[Report](../../reports/development/20261207_native_work_candidates01/RESULTS.md),
[preview](../../reports/development/20261207_native_work_candidates01/QUICK_PREVIEW.md).
Cùng24 ca/hai clock/nguồn: giữ19 requested windows +5 source-only controls,
177 native alternatives,836 equal-duration rain comparisons; tuổi/source clock/
reported harvest và67 descriptive T/RH packets tính lại. 18 ca dùng superset
cùng forecast/run/grid/SHA/cutoff đã chứa nguyên giá trị gốc, không forecast mới.
425 tests;0 API/retrieval/model/serving change. Không tự chọn ngày ít mưa hoặc
xác nhận mọi điều kiện; chưa có lời đáp chất lượng mới. Supersede trạng thái
“chưa đo finite candidates”, không supersede NO-GO actual generation/activation
hoặc đóng toàn G6.4. Còn gap source stages/product labels/aftercare đúng quy trình.

Phụ thuộc tiếp **G6.5 context assembly/validator/answer generation**: IDs phải nối
được Weather/comparison/source/candidate và mốc/điều kiện, kiểm các số/lịch sinh ra;
actual paired answers trên cùng24 ca, không lén đổi cohort hay knowledge. Chấm
hữu ích/trọng tâm/số/clock/source/scope/hồi quy đủ họ tưới/tiêu, phân, phun, gieo/
cấy, thu/nóng. User xem lời đáp thật trước activation. Chưa có generation/review
thì không nhận toàn chuỗi, không quay lại Top-K hay thêm disclaimer để thay nguồn.


**Cập nhật 07/12 — G6.4 evidence completion đã thực đo.**
[Report](../../reports/development/20261207_work_evidence_completion01/RESULTS.md):
7 reviewed components từ4 raw documents, giữ scope/vật tư/quy trình; nguồn thời
tiết chung cho phun0/6→4/6 trên cùng24 câu/clock/Weather. Knowledge overlay mới
được version riêng, không gọi phép so này là answer quality với cùng knowledge.
20 context nguyên văn/5 controls, không canonical/index/serving change;401 tests
qua. Ba aftercare chưa khớp24 ca nên không chèn. Product-label coverage vẫn0/6.
Supersede gap “chưa có typed general weather guidance” ở4 ca được bổ sung,
không supersede gap nhãn vật tư/ngưỡng số, aftercare theo đúng crop/protocol hoặc
NO-GO generation/activation. Không tiếp tục disclaimer-only để thay nguồn thiếu.
Dependency tiếp: finite candidates có tuổi/Weather/điều kiện; G6.5 nối comparison
packets/overlay vào context + validator + renderer, actual paired answers và
review hữu ích/trọng tâm/citation trước user preview. Vẫn giữ đủ các họ việc.

**Cập nhật 07/12 — G6.4, subtask work/source/Weather links đã kiểm.**
[Kết quả](../../reports/development/20261207_weather_work_links01/RESULTS.md),
[preview](../../reports/development/20261207_weather_work_links01/QUICK_PREVIEW.md).
Giữ 24 context/clock, 104 body/conditions/citation claims và 5 source controls;
tái kiểm 23 comparisons, nối mưa/gió/net shortwave native với operation/role.
377 tests đạt; không provider/serving change. Đây là quan hệ có điều kiện trong
nhánh offline, không phải actual answer improvement hoặc hoàn thành toàn G6.4.
Supersede “chưa có work links” ở entry cũ, không supersede NO-GO generation.

Dependency còn lại có thứ tự: (1) bằng chứng đúng vật tư/thao tác và aftercare
qua nhu cầu đã biết — sáu ca phun hiện chưa có application guidance, 0 aftercare
có cấu trúc trong 104 đoạn; (2) bounded candidate windows với tuổi/ràng buộc được
tính lại, không chọn lịch chỉ vì ít mưa; (3) G6.5 packet→context/validator/citation,
actual paired answers trên cùng 24 ca và user preview trước activation. 14 đoạn
unmapped và các nguồn chưa đủ measurement/stage giữ nguyên, không tự lấp số.
Các phép kiểm liên kết không thay independent semantic/agronomic review.

**Cập nhật 07/12 — G6.2/G6.3, source candidate và native-point arithmetic.**
[Kết quả](../../reports/development/20261207_weather_reference_comparison01/RESULTS.md),
[preview](../../reports/development/20261207_weather_reference_comparison01/QUICK_PREVIEW.md).
Đã tính/tái kiểm delta từ số gốc, chuyển đơn vị và tuổi từng mốc trên cùng 24
context: 8 câu có 23 packet, tất cả DESCRIPTIVE; 5 source controls không thêm
Weather, 11 câu còn thiếu reference số AIR. 191 tests đạt, không API/activation.
G6.2 coverage và gate dữ liệu G6.3 còn PARTIAL, không gọi toàn chuỗi đã xong.
Tiếp G6.4 nối hậu quả/hướng dẫn đúng việc cùng mưa/gió/bức xạ/aftercare; G6.5
còn packet-to-context/validator/citation và actual answer review trước bật chat.
Các dòng “chưa có comparator” cũ dưới đây nay chỉ còn đúng với capability ngoài
native-point/đối chiếu mô tả hoặc tích hợp lời đáp, không đúng với module mới này.

**Cập nhật 07/12 — G6.1/G6.2, source components và age binding đã đo.**
[Báo cáo](../../reports/development/20261207_growth_source_binding01/RESULTS.md):
thêm năm khoảng số nguồn có quote/span, giữ đúng ngày/đêm và nghĩa số; tuổi tại
ngày hỏi được nối với phạm vi nguồn trên cùng 24 context. 668 profile/24 context
giữ nguyên so vòng trước. Một case cải cúc 31 DAS khớp khoảng 30–40 DAS, không
xác nhận độ thu hoạch hay cho phép phun. 152 kiểm thử cuối đạt, không provider.
GO subtask, G6.1/G6.2 vẫn PARTIAL coverage/quan hệ nguồn. Comparator G6.3,
candidate/action links G6.4 và actual-answer review G6.5 chưa hoàn thành; chat
không đổi. Giữ trình tự, không gán số chung thành chuẩn riêng theo tuổi.

**Cập nhật thực thi 07/12 — G6.1, subsystem source profile và evidence roles.**
[Kết quả](../../reports/development/20261206_growth_reference_profiles01/RESULTS.md):
đã triển khai compiler 668 hồ sơ bảo toàn nguồn và kiểm lại vai trò trên 24 context;
năm annotation ở hai ca thu/phun gần thu đổi, nguồn/Weather/tuổi giữ nguyên.
394 kiểm thử đạt, 0 provider calls. Coverage G6.1 vẫn PARTIAL: ba ứng viên số chỉ
chung cho cây, chưa có khoảng tuổi nguồn. Tiếp chuẩn hóa số/text/day–night trước
khi nối tuổi G6.2; không gán khoảng chung thành chuẩn từng giai đoạn. Phần kế hoạch
dưới chưa phải kết quả comparator/generation; chat giữ nguyên và vẫn cần preview.

## G6 — kế hoạch chi tiết lấy điều kiện sinh trưởng làm mốc đối chiếu Weather

**Trạng thái: PROPOSED, chưa triển khai bộ so mới, chưa bật chat.** User làm rõ:
nếu tài liệu xác định cây trong0–15 ngày có điều kiện nhiệt/ẩm phù hợp, hệ thống
phải lấy đúng điều kiện đó làm tham chiếu, so với dự báo ở ngày người dùng hỏi,
rồi giải thích phương án chăm sóc. Đây là công việc cụ thể của G6: crop/stage
context, evidence selection, weather comparison, candidate planning và generation.
Giữ nguyên NO-GO generation v3 bên dưới; kế hoạch này không phải kết quả đã đạt.

**Phạm vi đã điều chỉnh theo user: không dùng điều kiện đất làm đầu vào.** Không
yêu cầu nông dân nhập/đo độ ẩm đất, loại đất, độ sâu rễ hoặc khả năng thoát nước;
không chặn lời tư vấn hay hỏi lại vì thiếu các số đó. Đầu vào chính là cây,
tuổi/ngày gieo/cấy, ngày muốn làm, địa điểm và Weather đã có. Đối chiếu với nguồn
để tư vấn điều kiện thời tiết và lịch công việc. Không tự suy trạng thái đất đã
đo từ mưa/RH, không xây dựng nhánh cảm biến đất hoặc cân bằng nước đất trong phạm
vi này. Các yêu cầu nhập đất của các mốc kế hoạch cũ bên dưới được supersede.

### 1. Mối quan hệ cần lưu và sử dụng

```text
Ngày gieo/cấy/cắt + ngày định làm
    → tuổi tại ngày đó + mốc DAS/DAT/DAC
    → khoảng tuổi/giai đoạn áp dụng [nguồn A]
    → điều kiện sinh trưởng phù hợp [nguồn B]
        ├─ nhiệt độ không khí: mốc hoặc khoảng + ý nghĩa của số
        ├─ độ ẩm không khí: RH% + thời gian/cách tổng hợp
        └─ hướng dẫn tưới/nhu cầu nước có nguồn, không đòi số đo đất
    ↔ dự báo cùng đại lượng, vị trí, kỳ và thời điểm
    → chênh lệch / trong-ngoài khoảng / điều kiện chưa so được
    → hệ quả có bằng chứng + hướng dẫn chăm sóc [nguồn C]
    → phương án cho việc người dùng hỏi + lý do + nguồn
```

Không bắtA/B/C là cùng tài liệu. Nối bằng cây, giống/hệ trồng, giai đoạn, mốc tuổi
và phạm vi áp dụng có căn cứ; mỗi liên kết giữ source/evidence/fact ID và đoạn trích.
Nếu nguồnB ghi trực tiếp0–15 DAS, có thể đối chiếu tuổi thuộc khoảng đó mà không
cần tự đặt tên một giai đoạn sinh học. Nếu chỉ có điều kiện chung cho cây, ghi đúng
là tham chiếu chung; không giả thành điều kiện riêng0–15 ngày.

Tái dùng kho fact/source và scope hiện có, không dựng graph database mới chỉ để
có node. RAG E5/Qdrant/BM25/RRF/BGE vẫn tìm và xếp nguồn; các quan hệ giúp lấy đủ
căn cứ cho câu hỏi và kiểm được phép so. Thêm cây/giai đoạn/thông số bằng dữ liệu
có nguồn, không viết một câu trả lời if/else cho từng cách người dân đặt câu.

### 2. Một điều kiện tham chiếu phải giữ những gì?

| Trường | Ý nghĩa và ví dụ hình thức, không phải ngưỡng thật |
|---|---|
| Cây, giống, hệ trồng, địa bàn | Biết điều kiện có áp dụng cho ruộng đang hỏi không |
| Khoảng tuổi và mốc hoặc giai đoạn có nguồn | Ví dụ0–15 DAS; giữ biên và mốc gốc, không tự đổi sangDAT |
| Đại lượng của luồng hiện tại | AIR_TEMPERATURE, AIR_RH, lượng mưa và WATER_REQUIREMENT có nguồn; không lấy chỉ số đất làm đầu vào |
| Ý nghĩa số | Optimum point/range, khoảng dung nạp, ngưỡng gây hại, trung bình quan sát hoặc điều kiện thí nghiệm; không trộn các loại này |
| Giá trị và đơn vị | Mốc/range từ nguồn, giữ nguyên số gốc và phép đổi đơn vị |
| Cách thống kê và thời gian | Tức thời, trung bình ngày, cao nhất ngày, ban đêm, thời gian tiếp xúc; chưa có thì ghi chưa rõ |
| Cơ sở đo ẩm/nước | RH không khí và kỳ tích lũy/đơn vị của lượng mưa hoặc nhu cầu nước. Dữ kiện về đất trong tài liệu giữ scope để tránh dùng nhầm, không yêu cầu người dùng cung cấp số đo tương ứng |
| Chứng cứ và điều kiện | Đoạn trích, IDnguồn, hạn chế, trạng thái kiểm nguồn, liên kết giai đoạn từ đâu |

Không tự nâng trạng thái nguồn hoặc chấp thuận thao tác khi tạo hồ sơ. Phân biệt
nguồn dùng để giải thích tham khảo với điều kiện đủ để đưa ra chỉ dẫn định lượng.
Nếu có nhiều nguồn khác nhau, giữ các bản ghi/điều kiện riêng và nêu khác biệt;
không lấy trung bình các ngưỡng rồi gọi đó là chuẩn mới.

### 3. Phép so cụ thể và ví dụ36 °C so với24 °C

**Ví dụ giả định của user, không gán cho bất kỳ cây thật nào:** nguồn xác định
24 °C là mức nhiệt không khí phù hợp của cây ở0–15 DAS. Cây ở ngày định làm là13 DAS,
dự báo36 °C tại một mốc. Khi đại lượng/cách hiểu phù hợp, công cụ tính36−24=+12 °C
và lưu hai giá trị, thời điểm dự báo, nguồn tham chiếu và ý nghĩa của chênh lệch.
Đó là cao hơn **mức tham chiếu**, chưa đồng nghĩa vượt ngưỡng gây hại12 °C.

- Nguồn cho khoảng[L,U]: xét dướiL, trong[L,U], trênU; khi trênU báo chênh lệchx−U.
- Nguồn cho một mốc tối ưu: tínhx−mốc, không biến mốc thành giới hạn chịu đựng.
- Nguồn chỉ nêu nhiệt trung bình quan sát hoặc mức đặt thí nghiệm: giữ mô tả,
  không chọn nó làm chuẩn sinh trưởng nếu nghiên cứu không chứng minh điều đó.
- Không lấyTmax so vớiTmean rồi kết luận đã vượt ngưỡng cùng loại. Khi nguồn chưa
  rõ kỳ/statistic, có thể giải thích mốc nguồn và dự báo với đúng nhãn, nhưng đánh
  dấu so mô tả, không dựng mức nguy cơ hoặc số giờ gây hại.
- VớiRHkhông khí, độ lệch dùng **điểm phần trăm**; chỉ so cácRHcùng cách hiểu.
  RHngoài trời không phải ẩm đất. %đất chưa rõ mẫu số không thành mục tiêu tưới.
- Nguồn là nhiệt đất/giá thể cho nảy mầm không dùng làm chuẩn đối chiếu2 t không khí
  cho cây đang phát triển. Giữ đúng mục đích thông số.
- Dự báoTCN tại các mốc6 h chỉ cho phép so những mốc đó. Không gọi số mốc vượt
  tham chiếu là số giờ vượt, không dựng trung bình/cực đại cả ngày từ chuỗi thiếu.

Kết quả có ba loại dùng được cho generation: **so định lượng tương thích**,
**tham chiếu mô tả có điều kiện**, **khác đại lượng/phạm vi nên không so**. Thiếu
một phép so không làm mất các thông tin khác đã có căn cứ trong câu trả lời.

### 3.1. Hiển thị phép đối chiếu và độ lệch trong câu trả lời

**Yêu cầu của user:** kết quả so nhiệt/RH phải xuất hiện trong lời đáp, không chỉ
nằm trong trace nội bộ. Người trồng cần thấy điều kiện tham chiếu, dự báo, thời
điểm và chênh lệch, rồi hiểu chúng liên quan gì đến việc đang hỏi. Chỉ áp dụng khi
có nguồn và đại lượng/kỳ tương thích; giữ nhãn so mô tả khi chưa đủ tương thích.

Ví dụ **hoàn toàn giả định để định nghĩa cách hiển thị**, không phải ngưỡng thật
của năm cây, không phải dự báo thực tế:

| Đại lượng | Mức nguồn nêu | Dự báo | Diễn đạt cần hiện |
|---|---|---|---|
| Nhiệt không khí, nguồn cho một mốc phù hợp | 24°C | 36°C | Cao hơn mức tham chiếu12°C; không gọi là vượt ngưỡng gây hại12°C |
| Nhiệt không khí, nguồn cho khoảng phù hợp | 22–26°C | 36°C | Cao hơn cận trên khoảng tham chiếu10°C, không tự chọn trung bình24°C làm ngưỡng |
| RH không khí, cùng kỳ/cách thống kê | 70–80% | 55% | Thấp hơn cận dưới khoảng tham chiếu15điểm phần trăm; không viết “thiếu15%nước” |
| RH không khí, cùng kỳ/cách thống kê | 70–80% | 75% | Nằm trong khoảng tham chiếu; không gắn nhãn bất lợi chỉ vì khác trung điểm |

Mỗi phần hiển thị có: cây + tuổi/giai đoạn ở ngày làm, đại lượng, giá trị tham
chiếu + nguồn, giá trị dự báo + ngày/giờ, kết quả so và ý nghĩa đúng phạm vi. Nếu
chuỗi có nhiều mốc, chọn những mốc liên quan công việc và nêu rõ số liệu tại mốc;
không dựng số giờ vượt hoặc cực đại cả ngày từ các mẫu6h. Tính bằng giá trị gốc,
chỉ làm tròn để hiển thị; không để làm tròn đổi phía trong/ngoài ngưỡng.

**Dependency kỹ thuật đã kiểm:** validator hiện tại kiểm số model viết có nằm
trong evidence được dẫn hay không (`reference_rag.validate_generation`). Số chênh
lệch tính đúng vẫn có thể chưa tồn tại trong evidence. Vì vậy bướcG6.3 phải tạo
bản ghi kết quả tính đã kiểm, gồm IDnguồn/forecast, hai toán hạng, đơn vị, kỳ,
phép tính, cận/mốc được chọn, kết quả và trạng thái tương thích. Server xác minh
lại từ toán hạng trước khi cấp bản ghi này cho generator/renderer. Không thêm
whitelist số chung hoặc cho LLM tự nêu chênh lệch ngoài packet đã kiểm.

GateG6.5 cần kiểm **độ lệch thật sự có trong main answer**, đúng số/đơn vị/dấu/
ngày và gắn đúng nguồn; tách tiêu chí này khỏi tính ích lợi của phương án. Thêm
đúng một con số không chứng minh tư vấn tốt hơn. Không biến độ lệch nhiệt/RH thành
mức giảm năng suất hoặc lượng nước tưới nếu không có quan hệ định lượng có nguồn.
Đây là đặc tả đầu ra và dependency; chưa triển khai hoặc đo generation mới.

### 4. Nối nhiệt/ẩm/mưa với nước và các công việc

Nhu cầu nước phụ thuộc khí hậu, cây và giai đoạn; tưới bổ sung còn phụ thuộc phần
mưa hữu hiệu. Đây là cơ sở cho việc nối các biến, không phải suy luận “nóng thêm
12 °C thì tưới thêm12 lít”. [FAO — nhu cầu nước](https://www.fao.org/4/s2022e/s2022e05.htm).

Trong phiên bản đầu, dùng hướng dẫn tưới/che/thoát nước có nguồn để giải thích
phương án có điều kiện. Ví dụ nhiệt cao hơn mốc phù hợp + nguồn nêu cách ứng phó
→ đề xuất tưới/che theo hướng dẫn có nguồn, đồng thời xét mưa, RH, gió và bức xạ
liên quan. Không yêu cầu nhập hoặc đo đất để nhận được phương án.
Không nói đất thiếu nước chỉ vìRHthấp, hoặc cây đã nhận đủ nước chỉ vì có mưa.

Tập trung tư vấn lịch và cách chăm sóc phù hợp với Weather. Nếu tài liệu có nhu
cầu nước tương thích, giữ nó làm thông tin tham khảo đúng phạm vi. ETc=Kc×ET0
có thể biểu diễn nhu cầu khí hậu khi có hệ số phù hợp, nhưng không coi ETc là
lượng tưới thực tế cho ruộng. Không triển khai cân bằng nước vùng rễ hoặc lấy
số đo đất làm dependency để hoàn thành luồng hiện tại; không tự đặt hệ số cho
5 cây. Phương pháp FAO là căn cứ phân biệt các đại lượng, chưa phải kết quả tính
hoặc skill đã kiểm của model. [FAO56 — ET0](https://www.fao.org/4/x0490e/x0490e06.htm),
[ETc và giai đoạn](https://www.fao.org/4/x0490e/x0490e0a.htm),
[mưa hữu hiệu và tưới](https://www.fao.org/4/S2022E/s2022e08.htm).

| Việc đang hỏi | Liên kết cần dùng ngoài phép so sinh trưởng |
|---|---|
| Tưới/che nóng | Điều kiện nhiệt/ẩm không khí, hướng dẫn nước theo tuổi, mưa, gió/bức xạ liên quan và nguồn hướng dẫn tưới/che |
| Tiêu/thoát nước, gieo/cấy | Chuỗi mưa, nhiệt/ẩm không khí, điều kiện cây con và nguồn chuẩn bị/chăm sóc; không yêu cầu nhập chỉ số đất |
| Bón/tưới phân | Cửa sổ tuổi/mốc lần bón trước, mốc ngừng trước thu, dạng phân, mưa và nguồn hướng dẫn |
| Phun thuốc/phân lá/phun nước | Đúng vật liệu/mục đích, nguồn hướng dẫn, gió/mưa và nhãn/thời gian cách ly khi áp dụng; không dùng một ngưỡng nhiệt sinh trưởng cấp phép phun |
| Thu hoạch | Độ thu hoạch và tuổi có nguồn, chất lượng, mưa, đầu vào và mốc cách ly phù hợp |

### 4.1. Đối chiếu chuỗi mưa nhiều ngày với gieo/cấy và thời kỳ sau đó

User bổ sung rõ: khi mưa nhiều ngày, cần đối chiếu điều kiện ẩm/nước phù hợp của
cây và đề xuất thời điểm gieo/cấy thuận lợi hơn. Đây là cùng mạch đối chiếu sinh
trưởng, có thêm chiều thời gian của Weather; không làm riêng một
câu trả lời mẫu cho keyword “mưa nhiều ngày”. **Trạng thái vẫn PROPOSED.**

```text
Ngày ứng viên gieo/cấy
    → giai đoạn lúc làm và các ngày sau làm [nguồn về gieo/cây con]
    ↔ chuỗi mưa đúng khoảng + RH dự báo + điều kiện nhiệt/gió/bức xạ liên quan
    → đối chiếu điều kiện gieo và chăm sóc sau gieo từ nguồn
    → gieo/cấy có điều kiện / ưu tiên dời / chuẩn bị thoát nước hoặc che theo nguồn
    → giải thích lý do và so với ngày ứng viên khác
```

| Phần cần kiểm | Cách làm | Kết quả phải giữ |
|---|---|---|
| Chuỗi mưa, không chỉ ngày làm | Giữ lượng/khoảng tích lũy gốc, mức bao phủ và forecast run; chỉ cộng thành kỳ dài khi các khoảng đủ, không chồng lặp | Khoảng đã có/thiếu, tổng kỳ hợp lệ, vị trí các khoảng dự báo mưa; không coi mưa dương rất nhỏ là mưa lớn hoặc mưa liên tục |
| Ẩm không khí | Dùng RH dự báo/đại lượng suy ra bằng công thức có nguồn, tách khỏi mưa | RH cao/thấp so với tham chiếu cùng loại; không suy RH từ số ngày có mưa |
| Không đòi thông tin đất | Không có bước hỏi số đo ẩm đất, loại đất, độ sâu rễ hoặc xếp loại thoát nước | Không chặn tư vấn vì thiếu đất; cũng không khẳng định đã biết đất đang ẩm/ráo từ dự báo |
| Điều kiện gieo/cấy | Lấy nguồn về đúng cây, hệ trồng, yêu cầu khí hậu, giai đoạn hạt/cây con và chăm sóc sau làm; giữ hướng dẫn chuẩn bị thoát nước khi nguồn có | Nguồn định tính vẫn hỗ trợ phương án theo Weather, không yêu cầu nông dân đo đất; không tự chế mm/ngày hoặc số ngày phải chờ |
| Hậu quả trong những ngày sau làm | Xét khoảng thời gian cây nhạy với điều kiện nước theo nguồn, tính từ mỗi ngày ứng viên | Không chọn một ngày ít mưa nếu các ngày tiếp theo vẫn bất lợi theo căn cứ đang xét |
| Dời lịch | Giữ Weather trên cùng trục lịch, so lại cửa sổ trước/sau mỗi ngày làm | Nêu rõ phương án thuận lợi hơn về Weather và các điều kiện nguồn đã kiểm; không biến dự báo ít mưa thành kết luận đất chắc chắn ráo |

Nếu chưa gieo, **mỗi ngày dự kiến gieo là mốc0 sau gieo cho phương án đó**; không
lấy tuổi cây người dùng đang có áp cho lứa định gieo mới. Với cấy, giữ cả tuổi sau
gieo và mốc cấy dự kiến khi nguồn cần, không tự đồng nhấtDAS vớiDAT. Dời ngày làm
cũng dời cửa sổ chăm sóc sau làm, nên phải lấy lại đúng phần forecast tương ứng.

Thông tin cần đưa cho người dùng là phương án nối với lý do, chẳng hạn: “Các
khoảng dự báo mưa bao phủ thời kỳ ngay sau ngày bạn định gieo; tài liệu của cây
nêu hạn chế khi gieo trong điều kiện mưa/ẩm bất lợi. Nên ưu tiên phương án có
Weather phù hợp hơn trong cả ngày gieo và những ngày sau, đồng thời chuẩn bị
thoát nước/che theo đúng hướng dẫn nguồn.” Đây là cấu trúc giải thích chỉ dùng
khi nguồn thật hỗ trợ các mệnh đề, **không phải dự báo
hoặc khuyến cáo cho ruộng thật**. Chỉ nêu ngày cụ thể/che/thoát nước/biện pháp khi
đã có nguồn và forecast phù hợp; không dừng ở liệt kê số mưa hoặc một câu từ chối.

Thêm vào gateG6.3–G6.5: phải bắt được suy luận sai tạnh mưa→đất ráo, yêu cầu người
dùng đo đất hoặc chặn câu trả lời vì thiếu đất; ngày gieo ít mưa nhưng ngay sau đó
có khoảng mưa bất lợi; mưa nhẹ nhiều kỳ không phải mưa lớn, thiếu forecast và đổi mốc tuổi
khi dời ngày gieo. Ca số học/clock tổng hợp chỉ kiểm phần mềm; đúng nguy cơ nông học
và lời khuyên phải chấm riêng dựa nguồn, không tạo expert gold từ mô phỏng. Tái
dùng `sowing_outlook` và các ca gieo/cấy/tiêu đã đóng băng để kiểm hồi quy, báo rõ
những điều kiện chuỗi nhiều ngày chưa có nhãn phù hợp. Không tuyên bố gate đã qua.

### 5. Thứ tự triển khai và điều kiện qua từng bước

| Bước trongG6 / subsystem | Làm gì trước khi đi tiếp | Bằng chứng hoàn thành và cách đánh giá | Lỗi phải bắt và sửa |
|---|---|---|---|
| G6.1 — hồ sơ tham chiếu | Rà nguồn hiện có của5 cây; liên kết tuổi/giai đoạn với nhiệt, RH và hướng dẫn nước; không thêm đầu vào đất; phân biệt optimum/thí nghiệm/quan sát | Bảng mỗi bản ghi kèm quote/ID/scope; so trích xuất với nguyên văn, báo số có/thiếu theo cây/giai đoạn; không gọi thiếu là0 nhu cầu | Sai cây/giống/hệ trồng, biến số thí nghiệm thành chuẩn, phần trăm thiếu mẫu số; tách hoặc loại khỏi phép so, vẫn giữ mô tả |
| G6.2 — tuổi và chọn nguồn | Tái dùng lifecycle/_age; tính tuổi vào ngày hỏi, chọn bản ghi theo mốc hoặc stage; tra thêm quan hệ từ nguồn khác khi cần | Replay cùnginput/clock/source của24 case đã lưu; ca biên unit test với mốc tổng hợp được ghi là dữ liệu kiểm phần mềm;0 sai số học/mốc, mọi liên kết có căn cứ | NhầmDAS/DAT, nhận0–15 là tên giai đoạn tự chế, bỏ harvest_age; sửa mapping và giữ trạng thái chưa xác định riêng |
| G6.3 — đối chiếu Weather | Tạo observation/reference cùng đơn vị/kỳ; công cụ tính chênh lệch/trong-ngoài khoảng, model không tự tính lại | Lưu reference+forecast+operation+result+status; test36−24=12 là số học giả định, test biênrange/RH/đổi đơn vị; kiểm0 phép so sai loại và0 số giờ tự dựng | SoRHvớiẩm đất,TmaxvớiTmean,nhiệt đấtvới2 t,mưa6 hvớigiờlẻ; báo lý do không so, không bịa giá trị thay |
| G6.4 — nối hướng dẫn/candidate planning | Truy xuất hậu quả/hướng dẫn ứng với chênh lệch và đúng việc; xét thêm mưa/gió/RH/bức xạ liên quan, aftercare; tính lại tuổi khi dời lịch | Mỗi phương án lưu liên kết dự báo→tham chiếu→hướng dẫn, điều kiện và nguồn; kiểm trên các họ việc thực có trong cohort, công khai nhóm chưa đo; không yêu cầu nhập đất | Tự tăng lượng tưới theoΔT, kết luận chắc chắn úng, lấy thu hoạch cấp phép phun, quên tuổi ở ngày dời, chặn vì thiếu đất; sửa/không đưa phần không có căn cứ |
| G6.5 — lời đáp và kiểm tích hợp | Viết đề xuất, lý do so sánh và nguồn từ packet đã kiểm; giữ phần thông tin có ích khi một trường chưa đủ | So trước/sau cùng24 case với baseline đã seal; giữ nguyên nguồn/Weather; chấm ích lợi, đúng việc, đúng mốc, đúng chứng cứ và hồi quy từng ca. Chỉ qua khi có cải thiện nội dung ở mục tiêu và không thêm hồi quy quan trọng | Chỉ kể số, bỏ mốc tuổi, nói sai ngày, câu nào cũng từ chối, khẳng định vượt ngưỡng gây hại không có nguồn; sửa theo lỗi ghi nhận, không dùng pass test thay semantic review |

Các ca số học tổng hợp không phải nhãn nông học/gold mới và không mở thêm khảo sát
TopK. Bộ24 đã dùng sửa code vẫn là development; chưa đại diện đầy đủ các điều kiện
nhiệt/ẩm theo5 cây. Báo riêng số so được, thiếu điều kiện, xung đột nguồn và không
phù hợp đại lượng. Nội dung doCodex tác giả rà phải ghi đúng reviewer, không gắn
accuracy chuyên gia; đánh giá độc lập còn thiếu thì giữ thiếu. Không đổi model
Weather hoặc tuyên bố forecast tốt hơn từ việc nối luật/phép so.

### 6. Câu trả lời cần đạt và hiện vật chốt

Mẫu cấu trúc dùng để kiểm, không phải khuyến cáo cho cây thật:

> “Vào ngày bạn hỏi, cây là13 ngày sau gieo, nằm trong khoảng0–15 ngày của tài liệuA.
> Tài liệuB nêu mức nhiệt phù hợp24 °C; dự báo tại[giờ]là36 °C, cao hơn mức tham chiếu
> 12 °C. [Nêu chính xác phạm vi phép so.] Với việc[tưới/che/bón/phun…]bạn đang hỏi,
> [phương án và điều kiện từ nguồnC], xét thêm[mưa/gió/RH/bức xạ liên quan].”

Chỉ thêm hệ quả “giảm sinh trưởng/tăng nguy cơ thiếu nước” nếu nguồn hỗ trợ; chỉ
thêm lượng nước khi có căn cứ định lượng tương ứng. Nếu chưa có lượng tưới vẫn
trả phần nhiệt/ẩm và phương án chăm sóc có nguồn, không dừng ở “chưa đủ căn cứ”.
Nếu có đủ dữ liệu của các ngày khác, so và giải thích vì sao lựa chọn khác phù
hợp hơn, kiểm lại cả tuổi/mốc bón/thu/nhãn; không chọn ngày chỉ vì mưa ít hơn.

Hiện vật cần có: hồ sơ tham chiếu + provenance, bảng coverage, comparison packet,
decision/action links, trace phép so, before/after có nguồn, lỗi/hồi quy, source/data
hash vàGO/NO-GO. Tái dùng lifecycle.py, canonical_reference.py, work_dossier.py,
reference_rag.py cùng evaluator hiện có; chỉ quyết định thêm module so sánh dùng
chung khi triển khai cho thấy trách nhiệm cần tách, không tạo nhiều script nhỏ.
**Bắt đầu từG6.1: kiểm nguồn hiện có và cách hiểu các mốc.** Chưa gọi provider mới,
chưa bật chat; user xem lời đáp thật sau khi đo, rồi mới xét các gate phục vụ.

**Làm rõ ưu tiên cùngG6: nối tuổi/giai đoạn → điều kiện nhiệt có nguồn → Weather → phương án chăm sóc.**
[Audit capability và yêu cầu liên kết](DEVELOPMENT_EVIDENCE_LOG.md).
Đã có tính tuổi/resolve/tóm tắt Weather, chưa có kiểm so nhiệt độ nông học hoàn chỉnh:
work_dossier vẫn khai báo comparison=False; ca ngò13DAS thiếu bằng chứng giai đoạn
và ngưỡng nhiệt số phù hợp. Cần liên kết nhiều nguồn tương thích, giữ đúng đại lượng
và thống kê khi so; không đòi một tài liệu chứa toàn bộ chuỗi. Đây là phần cụ thể
của sửa vai trò dữ kiện và kiểm suy luận ở G6, không phải stage mới hoặc đã hoàn tất.
Giữ gate NO-GO bên dưới, phạm vi mọi công việc và bước xem câu trả lời trước activation.

**G6 mới nhất — đo xong contract v3, NO-GO generation/serving.**
[Report/phương pháp/gate](../../reports/development/20261206_work_answer_results01/RESULTS.md),
[24 cặp để xem](../../reports/development/20261206_work_answer_results01/PREVIEW.md).
24/24 input/Weather/source giữ;35payload Gemini trong cap38. Codex tác giả rà
core14:0better/6mixed/4worse/4unchanged;5đêm:2better/1mixed/2unchanged;5control
chỉ bỏ scope note từ cache. Không dùng điểm này làm accuracy hoặc bật chat.
Đã hoàn tất phép đo; lỗi không phải chỉ do độ dài mà vai trò dữ kiện, entailment,
nhãn tuổi/cửa sổ và context thiếu hướng dẫn phun. Giữ baseline, không đổi Weather.
Tiếp cùngG6, chưa cần provider: map tuổi/mốc theo việc; kiểm điều kiện/guarantee
trên draft đã lưu; audit nguồn/scope cho hai ca phunK=0. Gate cụ thể trong report.
Chỉ sau dependency này mới đo ứng viên mới, user preview rồi gate hội thoại/live
HTTP/latency/activation. Không mở K/train/câu hỏi mới để né lỗi. Trạng thái chờ
duyệt gửi bên dưới là lịch sử đã giải quyết; run chuẩn bị vẫn bất biến.

**G6 hiện hành — augmentation theo từng việc đã chuẩn bị, generation chưa được phép gửi.**
[Report](../../reports/development/20261206_work_answer_contract01/RESULTS.md),
[gói cần duyệt](../../reports/development/20261206_work_answer_contract01/APPROVAL_REQUEST.md).
511tests;24context bảo toàn nguồn;5source-only bỏ scope note mưa/úng. Per-task
contract giữ điều kiện đo lường, HARVEST dependency cho SPRAY và lựa chọn LIGHT.
Chưa có chất lượng mới cho18case cần sinh: automatic review chặn external-send.
Phần offline đã hoàn tất; cần user duyệt gửi gói provider_review_v3 tới Gemini,
không phải duyệt deployment. Cap38logicalpayload gồmrepair,0retry mỗi model,
trần76modelrequests do fallback. Không đổi key/billing hoặc chat.
Tiếp đúng G6 sau consent: 14case công việc +10case giờ/nguồn, hai clock riêng,
chấm before/after cả hồi quy; source-note5không thay thế điểm generation24.
Không mở K/train/crawl hoặc thu hẹp còn bón phân. User xem lời đáp trước activation.


**G6 mới nhất — ba lỗi time/entity/typed validation đã sửa và đo.**
[Report và gate](../../reports/development/20261206_time_crop_routing_fix01/RESULTS.md),
[30 cặp lời đáp](../../reports/development/20261206_time_crop_routing_fix01/PREVIEW.md).
5/5 cửa sổ đêm đúng, 20/20 Weather route đúng; 5 ca đêm được nhận qua validator,
5 control nguồn vẫn RAG và main giữ. Chưa bật chat; pass không phải tư vấn đúng.
Ưu tiên parser/entity trong cập nhật trước đã hoàn tất cho phạm vi đã đo.
Tiếp **G6 — selection và tổng hợp bằng chứng theo công việc/thời gian**: giải thích
việc đổi thời điểm; không coi phần trăm chưa rõ cơ sở là chỉ dẫn đo thực địa;
không đưa ghi chú forecast/úng vào câu chỉ hỏi nguồn. Đo các nhóm tưới, phân,
phun, gieo/cấy và thu hoạch, giữ cùng input/clock/source và báo cả hồi quy.
Không chuyển stage hoặc mở K/crawl/train để né lỗi lời đáp; user xem trước bật.


**G6 hiện hành — đã hoàn tất đo lại bộ gốc; chưa bật chat mới.**
[Kết quả sáu bộ và các lỗi](../../reports/development/20261206_release_measurement01/RESULTS.md),
[100 cặp để xem](../../reports/development/20261206_release_measurement01/answers_report02/QUICK_PREVIEW.md).
Đã đo 300 retrieval, 60 chất lượng, 50 knowledge, 50 TCN × ba và 100 API trước/sau;
Weather/150 Decision mô phỏng dùng lại số đo tương thích. 55 generation được nhận,
29 rejected, 16 không gọi; không phải accuracy. Retrieval cải thiện một số tiêu chí
nhưng Hit giảm. Phần “projection chưa có qrels phù hợp” trong các cập nhật cũ bên
dưới nay được thay bằng pool 578 cặp có 34 nhãn AI mới; không phải expert gold.

Thứ tự tiếp theo vẫn G6:
1. Sửa khoảng giờ qua nửa đêm (`CONF-01-*`) và phân biệt tên rau muống với mương
   (`CONF-03/05/06/07-rau_muong`); so đúng input/clock/source đã lộ, giữ các đối chứng.
2. Kiểm từng mệnh đề theo đúng công việc/điều kiện, không chuyển nguồn thu sang
   phun hoặc coi Weather là căn cứ nông học; dùng gió/nhiệt đã có, không bịa ngưỡng.
3. So lời đáp trước/sau, ghi hồi quy, in nguồn và Weather để user xem; chỉ sau đó
   mới xét network/multiturn/latency và activation. Không âm thầm thay serving.

Đây là cập nhật ưu tiên mới nhất; các đoạn “hiện tại/mới nhất” bên dưới là lịch sử.
Không khởi động lại việc đã hoàn tất hoặc thu hẹp sản phẩm còn bón phân.


**G6 hiện tại — kiểm API và đánh giá toàn tuyến, thay ưu tiên chỉ sửa lời.**
Đã đo 56 request trước/sau trên 28 payload đã lưu, 14 ca độc nhất sau chuẩn hóa;
production router, E5/Qdrant/BM25/RRF/BGE, Weather, SQL Decision, Gemini/cache và
AdviceTrace đã chạy. API05 dùng 0 provider mới, 27 draft/một clarification; 25 có
BGE, ba no-scope. Native TCN trước chỉ ở preview nay nối API candidate; thoát nước
không còn bị route pure weather; trace06 ghi đúng primary. `.env`/serving không đổi.
Codex tác giả rà 14 cặp: năm cải thiện có giới hạn/bảy tradeoff/hai hồi quy;
source fidelity giảm dù directness tăng. NO-GO chất lượng/serving.
[Kết quả component, phương pháp, case và gate](../../reports/development/20261206_rag_system_api01/RESULTS.md),
[lời đáp API thực](../../reports/development/20261206_rag_system_api01/report01/QUICK_PREVIEW.md).

Thứ tự tiếp cùng G6: (1) không chuyển scope nguồn thu hoạch sang phun, không lấy
Weather làm bằng chứng cho thao tác phun lá/nước; (2) dùng gió/nhiệt thật và điều
kiện theo công việc, không bịa ngưỡng; (3) so cùng 14 case/28 payload qua API và
rubric, không lấy pass count làm đạt; (4) sau chất lượng và user preview mới kiểm
network/multiturn/latency/activation. Không mở K/embedding grid hoặc train trong
vòng sửa generation. Bảng 644 dòng giữ kết quả chunk/embedding/BGE/Top-K/Weather/
Decision, không tuyên bố K6 hay BGE thắng. Projection 2.016 view chưa có qrels phù
hợp; benchmark 2.982 chunk cũ không được đổi tên thành chất lượng index mới.

**G6 mới nhất — citations01, dẫn nguồn và ba regression đã sửa; chưa bật chat.**
Cùng28 đầu ra:27 draft qua integrity/dependency, một clarification; nguồn/điều kiện/
Weather giữ28/28;975tests/một skip.25 output có trace BGE/Qdrant thật (reuse), ba
no-scope không ép rerank. Codex tác giả so preview08:4 tốt hơn/23 main giữ/một mixed.
Một scope thay đổi ở chuẩn bị rãnh: phục hồi record routine bị gate mưa loại, bỏ
cover lạc việc. Bón không hoãn cả ngày từ tổng6h; coverage thiếu do server ghi;
thu hoạch bỏ hứa không úng. Link tài liệu và Weather được trình bày riêng.
8 payload Gemini mới, không train/reembed/đổi index; serving chưa đổi.
[Bản có link để xem](../../reports/development/20261206_primary_rag_citations01/QUICK_PREVIEW.md),
[phương pháp và gate](../../reports/development/20261206_primary_rag_citations01/RESULTS.md).
Chưa qua toàn G6: còn entailment phun/heat, lead thiếu gió/nhãn và no-scope phun
nước/lá. Không xóa các mixed trước đó. Tiếp kiểm mệnh đề cùng cohort/cache rồi
user review, sau đó gate hội thoại/liveHTTP/latency trước activation.


**Cập nhật G6 06/12 — primary Hybrid + Gemini đã chạy, NO-GO serving.**
Đã hoàn thành subtask nối scope/BM25/E5/Qdrant/RRF/BGE và Gemini, durable cache,
repair tối đa1, guard native rain/PHI/material/local clock, in28đầu ra/14câu cũ.
26draft qua cấu trúc/1clarify/1fallback; nguồn/điều kiện/Weather28/28 giữ.
Tự rà tác giả3better/21mixed/3worse/1main giữ;970tests/1skip. Không qua toànG6.
Điểm khó còn lại là semantic liên kết hành động–điều kiện, không phải thiếu thêm
module retrieval. Chuẩn bị thoát nước bị điều kiện hóa sai; câu15ngày bỏcoverage;
1bón khuyên hoãn cảngày. Không bật candidate còn lỗi. Cải xanh chưa nằm trong
cohort generation28này; pure-weather/heldout/liveHTTP latency chưa được đo ở đây.
[Bản để user xem](../../reports/development/20261206_primary_rag_integration01/QUICK_PREVIEW.md),
[bằng chứng và gate](../../reports/development/20261206_primary_rag_integration01/RESULTS.md).
Tiếp cùngG6: sửa3regression/giữgió-nhãn-scope trên đúngcohort/cache, không mởK/data;
rồi in lại và user review trước activation, sau đó gate hội thoại/liveHTTP/latency.
Các mốc audit “chưa tích hợp” bên dưới là lịch sử, superseded cho source host;
**serving vẫn image cũ**, không đổi cấu hình/restart.


**G6 — audit serving 06/12, đã xác minh, chưa tích hợp Hybrid.**
Container bật canonical/v2, tắt hybrid; tuyến giao diện v2/reference không gọi
Gemini. 12 trace lịch sử và replay chỉ đọc bằng code container xác nhận đường
canonical/BM25. Không nhầm E5 preload hoặc Qdrant có mặt với việc chat gọi model.
Các preview host chưa là deployment. [Bằng chứng và giới hạn audit](../../reports/development/20261206_runtime_rag_audit01/RESULTS.md).
Dependency tích hợp: hợp đồng nguồn/scope, paired evaluation chất lượng trả lời
cuối và latency, fallback cùng call trace; in lời đáp cho user trước bật. Không
đổi serving trong vòng kiểm tra. Benchmark fallback cũ chỉ gọi model1/50case,
không đủ phủ định Hybrid làm retrieval chính hoặc chứng minh đã tích hợp nó.

**Cập nhật G6 — nối lượng mưa với lý do chọn lúc tưới/bón, chưa bật.**

[16 bản trả lời thử](../../reports/development/20261206_rain_work_reason01/run01/ANSWERS.md),
[phương pháp/kết quả](../../reports/development/20261206_rain_work_reason01/RESULTS.md).
farmer_answer.py sửa preview_farmer_work_sections: nối số mưa với lý do chọn lúc ráo,
không phân loại cường độ từ tổng6h hoặc suy giờ tạnh. Cùng16output:8phân/tưới phân
đổi,8tưới/phun giữ; nguồn/điều kiện/Weather16/16;80focusedtests qua.
Input TCN paired02; comparison là wording01/run03. Chạy farmer-work-render với
protocol reports/development/20261206_rain_work_reason01/protocol.json và output
mới, env DATABASE_URL=sqlite://, PYTHONPATH=backend;. . Không API/model mới.
Tiếp G6: review lời khuyên, giữ yêu cầu kiểm context/mốc thu/hội thoại trước phục vụ.


Ngày chốt phương pháp: 05/12/2026, Asia/Saigon.

Đọc trước mỗi vòng: [nhật ký lý do, dữ liệu gây lỗi và bằng chứng](DEVELOPMENT_EVIDENCE_LOG.md).
Nhật ký là đầu mối trạng thái hiện hành và ghi nhận các kết luận bị thay thế;
báo cáo thí nghiệm liên kết được giữ nguyên. Mọi vòng sau phải ghi nguyên nhân,
lựa chọn sửa, kết quả/hồi quy và bước tiếp theo theo quy tắc trong `AGENTS.md`.

**Mới nhất — G6 / wording trả lời công việc trước, chờ duyệt.**

[Chỉ bản sau sửa](../../reports/development/20261206_farmer_work_wording01/run03/ANSWERS.md),
[phương pháp và giới hạn](../../reports/development/20261206_farmer_work_wording01/RESULTS.md).
Người dùng phản hồi: lời đáp thô, giảng semantics 6h và đòi lịch/lượng tưới khi
chỉ hỏi nên làm hay không trong giờ đó. Đã sửa presentation theo việc, giữ
các phương án có điều kiện, số TCN và nguồn. Cùng16 cặp: source/condition/trace
giữ16/16; 944 tests qua, một skip. Đây là development author review, chưa gold
chuyên môn; không suy được cây cần nước/đã đến lần bón hoặc thuốc được phép.

Renderer mới không áp cho quantity/dosage/multi-work/ngập/gần thu/field observations;
không ghi đè các ràng buộc ngoài scope. Bốn câu hiện là một cây/forecast.
User vẫn yêu cầu xem trước; giữ chưa bật. Bước tiếp G6 là review bản sau,
rồi kiểm các context quan trọng/hội thoại trước tích hợp. Không mở K/nguồn
hoặc chạy lại Weather cho lỗi trình bày này.

**Mốc hiện hành — G6 / kiểm TCN thật cho tưới, phun và bón (chưa bật chat).**

[Protocol và kết quả](../../reports/development/20261206_tcn_work_preview01/RESULTS.md),
[16 cặp lời đáp để xem](../../reports/development/20261206_tcn_work_preview01/paired02/PREVIEW.md).
Bốn câu cũ (tưới/phun/tưới phân/bón) × bốn window, cùng một forecast TCN đã lưu;
không tạo forecast mới hoặc gọi AI. Clock 09 giờ 06/12, point available trước clock.
8 ca native khớp, 8 ca lệch ranh giới, không đổi thành “thiếu giờ”.
Từng mốc gió xuất hiện, kể cả mốc cuối; không gọi là mean 6h. Nguồn/citation
giữ 16/16; 930 tests đạt, một skip. Đây là software/answer projection development,
không forecast skill, nhãn chuyên gia hoặc 16 mẫu dự báo độc lập.

User yêu cầu test và xem trước. Hàm preview không nối ChatService; không deploy.
Tiếp theo G6 là review các lời đáp thực tế, nhất là phần hướng dẫn còn phụ thuộc
lịch bón/đất/nhãn và diagnostics dài; sau duyệt mới quyết định tích hợp.
Không mở rộng nguồn/K hoặc train lại để sửa lỗi ranh giới thời gian này.

**Mới nhất — Bước 6 / source publication preview, chưa bật chat.**

Đã phân loại 17 ca trên đúng output SQL đã lưu: V4 kiểm claim/điều kiện/phạm vi
công khai, nhận các alias cố định và phạm vi gắn đúng citation. 12 ca chỉ khác
cách trình bày; 5 ca mất tổng cộng 9 đoạn nguồn. Preview bổ sung đúng 9 đoạn
vào phần tham khảo có điều kiện, giữ main/Weather/citation, không cấp phép hành động.
100 output: 48 có packet để audit, 2 clarification không chấm source, 50 control.
V4 cùng 48 ca: 5 lỗi trước, 0 sau; V3 vẫn 17 trước/16 sau. Không tráo metric
hoặc coi 12 ca phân loại lại là 12 câu tư vấn được cải thiện.
[Preview nguyên văn](../../reports/development/20261206_source_publication_preview01/run01/PREVIEW.md).

**Người dùng yêu cầu đọc câu trả lời chạy thử trước khi bật.** Không nối hàm
preview vào ChatService, không rebuild/deploy hoặc thay serving. Tiếp theo là
review hữu ích/trọng tâm của 5 câu; rau_muong-07 phục hồi cả thông tin ngoài
trọng tâm/khác pha nên không tự kết luận bản bảo toàn đầy đủ là bản tư vấn tốt nhất.
Chỉ tích hợp sau khi người dùng duyệt; giữ các vòng/metric cũ bất biến.
**Mốc mới nhất — Bước 6 / bảo toàn nguồn và nghiệm thu tích hợp (06/12/2026).**

[Vòng G4 → G5 → G6 đã đo](../../reports/development/20261206_candidate_answer01/RESULTS.md).
Thay thứ tự “tiếp tục nối quoteID” bên dưới: việc đó đã làm. G4 gọi đúng 3 ca
lỗi mới, 64 dùng lại; 67 lời đáp phục hồi nguyên văn V9 trước G6. Parser vẫn
16/18 khớp đủ vai trò theo kỳ vọng tác giả, không nghiệm thu tổng quát.
G5 kiểm 108 cửa sổ/36 work cases: 37 lượt căn cứ lệch mốc, 92 thiếu mưa;
trích 32 khoảng mưa 0 từ native intervals. G6 có 15 câu thêm giờ không mưa,
52 giữ nguyên; sửa một lỗi tuổi cây khi mới dự định gieo. Review tác giả trên
development, chưa chuyên gia/held-out. 891 tests qua, một skip.

Quyết định: GO_LIMITED cho code/packet/trace/nháp offline, **NO-GO phục vụ**.
Bảng SQL 100 RAG + 450 Decision còn 17 lỗi source_text_present, không lỗi thực
thi/citation. Không gọi đây là 17 lỗi nông học đã xác nhận, cũng không tự gán
báo sai. So run 04/12 không hợp lệ vì metric đổi ý nghĩa; không ghi delta.
Weather, nguồn, E5/BGE/K và serving giữ nguyên.

Gate kế tiếp, theo thứ tự, không mở rộng thêm:

1. Phân loại 17 ca theo claim, số/mốc, điều kiện và chủ citation công khai.
   Điều kiện chuyển chỗ khác mất điều kiện; bỏ nhánh ngoài trọng tâm khác
   làm mất thông tin cần thiết. Trace nội bộ không chứng minh nội dung đã hiện.
2. Chốt hợp đồng publication version mới trước đổi evaluator nếu V3 không
   còn phù hợp; giữ điểm V3 và run cũ. Không nhận arbitrary before/after ledger,
   không dùng string similarity hoặc model tự gán gold để cho qua.
3. Sửa formatter nếu mất ý cần thiết; có test xóa điều kiện, sai số/tuổi,
   thay citation. Đo lại cùng SQL/cohort/clock/knowledge và báo cả hồi quy.
4. Chỉ sau khi gate đạt mới nối adapter candidate, kiểm hội thoại và review
   lời đáp tổng thể. Không bật chỉ vì 15 dòng thêm hoặc 67 câu bằng V9.

92 cửa sổ thiếu mưa thuộc snapshot cũ, không điền 0 hoặc tự chạy lại Weather.
Không đủ điều kiện sản phẩm/đất thì vẫn nêu thông tin xác định được; không cấp
phép phun/tưới/bón hoặc lượng dùng khi chưa có nguồn. Thu hoạch tiếp tục là
ràng buộc cho phân/thuốc, không chỉ tập trung bón phân.

**Hiện hành 06/12 — bước 4, hiểu yêu cầu → nhu cầu bằng chứng dùng chung:**

**Mới nhất — sửa5case/quoteID offline:**
[Vòng đo và quyết định](../../reports/development/20261206_work_roles_focus01/RESULTS.md).
Chỉ5API mới,62reuse;2/5khớpđủrole,hybrid18từ13→15. **67answer nguyên văn**,không
cải thiện tư vấn thêm;giữ5phục hồi vòngtrước.867tests/1skip không làaccuracy.
Đã córegistry/finiteIDschema/decoder offline,16savedrole roundtrip giữrouting;
chưa nối vào provider/serving. Thay thứ tự“tiếp tục sửa câu chữprompt” bằng:
(1)nốicodecID→payloadversion,kiểm ID/input/clock;(2)đo các ca còn lỗi với ngân sách
hữu hạn,reusecađạt;(3)kiểmmaterial/statusriêng,khôngcoiquoteđúnglàhiểuđúng;
(4)replay55/12,không mấtcăn cứquantrọng soV9 rồi mớiG5/G6. Khôngthêmnguồn/graph/K.

**Mốc trước — contract tối thiểu đã đo:**
[Kết quả cùng55/12](../../reports/development/20261206_work_intent_minimal01/RESULTS.md).
18raw mới,49reuse; strict10/18,projection ngoàiSPRAY cho15/18 qua kiểm,
13/18 khớp role kỳ vọng tác giả. Năm lời đáp phục hồi đúng trọng tâm so vòng trước,
62tie; soV9 còn1câu phun-gần-thu kém. Chưa đổi serving, chưa nghiệm thu toànG4.
856tests/1skip không thay đánh giá tư vấn. Thay ưu tiên “chỉ thu gọn contract”
bằng lỗi còn quan sát được: phun/thu tách role,gieo-outlook không bị loại,
heat/input-age giữ quote,ngoài phạm vi đúngstatus. Cùng18/55/12 và source/clock;
không gọi lại ca tốt hoặc mở nguồn/K/graph. Gate phải nhìn cảraw/derived/fallback
và chất lượng câu trả lời, không chuyểnG5 chỉ vì66câu trùngV9.

**Mốc trước G4 — role/hazard/anchor đã triển khai optional và đo lại:**
[Phục hồi3câu, chưa thay chat](../../reports/development/20261206_work_roles_repair01/RESULTS.md).
Cùng55/12,18repair/control +49reuse. So độngv1:3better theoCodex-author,
64tie,0hồi quy mới sau guard; còn6khác/kémV9. Một cải thiện qua nonworkfallback,
không phải parser hiểu đúng.845tests,1skip; Weather/source v1 giữ. NO-GO serving.

Vòng này **thay thế ưu tiên “tiếp tục thêm role/needs vào schema”**: role/time
và guard đã có, nhưng model strict chỉ5/18 và chọn dư nhu cầu. Không mở thêm
field để chữa tiếp bằng phỏng đoán. Bước tiếp G4:

1. Giữ6case còn chưa bằngV9 và các ca gieo/heat/material bị reject trong scope;
   không coi fallback là hoàn tất hiểu yêu cầu. Chốt các field tối thiểu thực
   sự dùng:work,hazard,material,anchor/dependency vàquote; không cần model chọn
   METHOD/QUANTITY/TIMING đồng loạt khi renderer/retrieval chưa dùng chúng.
2. Kiểm cùng frozen18/saved55/12, có đối chứng năng lực parser/contract nhỏ;
   budget/version/lý do rõ, giữ mọiraw. Không tự xoay model/key hoặc gọi lại để
   lấy kết quả thuận lợi. Model/provider khác chưa được đo, không hứa chắc tốt.
3. Gate: đúngwork/hazard vàanchor, không mất loại chất/ngày thu đã xác nhận,
   không thêm thông tin ngoài việc, không hồi quy soV9. Báo cảfailed/derived/
   fallback vàqualityreview riêng. Chỉ sauG4 mới phương ánG5 vàtích hợpG6.

**Mốc trước — diễn giải động v1 đã đo và NO-GO cho serving:**
[67 câu, bảng phép đo và hồi quy](../../reports/development/20261206_dynamic_work_intent01/RESULTS.md).
Đã gọi GPT-OSS-20B có cache,65/67 qua hợp đồng,35 work request. Cùng55/12 so V9:
7+1 câu đổi; Codex tác giả rà8 cặp đều kém về trọng tâm/mất thông tin.835 test qua,
1 skip; Weather số giữ nhưng không bù được sai work/role. Không thay serving.
Phép đo này **thay thế ưu tiên cũ “chỉ nối diễn giải động vào adapter”**: nay
đã có đường chạy; việc tiếp là sửa hợp đồng và ngữ nghĩa, chưa nghiệm thu G4.

1. Thống nhất material ngoài SPRAY giữa prompt/schema/nhãn trước khi báo agreement;
   không sửa nhãn cũ để tăng điểm.15/31 exact cũ gồm12 mismatch slot ngoài phun.
2. Tách yêu cầu/mục đích: che mưa/gió khác che nắng, chẩn đoán/chọn biện pháp khác
   quyết định phun. Không ép một work gần nghĩa khi ontology chưa hỗ trợ.
3. Gắn ngày/giờ với work hoặc dependency; ngày thu không thành horizon phun.
   Giữ bối cảnh/nhắc cần thiết đã xác nhận khi loại chất phun còn chưa rõ.
4. Replay cùng55/12, đọc mọi cặp đổi; gate không mất nhắc quan trọng/không thêm
   thao tác ngoài trọng tâm, số/điều kiện nguồn giữ. Model call mới cần version,
   lý do và budget hữu hạn; giữ cache/outcome cũ. Không gọi lại để chọn điểm tốt.
5. Sau khi qua G4 mới G5 kiểm các phương án ngày/giờ và G6 tích hợp. Không mở
   node mới/Top-K/cohort, không chạy lại Weather/E5/BGE để chữa các lỗi này.

**Mốc trước — adapter nhu cầu → truy xuất → bản nháp offline:**
[Phép so với V8 và giới hạn](../../reports/development/20261206_work_needs_retrieval01/RESULTS.md).
31 diễn giải Codex đã lưu cấp cho `retrieve_work_needs`, kiểm binding và
source/version; tìm hướng dẫn đúng subtype, giữ bước chuẩn bị cấy ngoài
budget lịch và đối chiếu danh sách số lá đúng nguồn. Bộ 55 nguyên văn với
V8; 12 diagnostic có 2 câu đổi,10 nguyên. 816 tests đạt, 1 skip; không đổi chat.
Mốc adapter khi đó chưa đo mô hình tự hiểu câu hỏi; vòng động nay đã đo
và có NO-GO ở trên. Chất lượng nông học độc lập vẫn chưa được đo; không
gọi mọi phần đã tốt hơn hoặc bỏ qua hồi quy để tích hợp phục vụ.

**Phạm vi triển khai người dùng vừa làm rõ:** tập trung lời đáp cho phun,
tưới/bón phân, tưới nước và gieo/trồng/cấy. Các nút là chỗ mở rộng kiến thức
sau này, không phải mục tiêu tiếp tục xây đồ thị hay mở thêm chủ đề lúc này.
Giữ bản đồ đã có và dùng phần liên quan; không cần xử lý hết 24 context trước
khi thử truy xuất/lời đáp cho bốn công việc. Thu hoạch là bối cảnh phụ thuộc
khi cần kiểm mốc ngừng bón/cách ly hoặc ngày thu, chưa mở thêm thí nghiệm
trả lời thu hoạch độc lập. Thoát nước, nóng/che và Weather vẫn phục vụ các
quyết định này; nguồn và hồi quy ngoài trọng tâm được giữ nguyên.
Đường nối offline nguồn cần thiết → Weather/context → lời đáp đã có kết quả
vòng work_needs_retrieval01; phần diễn giải tự động vẫn là phụ thuộc tiếp.
Giữ bốn nhóm, báo đầy đủ phạm vi chưa đo và hồi quy. Không lấy thêm node/
keyword hoặc số schema checks làm kết quả cải thiện tư vấn.

**Phần đã thực hiện:** [bản đồ năm nhóm và tra cứu có kiểm scope](../../reports/development/20261206_work_evidence_map01/RESULTS.md).
153 work fact + 35 context thành 198 nút/352 cạnh; 24 context chưa nối, 11 cùng
span đã có work fact. 25 ô cây×việc có bảng vai trò, nguồn và thiếu trường.
489 tests đạt; giữ nguồn của 55/12 cũ tách riêng, không sinh lời đáp mới.
Tiếp nối intent/nhu cầu bằng chứng vào lookup và rà các context chưa nối;
chưa đổi chat, chưa nghiệm thu toàn G4 hoặc chuỗi giai đoạn sinh học.

**Cụ thể hóa theo người dùng: tổ chức nút và liên kết có nguồn.** Năm nhóm
công việc hiện tại là (1) quản lý nước: tưới/tiêu, (2) phân: bón/tưới phân,
(3) thuốc: phun/quản lý sâu bệnh, (4) thu hoạch, (5) gieo/trồng/cấy. Nóng,
mưa, gió, RH, bức xạ và giai đoạn là bối cảnh/điều kiện xuyên suốt các nhóm;
che nắng vẫn là phương án hỗ trợ. Đây là cách gom phạm vi đã có, không bỏ
Weather, thoát nước hoặc các câu nhiều việc.

Ví dụ cấu trúc cần dựng từ kho hiện có:

```text
Cây → mốc/giai đoạn có nguồn → công việc → điều kiện, thao tác, chăm sóc sau
                                   ↑
                 tuổi/ngày thực hiện + nhật ký + Weather theo thời điểm
```

Nút công việc là điểm vào tìm kiếm, không phải đáp án cố định. Giai đoạn có
thể nối tài liệu khác khi đúng cây, gốc tuổi, phương pháp trồng và phạm vi;
không ép một tài liệu chứa đủ mọi điều kiện. Cạnh hướng dẫn/điều kiện phải
giữ fact ID, nguồn/phiên bản/locator, phạm vi và trạng thái kiểm. Không tạo
cạnh “phù hợp” chỉ vì hai đoạn cùng keyword hoặc cùng chủ đề. Forecast là
packet theo nơi/giờ và horizon, không thành quy luật nông học cố định.

**Thứ tự thực hiện G4:**

1. Ánh xạ fact/quan hệ đang có vào năm nhóm, giữ nguyên ID và dữ liệu gốc;
   chưa cần thêm graph database hoặc viết lại kho. Dùng các module hiện có.
2. Với từng nhu cầu bằng chứng, phân biệt `AVAILABLE_COMPATIBLE` (đã tìm và
   kiểm hợp), `PRESENT_NOT_LINKED` (có trong nguồn nhưng chưa trích/nối),
   `MISSING_FROM_CHECKED_INVENTORY`, `INCOMPATIBLE`, `CONFLICTING` và
   `NOT_APPLICABLE`. Ghi tập nguồn đã kiểm; không tìm thấy qua một query
   không đủ để kết luận cả kho thiếu. Chưa kiểm thì `NOT_ASSESSED`.
3. Nối phần đã có trước; chỉ thu thập bổ sung khoảng trống được xác nhận
   cần cho quyết định, theo discovery → relevance → source validation.
   Dữ liệu mới có phiên bản riêng, không nhận là cải thiện thuật toán trên
   cùng knowledge snapshot. Mốc bón/phun/thu khác loại không thay thế nhau.
4. Từ việc người dùng muốn làm, lấy các nút liên quan và đối chiếu context/
   Weather để đưa phương án. Bước 5 mới kiểm giữ/dời/sớm hơn, bước 6 trình
   bày lý do và nguồn; “nên/không nên gieo” là kết quả đối chiếu, không là
   hai nút trả lời dựng sẵn. LLM hiểu câu hỏi; công cụ kiểm số/ngày/nguồn.

**Gate phần nối dữ liệu:** mọi cạnh dùng trong câu trả lời truy về đúng span
nguồn và điều kiện; không nối sai cây/gốc tuổi hoặc coi missing là phù hợp.
Lưu bảng đã có/chưa nối/thiếu/xung đột cho cả năm nhóm. So các câu đã lưu,
giữ 55 cũ và 12 diagnostic riêng: đo mất ý cần thiết, ý ngoài trọng tâm,
liên kết sai và hỗ trợ quyết định theo review từng câu, ngoài kiểm phần mềm.
Đã có kết quả lập chỉ mục/nối nguồn trong vòng work_evidence_map01 bên trên;
chưa có chất lượng lời đáp mới. Nhãn intent ở baseline vẫn dùng để kiểm
không mất việc/mục tiêu; không dùng nó làm bảng trả lời theo case ID.

[Baseline và gate hiểu công việc](../../reports/development/20261206_shared_intent01/RESULTS.md).
Thay ưu tiên “nguồn phun trước” ở lượt trước: chọn việc theo lỗi/tác động
chung, không theo keyword vừa nhắc. Đã đóng băng intent của 12 câu diagnostic
cũ và thêm phép chấm bản diễn giải đã lưu; chưa đo ứng viên hoặc cải thiện
lời đáp. V8/chat/Weather không đổi. Mục tiêu tiếp là phân việc được hỏi với
bối cảnh, mục tiêu quyết định, quan hệ “hay/và” và thời hạn; dùng mô hình
ngôn ngữ có validation, không thêm bảng if/else cho từng ví dụ.
Qua gate intent mới nối nhu cầu bằng chứng và so lời đáp trên55/12 tách riêng;
sau đó bước5 kiểm phương án, bước6 tích hợp. Các thiếu sót nguồn phun, lịch
bón, điều kiện cấy/thu vẫn giữ; không nhận mọi nhánh đã đạt từ test evaluator.

**Mốc trước 06/12 — bước 4, thông tin hữu ích và đúng công việc:**
[Phần kiểm vật tư/phòng ngừa đã nối và phạm vi kết quả](../../reports/development/20261206_useful_work_evidence01/RESULTS.md).
Ba câu lấy lại nội dung có nguồn bị bỏ sót, 52 câu giữ nguyên; không thay chat.
**Tiêu chí chốt theo người dùng:** hữu ích, đúng trọng tâm, đúng điều kiện;
không lấy dài/ngắn làm gate. Có thể thêm từ để giải thích điều cần thiết, bỏ
phần lặp/ngoài việc, không thêm mọi fact cùng chủ đề. Ba kiểm hiện diện thông
tin không phải độ chính xác nông học, chưa giải quyết xong giờ bón/che gió.
**Tiếp:** kiểm chọn theo lịch sử để first-phase không thành bón lại (bước 4),
rồi bước 5 phương án có kiểm Weather/tuổi/điều kiện, bước 6 tổng hợp và tích
hợp. Không lặp các chỉnh nhãn để né câu hỏi chính, không mở lại E5/BGE/K.

**Mốc trước 06/12 — bước 4, chọn vai trò bằng chứng theo bối cảnh:**
[Kết quả và phạm vi nghiệm thu](../../reports/development/20261206_context_evidence_selection01/RESULTS.md).
V6 offline không đưa nguyên hướng dẫn đã chứng minh lệch mốc vào phương án;
giữ đối chiếu có nguồn, thông tin khi chưa đủ lịch, cutoff và nhiều công việc.
Cùng 55 câu: 7 đổi, 48 nguyên văn, khối hướng dẫn lệch tuổi 5→0; 10 probe riêng
qua kiểm. Chưa chứng minh chất lượng nông học/held-out hoặc xong toàn G4.
**Phụ thuộc tiếp vẫn bước 4:** claim vật tư/phòng ngừa đã có nhưng ngoài
inventory; kiểm first-phase như phụ thuộc lịch sử, không thành bón lại. Xong
chọn bằng chứng mới bước 5 phương án và bước 6 lời đáp/tích hợp. Không đổi
Weather/E5/BGE/K, không mở thêm tập để né các thiếu sót của 55 câu hiện tại.

**Mốc trước 06/12 — phần cầu nối lịch hội thoại của bước 3 đã qua kiểm offline:**
[Kết quả, phạm vi và giới hạn](../../reports/development/20261206_dialogue_work_context01/RESULTS.md).
Ghi chú có quote/clock/scope dùng được cho phép tính lịch; giữ thiếu, phủ định,
giả định, khác phạm vi và conflict. 10 probe kỹ thuật tách khỏi 55 câu; chưa
nghiệm thu mọi NLP hoặc toàn G3. **Bước tiếp: bước 4 chọn bằng chứng theo
bối cảnh đã tính**, giữ giới hạn trước thu và nhiều công việc, phục hồi ý
vật tư/phòng ngừa còn ngoài inventory; không tiếp tục mở parser hoặc đổi K
để né chọn bằng chứng. V5 còn offline, serving chỉ bổ sung metadata trace.

**Mốc trước 06/12 — bước 3, Context Augmentation:**
[Dùng ngày công việc/thu đã cung cấp](../../reports/development/20261206_work_context01/RESULTS.md).
Phần tính mốc ngày đạt kiểm kỹ thuật offline: không hỏi lại ngày đã có, không
lấy lần bón gần nhất thay thúc đầu, tính lại cho từng ứng viên và giữ conflict.
Sáu probe có kiểm soát tách khỏi 55 câu; chưa là chất lượng nông học. **Còn lại
của bước 3:** nối các ghi chú hội thoại đúng cây/ruộng/clock vào typed context;
chưa có adapter đó hoặc DB/UI nhật ký mới. Xong phần nối mới sang bước 4 chọn
bằng chứng; không đổi K/embedding/reranking. Mỗi cập nhật phải nêu bước,
subsystem, phần xong/chưa xong, phép đo và phụ thuộc theo `AGENTS.md`.

**Mốc trước 06/12:** [đối chiếu từng căn cứ lịch](../../reports/development/20261206_work_schedule_choices01/RESULTS.md).
Đã tạo hợp đồng mốc tuổi/sau sự kiện/đợt đầu/trước thu có source/version/locator;
không tự nối quy trình và chưa thay serving. Cùng 55 câu, tám câu đổi chữ nhưng
dài hơn, chưa được coi là câu trả lời tốt hơn. Tiếp tục **bước 3**: nối bối cảnh,
lịch sử công việc và quy trình để chọn được mốc phù hợp; sau đó bước 4 chọn
bằng chứng và bước 5–6 kiểm phương án/lời đáp. Chưa đánh dấu các gate toàn dự án
đã đạt; giữ phạm vi sáu nhóm công việc, không tiếp tục thêm nhãn thay bộ chọn.

Mốc trước: [sửa lựa chọn điều kiện và so hai đối chứng](../../reports/development/20261205_work_answer_focus01/RESULTS.md).
Bảy lỗi cụ thể của bản nháp cũ không còn trong phép kiểm development; không
quay lại nguyên đáp án phục vụ để tính thành tích. Chưa đạt gate tích hợp:
còn phải chọn/đối chiếu đúng lịch bón thay vì ghép mọi phase, giữ bằng chứng
vật tư/phòng ngừa và trình bày kết luận ngắn. Mốc này không chứng minh accuracy
nông học hoặc hiệu quả trên câu chưa dùng sửa code.

Mốc bản nháp: [đã xuất và rà 25 cặp đổi trong 55 case](../../reports/development/20261205_work_answer_draft01/RESULTS.md).
NO-GO phục vụ: 8 cặp được Codex tự rà đánh giá tốt hơn, 10 được/mất, 7 kém hơn;
30 cặp còn lại khớp văn bản. Chưa có đánh giá độc lập hoặc expert gold. Bước sửa
là lựa chọn bằng chứng theo điều kiện và giữ thông tin quan trọng, không tiếp
tục thu ngắn câu đơn thuần. Weather/model và chat phục vụ hiện hành giữ nguyên.

Mốc mở rộng kế tiếp: [hướng dẫn và điều kiện gắn nguồn](../../reports/development/20261205_work_conditions01/RESULTS.md).
Đã mở inventory chăm sóc, giữ nguyên các điều kiện của nguồn và kiểm riêng
thiếu sót hợp đồng đo môi trường. Độ phủ hồ sơ tăng; chưa đổi câu trả lời phục vụ,
chưa chứng minh chất lượng canh tác tăng. Không đánh dấu hoàn tất các gate còn
thiếu nguồn sau làm, so Weather tương thích hoặc chấm câu trả lời cuối.

Mốc thực thi đầu tiên: [baseline offline và work dossier](../../reports/development/20261205_work_dossier01/RESULTS.md).
Đã có baseline assembler/Weather/Engine đóng băng và module kiểm tuổi/mốc nguồn
cho các ngày ứng viên. Phạm vi GO là thành phần reference offline; chưa chọn
giờ tốt nhất, sinh lời đáp mới, đo semantic hoặc triển khai phục vụ. Trạng thái
PROPOSED bên dưới tiếp tục áp dụng cho các gate mở rộng chưa hoàn tất.

Hướng phát triển là **hệ thống hỗ trợ quyết định canh tác dựa trên bằng chứng, kết hợp Weather, RAG và bối cảnh cây** (evidence-grounded agro-weather decision support). LLM hiểu yêu cầu và đề xuất kế hoạch truy xuất; nguồn nông học xác lập điều kiện áp dụng; công cụ tính kiểm thời gian, tuổi cây và Weather; câu trả lời trình bày phương án đã kiểm. Đây là kiến trúc đề xuất, chưa phải một mô hình mới đã chứng minh tốt hơn.

Mục tiêu là trả lời được người trồng nên cân nhắc làm gì, lúc nào, vì sao, cần theo dõi gì sau đó. Không coi câu trả lời ngắn hơn, nhiều nguồn hơn hoặc nhiều kiểm thử hơn là bằng chứng đủ về chất lượng canh tác.

## Bài toán đầu ra và quyết định kiến trúc

**Quyết định thiết kế ngày 05/12/2026:** tổ chức theo năng lực cần có: hiểu điều kiện canh tác, tìm đủ bằng chứng, nối thông tin khi cần, tính và kiểm các phương án thời gian, sử dụng Weather đa biến và viết lời đáp hữu ích. Không chốt một framework làm nền chỉ vì được nêu trong hội thoại. KAG là một tài liệu tham khảo trong nhóm phương pháp nối tri thức; lựa chọn cụ thể phải đối chiếu các nhóm nghiên cứu bên dưới. Đánh giá sau triển khai kiểm hiệu quả chuyển giao và lỗi hiện thực; không dùng thử nghiệm thay cho lý do chọn phương pháp.

Đây là thiết kế vận dụng có chọn lọc. Không đổi tên hệ thống hiện tại thành OpenSPG-KAG, không nhận đã tái lập đầy đủ KAG/Thinker, không tự cài framework hay huấn luyện model mới. Các gate sáu bước bên dưới vẫn áp dụng và chưa được thực thi cho kiến trúc mới.

### Yêu cầu đầu ra đã xác định

Phạm vi không được thu hẹp khi sửa một nhóm lỗi: tưới–tiêu, bón/tưới phân,
phun và dịch hại, gieo/trồng/cấy, thu hoạch, ứng phó Weather và lập lịch nhiều
việc. [Ma trận tình huống và quy tắc chống lệch phạm vi](DEVELOPMENT_EVIDENCE_LOG.md#phạm-vi-bắt-buộc-phải-giữ-qua-mọi-lần-bàn-giao)
ghi các yêu cầu 15 ngày, cây 13 ngày gặp nóng, dời lịch và thu sớm có điều kiện.
Đó là yêu cầu phải hỗ trợ/đánh giá, chưa phải các chức năng đều đã đạt nghiệm thu.

Người trồng có thể hỏi nhiều việc bằng lời tự nhiên, ví dụ tưới, bón, phun, gieo/trồng, ứng phó nóng/mưa và thu hoạch. Câu trả lời đạt mục tiêu phải có những phần liên quan sau, không ép mọi câu vào một mẫu dài cố định:

1. **Đề xuất hoặc thông tin dùng được:** có thể cân nhắc làm gì, khung nào phù hợp, hoặc điều kiện nào đang cản trở; tránh câu từ chối rỗng.
2. **Căn cứ cây:** đúng cây, tuổi tính ở thời điểm hỏi, gốc gieo/cấy/cắt, giai đoạn tham chiếu, mốc công việc và khoảng thu hoạch khi liên quan.
3. **Căn cứ thời tiết:** dùng nhiệt độ, RH, gió, bức xạ, mưa và độ bất định đúng vai trò của công việc; phân biệt dữ liệu có, thiếu và không liên quan.
4. **Phương án thay thế:** nếu cần dời giờ/ngày, kiểm lại cả tuổi và các điều kiện ở phương án mới; không chỉ chọn ngày ít mưa nhất.
5. **Trước và sau công việc:** cung cấp hướng dẫn phù hợp từ RAG nếu có, gắn nguồn và điều kiện vào đúng phát biểu.
6. **Thông tin cần bổ sung:** chỉ hỏi dữ liệu chưa có mà có thể thay đổi lựa chọn hoặc mức chắc chắn. Chưa có lượng tưới vẫn có thể trả lời phần khí tượng/chăm sóc có nguồn.

Đích của bài toán là **hỏi đáp hỗ trợ quyết định có ràng buộc và lập lịch dưới dự báo bất định**, rộng hơn tìm đoạn văn tương tự. Chưa đặt mục tiêu điều khiển thiết bị, tự kê thuốc, tự xác định liều hoặc tối ưu năng suất khi thiếu dữ liệu để tính các mục tiêu đó.

### Khảo sát theo năng lực thay vì theo một framework

Các hàng dưới giải quyết những lớp khác nhau, không phải các sản phẩm thay thế toàn bộ hệ thống cho nhau. Khảo sát để chọn hoặc loại bằng sự phù hợp bài toán và điều kiện triển khai; không tạo hàng đợi cài và thử hết mọi tên.

| Lớp cần giải quyết | Nghiên cứu hoặc công cụ đã đối chiếu | Điểm phù hợp với dự án | Giới hạn cần giữ khi chọn |
| --- | --- | --- | --- |
| Đúng điều kiện canh tác | [TSCA-RAG, Frontiers in Plant Science 2026](https://www.frontiersin.org/journals/plant-science/articles/10.3389/fpls.2026.1802748/full) | Truy xuất kết hợp ngữ nghĩa, BM25 và metadata thời gian/môi trường/ngữ cảnh; sát lỗi đoạn đúng chủ đề nhưng sai giai đoạn/điều kiện | Nghiên cứu trên cà chua và có fine-tune embedding; không chuyển mức cải thiện sang năm cây. Bài nêu hạn chế về thiếu điều kiện, quan hệ giữa các chiều và latency; không coi metadata là phép lọc cứng khi điều kiện chưa biết |
| Hiểu câu hỏi nông dân và sửa truy vấn | [TRDC-RAG, CMC 2026](https://www.techscience.com/cmc/v89n3/69346/html) | Phản hồi truy xuất giúp sửa câu hỏi khẩu ngữ; kết hợp vector và quan hệ có cấu trúc | Dữ liệu cải dầu, kết quả chủ yếu đo qua RAGAS; tác giả nêu thiếu kiểm đa seed/thống kê và có độ trễ bổ sung. Mượn cơ chế nếu đúng lỗi, không nhận là nhãn chuyên gia hay giải pháp Weather |
| Giữ ngữ cảnh dài của quy trình | [RAPTOR, ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/8a2acd174940dbca361a6398a4f9df91-Abstract-Conference.html) | Truy xuất nhiều mức từ cây tóm tắt, phù hợp khi câu hỏi cần tổng thể quy trình nằm ở nhiều đoạn | Tóm tắt có thể mất điều kiện chi tiết; mọi con số/thao tác vẫn phải trở về đoạn gốc. Không cần xây cây toàn kho nếu lỗi chỉ là thiếu một trường metadata |
| Liên kết bằng chứng qua tài liệu | [LightRAG](https://arxiv.org/abs/2410.05779), [HippoRAG 2, ICML 2025](https://proceedings.mlr.press/v267/gutierrez25a.html), [GraphRAG Local Search](https://microsoft.github.io/graphrag/query/local_search/), [KAG](https://arxiv.org/html/2409.13731v3) | Các cách khác nhau để kết hợp quan hệ và văn bản, truy tìm thông tin liên quan hoặc giải câu nhiều bước | So cơ chế indexing/traversal, bảo toàn nguồn, cập nhật và chi phí; không coi các hệ này giống nhau hoặc đều là bộ giải lịch. Chưa chọn graph engine bắt buộc |
| Câu đơn giản và câu phức tạp dùng mức xử lý khác nhau | [Adaptive-RAG, NAACL 2024](https://aclanthology.org/2024.naacl-long.389/) | Chọn đường truy xuất phù hợp độ phức tạp, tránh câu Weather đơn giản bị kéo qua toàn bộ chuỗi | Paper dùng classifier được huấn luyện; một router prompt không được gọi là đã tái lập mô hình của paper. Không lấy chế độ không retrieval để tự bịa thông số cây |
| Truy xuất sai hoặc bằng chứng yếu | [Corrective RAG](https://arxiv.org/abs/2401.15884), [Self-RAG, ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/25f7be9694d7b32d5cc670927b8091e1-Abstract-Conference.html) | Đánh giá chất lượng bằng chứng và quyết định cần tìm/sửa thêm trước sinh lời đáp | Self-RAG có cơ chế học riêng; tự phê bình bằng prompt không tương đương. Web fallback của CRAG không tự áp dụng: nguồn mới vẫn theo quy trình kiểm nguồn của dự án, không đưa kết quả web chưa kiểm thành tư vấn |
| Điều phối công cụ theo thông tin vừa thu được | [ReAct](https://react-lm.github.io/), [IRCoT](https://aclanthology.org/2023.acl-long.557/), [Thinker](https://arxiv.org/abs/2511.07943) | Điều phối tìm nguồn, lấy Weather, tính tuổi và truy xuất phụ thuộc | Gọi công cụ không bảo đảm phương án đúng; giới hạn vòng, schema và giữ log hành động/bằng chứng thay vì yêu cầu chuỗi suy nghĩ riêng tư |
| Tìm lịch thỏa điều kiện | [LLM-Modulo](https://arxiv.org/html/2411.14484v1), [constraint programming và CP-SAT](https://developers.google.com/optimization/cp/) | Bộ kiểm ngoài bắt lỗi; bộ giải ràng buộc tìm lịch khi đã biểu diễn được biến/điều kiện | LLM không nhất thiết phải tự sinh mọi khung giờ. Với một công việc và ít cửa sổ có thể liệt kê rồi kiểm; CP-SAT chỉ đáng thêm khi có nhiều công việc/tài nguyên phụ thuộc. Dữ liệu thiếu và bất định không trở thành ràng buộc chắc chắn |
| Dùng thời tiết trong tính toán nông học | [FAO56 chương 1](https://www.fao.org/4/X0490E/x0490e04.htm), [chương 8](https://www.fao.org/4/X0490E/x0490e0e.htm) và kiểm định forecast theo lead | Phối hợp khí tượng, cây, đất và nước; giữ nhánh model Weather và độ bất định riêng | Framework RAG không thay công thức vật lý, dữ liệu đất hay kiểm skill. Chưa có đủ đầu vào thì chỉ công bố capability thực có |

Ưu tiên về **năng lực** ở phiên bản tiếp: (1) truy xuất đúng điều kiện và bảo toàn nguồn, (2) điều phối theo nhu cầu với công cụ tính, (3) kiểm phương án ngày/giờ, (4) sử dụng Weather đa biến. Đồ thị, cây tóm tắt, classifier huấn luyện và solver tối ưu là các cách hiện thực được chọn theo lỗi và độ phức tạp thực, không phải hạng mục bắt buộc phải cài thêm. Những công trình 2026 về canh tác là cơ sở so sánh gần miền hơn; không vì gần miền mà nhận toàn bộ cơ chế hoặc số liệu của chúng.

### Quy tắc lựa chọn để giảm thiên lệch

Một ví dụ công nghệ do người dùng hoặc người phát triển nêu ra chỉ mở thêm ứng viên xem xét. Nó không là yêu cầu triển khai, không tự được ưu tiên và cũng không bị loại vì người dùng nhắc phải tránh thiên lệch. Trước khi chọn cơ chế phải ghi cùng một chuỗi lập luận cho mọi ứng viên:

**Yêu cầu đầu ra → lỗi hoặc nhu cầu thực có → cơ chế xử lý → bằng chứng nghiên cứu → điều kiện chuyển giao → chi phí và rủi ro → quyết định.**

Sáu câu hỏi bắt buộc trong mỗi quyết định:

1. Cơ chế giải quyết lỗi nào trong dữ liệu/code hiện tại? Case ID hoặc khoảng trống chức năng nào chứng minh cần nó?
2. Nghiên cứu đo nhiệm vụ nào, trên ngôn ngữ/cây/corpus nào, bằng nhãn người hay AI? Có đối chứng và phân tích thành phần không?
3. Điểm tương đồng là cấu trúc nhiệm vụ, hay chỉ trùng chữ “nông nghiệp”? Phần nào không thể chuyển sang dự án?
4. Có phương án đơn giản hơn dùng lại SQL/JSON, chỉ mục, parent context hoặc phép tính hiện có đáp ứng được không?
5. Cần thêm dữ liệu, nhãn, LLM calls, phần cứng hoặc bảo trì gì? Nếu thiếu một điều kiện, cơ chế còn hoạt động được ở phạm vi nào?
6. Dấu hiệu nào sẽ bác bỏ lựa chọn: không giảm lỗi đích, tăng từ chối sai, mất điều kiện nguồn, hoặc tăng chi phí không có ích tương ứng?

Không gộp các câu hỏi thành một điểm có trọng số tùy đặt. Loại trước phương án không đáp ứng điều kiện bắt buộc về nguồn, phạm vi, dữ liệu hoặc tài nguyên. Với các phương án còn lại, so lợi ích dự kiến và đánh đổi theo từng lớp. Nếu chưa phân định được, ghi rõ điểm còn thiếu để chọn; không tạo thứ hạng giả từ F1 của các paper khác corpus/model/nhãn.

### Đọc mức bằng chứng trước khi suy sang dự án

| Nguồn đã kiểm | Bằng chứng thực sự liên quan | Điều không được suy ra |
| --- | --- | --- |
| TSCA-RAG, Frontiers 18/06/2026 | Bài toán canh tác cà chua nhấn mạnh bằng chứng đúng chủ đề nhưng không phù hợp điều kiện. Gợi ý ưu tiên matching giai đoạn/môi trường/ngữ cảnh | Không có nghĩa mọi metadata phải thành lọc cứng; chưa chứng minh hiệu quả cho năm rau Việt Nam hoặc Weather TCN |
| TRDC-RAG, CMC 22/10/2026 | Câu khẩu ngữ và truy vấn quan hệ trong canh tác cải dầu; có sửa truy vấn theo phản hồi và hai kênh truy xuất | Paper dùng một seed, thiếu kiểm ý nghĩa thống kê nhiều lần chạy và báo latency tăng. Không lấy RAGAS làm độ chính xác chuyên gia hoặc số giây của paper làm SLA của mình |
| [RAPTOR](https://proceedings.iclr.cc/paper_files/paper/2024/hash/8a2acd174940dbca361a6398a4f9df91-Abstract-Conference.html) | Truy xuất theo cây tóm tắt nhiều mức cho hiểu tài liệu dài | Không chứng minh summary giữ nguyên mọi điều kiện/liều/mốc; cần trở về bằng chứng gốc trước tư vấn cụ thể |
| [LightRAG, mục 4.1 và phụ lục](https://arxiv.org/html/2410.05779) | Có đánh giá trên tập Agriculture của UltraDomain và so sánh đáp án bằng LLM theo các chiều chất lượng | “Agriculture” ở đây là tài liệu nhiều chủ đề, không phải kiểm tư vấn cho năm cây và dự báo thực địa. Tỷ lệ thắng theo AI không là accuracy nông học |
| [HippoRAG 2, ICML 2025](https://proceedings.mlr.press/v267/gutierrez25a.html) | Nối graph với passage và truy xuất liên tưởng; phân tích cả factual, sense-making và associative memory | Không là bộ giải thời gian/canh tác. Cần đọc cả [chi phí và hiệu quả, phụ lục F](https://arxiv.org/html/2502.14802), không chỉ điểm QA cao |
| [KAG, mục phương pháp và hạn chế](https://arxiv.org/html/2409.13731v3) | Quan hệ có kiểu, liên kết đoạn nguồn và toán tử logic/tính toán cho hỏi đáp nhiều bước | Không tự có quy tắc canh tác; không bảo đảm rẻ hoặc phù hợp nhất với mọi loại câu |
| [Sufficient Context, ICLR 2025](https://arxiv.org/abs/2411.06037) | Phân biệt bằng chứng chưa đủ với mô hình sử dụng sai bằng chứng đã đủ; có cả trường hợp context hữu ích nhưng chưa đầy đủ | Không dùng một điểm autorater để chặn hết lời đáp. Áp dụng phân tích lỗi và trả phần có ích, gắn phần chưa xác minh đúng chỗ |
| [Adaptive Retrieval, ACL 2025](https://aclanthology.org/2025.acl-long.319/) | So 35 phương pháp trên sáu dataset với chất lượng và hiệu quả tính toán | Pipeline phức tạp không mặc nhiên cần thiết; không áp dụng kết luận của benchmark như thứ hạng chắc chắn trên dữ liệu hiện hành |

Đây là khảo sát có mục tiêu để chọn thiết kế, không tuyên bố đã đọc hết mọi nghiên cứu hiện có. Mỗi phát hiện mới phải quay lại sáu câu hỏi lựa chọn; số paper hay tên framework không phải tiêu chí thành công.

### Ưu tiên hiện tại theo nhu cầu thay vì thương hiệu

| Nhu cầu đã thấy | Quyết định thiết kế hiện tại | Khi nào cần cơ chế mạnh hơn |
| --- | --- | --- |
| Đúng cây, gốc tuổi và điều kiện nguồn | Ưu tiên schema và matching điều kiện trong kho hiện có; trạng thái chưa biết được giữ riêng | Graph traversal khi cần đường nối nhiều tài liệu mà quan hệ hiện tại không biểu diễn/tìm được; so KAG, LightRAG, HippoRAG theo đúng yêu cầu đó |
| Giữ điều kiện đi cùng thao tác | Giữ đoạn nguồn và ngữ cảnh liên quan, không mặc định tạo summary toàn kho | Truy xuất phân cấp khi lỗi thực cho thấy cần kết hợp quy trình dài; summary phải có đường trở về span gốc |
| Câu hỏi đa dạng hoặc nhiều việc | Hiểu mục tiêu và chuẩn hóa truy vấn có kiểm bảo toàn intent; route theo nhu cầu | Truy xuất lặp khi kết quả trước tạo nhu cầu bằng chứng mới; không rewrite câu đã rõ chỉ để dùng kỹ thuật mới |
| Chọn ngày giờ và tính lại tuổi | Công cụ tính và kiểm cửa sổ trên các ứng viên hữu hạn | Constraint solver khi nhiều việc/tài nguyên/phụ thuộc khiến liệt kê đơn giản không đủ; không bắt LLM sinh những cửa sổ Python đã liệt kê chính xác được |
| Câu trả lời sai hoặc từ chối rỗng | Tách thiếu nguồn, retrieval miss, dùng sai context, sai tính toán và sai diễn đạt trước khi sửa | LLM mạnh hơn hoặc fine-tune chỉ khi bằng chứng đúng/đủ mà lỗi sử dụng vẫn tồn tại và có dữ liệu đánh giá phù hợp |
| Weather mới chủ yếu dùng mưa | Hoàn thiện gói đa biến và binding, phép so theo nguồn, giữ nhánh model độc lập | ET0/ETc/cân bằng nước khi đủ đầu vào; cải tiến model chỉ từ chẩn đoán skill, không từ tên phương pháp RAG |

Các lựa chọn trên ưu tiên phần cần có trước, không loại vĩnh viễn công nghệ khác. Nếu phương án đơn giản giải quyết được nhu cầu, không thêm graph/agent/training chỉ vì mới; nếu nó không đáp ứng thì có bằng chứng cụ thể để nâng cấp. Sáu gate bên dưới kiểm việc hiện thực và chất lượng đầu ra, không buộc dùng một framework nhất định để được ghi đạt.

### Ví dụ cơ chế đối chiếu với yêu cầu đầu ra

| Yêu cầu cụ thể của dự án | Cơ chế nghiên cứu phù hợp | Vì sao tương đồng | Cách vận dụng đã chọn và phép kiểm đúng trọng tâm |
| --- | --- | --- | --- |
| Nối ngày gieo → tuổi → giai đoạn → việc làm từ nhiều tài liệu | Metadata có điều kiện; quan hệ có kiểu hoặc đồ thị khi cần nhiều bước | Cần quan hệ đúng và mốc số/thời gian, không chỉ đoạn có từ giống câu hỏi | Chuẩn hóa quan hệ có source/locator và gốc tuổi; kiểm liên kết sai cây/mốc, độ phủ bằng chứng và xung đột |
| Giữ nguyên văn điều kiện của quy trình | Truy xuất đoạn gốc và ngữ cảnh cha; chỉ mục quan hệ–span khi có đồ thị | Cấu trúc giúp tính/so nhưng văn bản chứa điều kiện khó mã hóa hết | Mỗi fact/edge trỏ tới span nguồn; kiểm claim/điều kiện không bị mất qua indexing và rendering |
| Câu nhiều việc và thông tin phụ thuộc kết quả vừa tìm | Điều phối công cụ theo ReAct/IRCoT; các logical-form planner là lựa chọn bổ sung | Không thể lập mọi truy vấn độc lập ngay đầu; kết quả mốc cây ảnh hưởng truy vấn sau | Kế hoạch công cụ có kiểu và dependency; kiểm bỏ sót intent, tham số truyền sai và vòng tìm không tạo bằng chứng mới |
| Dời ngày nhưng vẫn phải đúng lịch cây, tránh mưa/gió và các ràng buộc khác | Bộ kiểm ngoài theo LLM-Modulo; liệt kê cửa sổ hoặc constraint solver tùy độ phức tạp | Tương đồng lập lịch nhiều điều kiện; một phương án nghe hợp lý vẫn có thể sai thời gian hoặc không thỏa điều kiện | Python kiểm tuổi, interval, phạm vi nguồn và ràng buộc từng ứng viên; đo vi phạm và phương án hữu ích |
| Dùng T/RH/gió/bức xạ để tư vấn nước, không suy từ mưa đơn lẻ | FAO56: bốc thoát hơi, hệ số cây và cân bằng nước | Đây là quan hệ vật lý–nông học của nhu cầu nước; tìm kiếm/LLM không thay phép tính này | Xây Weather packet đa biến; ET0/ETc chỉ khi đủ contract và tham số phù hợp; kiểm tính toán riêng với kỹ năng forecast và liều tưới |
| Câu đơn giản phải trả gọn, câu phức tạp mới truy xuất thêm | Adaptive retrieval và kiểm chất lượng bằng chứng | Không phải câu nào cũng cần nhiều lần LLM hoặc đồ thị toàn kho | Route đơn giản cho Weather trực tiếp/tra cứu một fact; route nhiều bước khi có dependency; đo số call, latency và lỗi bỏ sót |

**Cơ sở nguồn:**

- [KAG, mục 2.2–2.3](https://arxiv.org/html/2409.13731v3): kết nối cấu trúc với đoạn nguồn và các toán tử truy xuất, sắp xếp, tính toán, suy diễn. Thí nghiệm hỏi đáp nhiều bước và ứng dụng chuyên ngành hỗ trợ lựa chọn cơ chế; không cung cấp ngưỡng nông học. Mục hạn chế nêu chi phí gọi LLM và token, vì vậy không mặc định bật toàn bộ chuỗi cho mọi câu.
- [Thinker, AAAI 2026](https://arxiv.org/abs/2511.07943): phân rã bài toán và truyền phụ thuộc qua hàm logic. Chọn nguyên tắc tổ chức tác vụ; không nhận đã tái lập kết quả mô hình được huấn luyện của paper, không dùng kiến thức nội tại làm nguồn duy nhất cho ngưỡng/liều.
- [Robust Planning with Compound LLM Architectures, mục 3–4](https://arxiv.org/html/2411.14484v1): đánh giá LLM-Modulo trong Travel Planner, Trip, Meeting và Calendar Scheduling. Cơ chế kiểm ràng buộc phù hợp lập lịch canh tác; môi trường nông nghiệp có trạng thái thiếu và dự báo bất định nên không được chuyển tuyên bố bảo đảm của các verifier đầy đủ sang toàn bộ tư vấn nông học.
- [FAO56 chương 1](https://www.fao.org/4/X0490E/x0490e04.htm), [chương 5](https://www.fao.org/4/X0490E/x0490e0a.htm), [chương 8](https://www.fao.org/4/X0490E/x0490e0e.htm): cơ sở sử dụng khí tượng, đặc điểm cây và nước trong đất. Dùng để xác định dữ liệu/công thức cần có, không dùng một Kc hoặc ngưỡng chung tùy ý cho cả năm cây.

### Luồng áp dụng vào repo

```mermaid
flowchart TD
    Q[Câu hỏi và hồ sơ cây] --> I[Hiểu mục tiêu và tách công việc]
    I --> P[Kế hoạch truy xuất và công cụ có kiểu]
    P --> K[Quan hệ tri thức có nguồn và đoạn văn gốc]
    P --> W[Weather TCN hoặc nguồn đã binding]
    K --> C[Tuổi và mốc cây cùng các điều kiện công việc]
    W --> C
    C --> A[Các phương án thời gian]
    A --> V[Kiểm bằng công cụ và điều kiện từ nguồn]
    V -->|Sai hoặc thiếu có thể bổ sung| P
    V -->|Đạt trong phạm vi hoặc có điều kiện rõ| O[Trả phương án và căn cứ]
```

Các công cụ dự kiến có trách nhiệm rõ: lấy fact/đoạn nguồn; tính tuổi ở ngày ứng viên; giải giai đoạn tham chiếu; đọc forecast đã binding; so điều kiện; kiểm cửa sổ công việc; trình bày phương án. LLM chỉ gọi các công cụ có schema; không thực thi mã hoặc SQL tùy ý do LLM sinh. Không cần viết riêng câu trả lời cho mỗi cách diễn đạt của người dùng. Vẫn cần code phép tính và bộ kiểm tổng quát, cùng dữ liệu/ràng buộc canh tác có nguồn.

Tái dùng `lifecycle.py` và `canonical_reference.py` để xây quan hệ–span, `planning.py` và `decision.py` cho kiểm phương án; Weather giữ mô hình và provenance riêng. SQL/JSON hiện có đủ để biểu diễn phiên bản đầu; quyết định dùng OpenSPG hoặc một graph database là quyết định hạ tầng tiếp theo nếu cần traversal/schema mà nền hiện tại không đáp ứng. Không gọi việc giữ SQL/JSON là đã triển khai đầy đủ framework KAG.

### Các lựa chọn được hoãn có lý do

| Lựa chọn | Lý do chưa đưa vào đường triển khai chính |
| --- | --- |
| Chỉ tăng K hoặc sửa prompt | Không giải quyết trực tiếp sai gốc tuổi, quan hệ thời gian và phương án trái ràng buộc |
| Cài toàn bộ OpenSPG-KAG ngay | Chọn cơ chế không đồng nghĩa phải thay toàn hạ tầng; cần đối chiếu dependency, tài nguyên và mapping kho trước khi quyết định package |
| GraphRAG global community summaries | Mục tiêu chính là công việc cho cây/ruộng/thời gian cụ thể; tổng hợp chủ đề toàn kho không phải chức năng đang thiếu. Local graph retrieval vẫn có thể bổ sung nếu có nhu cầu tìm liên kết phù hợp |
| Fine-tune Thinker hoặc tạo nhiều tác tử | Chưa có yêu cầu dữ liệu/đo lường nào cho thấy phải dùng training hay nhiều agent để hiện thực dependency và công cụ kiểm |
| ET0 tính từ đầu vào thiếu rồi khuyên số lít | Không đáp ứng phương pháp vật lý và điều kiện nước trong đất; ưu tiên gói đa biến và tư vấn có nguồn, hoàn thiện đầu vào để mở capability định lượng |

### Giả thuyết triển khai và cách xác định thất bại

Lý do chọn phương pháp đã được xác định ở trên. Ba phép so sau kiểm đúng cơ chế chuyển giao, tái sử dụng bộ development và cache; không phải khảo sát công nghệ ngẫu nhiên:

1. **Quan hệ có nguồn:** trên các câu cần nối cây/mốc/công việc, so baseline với lớp quan hệ mới. Mong đợi giảm sai gốc mốc và tăng số ý cần thiết được nguồn hỗ trợ. Nếu nguồn đã có mà vẫn thiếu, kiểm đường nối/extraction; nếu nguồn không có, ghi thiếu dữ liệu, không quy cho embedding.
2. **Lập phương án có validator:** trên cùng câu/snapshot, so phương án trước và sau kiểm. Mong đợi giảm vi phạm ngày/tuổi/điều kiện, đồng thời không làm tăng từ chối khi có phương án phù hợp. Nếu tất cả bị chặn, rà scope và trạng thái UNKNOWN của bộ kiểm, không bỏ kiểm hoặc tự điền điều kiện ruộng.
3. **Weather đa biến:** so lời đáp/lập lịch trước và sau sử dụng các biến liên quan trên cùng dữ liệu. Kiểm mỗi yếu tố thực sự đi vào điều kiện/phép tính đúng nơi, cùng ca tương tác và ca không liên quan. Nhiều biến xuất hiện trong lời đáp không tự là cải thiện; phải tăng hữu ích mà không tăng suy diễn thiếu nguồn.

Một phép loại bỏ thành phần có kiểm soát (ablation) chỉ thực hiện khi cần phân biệt nguyên nhân. Không dựng mọi tổ hợp framework hoặc chạy lại Weather/E5/BGE để thử giả thuyết thuộc schema/planner. Bất kỳ thay đổi dữ liệu kho nào phải báo là thay dữ liệu, không diễn giải thành thắng lợi thuật toán trên cùng kho.

## Điểm xuất phát và thay đổi so với trước

| Thành phần | Nền hiện có được giữ | Khoảng trống cần giải quyết |
| --- | --- | --- |
| Weather | TCN Surface, dữ liệu lịch sử, model registry, các phép đo và thí nghiệm mưa đã lưu | Lớp lập lịch còn thiên về mưa; cần sử dụng các biến liên quan theo từng công việc, giữ đúng nguồn và độ phân giải |
| RAG | Kho canonical, nguồn/locator, BM25/E5/BGE và kết quả đánh giá cũ | Cần tìm đủ chuỗi điều kiện trước làm, thao tác, chăm sóc sau làm và các mốc liên quan |
| Bối cảnh cây | `lifecycle.py`, resolver tuổi/giai đoạn và phạm vi nguồn | Phải tự đối chiếu mốc thu hoạch/lịch bón khi công việc cần, thay vì đợi người dùng hỏi đúng từ khóa |
| Decision | Bộ so sánh điều kiện và trace hiện có | Cần xét nhiều phương án thời gian, tính lại tuổi cây và kiểm điều kiện cho từng phương án |
| Lời đáp | Các sửa lỗi intent, ghép lời và nguồn đã nghiệm thu | Cần viết từ phương án đã kiểm, tránh cả từ chối rỗng lẫn khẳng định vượt nguồn |
| Đánh giá | Shared scorecard, bộ 50 câu, 60 câu retrieval, các ca đích và nhãn cũ | Cần khóa một baseline đồng nhất với code hiện tại; tách rõ kiểm phần mềm, điểm AI theo nguồn và chất lượng dự báo |

Các dấu vết kiểm code ngày chốt:

- `backend/app/services/agronomy/planning.py::plan_irrigation`: nhánh lập lịch dựa nhiều vào lượng/xác suất mưa; T/RH/gió/bức xạ/ET0 có mặt trong phần tóm tắt hoặc screening, chưa phải cân bằng nước của ruộng.
- `backend/app/services/weather/surface_shadow.py::derived_weather`: ET0/ETc đang `NOT_AVAILABLE`; chưa có hợp đồng đầu vào FAO56 đầy đủ và Kc theo cây/giai đoạn được nguồn hỗ trợ. Không điền hệ số để làm đủ tính năng.
- `backend/app/services/agronomy/decision.py::AgronomicDecisionEngine.evaluate`: `harvest_timing_references` hiện được chọn trong nhánh intent thu hoạch; cần truy xuất theo nhu cầu phụ thuộc của công việc khác như bón phân.
- `backend/app/services/agronomy/lifecycle.py` đã có quan hệ bằng chứng và resolver; tái sử dụng trước khi cân nhắc cơ sở dữ liệu đồ thị mới.

Giữ kết luận thí nghiệm loss mưa đã chốt và mô hình hiện tại; không mở lại training để hoàn thành kiến trúc này. Giữ kết quả K1–10 đã có, K6 phục vụ hiện tại; không gọi K6 tối ưu toàn hệ thống. Không chạy lại E5/BGE cho các bằng chứng không đổi.

## Trình tự và ý nghĩa của hoàn tất

```mermaid
flowchart TD
    A[1 Khóa baseline và phép đo] --> B[2 Chuẩn hóa bằng chứng Weather]
    A --> C[3 Hoàn thiện bối cảnh cây và công việc]
    B --> D[4 Truy xuất đủ bằng chứng cần dùng]
    C --> D
    D --> E[5 Lập và kiểm các phương án thời gian]
    E --> F[6 Viết lời đáp và nghiệm thu tích hợp]
    B --> W[Đánh giá và cải tiến model Weather khi có thí nghiệm riêng]
    W --> B
```

Bước 2 và 3 có thể thực hiện độc lập sau bước 1. Bước 4 dùng hợp đồng đã đạt của cả hai; bước 5 cần bằng chứng hợp lệ của bước 4; bước 6 nhận phương án đã kiểm ở bước 5. Có thể dựng giao diện module bằng dữ liệu mẫu trước, nhưng không ghi đạt nghiệm thu khi phụ thuộc chưa đạt.

Mỗi bước có một quyết định: **GO** (đạt đúng phạm vi), **NO-GO** (giữ baseline và sửa lỗi), hoặc **GO_LIMITED** (chỉ những khả năng được liệt kê đã đạt). Ví dụ chưa có ET0 không chặn câu trả lời định tính có nguồn về nắng nóng; đồng thời không được ghi chức năng tính số lít tưới đã hoàn tất. Phần chưa có số liệu là `NOT_AVAILABLE`, không phải lỗi bằng 0.

Các điều kiện dưới đây là **quy tắc nghiệm thu kỹ thuật đề xuất**, không phải ngưỡng sinh học, mức chính xác đã đo hay tiêu chuẩn bảo đảm ngoài ruộng. Khóa chúng vào protocol trước khi chạy ứng viên. Sửa protocol phải có phiên bản mới và lý do, giữ nguyên lần không đạt.

## Bước 1 Khóa baseline và bộ đánh giá

**Đầu vào:** code/config hiện tại; bộ 50 câu development, các snapshot và kết quả đã lưu; ca người dùng về tưới phân; snapshot Weather và knowledge; kết quả Weather/retrieval lịch sử.

**Việc làm:**

1. Chọn một bản code hiện hành làm đối chứng và lưu hash các file thực dùng. Workspace có thay đổi nên tên branch hoặc commit không đủ.
2. Xuất manifest liệt kê chính xác từng case, câu hỏi, crop, tuổi/gốc tuổi, clock, vị trí, forecast source/run/snapshot, tri thức, rubric và nhãn. Các bộ 50, 60 và ca đích giữ riêng, chỉ báo phần giao nếu trùng.
3. Tái dùng đầu ra/nhận xét khi toàn bộ đầu vào có ý nghĩa, đáp án và rubric khớp hash. Chỉ tạo lại phần không còn tương thích. Không ghép 50 lời đáp từ các phiên bản khác nhau thành một baseline giả đồng nhất.
4. Khóa danh sách lỗi từ dữ liệu đã có: sai intent, sai tuổi/mốc, thiếu Weather, sai nguồn, thiếu bằng chứng, từ chối khi có thể trả thông tin, dài/lặp. Lưu case ID và quote cụ thể.
5. Chỉ bổ sung ca kiểm phần mềm cho lỗi chưa có trong bộ cũ; ghi rõ là tình huống development giả định. Không dùng chúng làm số đo thời tiết hoặc nhãn nông học độc lập.

**Đo và gate:** 100% case trong manifest có hash và lý do giữ/loại; không có bản ghi trùng bị đếm hai lần; mọi metric có định nghĩa, mẫu số, chiều tốt hơn và trạng thái thiếu. Replay deterministic hai lần phải cùng output sau khi bỏ đúng các trường biến động đã khai báo. Đầu ra LLM không bị yêu cầu byte-identical; phải khóa cấu hình, số lần lấy mẫu và giữ mọi kết quả.

**Lỗi dự kiến và sửa:** lệch clock/forecast → khóa snapshot, không gọi dữ liệu mới để so; code không khớp run cũ → lưu baseline mới và tách kết quả lịch sử; nhãn hết hiệu lực → chỉ chấm lại packet đổi; thiếu nhãn → ghi thiếu, không tự cho FAIL hoặc PASS.

**Hiện vật để chốt:** manifest, protocol, baseline output, danh sách lỗi, bảng nhãn còn dùng được, kiểm tái lập và quyết định G1. Khi chưa đủ hiện vật này, các gate mới vẫn `PROPOSED`.

## Bước 2 Tạo gói bằng chứng Weather dùng cho quyết định

**Đầu vào:** các forecast đã được binding, vị trí và cửa sổ người dùng hỏi từ bước 1. Giữ TCN và dữ liệu ngoài thành các nguồn phân biệt.

**Việc làm:**

1. Mỗi giá trị có source, model/run, issue time, valid time, lead, vị trí, đơn vị, độ cao/loại biến, khoảng tích lũy, độ phủ và QC. Biểu đồ và chat phải cùng binding hoặc nêu rõ sự khác biệt.
2. Tính đúng những gì dữ liệu cho phép: nhiệt độ min/max theo mẫu và thời gian nóng khi có ngưỡng theo nguồn; RH; gió/gió giật nếu có; lượng mưa từng khoảng/tổng khoảng; bức xạ đúng loại và đơn vị. Cực trị của mẫu 6 giờ không được gọi là cực trị liên tục cả ngày.
3. Tách lượng mưa, xác suất mưa và cường độ. Không chia đều lượng mưa 6 giờ thành mưa từng giờ; không gọi khoảng thiếu là khô. Tổng hợp xác suất phải đúng hợp đồng, không cộng xác suất giờ để tạo xác suất ngày.
4. Giữ riêng bức xạ tới và bức xạ thuần; công suất W/m² và năng lượng J/m². Chỉ tích phân khi đủ khoảng và đúng định nghĩa.
5. Thiết lập capability theo đầu vào: thông tin khí tượng; đánh giá theo điều kiện nguồn; ET0; ETc; cân bằng nước/liều tưới. Mỗi mức có điều kiện riêng. ET0/ETc không tự là lượng nước cần tưới; thiếu đất, nước sẵn có và hiệu suất hệ tưới thì không suy số lít.
6. Với ET0/VPD hoặc đại lượng suy ra mới, khóa công thức, biến bắt buộc, QC, đơn vị, độ phân giải và phép kiểm độc lập trước khi triển khai. Áp suất/độ cao, gió 2 m và dữ liệu bức xạ phải theo phương pháp được chọn; không dùng gió 10 m như gió 2 m.

**Đo và gate:** tất cả trường công khai phải truy được nguồn hoặc mang trạng thái thiếu rõ; 0 lỗi nguồn/đơn vị/thời gian/tích lũy trong bộ kiểm hợp đồng; các phép tính đối chiếu với công thức/ví dụ tham chiếu đã khóa, tolerance theo từng đại lượng trong protocol; 100% tình huống thiếu khoảng không tạo tổng đầy đủ hoặc cửa sổ khô giả. Gói có dữ liệu thiếu vẫn hợp lệ nếu không tự điền.

**Lỗi dự kiến và sửa:** tổng ngày từ thiếu giờ → báo tổng phần có dữ liệu và độ phủ; âm mưa hay sai đơn vị → QC chặn giá trị; trộn model và provider → sửa binding, giữ nguồn gốc; khả năng ET0 chưa đủ → GO_LIMITED cho thông tin định tính, giữ ET0 thiếu và bổ sung đúng đầu vào khi có nhu cầu.

**Nhánh model Weather được giữ trong lộ trình:** tái dùng số liệu MAE/RMSE/Bias theo biến/lead; mưa thêm POD, FAR, CSI, ETS và contingency; probability dùng Brier/reliability khi có phân phối hợp lệ. Một ứng viên mới chỉ mở từ lỗi đã chẩn đoán, có một giả thuyết và protocol riêng; chọn bằng validation, cùng cohort/mask/đơn vị và công bố guardrail các biến khác. Primary không cải thiện hoặc guardrail xấu đi thì giữ baseline. Không chọn model bằng accuracy tổng của lớp không mưa, không dùng test để chọn, không coi forecast lịch sử trên ERA5 là bằng chứng skill IFS vận hành. Bước dữ liệu không chạy training để làm đủ báo cáo.

**Hiện vật để chốt:** weather packet schema, snapshot, bảng coverage/QC, phép kiểm tính toán, danh sách capability đạt/chưa đạt, kết quả G2; các phase Weather thực thi theo `docs/weather/WEATHER_AI_RESEARCH_REPORTING.md`.

## Bước 3 Hoàn thiện bối cảnh cây và bằng chứng công việc

**Đầu vào:** profile năm cây, ngày gieo/cấy/cắt hoặc tuổi/gốc tuổi, mục tiêu thu, tri thức hiện có và lỗi từ bước 1.

**Việc làm:**

1. Tính tuổi tại thời điểm đang hỏi và từng ngày ứng viên; phân biệt sau gieo, sau cấy, sau cắt, sau lần bón. Giai đoạn theo tuổi là ước tính có nguồn, không tự xác nhận hình thái.
2. Truy xuất tự động khoảng thu hoạch và mốc ngừng bón/phun khi công việc cần. Ngày thu tham chiếu chỉ tạo khoảng còn lại đến mốc, không xác nhận cây đã chín hoặc tự tạo thời gian cách ly.
3. Chuẩn hóa bằng chứng thành quan hệ có nguồn: cây → giai đoạn/mốc → điều kiện → công việc → chăm sóc sau làm. Mỗi quan hệ có source/locator/hash, phương pháp trồng, giống/phạm vi và điều kiện.
4. Cho phép tài liệu A về tuổi–giai đoạn và B về chăm sóc của giai đoạn đó. Kiểm sự tương thích định nghĩa, cây, hệ trồng, giống và địa lý; cùng tên giai đoạn chưa đủ để duyệt tương đương. Giữ mức tham khảo khi chưa xác nhận được.
5. Lập bảng khoảng trống cho năm cây × sáu nhóm việc: tưới, bón, bảo vệ thực vật, gieo/trồng, ứng phó nóng/mưa, thu hoạch. Mỗi ô có nguồn dùng được hoặc loại thiếu cụ thể; không yêu cầu mọi tài liệu chứa toàn bộ thông tin.
6. Chỉ bổ sung nguồn cho thiếu thật. Dùng discovery → relevance validation → source validation, Việt Nam trước, quốc tế bù khoảng trống có điều kiện; không hard whitelist domain lúc discovery.

**Đo và gate:** mọi claim được sử dụng có nguồn và điều kiện áp dụng; 0 liên kết sai cây/gốc tuổi/hệ trồng trong bộ kiểm; 100% khoảng trống được phân loại là thiếu nguồn, thiếu extraction, không tương thích hoặc không áp dụng. Các mốc chưa đủ không được tự suy thành khoảng sinh trưởng. Các quan hệ chưa được xác minh không được cấp quyền kết luận riêng cho ruộng.

**Lỗi dự kiến và sửa:** nguồn đã có mà không lấy ra → sửa extraction/route, không crawl thêm; cùng nhãn nhưng khác định nghĩa → giữ riêng và hạn chế phép nối; mốc thu 20–30 ngày nhưng tuổi 15 → trả khoảng tham chiếu 5–15 ngày nếu đúng gốc tuổi/phạm vi, không khẳng định còn đúng 5 ngày; nguồn xung đột → giữ hai nguồn và mô tả xung đột thay vì lấy trung bình.

**Hiện vật để chốt:** bảng quan hệ có nguồn, bảng khoảng trống, review liên kết, các ca kiểm biên và quyết định G3 theo từng capability. Không đợi tìm đủ mọi tham số của mọi cây mới chuyển bước 4 cho phần đã có.

## Bước 4 Truy xuất theo bằng chứng cần để giải quyết công việc

**Đầu vào:** câu hỏi, bối cảnh từ bước 3 và gói Weather từ bước 2.

**Việc làm:**

1. LLM chuyển câu hỏi thành cấu trúc: một/nhiều công việc, thời gian, mục tiêu, thông tin đã biết, các bằng chứng còn cần. Không dùng một từ khóa duy nhất để quyết định toàn câu.
2. Tái dùng canonical/BM25/E5/BGE. Truy vấn tách theo nhu cầu: điều kiện cây; thời tiết liên quan; điều kiện trước làm; cách làm; sau làm; thu hoạch/cách ly nếu liên quan.
3. Chuỗi truy xuất dừng khi đủ các ý cần có nguồn, không có bằng chứng mới, hoặc hết ngân sách đã khóa. Đề xuất ban đầu: tối đa 3 vòng truy xuất logic, tổng 6 lần gọi công cụ tìm; đây là ngân sách phần mềm, chưa phải cấu hình tối ưu đã đo. Hết ngân sách thì trả phần đã biết và chỉ rõ phần thiếu, không lặp vô hạn.
4. Chỉ đưa context liên quan và điều kiện gắn với nó cho bước sau. Giữ giới hạn hiện hành khi đo phiên bản đầu; không thay cả chunking, embedding, reranker và K cùng lúc.
5. Chunking chỉ thay khi kiểm thấy điều kiện bị tách khỏi thao tác; retrieval chỉ thay khi bằng chứng có trong kho nhưng không được tìm; reranking chỉ thay khi bằng chứng đúng có trong tập ứng viên nhưng xếp sau nhiễu. Mỗi lần một ứng viên và so cùng dữ liệu.

**Đo:** evidence coverage = số ý bắt buộc có bằng chứng phù hợp / số ý bắt buộc có nhãn; pool Recall/nDCG chỉ áp dụng trên tập nhãn phù hợp; tỷ lệ giữ đúng điều kiện, nguồn lạc đề và số vòng/token/thời gian. Nhãn relevance cũ chỉ tái dùng khi câu hỏi và bằng chứng khớp; unjudged không là negative.

**Gate:** evidence coverage tăng trên cùng population có nhãn, 0 mất điều kiện quan trọng mới; không tăng từ chối sai trên các câu đã có đủ bằng chứng; số vòng không vượt ngân sách. Nếu bộ hiện tại đã đạt trần coverage thì chỉ nhận thay đổi khi giữ coverage và giảm chi phí trong phép đo tương thích. Thiếu nhãn thì hoàn tất kiểm kỹ thuật nhưng chưa nhận cải thiện retrieval; chấm phần cần thiết từ nguồn, không mở grid vô hạn.

**Lỗi dự kiến và sửa:** lấy đủ sáu đoạn nhưng thiếu aftercare → sửa truy vấn phụ thuộc; lấy nhiều nguồn nhưng mâu thuẫn → trả conflict cho planner; nâng recall nhưng câu trả lời nhiễu hơn → không promote theo recall riêng; câu hỏi “tưới phân” bị thành tưới nước → sửa hiểu công việc và chạy hồi quy cả câu có hai việc.

**Hiện vật để chốt:** kế hoạch truy xuất có cấu trúc, evidence packet và lý do giữ/bỏ, nhãn/quote theo nguồn, metrics trước/sau, chi phí và quyết định G4. Không lưu hoặc yêu cầu chuỗi suy nghĩ riêng tư của mô hình; chỉ cần bản ghi bằng chứng và kết quả công cụ có thể kiểm.

## Bước 5 Lập và kiểm các phương án ngày giờ

**Đầu vào:** bằng chứng bước 4, cửa sổ forecast và điều kiện ruộng đã biết. Xét ở độ phân giải mà forecast thực sự hỗ trợ.

**Việc làm:**

1. Sinh phương án trong khoảng người dùng hỏi và phạm vi forecast: làm ở khung dự định; chọn khung khác; dời ngày; làm có điều kiện; theo dõi hoặc hỏi thêm dữ liệu có thể thay đổi lựa chọn.
2. Tính lại tuổi/giai đoạn/mốc cây tại mỗi phương án. Kiểm đồng thời điều kiện trước–trong–sau làm và mốc thu hoạch/cách ly có nguồn.
3. Phân biệt ràng buộc bắt buộc theo nguồn/nhãn sản phẩm với ưu tiên mềm. Screening hiện có không tự trở thành ngưỡng sinh học cho mọi cây.
4. So phương án theo điều kiện đáp ứng, rủi ro thời tiết và mức đủ bằng chứng. Ưu tiên phương án không vi phạm ràng buộc; trình bày tradeoff còn lại. Không tạo tổng điểm có trọng số tùy ý để gọi là tối ưu.
5. LLM có thể đề nghị thêm bằng chứng; công cụ Python thực hiện phép tính và validator kiểm kết quả. Phương án không qua validator không được đưa thành khuyến nghị chắc chắn. Không có phương án đầy đủ vẫn phải trả thông tin hữu ích và phương án có điều kiện nếu được nguồn hỗ trợ.

| Công việc | Các yếu tố cần kiểm khi phù hợp |
| --- | --- |
| Tưới hoặc chống nóng | Nhiệt độ, RH, bức xạ, gió, mưa, tình trạng đất và giai đoạn; ET0/ETc chỉ dùng khi capability tương ứng đạt |
| Bón/tưới phân | Lịch bón, lần bón trước, tuổi/mốc thu, phương pháp; mưa trước/trong/sau và hướng dẫn sau bón |
| Phun hoặc tưới thuốc | Làm rõ phun lá/tưới gốc, mục tiêu và sản phẩm khi cần; gió/gió giật, T/RH, khoảng tránh mưa và cách ly theo nguồn phù hợp |
| Gieo/trồng | Điều kiện cây, nhiệt độ phù hợp theo nguồn, chuỗi mưa, khả năng thoát nước; không suy úng chắc chắn chỉ từ mưa |
| Thu hoạch | Tuổi/mục tiêu/dấu hiệu theo nguồn; điều kiện thời tiết liên quan và các ràng buộc đã có |

**Đo và gate:** tất cả phương án được khuyến nghị có trace kiểm tuổi/thời gian/nguồn; 0 vi phạm ràng buộc cứng trên bộ kiểm; 100% ca đã khóa về sai đơn vị, thiếu forecast hoặc dời vượt cửa sổ công việc phải được phát hiện. Đo riêng độ hữu ích ở bước 6 để không nhận một planner luôn từ chối.

**Kiểm độ nhạy:** với các tình huống development giả định được thiết kế nhất quán, thay một yếu tố rồi kiểm đúng đại lượng chịu ảnh hưởng. Gió đổi có thể đổi trạng thái phun nhưng không tự đổi lịch thu; mưa đổi không được thay tuổi; dữ liệu thiếu không trở thành 0. Không yêu cầu mọi thay đổi thời tiết đều phải đảo quyết định; nếu chưa vượt điều kiện hoặc yếu tố không liên quan thì giữ kết luận có thể đúng. Những kiểm này chứng minh hành vi phần mềm, không chứng minh hiệu quả ngoài ruộng.

**Lỗi dự kiến và sửa:** dời tránh mưa nhưng quá mốc bón → validator loại và chọn phương án còn hợp lệ; 4 mm/ngày bị hiểu là đất khô hoặc không mất phân → sửa quan hệ suy diễn; có RH mà suy đất ướt → tách biến không khí/đất; dự báo xa bị nói chắc chắn → hạ mức khẳng định theo dữ liệu bất định thực có, không tự sinh probability.

**Hiện vật để chốt:** danh sách ứng viên, tuổi và bằng chứng từng phương án, lý do giữ/loại, kết quả các ca biên/độ nhạy và G5. Kiến trúc có các phép kiểm chung và quan hệ dữ liệu, không viết một nhánh trả lời riêng cho từng cách người dân đặt câu.

## Bước 6 Viết lời đáp và nghiệm thu tích hợp

**Đầu vào:** phương án đã kiểm, bằng chứng, missing/conflict từ bước 5. Không để mô hình tự bổ sung con số hoặc khuyến nghị bên ngoài packet.

**Việc làm:**

1. Trả lời đề xuất hoặc thông tin dùng được trước; lý do Weather và cây sau; thao tác sau làm nếu có nguồn; điều kiện và câu hỏi bổ sung cuối. Nguồn gắn đúng phát biểu, link tham khảo phía dưới, không bắt mở mũi tên mới thấy nội dung chính.
2. Validator kiểm các con số/thời gian/nguồn, cây/giai đoạn, nội dung vượt căn cứ và mâu thuẫn với phương án. Nếu sinh không hợp lệ, dùng bản trình bày có cấu trúc từ phương án đã kiểm; giữ thông tin hữu ích, không mặc định chỉ trả lời “chưa đủ căn cứ”.
3. So trên đúng 50 câu đã khóa và bộ ca đích riêng. Đánh giá toàn bộ đáp án cuối, không chỉ đoạn được rút gọn. Bản packet đổi phải được chấm lại các tiêu chí phụ thuộc; chỉ kế thừa nhận xét thực sự còn tương thích.
4. Chạy đường phục vụ thật để kiểm binding, database, timeouts và hội thoại nhiều lượt. Các phép SQL dùng môi trường backend chuẩn; replay offline không thay nghiệm thu HTTP hoặc tải.

**Rubric AI theo nguồn, mỗi câu 7 tiêu chí:** đúng trọng tâm; số/thời gian/đơn vị; hỗ trợ từ nguồn; đúng phạm vi cây/giai đoạn/hệ trồng; hành động không vượt căn cứ; dễ đọc; hữu ích cho công việc. Sáu tiêu chí đầu tái sử dụng định nghĩa cũ khi tương thích. Tiêu chí hữu ích là bổ sung mới: trả lời công việc bằng phương án đã kiểm hoặc thông tin cụ thể có nguồn kèm điều kiện có ý nghĩa; câu từ chối rỗng hoặc khuyên làm sai đều FAIL.

Mỗi verdict là PASS/FAIL/NOT_VERIFIABLE/NOT_APPLICABLE kèm quote và lý do. Không dùng chính lời đáp làm nguồn xác nhận lời đáp. Codex có thể chấm trực tiếp packet đã lưu, không bắt buộc gọi API khác; ghi rõ cùng agent phát triển, nhãn AI development, không phải chuyên gia. Giữ từng nhận xét theo packet hash/rubric/reviewer, ghi ngay sau mỗi câu; thiếu vẫn là thiếu.

**Gate nhận phiên bản development:**

- 0 lỗi nghiêm trọng trong các output được nhận: sai cây/gốc tuổi, bịa ngưỡng/liều, sai thời gian/đơn vị ảnh hưởng hành động, khuyến nghị trái ràng buộc hoặc mất nguồn quan trọng. Phải sửa và chạy lại phần ảnh hưởng trước khi nhận.
- Số PASS về hữu ích tăng trên cùng bộ 50 câu so baseline, với số lên trừ số xuống lớn hơn 0; tổng PASS source-support và applicability không giảm, không tăng từ chối sai trên các ca answerable đã gán nhãn. Nếu chưa có nhãn answerable thì metric đó chưa đạt điều kiện so, cần chấm bổ sung từ nguồn trên bộ đã khóa.
- Mọi câu có outcome cho mọi tiêu chí: 50 × 7 = 350 mục reviewer. Đây là kế hoạch chấm hữu hạn, chưa phải 350 mục đã chấm; không cộng nhãn cũ khác rubric hoặc bộ 281 câu lịch sử vào đây. Báo cả PASS/FAIL/không xác minh/không áp dụng, không bỏ mẫu khó để tăng tỷ lệ.
- Báo paired wins/losses/ties và CI phù hợp nhóm câu; nếu CI chưa tách 0 thì kết luận cải thiện mô tả trên development, chưa chứng minh khái quát hóa. Không ép kết luận thống kê từ một số cải thiện nhỏ.
- Không có lỗi tích hợp nghiêm trọng chưa giải quyết. Latency p50/p95, token, lỗi và tài nguyên phải được đo hoặc ghi chưa có; SLA số cụ thể phải khóa theo baseline/môi trường và nhu cầu triển khai trước khi đo ứng viên. Chưa có SLA không được ghi đã nghiệm thu hiệu năng sản xuất.

Nếu không đạt hữu ích, đọc các câu thua và quay đúng lớp: thiếu nguồn → bước 3; không tìm được nguồn → bước 4; chọn giờ sai → bước 5; kế hoạch đúng nhưng diễn đạt sai → bước 6. Một ứng viên cho mỗi vòng sửa, không đồng thời thay mọi thành phần. Nếu không tốt hơn sau đánh giá thì giữ phiên bản trước và đóng giả thuyết đó, không kéo dài vô hạn.

**Nghiệm thu cuối và giới hạn công bố:** các câu đã dùng sửa code là development. Chỉ chấm held-out thực sự chưa dùng sau khi khóa bản ứng viên nếu bộ đó có tồn tại và được niêm phong. Không gọi bộ development cũ là held-out mới. Chưa có thử người trồng/ngoài ruộng thì chỉ công bố chất lượng AI theo nguồn và hợp đồng phần mềm đã đo, không kết luận tăng năng suất, tiết kiệm phân hoặc độ chính xác chuyên gia.

**Hiện vật để chốt:** đáp án trước/sau, ledger 350 mục, bảng so từng tiêu chí và ca hồi quy, log HTTP/load theo phạm vi thực chạy, checksum triển khai, cách quay về baseline và G6. Word chỉ nhận kết quả đã chốt đúng phạm vi khi thực hiện đợt cập nhật báo cáo.

## Cách lưu bằng chứng và tránh làm lại

Mở rộng các module hiện có theo trách nhiệm, không tạo nhiều script rời. `lifecycle.py` phụ trách bối cảnh cây; `canonical_reference.py` phụ trách bằng chứng và truy xuất; `planning.py` phụ trách phương án; `decision.py` kiểm điều kiện; `farmer_answer.py`/`presentation.py` trình bày; Weather giữ schema và phép suy ra trong các module Weather. Nếu cần một module điều phối LLM mới, chỉ tạo một module cho trách nhiệm này và tài liệu hóa trong README.

Mỗi bước thực thi ghi vào thư mục mới dưới `reports/development/<run-id>/`, gồm protocol, manifest, inputs/references, outputs, metrics, failures, judgments nếu cần và quyết định gate. Dùng tham chiếu hash cho dữ liệu lớn thay sao chép cache/tensor. Không sửa run cũ, không xóa chứng cứ lỗi để làm đẹp kết quả.

Khóa tái sử dụng ở mức **đầu vào có ý nghĩa + code/config liên quan + rubric + output**. Tái dùng E5 theo text/model/tokenizer/recipe; BGE theo query–passage/model/recipe; nhãn theo packet/rubric/reviewer. Đổi source bytes hoặc điều kiện thì không mặc nhiên giữ nhãn. Timeout không rõ kết quả phải đối soát, không gửi lại mù. Không đổi key để né quota; dùng packet offline nếu phù hợp.

Shared scorecard được dùng khi có thay đổi ảnh hưởng đường tích hợp, trong môi trường backend chuẩn:

```text
python -m pipelines.system_evaluation run --output <new-before-directory>
python -m pipelines.system_evaluation run --output <new-after-directory>
python -m pipelines.system_evaluation compare --before <before-directory> --after <after-directory> --output <new-comparison-directory>
```

Hai lệnh `run` nằm trước và sau thay đổi, không chạy liền nhau trên cùng code rồi gọi là before/after. Dùng evaluator hẹp cho từng lớp; shared scorecard hiện hành không tự chấm planner LLM, hữu ích hoặc tất cả Weather features mới. Phải bổ sung phép đo tương ứng trước khi ghi gate mới đạt. Các tên hiện vật trong kế hoạch là yêu cầu đầu ra, chưa có runner hoặc kết quả thì không trình bày như lệnh đã chạy thành công.

## Trạng thái lúc lập kế hoạch ban đầu — lịch sử, không điều hành lượt hiện tại

Ưu tiên và cổng nghiệm thu hiện hành nằm ở mục đầu tài liệu ngày 10/12. Bảng dưới
giữ để truy lịch sử; không dùng trạng thái PROPOSED này để khởi động lại các phần
đã có bằng chứng hoặc coi một bản sửa scoped là toàn cổng đã đạt.

| Bước | Trạng thái ngày chốt | Điều còn cần để đóng |
| --- | --- | --- |
| 1 Baseline | PROPOSED, đã có nhiều bằng chứng cũ | Manifest baseline hiện hành và đối chiếu khả năng tái dùng từng bộ |
| 2 Weather | Có module/số liệu nền, gate mở rộng PROPOSED | Contract các biến, binding, coverage và capability được kiểm theo kế hoạch mới |
| 3 Cây và công việc | Có resolver/kho nguồn, gate mở rộng PROPOSED | Đối chiếu mốc phụ thuộc và review quan hệ/phạm vi cho các việc cần dùng |
| 4 Retrieval | Có kết quả E5/BGE/K cũ, điều phối nhiều bước PROPOSED | Coverage theo nhu cầu bằng chứng và ngân sách truy xuất hữu hạn |
| 5 Phương án | Có Engine/heuristics, planner tổng quát PROPOSED | So ngày/giờ, tái tính tuổi và kiểm ràng buộc theo nguồn |
| 6 Lời đáp và tích hợp | Có các bản sửa đã nghiệm thu riêng, gate mới PROPOSED | Paired final-output review và kiểm tích hợp của bản kiến trúc mới |

**Chỉ dẫn khởi đầu khi chốt kế hoạch (lịch sử):** làm bước 1 để khóa baseline.
Vòng scoped hiện hành đã khóa 50+5 case/clock/Weather/kho trong
`work_conditions01/evaluation03` và tái dùng ở các report liên kết phía trên;
không lặp lại bước 1 chỉ vì gặp đoạn lịch sử này. Điều đó không tự nghiệm thu
G1 cho mọi năng lực mới. Hiện tiếp tục phần tiếp nhận context ở bước 3 theo
nhật ký; chỉ thay cohort/baseline khi có protocol và lý do rõ. Không sửa thêm
nhãn chữ, chạy training hoặc mở lại Top-K để thay phần việc này. Giữ kết quả cũ.

## Cơ sở phương pháp

- Khảo sát theo chín lớp năng lực, điểm tương đồng và giới hạn chuyển giao nằm ở mục **Bài toán đầu ra và quyết định kiến trúc**. Không có framework duy nhất được chốt làm nền. Các nguồn dưới bổ sung cho các lớp riêng, không phải danh sách framework phải thử hết.
- [FAO56 về bốc thoát hơi](https://www.fao.org/4/X0490E/x0490e04.htm): nhiệt độ, độ ẩm, gió, bức xạ cùng đặc điểm cây và điều kiện quản lý ảnh hưởng trao đổi nước. Cơ sở để thiết kế lớp Weather đa biến; không cung cấp sẵn ngưỡng/liều cho năm cây của dự án.
- [IRCoT tại ACL 2023](https://aclanthology.org/2023.acl-long.557/): truy xuất nhiều bước phụ thuộc thông tin đã tìm được. Vận dụng nguyên tắc vào lập danh sách bằng chứng, chưa có kết quả chứng minh ưu thế cho hệ nông nghiệp này.
- [Adaptive Retrieval tại ACL 2025](https://aclanthology.org/2025.acl-long.319/): cần đo chất lượng cùng hiệu quả tính toán; pipeline phức tạp không mặc nhiên hơn phương pháp đơn giản. Cơ sở cho ngân sách hữu hạn và điều kiện giữ baseline.
- [ECMWF về dự báo trung hạn](https://www.ecmwf.int/en/forecasts/documentation-and-support/medium-range-forecasts): dự báo tổ hợp mô tả các khả năng tới 15 ngày và độ bất định. Không coi xác suất TCN hiện có là xác suất ENS hoặc đã được hiệu chuẩn vận hành.

Các ngưỡng canh tác cụ thể phải lấy từ nguồn phù hợp với cây/công việc và điều kiện áp dụng. Kiến trúc trên là tổng hợp thiết kế cho dự án, không phải một thuật toán nguyên mẫu đã đạt “tốt nhất” theo các bài báo này.

# Nhật ký lý do phát triển và bằng chứng để viết báo cáo

## 13/12 — Bước 6: hoàn tất năm nhóm giám sát vận hành

**Nhu cầu/lỗi hiển thị:** CPU/RAM trước chỉ là tiến trình API, chưa có máy Windows/Docker, heartbeat/hàng đợi hoặc bộ đếm Gemini chi tiết. Người dùng yêu cầu làm hết phần giám sát còn lại. **Phạm vi/chọn sửa:** agent host read-only localhost, psutil và Docker CLI đúng project; worker pulse không đổi vòng tác vụ; attempt Gemini ở finally giữ retry/cancel; SQL queue read-only; Prometheus/Grafana/alert và tám tab UI dùng chung thiết kế admin. Không thay Weather model, retrieval, kế hoạch công việc, prompt hoặc model release. Lỗi một nhóm truy vấn giữ nhóm còn đọc được; alerts query lỗi không được coi không có cảnh báo.

**Đo/adoption:** GO_OBSERVABILITY_LOCAL, đã triển khai.38/38 backend/collector/runtime,238/238 hồi quy dựng lời đáp,33/33 frontend và typecheck/production build;68/68 browser desktop/tablet/mobile320–1440/reduced-motion, mất nguồn/stale/query lỗi/queue fixture. Ba scrape target UP,17 panel Grafana,27 rule hợp lệ và ba nhóm fixture Promtool đạt; agent logon task Running. Snapshot18 container,2 heartbeat Surface mới, ba worker cũ dừng được giữ. Không chạy train/promote/chat hoặc bật worker cũ để tạo số liệu. Hồ sơ lỗi thử/ảnh/sourcehash/image trong [RESULTS](../../reports/development/20261213_observability_full01/RESULTS.md).

**Kiểm hệ thống/giới hạn:** shared scorecard PostgreSQL read-only đạt cùng cohort đối chứng,100 RAG+450 Decision, giữ16 source_text_present chưa đạt trùng nguyên danh sách đối chứng.47 chỉ số không đổi,28 không có; năm chênh lệch đều latency, gồm hai tăng; không suy hiệu quả hay độ đúng từ tải máy khác nhau.50 văn bản canonical/provenance không đổi. Không chấm lại nhãn nông học cho tưới/tiêu/phân/phun/gieo-cấy/thu/bố trí công việc. Lỗi driver host được lưu và chạy lại trong image backend; browser sửa giả định một backend và chờ render khi đổi cửa sổ, không sửa production để ép ca kiểm đạt. Không còn phụ thuộc bắt buộc cho phạm vi giám sát này; SystemEvaluationFailed, bản AI cũ và ổ C gần đầy vẫn được báo đúng để xử lý riêng.


## 13/12 — Bước 6: trang sự cố ưu tiên tài khoản và lượt cần kiểm tra

**Lỗi người dùng thấy:** link giới thiệu/đăng nhập/khu vườn chiếm hàng đầu, chọn tài khoản nằm trong tiêu đề phụ; ô HTTP toàn hệ thống và trace theo tài khoản nằm cùng hàng, khó nhận phạm vi. **Chọn sửa:** chọn/tìm tài khoản tại chỗ bằng API read-only đã có, giữ deep-link; hai ô hỏi đáp24h và bộ lọc các trace đã tải ở cột chính, HTTP toàn hệ thống1h/công cụ ở cột phụ. Lượt lỗi lên trước, nút mở log có traceID, lỗi đầy đủ/mã mở thêm; thu gọn ba link công khai. Không tạo ticket/trạng thái giải quyết mới vì backend chưa có chức năng đó.

**Kiểm/căn cứ:** frontend-only, API và types/Model giữ hash trước-sau; không dùng UI fixture thành nhãn chuyên gia. Docker đầu vòng tắt nên baseline fetch failed0check, đã khởi động lại để kiểm thực. Attempt đầu18/19 có selector kiểm khu vườn lấy nhầm link ở thanh điều hướng; sửa recipe về cột công cụ. Build,33 hồi quy frontend và3 test quyền/phạm vi customer-experience đạt. Kết quả cuối, ảnh, không-improvement về chiều cao và adoption được ghi trong `reports/development/20261213_incident_workbench01/RESULTS.md`. Không chấm mới các nhóm công việc nông nghiệp; serving Weather/RAG/Decision giữ nguyên.


**Chốt UI sự cố:** GO_UI đã triển khai local;34/34 kiểm browser,3/3 backend customer-experience,33/33 hồi quy frontend và typecheck/production build đạt.5 nguồn hợp đồng/Model/giám sát giữ checksum; không có mutation, train hay lời đáp mới. Desktop live rỗng cao hơn25px, mobile390 thấp hơn68px; chỉ dùng để mô tả bố cục. Không còn phụ thuộc UI bắt buộc trong yêu cầu trang này.

## 13/12 — Bước 6: đưa telemetry có phạm vi lên trang Giám sát

**Lỗi/quan sát:** ảnh người dùng chỉ thấy ô số và danh sách dịch vụ; biểu đồ nằm trong tab khác. Counter HTTP cũ cộng cả admin polling, health/readiness và scrape, p95 có bucket hữu hạn cao nhất10 giây. Linux process CPU/RSS đã tồn tại nhưng không hiển thị. Loki/Promtail/Grafana dừng (exit255 lịch sử), nên trang không đọc log. Forecast DB gần nhất khác snapshot Surface AI đang dùng; không thể nói một trạng thái cho cả hai. Surface có bản cũ từ05/12, IFS gần đây giữ bản còn phủ tương lai, ERA5 work_state WAITING dù status PASS.

**Chọn thay đổi:** lọc `/api/*` trừ admin làm request ứng dụng; giữ tổng backend và đường riêng cho giám sát. Đếm đang xử lý theo scope cố định, trả gauge về mức cũ khi lỗi. CPU tính số lõi và RAM RSS MiB của API, không gán thành CPU/RAM toàn máy hay worker. Histogram tới300 giây, p95 vẫn là ước lượng. Probe/query HTTP song song có giới hạn, DB session không sang thread; polling mặc định30 giây và pause khi ẩn/tab log đóng. Chuỗi thiếu mẫu giữ null và ngắt đường, không vẽ số0. Trạng thái Surface đọc whitelist, không trả signed URL/provider payload; WAITING và forecast OLDER_FORECAST được giữ riêng. Giao diện mở trực tiếp đồ thị, có bảng endpoint/luồng/cảnh báo tiếng Việt, trace vẫn mở log. Khởi động dịch vụ log/công cụ có sẵn và đặt restart policy bằng overlay riêng.

**Kiểm/giới hạn:** nguồn baseline, JSON và exposition được giữ ở `reports/development/20261213_monitoring_workbench01`. Tests cũ kỳ vọng4 chart được cập nhật thành6 vì có CPU/RAM, bổ sung phạm vi/NaN/NULL/sanitization/exception gauge. Bản đồ nguồn/Weather/RAG/Decision và trọng số không đổi; không phát sinh nhãn đúng nông học cho tưới/tiêu/phân/phun/gieo-cấy/thu/che. API restart tạo counter reset, Prometheus rate/increase xử lý reset; chưa có mẫu quan sát không biến thành0. Nghiệm thu browser khởi chạy sớm một lượt trước backend healthy nên fetch failed, không có UI check; giữ attempt và chạy lại sau readiness. Kết quả cuối, regression, ảnh và adoption ở RESULTS của vòng này; không tuyên bố performance benchmark hoặc forecast skill từ telemetry.


**Chốt giám sát:** GO_TELEMETRY_UI đã triển khai local; 15/15 backend,33/33 hồi quy frontend và production build đạt. Sau kiểm hồi quy121/122 phát hiện tràn log tablet, sửa vùng nhãn hỗ trợ đọc màn hình trong bảng; bản cuối đạt32/32 kiểm giám sát trên desktop/tablet/mobile, mất metric và trace. CPU/RAM chỉ là tiến trình API. Chưa có mẫu request thực thì không tạo độ trễ giả. Chi tiết attempt, ảnh và image ở [RESULTS](../../reports/development/20261213_monitoring_workbench01/RESULTS.md). Vòng UI/telemetry này hoàn tất; trạng thái Weather cũ/chờ nguồn vẫn hiển thị đúng và là vấn đề vận hành riêng.

## 13/12 — Bước 6: các trang Vận hành dùng chung cách tổ chức với MLOps

**Nhu cầu:** Model/MLOps đã được người dùng chấp nhận. Năm trang còn lại trong Vận hành vẫn khó quản lý: mã dự báo dài được trình bày như chỉ số lớn; lịch sử/bảng tràn nhiều hàng; trạng thái tri thức dùng enum; hai nhóm duyệt nối liên tục; phần kết quả hỏi đáp ở dưới form dài. Đây là phần UI/UX quản trị, không phải mở lại nghiên cứu hoặc thuật toán.

**Chọn thay đổi:** Tác vụ tìm/lọc/phân trang trên danh sách đã tải, bảng desktop/thẻ mobile. Weather hiển thị thời điểm/nguồn và số liệu có thật; mã/lỗi mở thêm, lịch sử sáu lượt một trang. Kho RAG dùng ô đếm trạng thái dịch sang tiếng Việt và tách kiểm tra/đồng bộ đang khóa. Tri thức cây tách tuyển chọn và bản ghi nông học; lọc từ khóa/cây/quyết định, giữ component bản nháp mounted; batch form nằm cạnh danh sách và có liên kết đi tới quyết định. Kiểm thử đặt bối cảnh/kết quả cạnh đầu vào, giữ nhãn chế độ cho kết quả cũ khi đổi chế độ và một cảnh báo nghiên cứu bằng tiếng Việt. Shared tone/notice/grid dùng palette MLOps đã duyệt, không tạo hệ màu khác.

**Đo/giới hạn:** baseline 21/21 trên cùng 10 route; ứng viên 102/102. Đọc ảnh thấy lịch sử Weather vẫn dài, nên bổ sung phân trang và kiểm riêng, không nhận bản 102 là chốt cuối. 33 hồi quy frontend và typecheck/build đã chạy; phép đo cuối, ảnh và image giữ ở `reports/development/20261212_operations_workbench01/RESULTS.md`. Ready/result/train và gửi câu hỏi chỉ dùng fixture trình duyệt; mọi POST không được giả lập đều bị chặn trong recipe. Không duyệt, nhập, chạy train hoặc chat LLM thật để kiểm UI. Các nhóm tưới/tiêu/phân/phun/gieo-cấy/thu/che không có nhãn/điểm nông học mới; luồng trả lời giữ nguyên. Bộ lọc không mở thêm dữ liệu ngoài API đang trả về, nhãn xuất bản không là kiểm định nông học.

**Chốt adoption:** 106/106 browser đạt cho bản thêm phân trang và cảnh báo gọn; tiếp đó kiểm thêm 20 phép trên panel đã tải xong do một ảnh 320 trước còn skeleton. Chú thích trên nền xanh có tương phản 4,06:1 được tăng đậm bằng một quy tắc CSS; image bàn giao đạt thêm 29 kiểm bố cục/tương phản, 54 mẫu chữ thấp nhất 5,81:1. Weather mặc định desktop cao1811→1276px; Kho RAG, hồ sơ cây và form kiểm thử cao hơn vì thêm phân vùng/thông tin, không tuyên bố tất cả ngắn hơn. API/type/worker/policy và component MLOps giữ checksum; backend image không đổi. GO_UI đã triển khai, vòng năm trang Vận hành hoàn tất; không có phụ thuộc UI bắt buộc hoặc nhãn hữu ích độc lập mới. Bằng chứng nguồn, ảnh, dữ liệu, hash và giới hạn trong report của vòng này.

## 12/12 — Bước 6: màu trạng thái và cảnh báo trên giao diện vận hành

**Lỗi người dùng thấy:** ảnh `/admin/model` của vòng bố cục mới còn nhiều nền trắng, các khối thiếu sắc độ khác nhau, trạng thái cần chú ý chưa nổi. GO bố cục của vòng trước không xác nhận người dùng đã hài lòng về màu sắc; vòng này sửa đúng lớp UI/UX quản trị.

**Quan sát/chọn thay đổi:** 18.431 mốc dữ liệu và 13 ngày mới là thông tin, không tự là trạng thái tốt/xấu. 0 mẫu đủ nhãn cần chú ý; worker đang kết nối được xác nhận từ API. Vì vậy dùng xanh lam cho thông tin/thiết lập, xanh lá cho kết nối/lựa chọn, vàng cho thiếu mẫu/cảnh báo và đỏ cho lỗi. Giữ chữ/biểu tượng; các cổng chưa đo không tô xanh. Cảnh báo thiếu dữ liệu chuyển lên trước biểu mẫu, không tăng số câu hoặc thay điều kiện train. Shared style thêm nền header/form/tab; metric/lỗi dùng tone sẵn có. Không có business logic hoặc model thay đổi.

**Đo và sửa tiếp:** baseline có 21 kiểm trên 10 route/desktop/mobile. Bản màu đầu đạt 69 kiểm nhưng đọc ảnh thấy ô mẫu thứ cấp vẫn trắng: phép so nhãn tiếng Việt bị lỗi encoding trong script chỉnh nguồn. Lỗi encoding so nhãn cổng được typecheck bắt trước deploy; nhãn ô thứ cấp được sửa sau đọc ảnh, thêm kiểm riêng. Npm PowerShell shim bị policy cục bộ chặn, dùng `npm.cmd`; không phải lỗi sản phẩm. Giữ attempt riêng, không ghi đè kết quả cũ. Bản cuối đạt **70/70 browser, 33/33 hồi quy frontend, typecheck/build**; 18 cặp màu chữ/nền đo được thấp nhất 5,51:1. Không tràn ngang trong cohort; nguồn API/type/worker/policy và backend image giữ nguyên. GO_UI đã triển khai local, vòng màu hoàn tất; ảnh, image, manifest và giới hạn tại `reports/development/20261212_admin_status_color01/RESULTS.md`. Không có chấm hữu ích độc lập; đây là UI-only, không thêm nhãn hay điểm đúng nông học cho bất kỳ nhóm công việc nào; advice serving giữ nguyên.

## 12/12 — Bước 6: bố cục quản trị bớt chữ và có khu vực tương tác riêng

**Lỗi người dùng thấy:** ảnh `/admin/model` sau vòng MLOps vẫn có form dài, danh sách điều kiện5 dòng, cảnh báo nhiều đoạn và phần giải thích ngang cấp. Card bao lớn chưa đủ tạo phân cấp; người dùng phản hồi các trang vận hành khó nhìn/khó tương tác. Kết luận GO vòng trước chỉ chứng minh workflow ứng viên, không chứng minh bố cục đã phù hợp; đánh giá bố cục đó được thay bằng vòng này.

**Thay đổi đúng tầng:** UI-only; giữ màu/chữ/thành phần hiện có, làm tiêu đề gọn, viền panel rõ, ô số liệu, thanh tab theo việc và form chia nhóm. Giữ panel mounted để giá trị không mất khi chuyển tab. Model tách chuẩn bị/kết quả/áp dụng; Weather tách dữ liệu và nhập; tri thức tách hồ sơ/duyệt/cấu hình; giám sát tách dịch vụ/log/chart/dữ liệu; tác vụ lọc trạng thái đã tải; thẻ người dùng điện thoại thu gọn, kiểm thử tư vấn chia bối cảnh. Đưa chi tiết và giới hạn vào phần mở thêm, giữ cảnh báo cần thiết cạnh nút. Không đổi API, quyền, threshold, lịch, nguồn hoặc model.

**Đã kiểm/khó khăn:** có baseline10 route×2 viewport từ Docker và source cũ. Công cụ QA ban đầu chờ cả loading phụ nên timeout, rồi trả DOM thô gây lỗi serialize; hai lỗi công cụ đã sửa, lưu từng attempt. Phép đếm chữ cũng được sửa escape regex và chờ API ổn định, chỉ dùng bộ `before_verified` để so bố cục. Ảnh ứng viên đầu cho thấy header điện thoại bị cao do flex-basis áp theo chiều dọc; đã sửa riêng và kiểm lại. Không dùng số tests hoặc bớt chữ để tuyên bố advice/model tốt hơn.

**Evaluator và adoption:** browser tự động + Codex tác giả đọc ảnh, dùng cùng route/viewport; dữ liệu UI live và clock tiến tự nhiên, không phải benchmark latency/cùng request count. Inventory MLOps13 ngày/52mốc giữ; ready/result dùng fixture trong browser, không ghi kho hoặc enqueue job thật. Đã đạt65 kiểm browser trên10 route, typecheck/build và33 hồi quy frontend; bản UI đã áp dụng, backend/client API/type/worker/policy giữ SHA. Model1440 phần hiện601→238 chữ,1968→1242px; Tác vụ và kiểm thử dài hơn khi có phân nhóm, được giữ trong báo cáo. Kết quả, số đo/hồi quy, ảnh và image trong `reports/development/20261212_admin_workspace_layout01/RESULTS.md`. GO UI; hoàn tất kiểm ảnh/thao tác và bàn giao, không còn phụ thuộc UI bắt buộc. Không có nhãn/đo hữu ích mới cho tưới/tiêu/phân/phun/gieo-cấy/thu/che; serving các lớp này giữ nguyên, không mở vòng nguồn/train để đánh giá UI.

## 12/12 — Bước 6: quản trị MLOps chọn dữ liệu, khóa tập đo và xem điều kiện áp dụng

**Nhu cầu/lỗi thấy được:** màn hình MLOps cũ thiên về MLflow/registry, nút train chỉ dùng toàn kho, không chọn ngày hoặc giải thích được số mẫu và khi nào thay model. Người vận hành cần quy trình xem dữ liệu → chọn ngày → xác nhận → xem kết quả và điều kiện áp dụng. Đây là hệ con MLOps/Weather admin, không đổi trả lời tư vấn.

**Đã xác minh:** lịch sử18.379 mốc, mới13 ngày từ22/11–04/12/2026 =52 mốc, tổng18.431 mốc duy nhất, không trùng giữa hai kho;0 mẫu đủ L8/H60. Nguồn quảng bá tới06/12 chưa đồng nghĩa máy tải xong ngày đó. Một mẫu cần8 mốc lịch sử +60 tương lai; quy tắc60/20/20 rồi purge360h hiện tại chỉ có đủ ba tập từ92 ngày liên tục. Cỡ mẫu tối thiểu kỹ thuật này không chứng minh đủ power nghiên cứu. Worker dùng một seed TCN gốc và không có khả năng đổi cả tổ hợp serving; registry ledger cũ không chứng minh đã swap model.

**Chọn sửa/rationale:** mở rộng cùng module `surface_training.py`, không thêm tuyến train song song. Preview theo ngày; ID băm gồm dates/roles/biên nhận/model/config/code (đường dẫn tương đối để Docker và host cùng ID). Submit đối chiếu ID, khóa đầy đủ đầu vào kể cả legacycaller, worker kiểm QC và drift trước/trong chụp rồi sau tối ưu. Validation chọn epoch, baseline/candidate chấm cùng test. Ngày mới ở ngoài khoảng chọn không tự đổi cohort; bản chính thức thay bản sơ bộ trong khoảng chọn làm ID đổi và phải xác nhận lại. UI phân biệt ngày/mốc/giá trị/mẫu, thông báo thiếu cụ thể; trạng thái lỗi và timeout có lời dễ hiểu. Thông tin kỹ thuật thu gọn, giữ mẫu giao diện và motion hiện có; giảm chuyển động tắt dịch nút trong phần mới.

**Evaluator/baseline/phạm vi:** kiểm phần mềm `test_surface_training`, `test_admin_storage_mlops`, `test_admin_api_auth`; cùng fixture tối ưu nhỏ, không chấm forecast từ fixture. Kiểm live API, Chrome desktop/tablet/mobile/reduced-motion, đổi ngày, chặn submit khi thiếu nhãn, rồi mô phỏng đủ dữ liệu/kết quả bằng interception chỉ trong browser test; không ghi fixture vào kho/hàng đợi thật. Reviewer UI là Codex tác giả; chưa có nghiên cứu usability độc lập. Hướng đo MAE/RMSE thấp, Bias gần0; gate phần mềm aggregateMAE thấp hơn + từng biếnMAE/RMSE không tăng, không nhận đó là cải thiện có ý nghĩa thống kê. Đổi khoảng ngày không là phép so trước/sau cùng test. Không có đánh giá lời đáp mới cho tưới/tiêu/phân/phun/gieo-cấy/thu/che trong vòng này; không thay kho/index/Decision.

**Bằng chứng và vấp thực:** gói `reports/development/20261212_mlops_operator_flow01/` giữ inventory, source/image trước, JUnit, ảnh và kiểm trình duyệt. Hai lượt phát triển đầu có lỗi fixture gốc đường dẫn, thiếu cohort trong kết quả trả về và mãHTTP sai kiểu; đã sửa và chạy lại phạm vi ảnh hưởng, ghi chi tiết trong RESULTS. Worker khởi động ngay sau stop bị giữ khóa cũ, không suy có heartbeat từ trạng tháiTaskRunning; khởi động lại sau khi tiến trình cũ đã thoát, kiểm heartbeat mới. Số kiểm cuối và trạng thái Docker ghi ở RESULTS; không đổi số đo khoa học cũ hoặc tạo training thật để làm đẹp UI.

**Adoption/phụ thuộc:**27 ca backend,26 kiểm browser và33 hồi quy frontend đạt; build/typecheck đạt, bản Docker local đã áp dụng và worker online. Host/Docker cùng ID, không có job thật; nhận UI/luồng ứng viên, giữ trọng số phục vụ. Nút áp dụng khóa rõ lý do: còn thiếu triển khai/đánh giá so cả tổ hợp, IFS mới/mưa/hiệu chuẩn và gói phát hành/chạy thử/rollback/phê duyệt. Khi đủ dữ liệu mới có thể chạy ứng viên; không tự biến điểm tốt hơn một seed thành quyền thay model. Đây là phạm vi còn lại được công bố, không kết luận toàn MLOps hoặc toàn Bước6 đã hoàn tất.

## 12/12 — Bước 6: sửa hình kiến trúc nhỏ, gộp vai trò và cắt khung trong Word

Hệ con tài liệu. Người dùng thấy Hình 4.1 thiếu chi tiết và chưa đẹp. Đã truy đúng ảnh nhúng trong bản IUH mới ở Downloads, SHA `3809897b3157e624e4f6cd428284a0c804542f4856b0d03f33d62fe0a86ed1c3`; bản này có sửa bìa/mẫu sau bản khoa học trước nên được dùng làm nền. Ảnh thực gộp PostgreSQL/Qdrant, Gemini/kiểm/lưu, có luồng Weather chung và khung giao diện bị cắt; vấn đề nằm trong ảnh nguồn, không chỉ Word co ảnh.

Chọn vẽ lại dạng vectơ và PNG400DPI theo trang A4, chia ba phần: Weather học/tạo dự báo; chuẩn hóa/tham chiếu/RAG; Context Builder và ba tầng Decision. Phân biệt dự báo TCN với dữ liệu giờ của tuyến tư vấn hiện tại; tách câu có căn cứ, Gemini sắp mã, máy chủ kiểm và dựng/dự phòng. Đổi vị trí hình ngay dưới đề mục để chữ đọc được, ba đoạn giải thích theo sau. Không thêm ngưỡng, trọng số nông học hay kết quả mới. Lượt dựng loại ký hiệu song song thiếu glyph Arial, thay bằng dấu cộng để hình không có ô vuông; locator chú thích được ràng buộc với ảnh trước nó để tránh sửa danh mục hình.

Kiểm cặp baseline150→151 trang: 63/63 bảng giữ nội dung; phần văn bản ngoài ba đoạn và 34/35 asset ảnh giữ nguyên, 5 section và 37 đối tượng ảnh giữ nguyên. Trước Word refresh chỉ hai part thay: document và ảnh kiến trúc. Word cập nhật mục lục trên bản sao, PDFium dựng 151 trang; xem contact sheet và riêng trang48–49, không cắt/chồng hình/chú thích. [RESULTS](../../reports/development/20261212_report_architecture_finish01/RESULTS.md) cùng module, asset và manifest ghi chi tiết. Reviewer Codex tác giả kiểm nội dung/bố cục; không chấm cohort mới hoặc nhận tăng độ đúng nông học. Không đổi model/RAG/Decision/chat hoặc dữ liệu. GO thay hình báo cáo; vòng này hoàn tất, không còn việc trước bàn giao.

## 12/12 — Bước 6: sửa mũi tên và vai trò trong sơ đồ slide

Hệ con tài liệu: ảnh người dùng có thể khiến người xem hiểu kho TCN đi vào tư vấn giờ, RAG bỏ qua Context Builder và Gemini tự kiểm lời đáp. Đối chiếu bằng chứng vòng báo cáo khoa học: tuyến giờ riêng; bằng chứng và bản ghi cần ghép ngữ cảnh; câu có căn cứ được tạo trước, Gemini chỉ sắp mã, máy chủ kiểm/dựng văn bản. Đã tạo PNG sửa theo bố cục gốc bằng built-in image_gen. Bản dựng đầu xuất hiện hai đường nối sai ở RAG; lượt sửa hai xóa Qdrant→chọn bằng chứng và tài liệu→truy xuất trực tuyến. Đã đọc ảnh cuối, giữ đúng ba tầng và nguồn câu hỏi vào BM25/E5. [RESULTS/ảnh/prompt](../../reports/development/20261212_architecture_slide_correction01/RESULTS.md). Không sửa deck/Word hoặc serving; không chấm câu hỏi mới hay nhận cải thiện forecast/advice. Reviewer Codex tác giả; GO ảnh tài liệu, không còn phụ thuộc trước bàn giao.

## 12/12 — Bước 6: cân bằng và kiểm chứng báo cáo bằng dữ liệu thực

**Lỗi và hệ con:** tài liệu học thuật. Báo cáo trước lặp nhiều kết quả Weather, trong khi chưa làm rõ đơn vị kho tri thức, độ phủ và phép suy luận thực. Việc mô tả kiến trúc bằng sơ đồ chưa đủ chứng minh nguồn đã vào Gemini hoặc tri thức cải thiện quyết định. Cần phân biệt những câu hỏi này bằng mã, dữ liệu và thí nghiệm đã có, không bổ sung nhãn giả.

**Dữ kiện đã kiểm:** kho chuẩn hóa 63 nguồn khác PostgreSQL 47 nguồn; bảng truy xuất có 1.717 dòng sinh trưởng/299 chăm sóc, catalog phục vụ có 401 đoạn công việc và 8 liên kết giai đoạn–môi trường, chỉ 3 liên kết có phạm vi riêng theo giai đoạn. Tuổi được tính theo ngày và gốc tuổi; tham chiếu chung không tự trở thành khoảng tối ưu theo tuổi. E5 768 masked mean/L2, cosine, BM25, RRF60, BGE và Top-K 10/12 được đối chiếu mã. Hai ca `07_v36_new_transplant` và `05_v36_new_foliar` đi qua nguồn RAG tới gói Gemini; context khớp cache thực 2/2. Gemini chỉ sắp mã câu, không sinh nội dung nông học mới. Phân vị TCN/xác suất sau xử lý chưa đi vào tuyến lời đáp công việc hiện tại; nhánh lập lịch cũ có heuristic riêng.

**Thay đổi và lý do:** cân bằng Chương 4–5–7; bổ sung độ phủ theo 5 cây, công thức và phương pháp thực, hai ca hoàn chỉnh, phụ lục chỉ dẫn/gói ngữ cảnh; phân tích lại đầu ra cũ thay vì tạo thực nghiệm mới. Bộ 76 bản ghi có 70 hợp lệ: 8 khác văn bản so thứ tự cố định, 62 giống, 6 dự phòng; giữ đủ câu 76/76. Không có chấm mù nên không nhận lợi ích chất lượng của Gemini. Bộ 150 tình huống vẫn giữ 150/150 nhãn như nhánh chỉ thời tiết; TCN50 giữ 50/50 nhãn, đổi 47/50 văn bản, 45/50 có giải thích và không chọn hành động chăm sóc. Sự không đổi nhãn chưa chứng minh đúng hoặc sai nông học. Các phạm vi cũ không bị đổi thành tuyến giờ hiện tại.

**Kiểm cặp và adoption:** baseline bản 133 trang SHA `636d6b2d1ae129fc09bb9c303578616a745c2329d80ceaacd6feb7688bd06206`; cohort/câu hỏi/clock/snapshot và nhãn giữ nguyên. 630 ô Weather được đối chiếu: 504 phụ lục +18 bảng chính giữ nguyên, 108 ô lặp kiểm khớp rồi bỏ; số đo khác giữ nguyên. Báo cáo cuối 143 trang, 8 chương, 64 bảng, 37 ảnh, không thiếu tham chiếu hình/bảng; tóm tắt 2 trang. Đã xuất Word/PDF và rà ảnh trang, sửa lỗi đơn vị dư và giãn dấu giờ trước chốt. Bằng chứng ở [RESULTS](../../reports/development/20261212_thesis_scientific_balance01/RESULTS.md), các audit JSON/CSV và manifest cùng thư mục.

**Phạm vi kết luận:** reviewer Codex tác giả kiểm tính nhất quán và trình bày, không phải chuyên gia độc lập. Không train, crawl, gọi provider, đổi runtime hoặc chạy lại shared scorecard cho sửa tài liệu. Các nhóm tưới/tiêu nước, phân, phun, gieo/cấy, thu và lập lịch giữ phạm vi đánh giá cũ; vòng này chỉ minh họa sâu hai ca cấy/phun lá, không đo hữu ích mới cho toàn nhóm. GO bàn giao báo cáo, không promote model/chat hoặc nhận toàn Bước 6 đạt chất lượng ngoài ruộng. Các hạn chế nghiên cứu đã công bố; không còn việc tài liệu bắt buộc trước bàn giao.

## 12/12 — Bước 6: làm rõ liên kết thời tiết–tri thức và system prompt

Hệ con: tài liệu học thuật. Bản trước chưa làm nổi bật chuỗi dữ kiện → mốc tuổi/giai đoạn → khoảng môi trường → điều kiện công việc, còn mô tả Gemini quá chung. Đã đối chiếu mã đang phục vụ: câu có căn cứ được tạo trước; Gemini chỉ sắp mã câu, bộ kiểm giữ đủ mã và máy chủ áp thứ tự nhóm. Viết rõ chỉ dẫn được ghép trong yêu cầu có cấu trúc, đầu vào nguồn RAG đã chọn, dạng phản hồi và dự phòng; không mô tả mô hình tự tạo ngưỡng hoặc lập luận nông học tự do.

Bổ sung sơ đồ 4.3, hai bảng quan hệ/ví dụ, tóm tắt và thảo luận. Ví dụ `saved66-02` dùng cùng dữ liệu đã khóa (ngò 16 DAS, 24,6–30,7°C, tham chiếu 10–30°C, lịch thúc hai 17–20 DAS), không tạo một ca đo mới. Báo cáo dùng tên gọi dự báo thời tiết theo giờ theo yêu cầu; không đổi dữ liệu giờ thành đầu ra TCN hoặc ERA5. Giữ kết quả ablation 150/150 hành động giống Weather-only và giới hạn nhãn AI, không suy hiệu quả nông dân đã kiểm thực địa.

Evaluator của lần sửa là so toàn bộ bảng Word và kiểm mô tả với mã hiện hành; không thay câu hỏi/clock/snapshot/baseline thực nghiệm. Có 60/62 bảng gốc giữ nguyên, hai bảng mô tả sửa tên/vai trò nguồn; thêm hai bảng giải thích, giữ mọi số Weather/RAG/lời đáp. Bản cuối 133 trang, danh mục đã cập nhật, QA sơ đồ/bảng/prompt đạt phạm vi tài liệu. Không train, gọi model hoặc đổi serving; không mở phép đánh giá khoa học mới. Không có hồi quy số đo qua phép so bảng, chưa có đánh giá hữu ích mới cho bất kỳ nhóm công việc nào.

Bằng chứng và adoption: [RESULTS](../../reports/development/20261212_weather_knowledge_contribution01/RESULTS.md), content checks và manifest trong cùng gói; reviewer Codex tác giả. Bản Word mới thay bản học thuật trước về phần giải thích, các báo cáo cũ giữ bất biến. Vòng tài liệu đã đóng, không còn phụ thuộc kỹ thuật trước bàn giao; nghiên cứu ngoài thực địa thuộc hướng tiếp theo đã nêu trong báo cáo.

## 12/12 — Bước 6: sửa lỗi đưa hướng dẫn repo vào báo cáo

**Hệ con và lỗi người đọc thấy:** tài liệu học thuật, không phải Weather/RAG/Decision runtime. Bản đã giao có bảng A.1 liệt kê thư mục train, tên script, lệnh Python; bảng D.1 là danh mục tệp kỹ thuật. Người đọc luận văn không có repo nên các phần này không giúp hiểu phương pháp. Việc kiểm số và bố cục ở vòng trước không phát hiện được lỗi về đối tượng độc giả; kết luận GO về trình bày của vòng trước được thay bằng vòng sửa này.

**Đã xác minh:** các đường dẫn và lệnh thực sự xuất hiện trong Word, không chỉ trong ảnh người dùng; còn có hai trích dẫn H20/H21 và đoạn tái lập/hướng phát triển mang giọng hướng dẫn code. Không có bằng chứng cần đổi số đo hay chạy lại mô hình. Đầu vào là bản 130 trang SHA `c1f7bb390d0823ce346e303d4e98ebb07468de04060dbec56b2ccc4dabbf59f6`, không sửa bản gốc Downloads hoặc báo cáo đầu vào cũ.

**Chọn thay đổi:** xóa hướng dẫn repo khỏi diễn giải; viết lại phụ lục A theo đơn vị mẫu, phân hoạch, phương pháp đối chứng và độ đo; phụ lục D theo bằng chứng và phạm vi kết luận của Weather, truy xuất RAG, lời đáp và toàn luồng. Tham chiếu nội bộ dùng tên hồ sơ và ngày, không dùng đường dẫn. Giữ mô tả định dạng dữ liệu GRIB, số lượng nguồn và phép kiểm toàn vẹn vì đây là phương pháp nghiên cứu, không là hướng dẫn chạy repo.

**Kiểm cặp và adoption:** 60/60 bảng ngoài A/D giữ nguyên toàn bộ ô; 36 đối tượng ảnh trong DOCX giữ byte gốc; phép quét nội dung không còn đường dẫn nội bộ, đuôi script/tệp dữ liệu, lệnh chạy và Git. Hai bảng mô tả được thay có chủ đích, không nhận là thay đổi độ chính xác hệ thống. Cùng cohort, số đo, câu hỏi và nhãn AI trước đó được giữ; không train, gọi provider hoặc chạy shared evaluator cho một sửa tài liệu. Recipe, before/after, SHA và kết quả QA tại `reports/development/20261212_academic_report_cleanup01/`. Còn phụ thuộc cập nhật mục lục, xuất và kiểm trang trước bàn giao; trạng thái cuối được ghi ở RESULTS, không tuyên bố pass khi chưa xem trang.

## 12/12 — Bước 6: sửa báo cáo Word theo hệ thống và thực nghiệm thực tế

**Hệ con:** báo cáo và evaluator chẩn đoán xác suất; không sửa answer generation, retrieval selection hay model phục vụ. Người dùng thấy báo cáo còn mô tả truy xuất SQL/BM25 như RAG chính, có nhãn phiên bản nội bộ và công thức thiếu bảng kết quả. Mục tiêu là bản Word có thể giải trình được: dữ liệu tạo thế nào → đo gì → trên mẫu nào → kết quả → nhận định và giới hạn.

**Đầu vào/kiểm chứng:** bản gốc Downloads SHA `c3ce85e1d88420027c864346c488ac0a295525d2e55fc5d0e90ff8e212b425f4`; hai manifest 11/12 đã kiểm 110 + 519 tệp. Weather 531 origin, 60 hạn, 18 grid, 7 biến, giao finite 17 nhánh; bảng chính sáu phương pháp, ERA5 là tham chiếu. RAG 300 câu kỹ thuật, 60 câu/pool578 nhãn AI, 76 context phát triển, 10 HTTP và 150 fixture×3 vẫn giữ mẫu gốc. Không dùng bảng mới khác mask để nhận cải tiến model. Luồng RAG và các nguồn giờ được kiểm bằng bằng chứng trước đó, không giả là đã chạy runtime mới trong vòng viết báo cáo.

**Thay đổi/rationale:** thay Chương 4, các phần RAG/đánh giá Chương 5, cập nhật Chương 6, viết lại Chương 7–8 và phụ lục; giữ khung tài liệu và công thức nền. Nêu rõ ba tầng và tất cả nhóm công việc; tách vector E5, reranker BGE, bảng chuẩn hỗ trợ phép tính và vai trò Gemini. Bỏ hai phương pháp ngoài phạm vi khỏi báo cáo mới, không gán dự báo cũ thành ERA5. Tạo hình 300 DPI bằng CSV đã khóa, học tuyến TCN bằng lịch sử train đã lưu; không dựng đường học mới. Thang nhãn truy xuất và tám tiêu chí lời đáp công bố trước bảng số, nêu reviewer là AI tác giả, không độc lập.

**Đo bổ sung:** `DIAGNOSTIC_PROTOCOL.json` khóa trước tính; 40 dòng AUC/AP/ECE, 400 bin reliability và 96 CI Brier/Pinball từ bank thực; 2.000 bootstrap, seed20261124, khối origin30/60 ngày, cùng cặp mẫu. Brier/N/positive, tổng bin/ECE đối chiếu40/40; bốn fixture AUC/AP đạt. Hạn6–24h mưa≥0,1: AUC0,819779/AP0,812727/ECE0,117523; chênh Brier−0,063047 với CI30 [−0,077789;−0,048856], CI60 [−0,078085;−0,049031]. Ngưỡng≥5 chênh+0,000230, CI chứa0; ≥10 N0. Giữ cả non-improvements, không chuyển AUC/Brier thành accuracy hoặc nhãn chuyên gia.

**Bằng chứng/kết luận:** `reports/development/20261212_thesis_revision01/` chứa builder, CSV, figure bindings, bản Word, kết quả QA và manifest cuối. Word gốc 162 trang; bản mới được xuất và đọc trang để sửa logo, danh mục, đánh số, ngắt bảng và nhãn. Canonical renderer thiếu LibreOffice; dùng Word COM mở bản sao riêng, xuất PDF và PDFium dựng PNG, không chỉnh bản gốc hay cửa sổ Word người dùng. Các lượt xuất lỗi/kẹt được xử lý riêng, không nhận là đã kiểm thành công. Trạng thái nghiệm thu và số trang cuối trong `RESULTS.md`. Không thay đổi serving; không chạy shared scorecard chỉ để viết lại tài liệu. Điểm còn yếu của dự báo, RAG, 16 lỗi hợp đồng cũ và các lời dài được giữ trong kết quả, không tuyên bố toàn Bước6 đạt chất lượng nông học. Dependency cuối vòng này là bàn giao DOCX/code/CSV/hình đã kiểm; đánh giá độc lập được ghi là hướng nghiên cứu, không mở vòng nguồn mới.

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

**Cụ thể ca và nguyên nhân:** lỗi lặp lịch bón ở saved66-02/26/34/58 và http10-03; tưới–phun ở saved66-12/66 và http10-10. Nguồn đang có đủ lịch đợt hai, lần bón trước/ngày thu, điều kiện nhãn và cơ chế nước tưới rửa thuốc; không phải thiếu dữ liệu để sửa cách viết. Gộp đúng chuỗi đã kiểm, union citation và lưu originals; không nâng lời khuyên có điều kiện thành quyền hành động. SDK retry semantics được kiểm tại máy, nhưng nguyên nhân provider timeout cũ chỉ là giả thuyết nếu quy toàn bộ cho retry; lượt mới còn timeout và5xx. Giữ 75/76 bất biến RAG và ca http10-08 đổi ID; control diễn đạt 76/76 đã khóa retrieval. Khi rà audit sâu có http10-07 đổi cờ stage_reference_method_from_planned_work từ false sang true trên request replay thô; stage/context/nguồn/số/lựa chọn không đổi. Lưu cả initial failure và audit bảo vệ các trường thật, không dùng phép so work_candidates=None như chứng cứ planner. Reviewer là chính Codex tác giả, cùng rubric V3 chấm lại hai phía; không độc lập, không held-out. Quyết định tiếp nhận trong phạm vi sửa và đóng băng điểm PARTIAL theo yêu cầu người dùng; không nhận whole-stage GO từ 917 test hoặc điểm AI. Hạn chế routing30 được phát hiện trong evaluator, chưa có30HTTP mới; không tự sửa thêm ngoài đợt chốt để thay mẫu số.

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

## 11/12 — Bước 6: xác minh toàn luồng RAG, đang sửa lỗi phát hiện qua HTTP

Người dùng yêu cầu nhất quyết dùng RAG thực sự. Đã khóa10 câu development mới đủ5cây/toàn nhóm việc tại `reports/development/20261211_full_rag_flow_verification01/`. Lượt đầu trênmainv36 dừng ởca tưới: E5/Qdrant/BM25/RRF/BGE vàGemini chạy thật, nhưng “15 ngày sau gieo” bị hiểu thành15ngày forecast và thêmviệc gieo. Không nhận1/10là10cađạt;9ca chưa gửi. Đồng thời kiểm mã thấy thứ tựBGE chưa được dùng đầy đủ khi chọnnguồn, một số thao tác bổ sung được lấy ngoài danh sách primary.

Đang sửa hệ con **hiểu câu hỏi và tiêu thụ nguồn RAG trong bộ chọn công việc**: `chat/context.py::without_crop_age` tách tuổi khỏi ý định/khoảng hỏi, dùng trong timeparser và `work_answer.py`. `reference_rag.py` thêm projection bất biến cho các source passage công việc đã kiểm, builder `build_operational_work_index` và `retrieve_operational_work`: E5→Qdrant/BM25→RRF→BGE trong nhóm nguồn cùng mức tương thích cây/tuổi/sự kiện. Thứ tựBGE được bộ chọn sử dụng trước ưu tiên nguồn/ngắn; nguồn gốc đầy đủ giữ lại, không tạo ngưỡng/liều. `chat/service.py` nối truy xuất nguồn công việc vào compile và cung cấp nguồn đó choGemini cùng câu đãkiểm; khi index được cấu hình mà truy xuất thất bại thì trả unavailable rõ ràng, không âm thầm phát lời catalog-only. `core/config.py` thêm `rag_work_evidence_index_path`; mainchưađổi, ứngviênv37 kiểmriêng.

Luồng mục tiêu: Weather + Farm Context → primary RAG → ứng viên tương thích → RAG nguồn công việc → chọn theoBGE → đối chiếu số/nguồn → Gemini diễn đạt → nguồn vàSQLtrace. Chỉ mục mới ở `.runtime/work_evidence/v1`; không thay/deletecanonicalindex/modelWeather. Builder chỉ ghi collectionmới cósnapshot; không nâng trạng thái tham khảo thànhphêduyệt hànhđộng.546test time/work/ref/canonicalđầu qua, còn phải kiểm chỉ mục vàHTTPtrên cùng10câu, so 66ca cũ, thực hiện fault/rank controls rồi mới áp dụng. README/log/plan sẽ cập nhật receiptthực sauchạy; không gọi hiện trạng là toànRAGđãđạt.

## 11/12 — Bước 6: đã áp dụng v36 cho lời đáp và nguồn

Nối tiếp v35, sửa hệ con trình bày lời đáp/API nguồn bằng dữ liệu có phiên bản, không sửa prompt hoặc ngưỡng. Luồng: Weather + Farm Context → primary BM25/E5/Qdrant/RRF/BGE → đối chiếu cây/nguồn → phương án → câu đã kiểm → Gemini sắp câu → trích đoạn chính xác và diễn giải tiếng Việt. Ba tầng Weather có nghĩa → tuổi/cây/độ lệch → lựa chọn công việc giữ nguyên.

Cây/trách nhiệm mới: `configs/work_source_presentations_v1.json` lưu14 identity quote+URL với trích đoạn/diễn giải,79 tương đương ngôn ngữ ghi chú,9 ghi chú chỉ dành cho bộ suy luận và15 quy tắc tránh lặp điều kiện đã có đủ trong thân. `backend/app/services/agronomy/work_answer.py` kiểm identity, chuỗi trích nguyên, lưu `source_reading`, `covered_scope`/`audit_scope`, giữ toàn bộ `sources` gốc; API có `original_quote`, `original_conditions`, `original_restrictions`, hash và liên kết. Điều kiện chưa rà giữ nguyên; điều kiện thực hành không bị phân loại thành audit. Hai khung giờ phun hiển thị chính là cặp đang so sánh, không xếp hạng lại hoặc bỏ các candidate gốc. `tests/test_operational_work_answer.py` kiểm hợp đồng trình bày này. Không thêm module nghiệp vụ hoặc thay frontend.

Đầu vào giữ nguyên56DEV và10HTTP đã lưu/Weather/clock/catalogv27; đầu ra `reports/development/20261211_farmer_source_reading01/candidate02/` và `review01/`.533 kiểm liên quan và16 kiểm phiếu tư vấn qua. Replay66/66 giữ lựa chọn, toàn bộ nguồn và phương án; chỉ cách hiển thị nguồn và một số danh sách giờ phun đổi. Codex cùng agent tự rà80mục trên10lời đầy đủ, không mù:70PASS/10PARTIAL→80PASS; không phải expert gold, held-out, accuracy hay forecast skill. Toàn10lời8098→7342từ, hai câu tiêu và che dài hơn do cần diễn giải; xem bảng từng ca, không lấy độ ngắn làm bằng chứng chất lượng. Chạy bằng `PYTHONPATH=backend;.` và `python -m pytest tests/test_operational_work_answer.py tests/test_work_answer_review.py tests/test_answer_benchmark.py tests/test_llm_evaluation.py tests/test_work_feasibility.py tests/test_weather_reference.py tests/test_advisory_document.py -q`; METHOD_PAIRED02/METHOD_REVIEW lưu cách tái lập sang thư mục mới, không ghi đè report đã khóa.

**Trạng thái:** đã áp dụng main v36, image `sha256:61afed4d5101f398…`; candidate8022 và main đều66/66packet/lời/schema/source publication khớp host và7hash đúng, readiness8000/8080đều200. Đã dọn container kiểm và đúng/tmp sau soSHA; exact rollback v35 giữ. [Biên bản](../../reports/development/20261211_farmer_source_reading01/RESULTS.md) ghi phạm vi, lỗi chạy và kết quả. Đã đóng phần sửa này; không còn chờ bật hoặc chờ chuyên gia. Câu ngoài cohort/held-out mới cần phép đánh giá riêng theo lỗi thực tế, không tìm thêm data vô hạn. Phép đo này không chạy Weather/RAG/provider mới; shared100RAG/450Decision và16failureV3 cũ giữ phạm vi lịch sử, không được thay bằng điểm tự rà lời. Không nhận toàn hệ thống hoặc mọi cây×việc ngoài cohort đã nghiệm thu.

**Lỗi/nguyên nhân và quyết định:** người dùng yêu cầu làm đến xong, không lặp tìm data/đợi chuyên gia.10lời v35 đều PARTIAL dễ đọc vì metadata cho bộ suy luận trộn với hướng dẫn, quote tiếng Anh và bảng gió dài, cặp so giờ phun lại in cả bốn phương án. Đây là lỗi trình bày, không chứng minh nguồn thiếu hoặc cần tuning model. Registry diễn giải dùng đúng bản nguồn/hash/URL, không phải số liệu khoa học mới; ngưỡng, scope cây/tuổi, điều kiện nhãn và quan sát ruộng giữ. Điều kiện đã có trong atom chỉ bỏ lặp khi mọi mệnh đề tương đương đã được rà đều có chuỗi khớp; lưu ID làm chứng, không dùng similarity hoặc LLM.

**Thử/sai và giới hạn:** bản dịch đầu dài hơn (candidate01), nên không dùng; bản cuối rút đúng cặp giờ/nguồn trùng và tách ghi chú resolver. Các XML đầu có lỗi fixture, helper span và các kỳ vọng cũ về đủ bốn dòng/nhãn footer; sửa giữ kiểm toàn bộ dữ liệu gốc và giới hạn, không nới guard. Không nhận mọi lời đều ngắn hơn hoặc suy expert accuracy từ phần mềm. Bổ sung cụ thể:10lời gồm tưới,tiêu,phân,thuốc,phânlá,gieo,cấy,thu,che và phối hợp;56DEV rộng hơn giữ riêng, không là66người dùng hay dự báo độc lập. Bộ câu dùng sửa vẫn development, chưa đánh giá các cây×việc/điều kiện ngoài chúng.

## 11/12 — Bước 5–6: sửa liên hệ cấy/tiêu/phân từ bảng chấm và áp dụng main v35

**Lỗi và đầu vào:** sau bộ chấm AI, người dùng hỏi làm gì tiếp. Tiếp đúng J03/tiêu, J15/cấy, J11/phân và J05/gieo: câu cấy chỉ chứng minh 23 DAS trong mốc 20–25; tiêu chỉ nhắc thông rãnh; phân 16 DAS chưa tới 17–20 nhưng phạm vi lần hai còn mờ; gieo lặp ý chịu úng/thoát nước. Nguồn đã có: trigger kiểm rãnh, lịch `topdress_2` theo DAS và hướng dẫn che cây mới trồng khi gặp nóng. Nguồn không cho ngưỡng số để kết luận cây bị hại, giờ cấy tối ưu hoặc ruộng cần tiêu. Lỗi thuộc nối giải thích công việc, không chứng minh cần thêm data, tuning model hay chờ chuyên gia.

**Sửa và lý do:** `work_answer.py::_connect_work_decisions` nối dữ kiện đã kiểm với chỉ dẫn đang chọn, lưu row/citation/hash Weather trong `work_decision_links` và câu gốc trong `presentation_edits`. Mưa + kiểm rãnh → chuẩn bị thoát nước; tiêu ngay cần quan sát đọng/ngập thực tế. Cấy đủ tuổi + nhiệt vượt khoảng chung → đưa hướng dẫn che có điều kiện cạnh kết luận; không gán mức vượt thành ngưỡng hại/nắng gắt. Phân chưa đến lần → nói rõ chưa nên tưới cho đợt đang xét; lịch khác cần nhật ký, khi đến lịch tránh giờ mưa để hạn chế cuốn trôi. Gieo chỉ gộp đúng tiền đề lặp cùng citation. Không đổi prompt, nguồn/canonical/index, retrieval/BGE, số/ngưỡng, lựa chọn quy trình hoặc phương án; không bắt đo đất hay tự cấp quyền hành động.

**Protocol và đo:** lưu exact mã v34/override trước sửa, khóa catalog v27 và rubric V3. So 56 ca DEV cũ và 10 lời HTTP cuối đã chấm, cùng câu hỏi/clock/Weather/nguồn; hai nhóm không là 66 người dùng hay forecast độc lập. 56 ca: 12 lời đổi, 44 nguyên; 10 ca: 4 đổi, 6 nguyên. Nguồn/quote/điều kiện, số/tuổi/stage, selections/candidates và phép so môi trường giữ 66/66; mọi câu gộp/thay có gốc trong ledger. Thứ tự Gemini cũ chỉ được chiếu lên atom còn lại, không nhận là phản hồi mới. `candidate01/` giữ bản trung gian; `candidate02/` là bản cuối rút phần lời ghép thừa và đưa care cấy vào đề xuất một lần. Chiều mong muốn: liên hệ/đúng trọng tâm tăng, không mất điều kiện hoặc tăng lỗi nghiêm trọng.

**Chấm cặp:** Codex cùng agent phát triển, không mù, rà 32 mục của 4 lời thay đổi; 48 mục kế thừa 6 lời/input/evidence nguyên. Cùng rubric V3: 65 PASS/15 PARTIAL → 70/10; trọng tâm 8→10 PASS, suy luận 7→10; năm mục còn lại giữ 10 PASS/mục, dễ đọc vẫn 10 PARTIAL. Tiêu/phân 13→15, cấy 14→15, gieo giữ 15/16 vì footer còn dài. Thân lời gieo 301→270 từ; tiêu 214→239, phân 319→333, cấy 395→415 vì thêm lý do. Không nhận lời đều ngắn hơn, best answer, accuracy, expert gold, held-out hay CI. [REVIEW](../../reports/development/20261211_work_reasoning_repair01/REVIEW.md) và `review02/` giữ lý do, B/E, hướng sửa và điểm từng câu.

**Kiểm và lỗi chạy:** 528 test liên quan cuối qua. Lượt đầu 222 pass/1 fail do test `manifest.touch()` cùng tick timestamp nên dùng cache cũ; sửa test đặt mtime khác xác định, không sửa cache nghiệp vụ. Giữ XML các lượt, không cộng thành nhãn nông học. Evaluator đầu đòi quote nhiều dòng raw xuất hiện trong Markdown có `>`; sửa kiểm đúng blockquote. Candidate harness đầu đảo toàn bộ atom khiến Weather không mở đầu, guard từ chối đúng; sửa harness giữ ownership bands như arranger, không sửa sản phẩm để vượt kiểm. Shared run mới bị SQLite guard trên host, quyền ghi rồi thiếu README/AGENTS trong fingerprint của image trước khi đo. Không nới guard hoặc tạo tài liệu giả. Verify 40 file và mã shared cũ (chỉ README metadata thay); tái sử dụng số đo 100 RAG/450 Decision với 16 lỗi V3 cũ và Weather CSV cũ. Không nhận shared/SQL snapshot/forecast skill mới; work route không nằm trong shared nên được đo trực tiếp bằng 66 ca.

**Áp dụng và phạm vi:** build v35 từ đúng v34, COPY một module. Image `61587630…`, work-answer `e79b2bf0…`. Candidate 8021 và main cùng qua 6 hash/66 packet khớp host, schema/source publication và hai thứ tự hợp lệ mỗi ca; readiness 8000/8080 đều 200. Sau GO có phạm vi mới chuyển compose, không rollback hoặc migration. Không HTTP chat/auth/RAG/Gemini/Weather/SQL mới; giữ live evidence v34 đúng phiên bản, không gọi replay thành live v35. Exact v34 image/override giữ. Candidate và đúng thư mục /tmp main đã dọn sau so SHA kết quả; không đụng DB/volume. Packet hash mới có thể làm cache arrangement cũ không khớp; không claim cải thiện latency/SLA.

**Quyết định và tiếp:** GO liên hệ nguồn cấy/tiêu/phân và gộp ý gieo; đã đóng sửa/kiểm/áp dụng, baseline tiếp là v35. Không nhận toàn G5/G6 hoặc toàn lời đã dễ đọc. Tiếp Bước 6: giảm metadata và lời nhắc trùng trong phần nông dân đọc, giữ nguồn/điều kiện; không lặp bật chat hoặc tìm data cho đủ. [RESULTS](../../reports/development/20261211_work_reasoning_repair01/RESULTS.md), [lời cùng 10 ca](../../reports/development/20261211_work_reasoning_repair01/candidate02/PREVIEW.md), protocol, paired data, review, XML, image/main receipts, rollback, cleanup và manifest cùng thư mục. README đã cập nhật flow, trách nhiệm source, đường dẫn, cách chạy và trạng thái v35.

## 11/12 — Bước 6: người dùng chọn AI chấm theo rubric, đóng phụ thuộc chờ người thật

**Yêu cầu và thay kết luận cũ:** người dùng phản hồi việc chờ phiếu chuyên gia không phải nhu cầu; muốn xây bộ tiêu chí để AI chấm rồi viết báo cáo đúng kết quả. Thay phụ thuộc chờ người thật trong mục lịch sử `blinded_work_review01`, không thay raw hồ sơ cũ hoặc gọi nhãn AI là chuyên gia. Phạm vi là hệ con đánh giá lời đáp, không mở lại Weather/RAG/nguồn/bật chat. Ba tầng Weather có nghĩa → cây/tuổi/độ lệch → lựa chọn công việc tiếp tục bắt buộc kiểm theo nguồn có sẵn.

**Vấn đề thực và lý do sửa:** R02/cấy và R06/tiêu của vòng trước có PASS Weather→work lỏng. Trong lời cấy tuổi23 nằm20–25DAS nhưng Weather tách riêng; trong lời tiêu, cơ chế nóng lá không chứng minh tiêu nước. Đếm ID đúng và nhiều số/link không đánh giá đủ quan hệ. Chọn tách tám tiêu chí cụ thể, không chỉ tăng prompt khuyên giám khảo khó tính hoặc đòi người chấm mới. `configs/work_answer_judge_v3.json` là dữ liệu rubric có mốc0/1/2 và điều kiện, module `work_answer_review.py` thêm prepare-scored/run-scored/schema/validator/scorecard. `decision_link` buộc trỏ dữ kiện Weather, quy tắc/tác động và đoạn hành động; LIST_ONLY không được PASS. Mã nguồn/SDK không thể tự xác nhận ngữ nghĩa; nhận xét AI vẫn phải ghi loại người chấm.

**Dữ liệu, evaluator và protocol:** cùng10 lời HTTP cuối v34/Weather/clock/source đã khóa trong packet vòng trước, đủ năm cây và tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp; không thay bằng cohort dễ hơn. 73 file parent verify nguyên;10 lời/evidence nguyên,6 đối chứng đổi lời có chủ đích và2 giữ nguyên trùng lời thật, không cộng mẫu độc lập. Bốn lỗi số/mốc/đại lượng/liều, một bỏ liên hệ, một phun vô điều kiện; hai kiểm không chấm oan ở tiêu chí mục tiêu. Rubric tối đa16 điểm/câu là engineering review, không accuracy. Baseline dữ liệu là lời v34, chưa có lời ứng viên; không nhận paired quality gain. PASS cao/lỗi nghiêm trọng và thiếu thấp là chiều mong muốn; Weather forecastskill/shared component giữ ngoài phép chấm này.

**Lượt Gemini và lỗi:** khóa18 packet trước chạy, model chính3.1/dự phòng3.5, SDK1attempt, cap36, không fallback vì JSON/điểm. Thực tế36 attempts,3 VALID/2 INVALID/31 lỗi gồm9 ServerError503,21 ConnectError và1 RemoteProtocolError không có HTTP status. Không gọi tất cả là503/quota hoặc gán câu sai vì API lỗi. Hai lời thật tiêu/gieo có16 ý kiến hợp lệ, một đối chứng có8;64/80 mục lời thật thiếu. Chỉ một kỳ vọng đối chứng có kết quả hợp lệ,7 thiếu/invalid; chưa đủ hiệu chuẩn, không là7 ca AI chấm sai. Giữ raw, input, model/version/usage/attempt và INVALID scopeE. Không thêm continuation hay gửi lại để kiếm điểm tốt.

**Lượt Codex hoàn tất nhu cầu:** đăng ký OFFLINE_PROTOCOL sau lượt Gemini/trước điền điểm; cùng Codex đang phát triển chấm toàn10, không mù và biết kỳ vọng đối chứng, mã model runtime cụ thể không được cung cấp. Không nhận hiệu chuẩn mù từ8 đối chứng đã biết; không trộn model hay chọn điểm cao nhất. Đọc nguyên lời/nguồn/footer, kiểm24 interval/tổng1,1mm/T24,3–30,1/RH64–92/gió1–3,33/bứcxạ768 trên10ca. Đủ80 ý kiến qua schema/ID/scope với lý do;65 PASS/15 PARTIAL, không FAIL phát hiện trong phạm vi tự rà, không đảm bảo không còn lỗi. Điểm13–15/16, cả10 cần sửa: trọng tâm8PASS/2PARTIAL; suy luận7PASS/3PARTIAL; rõ nghĩa0PASS/10PARTIAL; năm mục còn lại10PASS mỗi mục. Không gọi là expert accuracy hay so với quan trắc ngoài ruộng. Hai điểm Gemini có thể đối chiếu giữ bất đồng: tiêu PARTIAL suy luận ở cảhai nhưng Gemini cho rõ/trọng tâm PASS; gieo Gemini16/Codex15 vì B003 lặp thoát nước. Không tính thống kê đồng thuận từ hai lời hoặc metric khác.

**Nguyên nhân và hướng sửa lời cụ thể:** J03 tiêu chỉ thông rãnh, thiếu cần tiêu hay chuẩn bị; J15 cấy tuổi đủ nhưng chưa giải thích Weather→chọn/hoãn; J11 phân đúng riêng lần2 chưa tới17–20DAS nhưng câu hỏi chung còn mờ, footer chứa ví dụ mưa cũ1,57/4/5,23mm. Các câu phun/phối hợp J02/J09/J18 thực sự có so nhiệt/gió/giật/bứcxạ/6so9giờ nhưng lặp câu/nguồn và bảng gió tiếng Anh; J04 OSU trùng; J05 lặp thoát nước; J14 tưới và J17 thu lặp ý/metadata dài. Hướng sửa được ghi ngay từng tiêu chí, không xóa ràng buộc, suy liều hoặc tự đặt giờ/ngưỡng. Chưa đổi lời phục vụ trong nhiệm vụ xây bộ chấm này.

**Kiểm, giới hạn và quyết định:**71 test đầu qua. Rà công cụ sau chạy thấy JSON malformed có thể bị nhầm transport-none; tách INVALID và thêm fakeSDK kiểm một call/không fallback, tổng điểm thiếu toàn bộ hiển thịnull. Không JSON malformed trong36attempts; hai INVALID scope đã không fallback.77 test cuối qua, giữ runner API snapshot/XML71/77, không gọi test là nhãn nông học. Xuất Codex qua PowerShell pipe lần đầu làm mất dấu; giữ bản lỗi/loại khỏi kết quả, chạy đúng tệp UTF-8 trực tiếp và kiểm lại80nhậnxét/tổng/B/E, không là80nhãn mới. Bản provider raw giữ, viewdẫnxuất dùngnull cho tổng thiếu. GO bộ rubric/công cụ và phép chấm AI development đủ10; không chờ người thật. Gemini chưa đủ hiệu chuẩn làm cổng tự động; Codex là tự rà không mù, không nhận ngoài ruộng/held-out/kappa hoặc toàn sáu cổng. Mainv34/image/6hash giữ, readiness8000/8080cuối200, không chat/Weather/SQL/build mới; shared/forecastskill không bị tác động nên tái sử dụng.22fileprovider so hash trong Docker/bản lưu rồi UID0dọn đúng2thưmục/tmp đãresolve (plan sởhữu root), không app/DB/volume. Việc kế tiếp nếu phát triển ứng dụng là sửa ba lỗi liên hệ và phần lặp đã nêu rồi chấm cùng inputs/rubric, không tìm data cho đủ. [RESULTS](../../reports/development/20261211_ai_rubric_judge01/RESULTS.md), [80ýkiến](../../reports/development/20261211_ai_rubric_judge01/AI_REVIEW.md), [phương pháp](AI_ANSWER_EVALUATION.md), plan01/provider01/codex01, CSV và manifest cùng thư mục. Chưa sửa báo cáo Word; có phương pháp và bảng kết quả trung thực sẵn để viết lại khi thực hiện phần báo cáo.

## 11/12 — Bước 6: reviewer bằng ID và bộ chấm mù, main v34 giữ nguyên

**Yêu cầu/phạm vi:** người dùng đồng ý tiếp phần đánh giá sau vận hành local. Đọc log/plan và hồ sơ v34, không mở lại bật chat hoặc tìm nguồn. Khóa nguyên 10 câu/lời HTTP cuối/Weather/tuổi/source card của `live_application_acceptance01/http03`, đủ năm cây và toàn nhóm việc, exposed development. Kiểm hash và dựng lại nguyên văn lời/source 10/10; không biến shuffle thành held-out. Reviewer V2 cũ có quote/path tự tạo và UTC/crop ambiguity đã ghi; không gửi lại bộ V2 hoặc so điểm khác cohort như gain chất lượng.

**Sửa hệ con đánh giá và lý do:** `work_answer_review.py` thêm `prepare-live`/`run-indexed`, mã B cho nguyên đoạn lời và E cho input/source, scope-check theo rubric bảy tiêu chí của `answer_benchmark.py`. Model không phải tự chép quote/JSON path; ước tính hệ thống không được làm nguồn tự chứng minh. Múi giờ UTC+07 giữ instant, crop identity từ registry, raw source conditions nguyên; model không thấy image/telemetry/điểm cũ/case ID gốc. ID đúng chỉ là binding, không phải ngữ nghĩa đúng. 64 kiểm công cụ/rubric qua: ID bịa/sai kiểu, scope sai, thiếu/trùng tiêu chí, quote nhiều dòng và execution bounded được kiểm. Không đổi code serving hoặc Weather/RAG/Decision.

**Protocol và kết quả thật:** model `gemini-3.5-flash-lite`, offline generate_content, temperature0, max output6000, timeout45giây, 1attempt/gói, không retry/fallback, dừng2 lỗi/invalid liên tiếp. Plan01 khóa trước chạy: R01(phun+tưới)/R02(cấy) VALID, R03(tưới)/R04(gieo) HTTP503, dừng4requests. Plan02 đăng ký riêng trước chạy, chỉ6gói chưa gửi, không lặp R03/R04, cùng model/rubric/payload; R05(phân lá)503/R06(tiêu)VALID/R07(che)503/R08(phân)503, dừng. R09(thuốc)/R10(thu) chưa gửi; không thêm continuation. Tổng8requests,3JSON qua kiểm,5ServerError503,0INVALID,2NOT_ATTEMPTED;21ý kiến raw đềuPASS,49/70 thiếu. Không gọi lỗi provider là sai nông học/quota/0 điểm hoặc21PASSthành100% đúng. [RESULTS](../../reports/development/20261211_blinded_work_review01/RESULTS.md), plans/runs, `review_cases.json`, `criterion_counts.csv`, `model_opinions.jsonl` giữ mọi outcome. Reviewer cùng họ model và3.5 từng sắp4lời trongcohort, không là bằng chứng con người độc lập.

**Đối chiếu semantic, khó khăn và quyết định:** tác giả đọc3lời và21ý kiến sau khi nhận kết quả, không mù; R01 có so3,3°C/gió/bứcxạ/6so9giờ ráo thật. R02 weather_reasoning PASS nói đã chọn thời điểm cấy, nhưng lời chủ yếu nêu tuổi/cây khỏe rồi so môi trường/liệt kê giờ ráo. R06 PASS dẫn cơ chế bức xạ làm nóng lá không tự giải thích nhu cầu tiêu. Rubric yêu cầu nối Weather với quyết định, không chỉ liệt kê số/lưu ý chung. Giữ hai điểm tranh luận trong [ADJUDICATION](../../reports/development/20261211_blinded_work_review01/ADJUDICATION.md), không sửa rawPASS thành expertPARTIAL hoặc tự áp ngưỡng/giờ cấy. Đây là thiếu độ chặt của đánh giá/câu trả lời phát triển, chưa là chẩn đoán quy trình nông học sai. GO dữ liệu chấm/export, NO-GO dùng reviewer làm cổng nghiệm thu khoa học. Không đổi lời main theo các điểm AI dễ dãi; nghiên cứu chưa có calibration/gold độc lập.

**Artifact và handoff:** [gói mù](../../reports/development/20261211_blinded_work_review01/HUMAN_BLIND_REVIEW.zip) có23file kiểm hash:10phiếu nguyên lời/nguồn/điều kiện/bảng24giờ,10packetB/E,rubric,70ôtrống vàmanifest. Không có mapping/AIopinions trongZIP, chưa gửi cho ai,0người/expertrating/held-out. Phụ thuộc để có nhãn độc lập là người thật trả phiếu `ratings.blank.json` cùng vai trò/danh tính/ngày; không tự điền model thành gold. Google503 là lý do7ca chưa có modelreview, không phải thiếu tài liệu; không gửi vô hạn. Mainv34/image`db981c4a…`/6hash/8000–8080ready200 giữ nguyên,0chat/Weather/SQL/build mới, không training. Shared scorecard/forecastskill không đo lại vì chỉ đổi công cụ review; các giới hạn và regression cũ giữ. Dọn thư mục review /tmp sau verify10file result; userapp thiếu quyền xóa thư mục dockercp sởhữu root được ghi lại, UID0 chỉ xóa đúng resolvedpath, không đụng app/DB/volume. Vòng này đóng phần công cụ/gói/8request/thực trạng reviewer; không đóng toàn khoa học hoặc mở lại tìm data để thay người đánh giá. Hai nhóm cấy/tiêu là điểm xem xét ứng dụng tiếp theo với cùng nguồn và tiêu chí cụ thể.

## 11/12 — Bước 6: kiểm chat hiện tại qua proxy, sửa deadline và áp dụng main v34

**Lỗi nhìn thấy và dữ liệu:** người dùng yêu cầu làm tiếp và nói rõ điểm kết thúc. Kiểm phần còn thiếu bằng chứng: forecast hiện tại và chat qua frontend chính, không tìm thêm tài liệu. Protocol khóa 10 câu development đủ năm cây và toàn nhóm việc. Weather trả 168 giờ mới. Ba câu v33 đầu trả 200; `http29/rau_muong_foliar` bị nginx 504 sau 40,043 giây. Pha dừng đúng protocol ở 4 POST, ghi 6 câu chưa gửi. SQL chỉ đọc tài khoản kiểm xác minh backend vẫn xong sau 62,645 giây, retrieval 1,440 giây, và lưu đủ 4 lời. [Báo cáo](../../reports/development/20261211_live_application_acceptance01/RESULTS.md), `http02/`, `before_proxy_trace_audit.json` giữ nguyên lỗi.

**Nguyên nhân, sửa và lý do:** nhánh `arrange_work_answer` gọi Gemini trực tiếp, thiếu deadline tổng như `_call_llm`; timeout SDK từng attempt không giới hạn cả thao tác/fallback. Backend lưu lời muộn khiến kiểm trực tiếp backend hoặc persistence trước đây không thấy lỗi gateway. Lưu exact v33 và protocol trước thay code. Sửa `work_answer.py` dùng `asyncio.wait_for` theo cấu hình 25 + 2 giây; quá hạn hủy, render cùng packet đã kiểm, giữ attempt/error/deadline/cache, không retry. Không đổi proxy timeout, prompt, nguồn, ngưỡng, Weather hoặc Decision. Deadline source fallback không được nhận thành generation thành công.

**Đo khóa và lỗi công cụ:** cùng 56 packet/clock/Weather/catalog và timely provider order, 56/56 lời và trace nguyên; slow stub kiểm hủy/nguồn/cache, không là provider benchmark. Lượt đầu 585 pass/1 test mới fail do alias TimeoutError ở Python 3.10; đổi `asyncio.TimeoutError`, 586 kiểm cuối qua, 1 cảnh báo SQLAlchemy host cũ. Giữ XML lỗi. Docker FROM image ID sai dừng trước build; dùng tag v33 đã verify ID. Candidate sơ bộ được thay sau sửa tương thích. Launcher dùng sai cổng frontend 80 thay 8080 dừng trước đăng ký, 0 chat/provider calls. Tất cả failure lưu trong hồ sơ, không cộng lượt test lặp thành mẫu độc lập.

**Áp dụng và kết quả thật:** candidate 8020 và main v34 cùng 6 hash/56 compile-render-schema-publication/counter nhãn/10 captured orders/deadline control qua; exact v33 rollback giữ, không migration, candidate đã dọn. 10 POST sau sửa đều 200, forecast đúng ngày mai/còn hạn lúc đánh giá/đủ mưa, quote/điều kiện/card/atom/SQL readback đủ. Primary BM25/E5/Qdrant/RRF/BGE thật 10; E5 encode 10/cache hit 0. Gemini có 8 order hợp lệ (4 chính/4 dự phòng), 2 deadline source fallback; 14 attempts = 8 response + 4 timeout + 2 in-flight bị hủy. Che 29,435 giây, phối hợp 36,489 giây vẫn 200, nguồn/nhãn đúng. Phân lá thử lại 10,025 giây; không gọi 62,645 → 10,025 là paired speed gain vì live Weather/clock khác. Tổng hai pha 14 POST/21 attempts; hai test account đã logout, giữ 14 trace. [Lời thực](../../reports/development/20261211_live_application_acceptance01/http03/ACTUAL_ANSWERS.md), `final_audit.json`, `live_cases.csv`, `live_acceptance.json`.

**Tự rà và quan sát bổ sung:** Codex tác giả không mù rà 10 lời; không có nhãn chuyên gia/held-out hoặc accuracy mới. Có đề xuất, so cây/độ lệch và điều kiện; câu gieo còn lặp ý thoát nước một phần, footer nguồn dài, không nhận “lời tốt nhất”. Kiểm delivery TTL bổ sung sau protocol thấy `transplant` qua TTL cache 3,562 giây khi Gemini chạy, dù còn hạn lúc đánh giá; facts/narrative/samples/interval giống bản refresh ở câu kế. Giữ failed assertion, script và 9/10 delivery TTL; không nhận 10/10 hoặc SLA, không sửa clock để lấy PASS. Contract hiện có kiểm hạn lúc tính quyết định; TTL cache không phải valid-time của forecast. Ba tầng giữ, nguồn chung không gán riêng tuổi; đất chỉ nhắc quan sát. Không training hoặc nguồn nông nghiệp mới. Shared component ngoài route arrangement tái sử dụng: 16 lệch V3, 5 p95 regression và Weather CSV cũ không đổi thành kết quả tốt mới.

**Quyết định và phần đã đóng:** `GO_LOCAL_CURRENT_WEATHER_WORK_CHAT`, main v34 image `db981c4a…`, work_answer hash `7820d79d…`, readiness 8000/8080 đều 200. Đã đóng forecast hiện tại → chat thật → sửa 504 → kiểm khóa → image/main → 10 live cuối → hồ sơ/cleanup; không còn bước bật hoặc provider chờ làm. Baseline tiếp là v34, thay v33 trong mục trước. 301 file của bốn report cũ verify nguyên. Vòng ứng dụng mới cần lỗi thực cụ thể; nhãn độc lập và chuẩn riêng theo tuổi là phụ thuộc nghiệm thu nghiên cứu riêng, không dùng để treo các công việc có căn cứ hoặc mở lại tìm data cho đủ. Không nhận toàn sáu cổng từ 10 DEV.


## 11/12 — Bước 6: kiểm HTTP/RAG/Gemini/SQL thật trên nguồn khóa; sửa nhãn phối hợp, main v33

**Mục tiêu và dữ liệu:** người dùng hỏi bước tiếp sau áp dụngv32. Chọn kiểm phần chưa được đo ởv32: auth/API/retrieval/provider/persistence thật. Đọc source/cache với live fallback tắt riêng cho phép đọc không có forecast còn dùng được; không đổi expiry hoặc nạp forecast cũ vào main. Khóa10 request/Weather/request_reference/evaluated_at của frozen56 ở server riêng8018 cùng imagev32, chỉ thay biên Weather và clock ChatService. Không override auth/RAG/provider/SQL, không thêm cờ fixture sản phẩm. PROTOCOL trước chạy ở [hồ sơ](../../reports/development/20261211_v32_http_work_check01/PROTOCOL.json).10case phủ tưới/phân/thuốc/phân lá/gieo/cấy/tiêu/thu/che/phối hợp, nhóm trùng không cộng thành mẫu độc lập.

**Đo API:**10/10 HTTP200, Weatherhash exactbaseline, mọi atom/card/quote/condition/protocol chọn giữ, lời đọc lại trong SQL khớp. E5 encode10/cachehit0, BM25/denseQdrant/RRF/BGE thật10. Gemini14attempts/4timeout,10orderhợp lệ;6 câu3.1 và4 câu3.5 dự phòng. Không HTTP retry, không acquisition Weather hoặc nhãn độc lập.9lời giống byte/1đổi thứ tự câu Weather; foliar rau muống đổi rankflag membership false→true vì projection tham gia RAG, source/atom/lựa chọn nguyên. Không lấy gain truy xuất hoặc accuracy từ flag đó. User blanketconsent sau các package cũ được đối chiếu để approval reviewer chấp thuận lại cùng lệnh; không bypass/không xin lại quyền. Auth credentials không lưu/gửi Gemini, testaccount ngẫu nhiên đã logout; conversations/traces cục bộ giữ audit. [integration_summary](../../reports/development/20261211_v32_http_work_check01/integration_summary.json), [lời thực](../../reports/development/20261211_v32_http_work_check01/http01/ACTUAL_ANSWERS.md).

**Lỗi/case được chứng minh:**10HTTP có nhãn đúng; thử thứ tự hợp lệ đảo hai RECOMMENDATION ID của `saved17/combined_spray_water` cho thấyv32 đặt lời chọn giờ phun dưới **Tưới nước** và lời tưới dưới **Phun**. Vì mọi atom vẫn còn, kiểm bảo toàn nội dung không phát hiện. Snapshotv32/counterexample trước patch giữ nguyên; không bịa là10HTTP bị sai. Nguyên nhân đã xác minh: renderer gán nhãn theo vị trí đoạn trong orderprovider thay vì owner. Đây là lỗi thực có thể tái hiện, không giả thuyết AI quên nguồn.

**Sửa và paired đo:** `work_answer.py` ánh xạ nhãn theo ID trong packet biên dịch, độc lập order trình bày. Nếu không khớp số work/proposal giữ nhãn chung thay vì đoán. Không thay prompt/Weather/crop/age/stage/nguồn/điều kiện/candidate/action. Cùng56packet/clock/nguồn,57 biến thể recommendationorder: v32 đúng56/57, sau sửa57/57;56lời mặc định nguyên và10actualproviderorderđã nhận nguyên.585test sáu module qua,1 cảnh báoSQLAlchemy cũ. Protocol bổ sung ghi sau patch, trước paired eval, có originalcounter trước patch; không giả preregistration. Tự rà của tác giả không mù nêu từng ca trong [AUTHOR_REVIEW](../../reports/development/20261211_v32_http_work_check01/AUTHOR_REVIEW.md), không gọi là best/expert/accuracy. Câu gieo còn nhắc thoát nước trong hướng dẫn nguồn, không nhận tối ưu độ gọn.

**Áp dụng và lỗi công cụ:** buildv33 từ đúngv32, work_answerhash1683da4a…, image1e79c578…; candidate8019 và main33 đều kiểm6hash/56schema-publication/counter/10providerorders,ready8000/8080200. Script launcher có lỗi đổi nhầm đường dẫn báo cáo, dừng trước mọi compose; sửa đường dẫn và giữ failure/script cũ rồi chạy lại thành công. Exact image/overridev32 giữ, không migration.8018/8019 đã dọn; main không fixture/publictestflag. Sau14providerattempts không gọi Gemini thêm: kiểmv33 là replay source/providerorders đã nhận, không10freshPOSTv33 hoặc traceRAGv33 mới. [RESULTS](../../reports/development/20261211_v32_http_work_check01/RESULTS.md), [deployment](../../reports/development/20261211_v32_http_work_check01/deployment_final.json).

**Quyết định/handoff:** GO có phạm vi đã áp dụngv33; đóng kiểm API và lỗi nhãn trong vòng này. Baseline tiếp theo làv33, nguồn/Weather/RAG còn nguyên. Tái sử dụng scorecard route không bị tác động, không chạy Weathertraining/E5 tuning để lấp số;5p95 regression và16lệchV3 cũ trong hồ sơ vẫn giữ. Chưa có nhãn chuyên gia/held-out/ngoài ruộng; không nhận toànsáucổng từ10DEV. Ưu tiên lỗi lời đáp cụ thể nếu tiếp tục phát triển, không lặp bật hoặc tìm data chung chung để kết thúc bằng danh sách thiếu.

## 11/12 — Bước 6: hết trở ngại quota, kiểm và áp dụng main v32

**Phụ thuộc được đóng:** người dùng hỏi giờ làm sao sau khi vòng sửa giữ nhận xét nhiệt bị tool quota chặn. Không mở lỗi mới hay tìm data. Clock08:36:53UTC/15:36:53UTC+7 đã qua mốc15:28 được báo; Docker inspect qua approval review, main vẫn đúngv31. Đọc log/plan/RESUME và xác minh83 file báo cáo trước nguyên,6 hash host khớp bản583test cuối. Đây là tiếp tục kiểm tích hợp/áp dụng, không thay thiết kế hoặc nới giới hạn nguồn.

**Thực hiện:** build lại imagev32 đúng guard metadata cuối, chỉ COPY `work_answer.py` hash56696e86… từ basev31. Candidate riêng8017 có image7b177192… và6hash đúng, không Python bind mount. Kiểm cùng56 request/clock/Weather/catalogv27/response đã lưu:56/56 compile/render/ChatResponse schema/publication khớp host. Sau GO có phạm vi mới chọn rootcomposev32, áp dụng backend không migration, kiểm6hash/readiness và56/56 main khớp từng answer/packet với candidate. Readiness8000/8080 đều200; không rollback, exact image/overridev31 và volume giữ, container8017 đã dọn.

**Ý nghĩa lời đáp/đo:** giữ nguyên bản đã tự rà:56/56 có nhận xét nhiệt khí tượng cạnh số Weather, cùng so với cây/độ lệch;14cơ chế đúng mục. `http29/cai_xanh_irrigation` vẫn28,7°C/chưa35°C theo khí tượng nhưng cao hơn mép22°C của tham chiếu cây6,7°C; không suy nắng gắt/Tmax ngày/cây đã hại. Toàn số/tuổi/stage/candidates/điều kiện/nguồn và ba tầng giữ. Cohort đủ tưới11/phân8/phun17/gieo9/cấy3/tiêu3/thu3/che3 và phối hợp, nhóm chồng không cộng thành112mẫu từ hai lượt replay.0 nguồn/Weather/provider/chat mới,0DBwrite; không gọi kiểm savedpublication là HTTP/persistence/traceE5/BGE/Gemini mới. Tác giả tự rà không mù ở vòng trước, không expert/gold;ca15ngày vẫn NA toàn khoảng.

**Bằng chứng tái sử dụng và giới hạn:** mã và output host không đổi nên không chạy lại583test hoặc shared chỉ để tăng số lượt. Giữ shared100RAG/450Decision,16failureV3cũ/0mới,V4 48/48/2loại/176đốichứng,47metricnguyên/28NA/5p95cao vàWeatherCSVnguyênbyte ở vòng trước; không nhận accuracy/gainWeather/SLA hoặc whole-stage nghiệm thu. Shared trước guard trên routecomponent khác không được gọi thành freshimageacceptance.

**Quyết định/handoff:** GO có phạm vi đã áp dụngv32, [RESULTS](../../reports/development/20261211_weather_meaning_apply01/RESULTS.md), [deployment](../../reports/development/20261211_weather_meaning_apply01/deployment_final.json), [review context](../../reports/development/20261211_weather_meaning_apply01/REVIEW_CONTEXT.md). Supersede trạng thái chờ quota/v31 trong mục lịch sử; hồ sơ cũ không sửa. Đóng đúng buildcuối→candidate56→GO→main56→cleanup của RESUME. Baseline ứng dụng tiếp làv32 và lỗi lời đáp cụ thể; không lặp bước bật hoặc tìm thêm nguồn cho đủ để dừng bằng danh sách thiếu. Giới hạn nghiên cứu/nhãn độc lập giữ riêng, không nhận toàn sáu cổng đạt.

## 11/12 — Bước 5–6: sửa bỏ sót nhận xét nhiệt khí tượng; v32 bị chặn bởi review quota

**Lỗi và nguyên nhân đã kiểm:** đọc lại lời v31 thấy `omit_background_heat` bỏ nhận xét khí tượng dưới ngưỡng đầu nếu đã có crop meaning. Cả 56 packet có `weather_magnitude_descriptions.temperature` nhưng 0/56 lời hiện câu đó. Ví dụ `http29/cai_xanh_irrigation` giữ 24,6–28,7°C/cây18–22°C/chênh6,7°C nhưng mất nhận xét so ngưỡng khí tượng35°C. 14 ca gồm `saved17/fertigation`, `http29/cai_xanh_irrigation` đặt giải thích cuốn trôi/bốc hơi dưới “Chọn giờ làm”. Đây là lỗi chọn/nhóm dữ kiện sẵn có, không chứng cứ model yếu hay thiếu data.

**Sửa và lý do:** giữ câu nhiệt nguyên từ cùng catalog, vai trò weather_heat trong phần Weather, kể cả khi có tham chiếu cây. Không suy Tmax ngày/nắng gắt/cây hại từ mốc nhiệt, không tự đặt mức ấm/mát dưới35°C. Gắn weather_mechanism cho water balance và giải thích phân được metadata `FERTILIZER_RAIN_LOSS_INFORMATION` xác định; render ở “Ảnh hưởng đến công việc”. Hướng dẫn giờ tưới/thu thực sự vẫn giữ. Guard cuối ngăn xếp mọi hướng dẫn phân thành cơ chế. Chỉ sửa `work_answer.py`/test hiện có, không prompt/nguồn/ngưỡng/planner. Khó ở việc giữ hai chuẩn khác nhau và không biến một phép so thành quyền làm.

**Đo và tự rà:** [PROTOCOL](../../reports/development/20261211_weather_meaning_restore01/PROTOCOL.json) khóa trước sửa, baseline exact v31 `existing_data_answer_review01/pairs.jsonl`, nguyên56 DEV/clock/Weather/catalog v27. Nhận xét nhiệt0→56;14 cơ chế sai mục→0; mọi atom cũ/text/citation/card/điều kiện/ứng viên/hành động giữ. Layer2/3 nguyên. Lượt đầu581 qua, sau guard metadata583 qua;1 cảnh báo cũ. Đối chứng25/35/37/39/thiếu nhiệt × có/không crop,2 đối chứng nhóm,2 đối chứng metadata cơ chế/thời điểm; fixtures không gold. 56 host compile/render/schema/publication qua, không HTTP/DBwrite/Weather/provider mới. Cohort: tưới11/phân8/phun17/gieo9/cấy3/tiêu3/thu3/che3 và phối hợp, không cộng nhóm chồng thành mẫu độc lập. Codex tác giả tự rà không mù;15ngày vẫn NA toàn khoảng. Điểm clarity2 vòng trước là ý kiến trong phần lỗi mục tiêu cũ, không chứng minh hết lỗi; vòng này ghi phần bị bỏ sót rõ ràng.

**Hồi quy:** shared100 RAG/450 Decision/80 metric giữ16 failure identities V3 cũ/0 mới;V4 48/48,2 clarification loại riêng,176/176 đối chứng bị chặn.47 metric nguyên/28NA/5p95 cao hơn đều lưu, không chạy lại chọn số đẹp, không nhận causal hoặc SLA. WeatherCSV nguyên byte, không training/model mới. Shared đo trước guard cuối; guard không nằm trên route component đo chung. Replay56 và583test sau guard là phép đo mã cuối, không gọi shared là image acceptance. [RESULTS](../../reports/development/20261211_weather_meaning_restore01/RESULTS.md), [REVIEW](../../reports/development/20261211_weather_meaning_restore01/REVIEW.md), [lời mới](../../reports/development/20261211_weather_meaning_restore01/QUICK_PREVIEW.md).

**Đóng gói và trở ngại:** build v32 sơ bộ từ đúngv31 thành công, hash tại build a98da414…; mã cuối sau guard là56696e86…, cần build lại rồi inspect. Automatic approval review không thực thi lệnh tạo container8017 vì usage limit, thông báo thử lại3:28PM và nói không xác định unsafe. Không bypass, không xin lại quyền Gemini. Lệnh scorecard độc lập được duyệt đã chạy xong, không thay candidate verification. Main/composev31 giữ,8000/8080ready200, không migration. [approval_block](../../reports/development/20261211_weather_meaning_restore01/approval_block.json) ghi rõ sự kiện; [RESUME](../../reports/development/20261211_weather_meaning_restore01/RESUME.md) chốt build cuối→kiểm image56→GO→áp dụng→kiểm main56→seal ở output mới, rollbackv31 nếu lỗi. Mã/kiểm host đã xong; không đóng deploymentv32 hoặc nhận cả Bước5–6/sáu cổng đạt. Không quay lại tìm data để thay lý do tool bị chặn.

## 11/12 — Bước 5–6: sửa lời và tự chấm cùng 56 dữ liệu đã có; main v31

**Yêu cầu/lỗi thực:** người dùng yêu cầu làm tiếp và chấm bằng dữ liệu hiện có, không tìm data cho đủ. Đọc toàn56 proposal/guidance/constraint/aftercare và70 source quotes/conditions đã lưu. `saved17/pesticide`, `http10/pesticide` cùng17 ca phun lặp phép so và dùng “ưu tiên đối chiếu” khó hiểu; 3 ca harvest gồm `saved17/harvest` biết31DAS và nguồn30–40DAS nhưng kết luận vẫn mở đầu “nếu đã đến lúc thu”; 34 ca gồm `saved17/irrigation` đặt cả giờ đêm ráo dưới “Chọn giờ làm”. Khó ở chỗ viết ngắn/dứt khoát dễ bỏ điều kiện nhãn, biến tuổi thành xác nhận chín hoặc coi mọi giờ ráo là giờ phù hợp. Đây là lỗi diễn đạt có quan sát; không là bằng chứng thiếu nguồn hoặc sai mô hình.

**Chọn sửa:** trong `work_answer.py`, giữ thuật toán/candidates/đa biến của v30 nhưng viết lựa chọn phun có điều kiện một lần; gộp tuổi và đề xuất thu chỉ khi cùng citation, DAS và tuổi trong khoảng nguồn, lưu toàn atom gốc/đường sửa để kiểm; tách forecast_dry_overview dưới tiêu đề dữ kiện riêng. Không bỏ nguồn/quote/điều kiện hoặc hỏi người dùng nhập đất; không thêm ngưỡng/dose/giai đoạn mới. Tất cả ba tầng được giữ, không thay bằng prompt. Baseline chính xác `source_limits_review01/paired56.jsonl`; protocol trước sửa, nguyên request/clock/Weather/catalog SHA b132e17d… củav27. Cohort này là DEV đã lộ, không held-out.

**Chấm và kiểm:** [REVIEW](../../reports/development/20261211_existing_data_answer_review01/REVIEW.md), 392 mục mỗi bản theo7 tiêu chí do Codex tác giả tự rà; 50 câu sửa rõ hơn ở phần mục tiêu/6 nguyên, không giảm điểm theo rubric này, không nhận “tốt nhất”, expert/accuracy/gold. Hữu ích toàn15 ngày `http10/outlook15` vẫnnull cả hai bản. 56/56 kiểm giữ số/tuổi/nguồn/stage/phương án, 70 cards/quotes/điều kiện duy nhất đã đọc, không tìm nguồn mới. Có đủ irrigation11/fertilization8/spray17/sowing9/transplant3/drainage3/harvest3/shading3; phối hợp được tính nhiều nhóm, không cộng thành mẫu độc lập. Những mặt chưa có nhãn độc lập không được lấp điểm đúng nông học.

**Đo hồi quy:** 569 test cuối qua, 1 cảnh báo SQLAlchemy có sẵn; lượt đầu189qua/1fail được giữ, sửa câu thu để giữ rõ gốc ngày sau gieo rồi kiểm lại. Shared100RAG/450Decision giữ16 lệch V3 cũ, không lỗi nội dung mới; V4 48/48,2clarification loại và176/176 đối chứng mất nguồn bị chặn. 47metric nguyên/28NA;1p95 thấp và4cao được ghi đủ; Weather CSV nguyên byte. Không nhận gain forecast/RAG semantic/SLA từ presentation tests.

**Áp dụng:** [RESULTS](../../reports/development/20261211_existing_data_answer_review01/RESULTS.md), [biên bản](../../reports/development/20261211_existing_data_answer_review01/deployment_final.json). Đóng gói v31 từ đúng v30, cô lập56/56 rồi main56/56 compile/render/ChatResponse schema/publication trên phản hồi đã lưu; so packet/answer/hash chính xác, xác minh6hash mã. Main v31/backend8000/frontend8080ready200; rollbackv30 giữ; container8017 đã dọn. 0 chat/provider/Weather mới/DBwrite; không gọi các phép replay này là HTTP mới, persistence mới hay trace E5/BGE/Gemini mới. Catalog/index/cache/model/schema nguyên. GO có phạm vi diễn đạt; không nhận toàn sáu cổng.

**Handoff:** vòng sửa/chấm/áp dụng bằng dữ liệu hiện có đã kết thúc. Baseline tiếp theo làv31; ưu tiên lỗi đầu ra cụ thể và kiểm cùngcohort đủviệc, không lấy nghiên cứu thiếu riêngtuổi/reviewer để báo ứng dụng chờbật. Các giới hạn đó giữ trong hồ sơ, không là kế hoạch tự tìm data vô hạn. Lời đầy đủ và chấm từng ca nằm tại hồ sơ mới bất biến sau seal; các kết luận lịch sử v30 giữ nguyên nhưng trạng thái phục vụ do mục này thay.

## 11/12 — Bước 5–6: sửa ưu tiên và lời báo “chưa hoàn thành”, main v30 giữ

**Phản hồi thực:** người dùng thấy mọi lần làm tiếp đều kết thúc bằng chưa tìm nguồn/chưa xong. Các vòng mới tập trung tìm nguồn và reviewer dù v30 đã áp dụng; báo tổng thể chưa xong khiến họ hiểu sản phẩm bị treo. Đọc lại FINISH_PLAN xác nhận từ trước đã quy định thiếu stage không chặn tư vấn theo nguồn chung. Không phát hiện lỗi code mới từ phản hồi quy trình này nên không sửa mã hoặc chạy thêm model cho có tiến độ.

**Kiểm và quyết định:** đọc lại9 đề xuất v30 đủ năm cây/tưới/phân/thuốc/phân lá/gieo/cấy/tiêu/thu/che;9 có đề xuất và source IDs thuộc cards, không nhận đó là chất lượng/accuracy.7 ca stage thiếu/NO_CONTEXT vẫn có phần làm được,2 ca stage có hỗ trợ không có nghĩa đủ mọi tối ưu. Các ví dụ cấy23DAS/thu31DAS có mốc quy trình riêng không cần chuẩn nhiệt riêng đúng ngày để trả phần đó. Backend/frontend200;không Weather/LLM/chat mới, không thay code/config/catalog/index. [Hồ sơ](../../reports/development/20261211_application_scope_closure01/RESULTS.md), [từng đề xuất](../../reports/development/20261211_application_scope_closure01/case_dispositions.json). Tái sử dụng các phép đo v30 tương thích, không chạy lại test khi mã nguyên.

**Handoff:** ưu tiên lỗi thực trong lời tư vấn → nguồn/điều kiện/kết luận/diễn đạt → paired cohort đủ việc → áp dụng nếu đạt. Không gọi lại reviewer vừa NO_GO hoặc tìm nguồn chung chung mà không chỉ ra nhận định cần hỗ trợ và tác động. Bổ sung nguồn vẫn discovery→relevance→source validation, không bịa ngưỡng/giai đoạn hoặc biến tối ưu chung thành riêng. Không tìm “tối ưu cho từng ngày” như một điều kiện treo sản phẩm; giữ cổng đủ giai đoạn chưa đạt nếu thiếu. V30 đã áp dụng, việc bật đóng; sáu cổng khoa học/expert/held-out/ngoài ruộng chưa nhận. Phải báo riêng phần ứng dụng đã làm và giới hạn còn lại; không nói cả hệ thống chưa làm xong sau mỗi sửa nhỏ.

## 11/12 — Bước 3/6: sửa hợp đồng dữ liệu chấm; NO-GO reviewer, main v30 giữ nguyên

**Vấn đề/ca:** lượt trước R01/R03/R05/R07/R08/R09 bị AI đọc nhầm UTC/khoảng; R09 nhầm `ngo` thành ngô; bảng ngưỡng Weather thiếu trong context; serialized JSON tạo lỗi quote xuống dòng. Sửa ở công cụ nghiên cứu `work_answer_review.py`, không sửa prompt chat/lời phục vụ để chiều điểm. Tên khoa học dùng registry, thời điểm chuyển UTC+7 có kiểm instant, nguồn Weather đưa kèm, quote kiểm trên value giải mã và đường dẫn đúng phạm vi. Chưa có raw/điều kiện thực nghiệm nào được biến thành gold.

**Đo:** cùng9 lời HTTP v29/câu hỏi/clock/Weather/catalogv27; giữ nguyên answer/farm/source cards, giá trị/instant Weather, có ledger9 ca. Khác protocol context/anchor nên không dùng PASS rate trước/sau làm quality gain.49 kiểm phần mềm qua.9 attempts Gemini3.1/0 retry/fallback:6 JSON/3 errors/0 strict valid;42 raw PASS không phải42 nhãn được nhận. R01 lỗi quote raw Markdown có `>` giữa dòng, không tự coi nguồn sai; R02/R06/R07 quote câu hỏi; R03/R05 tạo chuỗi min/max không có ở path samples; R04 ServerError, R08/R09 ClientError. Không lưu mã HTTP ở runner đã chạy nên không gọi chắc429/500; bổ sung safe status diagnostic+6 đối chứng, không gửi lại chỉ để lấy mã/điểm đẹp. Giữ runner đã thực thi khớp hash protocol riêng với mã sau cải tiến log. [RESULTS](../../reports/development/20261211_review_context_finish01/RESULTS.md), [diagnostic](../../reports/development/20261211_review_context_finish01/review_diagnostics.json).

**Khó và lựa chọn:** model có thể trả JSON hợp lệ nhưng gắn bằng chứng sai câu/path; kiểm chuỗi không chứng minh sự thật, nhưng nới kiểm sau nhận FAIL sẽ tạo nhãn giả. Raw FAIL11→0 không nhận cải thiện vì thiếu21 ý kiến và contract đổi. Tất cả invalid/missing giữ nguyên, reviewer không dùng nghiệm thu. Tạo template người chấm9 ca với hash/ô nhãn null, không gửi cho ai/không điền AI. DEV vẫn DEV, expert0, held-out100 chưa tạo; không thay kiểm model bằng độ đúng chuyên gia.

**Nguồn Bước3:** kiểm primary ISHS/Acta2018 về Menang/nảy mầm/8DAS, chưa toàn văn; không chuẩn16DAS Việt Nam. ACIAR thuộc cải dầu/chọn chịu nhiệt, không chuyển sang rau cải lấy lá. QĐ81/2024 Kon Tum đã có registry, không tính nguồn mới; link không khả dụng không dùng search excerpt thay gốc.0 chuẩn riêng tuổi mới/8 bối cảnh33 ca giữ. [Screening](../../reports/development/20261211_review_context_finish01/source_screening.json). Không làm mất ba tầng hoặc thu hẹp vào phân; gói9 phủ năm cây/9 việc đơn, phối hợp không đo reviewer mới mà giữ kết quả frozen56 tương thích.

**Áp dụng/tiếp:** main image457583ee… và hash work_answer/reference_rag/canonical_reference kiểm nguyên; không chat POST mới, không Weather/embedding/Qdrant/model runs mới, không migration hoặc deployment. Công cụ đánh giá thêm được dùng nghiên cứu; reviewer NO_GO, không ngụ ý chất lượng hệ thống đã nghiệm thu. Bước tiếp độc lập vẫn cần người chấm thực hoặc judge bám nguồn đủ contract và nguồn tương thích; không thể tự tạo expert labels bằng code. Weather/shared scorecard v30 được tái sử dụng vì mã phục vụ/input không đổi, không chạy training để thêm chỉ số.

## 11/12 — Bước 3/5–6: kiểm nguồn còn thiếu, sửa kết luận phun và áp dụng main v30

**Lỗi người dùng thấy và nguyên nhân:** v29 liệt kê “Có thể cân nhắc phun trong…” cả giờ trưa chỉ từ các khung ráo; điều kiện tránh nắng/gió/nhãn ở dưới dễ bị hiểu là mọi giờ đó đều nên phun. Phạm vi case gồm17 phun của saved17/http10/http29 và hai HTTP mới lưu từ completion_audit01; phân không phải toàn sản phẩm. Chỉ sửa kết luận so sánh trong `work_answer.py`, không sửa prompt hoặc ngưỡng.

**Cách sửa/lý do khó:** ưu tiên đối chiếu một trong hai khung đại diện khi T/gió/giật/bức xạ cùng không cao hơn, ít nhất một biến thấp hơn, vẫn còn dự báo ráo sau làm. Giữ nguyên số giờ đánh đổi, RH, nhãn và mọi ứng viên; biến trái chiều không tự cho điểm hay xác nhận phun được. Ví dụ http10 so sáng mát hơn với chiều; http29 chiều mát hơn nhưng chỉ còn1 giờ ráo thay4; không giấu đánh đổi để gọi tối ưu. Đây là phép so có điều kiện, không nhãn an toàn sản phẩm.

**Đo và hồi quy:** cùng56/clock/Weather/catalogv27:17 đề xuất phun đổi,39 câu nguyên; giữ nguồn/quote/conditions, tuổi, stage, môi trường, hash Weather và toàn ứng viên. Đủ tưới11/phân8/phun17/gieo9/cấy3/tiêu3/thu3/che3 có chồng câu phối hợp. Cùng9 HTTP v29 và cùng provider order:2 đổi/7 nguyên. Harness đầu so thứ tự mặc định nên thấy khác ở tưới, sửa phép đo giữ đúng order gốc; không sửa sản phẩm theo harness. Focused01 189pass/1 assertion cụm cũ fail; kiểm cuối563pass. Shared100RAG/450Decision giữ16 lệch V3 cũ/0 mới;47 nguyên/28NA/5 latency thấp hơn không suy do sửa code;V4 48/48 và176/176 đối chứng bị chặn. Tác giả tự rà17 đề xuất, không nhận tốt nhất/độc lập. [RESULTS](../../reports/development/20261211_source_limits_review01/RESULTS.md), [paired](../../reports/development/20261211_source_limits_review01/paired56.jsonl).

**Nguồn và giới hạn đã nói cụ thể:** tìm được trang gốc/tóm tắt cải cúc Ukraine, PDF403; tổng nhiệt không là tối ưu không khí cho16/31DAS Việt Nam. Đọc văn bản PDF rau muống nano/amoni:25±2°C/RH70% là buồng thực nghiệm, không tối ưu cạn13DAS. Texas xà lách nhà ươm/ngày–đêm không thay trạng thái ngoài ruộng16/31DAS khi thiếu lịch cấy.0 chuẩn riêng tuổi mới được nhận,8 bối cảnh/33case vẫn giữ; nguồn chung và hướng dẫn đúng việc vẫn trả được. Không kết luận thế giới không có nguồn. [Nguồn](../../reports/development/20261211_source_limits_review01/SOURCE_REVIEW.md), [33 case ID/lý do](../../reports/development/20261211_source_limits_review01/source_dispositions.json).

**Review thực có lỗi:**9 payload mới/9 Gemini3.1 phản hồi/0 retry/fallback, không chạy lại gói56 trước bị chặn.2 receipts qua quote check ban đầu/7 không qua; validator serialize JSON làm lỗi giả xuống dòng. Giữ nguyên, không gọi lại để lấy điểm đẹp.11 FAIL AI:6 nhầm UTC/khoảng giờ,4 nhầm `ngo` thành ngô thay vì Coriandrum,1 đúng là gói chấm thiếu bảng ngưỡng Weather nên không thể chấm nguồn phần đó. Không đổ tất cả cho UTC; không dùng AI PASS làm gold. Audit chứng minh mưa01–03h=0,2mm/06–09h=0,4mm đúng giờ Việt Nam. Setup Docker lỗi quyền ghi trước API được ghi; lỗi print harness sau audit không thay receipts. [Review](../../reports/development/20261211_source_limits_review01/review_summary.json).

**Áp dụng và phụ thuộc tiếp:** mainv30 image457583ee… đã chạy, backend/frontend200;1 API cô lập phân lá+1 API main thuốc đều E5encode/Qdrant/BGE/Gemini/nguồn/message,2attempts/2responses/0 fallback; đây không là2 mẫu chất lượng độc lập. Giữ exact v29 override/image rollback, catalog/index/cache/model nguyên, không migration. [Biên bản](../../reports/development/20261211_source_limits_review01/deployment_final.json). Bản sửa này đã bật; toàn sáu cổng, nguồn riêng tuổi, expert/held-out labels, tối ưu planner/SLA chưa được nhận. Đất chỉ lưu ý quan sát. Việc tiếp theo phải dùng nguồn tương thích và sửa gói chấm trước khi dựa vào AI; không tự tạo gold hoặc gọi test là chất lượng nông học.

## 11/12 — Bước 2/3/5–6: sửa QC đầu vào, quan hệ dữ liệu và khôi phục sau bật Docker; main v29

**Lỗi thực và nguyên nhân:** sau khi bật Docker, backend/Redis chạy nhưng PostgreSQL/Qdrant/MinIO dừng, `/ready` trả 503 `database is not ready`; ba dịch vụ thiếu restart policy. Khôi phục container cũ và đặt `unless-stopped`, giữ volume/image. Probe dữ liệu lỗi xác minh schema giờ nhận RH150%, mưa-1mm, gió-3m/s và inf/NaN; mảng có null/thiếu giờ vẫn có thể báo available. Đây là lỗi hợp đồng dữ liệu, khác thiếu ngưỡng nông học; không được dùng dữ liệu sai để mô tả mưa/nhiệt/gió hoặc khuyên làm việc.

**Thay đổi và vì sao:** `HourlyWeatherPoint` giữ giá trị lỗi là None theo miền định nghĩa/kiểm hữu hạn, không tự đặt dải nhiệt sinh học; normalizer ghi biến thiếu nếu từng giờ thiếu/lỗi, giữ mưa thiếu khác 0. Áp dụng khi validate point từ provider hoặc cache/snapshot. Kiểm rộng còn lộ 33 lỗi graph cũ: hash cha v1 đã đổi khi thêm ba quy tắc gieo, nhưng sáu bản ghi cha của các relation cũ khớp toàn bộ với snapshot niêm phong. Chỉ cập nhật binding sau đối chiếu từng bản ghi; không sửa validator để bỏ kiểm, không thêm cạnh/điều kiện. Graph này là công cụ offline, không được gọi là nguồn RAG mới trong chat. [Phương pháp và kết quả](../../reports/development/20261211_completion_audit01/RESULTS.md), [chẩn đoán binding](../../reports/development/20261211_completion_audit01/graph_binding_diagnosis.json).

**Đo/hồi quy:** baseline cùng 56 ca là work_release_finish01/replay02 và inputs gốc gate_acceptance01/replay01, catalogv27. 56 packet/lời tái biên dịch nguyên, giữ số/nguồn/tuổi/phương án; đây không phải lấy lại raw forecast rồi đo skill. 16 đối chứng QC cùng bộ: baseline02 16 FAIL, sau sửa 16 PASS; 558 kiểm cuối qua. Lượt baseline01 có một lỗi harness gọi sai tên method, đã giữ và sửa trước đo baseline02; focused01 có 33 lỗi binding đã chẩn đoán, không loại chúng để tăng pass. Shared 100 RAG/450 Decision giữ 16 lệch V3/0 mới, 47 metric nguyên/28 NA/5 p95 xấu hơn; không suy nguyên nhân từ tải phát triển hoặc nhận SLA. Weather CSV nguyên byte; contract V4 48/48, 176/176 đối chứng bị chặn, hai ca không packet ghi riêng.

**Runtime và lỗi giữ lại:** 9 POST trên cùng image v29 đủ năm cây, tưới/phân/thuốc/phân lá/gieo/cấy/tiêu/thu/che; 9 giữ nguồn/message/Gemini, 8 primary RAG. `cai_xanh_fertigation` có `HYBRID_RETRIEVAL_UNAVAILABLE/ResponseHandlingException`; log Qdrant có query12,078s, vượt client10s, phù hợp giả thuyết timeout nhưng không có inner exception để khẳng định tuyệt đối. Không tăng timeout hoặc xóa ca lỗi để báo đạt. Kiểm lại đúng câu trên cùng image: query embedding cache hit, Qdrant/BGE thành công, nguồn giữ đúng. Audit đầu KeyError vì giả định mọi trace có E5 flag được giữ; audit02 dùng trạng thái có thật, không điền mặc định PASS. Sau áp dụng, một smoke main có E5 encode/Qdrant/BGE/Gemini thật. Tổng 11 POST (9 câu khác nhau +2 lượt lặp), 10 primary RAG thành công/1 fallback, 9 lượt có E5 encode được ghi/1 query cache hit/1 thiếu trace chi tiết, 11 Gemini phản hồi hợp lệ/12 attempts/1 primary lỗi dùng model dự phòng. Gemini sắp ID câu đã kiểm, không là chấm độc lập. [Trace đầu](../../reports/development/20261211_completion_audit01/runtime_provider02/summary.json), [kiểm lại](../../reports/development/20261211_completion_audit01/runtime_recovery01/summary.json), [main](../../reports/development/20261211_completion_audit01/runtime_main01/summary.json).

**Dữ liệu khó và phần còn thiếu:** tìm thêm 6 hồ sơ nguồn/đầu mối, chưa có nguồn phù hợp mới để đóng 8 bối cảnh. Cải xanh CTU16 NSKT sau cấy không phải16 DAS; ngò NFT hai tuần sau nảy mầm/24°C là điều kiện thực nghiệm; xà lách27DAS/ươm không định nghĩa stage16/31DAS ngoài ruộng. Hai đầu mối không đủ bản gốc vẫn NOT_VERIFIABLE/DISCOVERY_ONLY. [Nguồn và lý do](../../reports/development/20261211_completion_audit01/SOURCE_REVIEW.md). Giữ 33 ca thiếu/14 ước tính có nguồn/9 không context, không biến nguồn chung thành riêng tuổi. Không thêm data vào catalog vì chưa qua nhận nguồn; thay đổi dữ liệu vòng này chỉ là binding có kiểm, không phải mở một bộ ngưỡng mới.

**Áp dụng/handoff:** main **v29/catalogv27/index delta**, 8000/8080 200, không migration, rollback v28 giữ tại hồ sơ mới; thay trạng thái v28 ở trên các mục lịch sử. Đã hoàn thành sửa QC và khôi phục có phạm vi; toàn sáu cổng, chất lượng độc lập/held-out và SLA giữ chưa đạt/chưa đo như protocol, không báo toàn hệ thống tốt nhất. Tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp đều có trong frozen56; HTTP vòng này đo 9 việc đơn, phối hợp chỉ kế thừa frozen phù hợp. Đất chỉ lưu ý quan sát. [Điều kiện hoàn thành từng phần](../../reports/development/20261211_completion_audit01/COMPLETION.md), [biên bản main](../../reports/development/20261211_completion_audit01/deployment_final.json).

## 11/12 — Bước 6 / diễn đạt, provider và áp dụng: main đã phục vụ v28

**Lỗi và nguyên nhân:** đọc lại đủ 56 ca theo nguồn cho thấy kết luận phun lặp từng giờ rồi lặp bảng, tưới mở bằng lý do nhiệt thay lời khuyên, và ba ca gieo ngò chỉ nói chuẩn bị dù có phương pháp đúng phạm vi. Phạm vi nhiệt/ẩm chung chưa được gọi tên nhất quán ngoài phun. Đây là lỗi tổng hợp/trình bày, không phải thiếu keyword hoặc cần huấn luyện lại Weather/E5/BGE. Cần giữ điều kiện thật: nhiệt cao không tự xác nhận thiếu nước, giờ ráo không thay nhãn thuốc hoặc lịch bón, mốc tuổi chung không thành tối ưu riêng theo giai đoạn.

**Thay đổi và bằng chứng:** `work_answer.py` gom đúng các ứng viên phun liền nhau trong kết luận; không lấp khoảng trống hoặc thay bảng từng giờ/scoring. Đặt điều kiện tưới trước nhiệt, ghi rõ tham chiếu chung ở mọi việc. Chỉ làm rõ đề xuất gieo nếu có WORK_CARE đã rà đúng cây/hệ/mục đích, giờ ráo và căn cứ thoát nước; giữ nguồn phương pháp/rủi ro. `test_operational_work_answer.py` thêm 4 kiểm helper/scope có tham số; `compose.work-advice.yaml` chọn đúng image/catalog/index/cache đã kiểm. Không sửa prompt, threshold, source data, SQL/schema, corpus/chunking hoặc model Weather. [Hồ sơ](../../reports/development/20261211_work_release_finish01/RESULTS.md), [lời API thực](../../reports/development/20261211_work_release_finish01/QUICK_PREVIEW.md), [trước/sau đóng băng](../../reports/development/20261211_work_release_finish01/replay02/pairs.jsonl).

**Paired và tự rà:** baseline foliar_retrieval_finish01/wording_final05, cùng 56 ID ghép/clock/Weather/catalog v27; 50 lời đổi/6 nguyên, 56 bảo toàn số, tuổi/stage, nguồn/quote/điều kiện, phương án và các phép so. `http10/pesticide` so sáng/chiều giữ 2,9°C và giờ ráo; `saved17/irrigation` nêu tưới khi cần nước trước lý do nóng; `saved17/sowing`, `http10/sowing`, `http29/ngo_sowing` thêm kết luận có điều kiện gắn phương pháp. Lịch ngò thúc hai 17–20 ngày không bị đổi để tưới sớm. 253 kiểm cuối đạt, một cảnh báo SQLAlchemy cũ. Codex tác giả tự rà đủ 7 tiêu chí/56 câu cả trước và sau: 28 rõ/hữu ích hơn trong phạm vi đã rà, 22 chỉ rõ phạm vi chung, 6 nguyên, không quan sát ca kém hơn trong phạm vi này. Nhãn không mù, không chuyên gia/độc lập; 392 nhận xét mỗi bản không là accuracy. `http10/outlook15` giữ NOT_VERIFIABLE cho hữu ích cả horizon thiếu phần; 33 ca nguồn riêng giai đoạn vẫn thiếu, 14 ước tính/9 không context không đổi. [Ledger tự rà](../../reports/development/20261211_work_release_finish01/author_ratings.jsonl).

**Provider/RAG/vận hành thực:** trước đổi 35/35 API đủ năm cây và toàn nhóm việc giữ mọi atom, Weather hash, quote/điều kiện, source card và message lưu DB. SQL READ ONLY xác minh 35/35 E5 query encode/Qdrant/BGE, 0 query cache hit; 5 cây phân lá lấy đúng hai reviewed references, không nâng thành fact canonical. Gemini Interactions thật có 38 attempts: 35 phản hồi hợp lệ, 3 attempts primary lỗi rồi fallback phản hồi; 32 câu dùng 3.1-flash-lite và 3 dùng 3.5-flash-lite. Khác các vòng key rỗng: lần này key được giữ trong process environment và SDK auth, không ghi vào payload/báo cáo, không gửi lại gói review bị chặn. Gemini sắp ID câu đã kiểm, không tự tạo nội dung nông học. Sau đổi main 2/2 smoke tưới/phân lá có RAG/Gemini thật và bảo toàn nguồn, không lỗi; tổng 40 attempts/37 phản hồi hợp lệ/3 lỗi, dưới budget 80. Không gọi hai smoke là đo lại toàn 35 hoặc review độc lập. [Trace trước](../../reports/development/20261211_work_release_finish01/runtime_provider01/summary.json), [sau](../../reports/development/20261211_work_release_finish01/runtime_main01/summary.json).

**Hồi quy/giới hạn:** shared run 100 RAG/450 Decision, 16 lệch V3 cũ và 0 mới; audit V4 48/48, đối chứng mất nguồn 176/176, 2 ca làm rõ loại có lý do. Giữ nguyên NO_GO cũ, không hạ chuẩn để nhận toàn hệ thống đạt. 47 metric nguyên/28 NA; 3 p95 thấp và 2 p95 cao có tải API đồng thời. Hai tăng là rag_only 201,352→219,925 ms và weather_only 93,518→144,387 ms; không nhận nguyên nhân/SLA hoặc tốc độ chung tốt hơn. Weather CSV nguyên byte, không training hoặc gain forecast. Guard startup 8014 hết trước preload hoàn tất nhưng sau đó ready 200; probe nhóm tưới sai do PowerShell encoding được sửa và giữ bản probe. Các lần trung gian trong RESULTS, không che failed attempts hoặc cộng test lặp.

**Quyết định áp dụng và handoff:** GO_SCOPED_LOCAL_PATCH đã thực hiện: **main image v28/catalog v27/index work delta**, code hash khớp image đã kiểm, 8000/8080 ready 200, hai provider smoke đạt, không migration. V27/override cũ giữ để rollback, container thử 8014 đã dọn, không xóa volume. [Biên bản cuối](../../reports/development/20261211_work_release_finish01/deployment_final.json). Bốn việc của FINISH_PLAN đã làm cho bản sửa local này, thay trạng thái “chưa bật” lịch sử. Phần phụ thuộc khoa học còn lại là tám bối cảnh nguồn theo tuổi và đánh giá độc lập/phạm vi sáu cổng đã khóa; không biến nguồn chung thành riêng tuổi hoặc nhận best answer. Giữ đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp; đất chỉ nhắc quan sát, không bắt đo. Không tự mở lại vòng tìm nguồn chung chung để ngăn bản công việc đã có căn cứ đang phục vụ.

## 11/12 — Bước 6 / bảo toàn nguồn: chẩn đoán đủ 16 ca V3 không khớp

**Lỗi/giả thuyết cần phân biệt:** scorecard còn 16 `source_text_present=False` bị dùng như lý do thiếu nguồn cho lời đáp, nhưng chưa có phân loại từng câu. Đọc lại 100 output component của foliar_retrieval_finish01/system02, xét 50 canonical_reference gồm 48 packet và 2 ca làm rõ. Xác minh nguồn và chạy công cụ contract-audit hiện có trên cùng dữ liệu, không SQL/chat/model mới. [Biên bản](../../reports/development/20261211_source_contract_resolution01/RESULTS.md), [16 câu với ví dụ](../../reports/development/20261211_source_contract_resolution01/CASES.md), [đoạn yêu cầu và công khai](../../reports/development/20261211_source_contract_resolution01/case_diagnoses.jsonl).

**Nguyên nhân xác minh:** 7 ca đảo các cặp cách viết hiển thị đã khai báo thì V3 khớp trở lại; 4 ca còn có chuẩn hóa mốc DAS thành ngày sau gieo hoặc bỏ chữ viết tắt dư; 5 ca gom phạm vi giống nhau thành ghi chú chung vẫn nêu chủ sở hữu trích dẫn. `ngo-06` giữ “15 ngày sau gieo” thay “15 DAS”; `xa_lach-08` bỏ `(DAS)` trùng với câu đã viết rõ ngày sau gieo, không đổi sang ngày sau cấy; `cai_xanh-07` giữ phần phạm vi với các nguồn [1]/[3] và [2]/[4]. V4 kiểm nội dung công khai, không dùng bản expected/original_sections nội bộ để thay. Khó vì phép kiểm nguyên đoạn và kiểm từng nội dung/điều kiện trả kết quả khác sau trình bày dễ đọc; không được chữa bằng chèn văn bản trùng hoặc đổi nhãn thiếu thành đúng.

**Phép đo/giới hạn:** V3 vẫn 32/48 với 16 không khớp; V4 48/48; 176/176 đối chứng mất/sai nguồn bị chặn, 0 chấp nhận sai trong bộ này; 2 ca làm rõ loại có lý do. Kết quả trùng audit tương thích trước, không có cải thiện lời đáp mới hoặc gain 32→48. Không thay sáu cổng hoặc NO_GO cũ, không nhãn độc lập/Weather skill/held-out; không gộp cohort 50 này với 56 câu đáp/35 HTTP. Bản phân loại cuối 7/4/5 sửa giả thuyết ban đầu “còn lại đều gom phạm vi” bị assertion bác tại xa_lach-08; KeyError probe ở ca làm rõ không có trường được sửa bằng đúng 16 ID khóa, không loại ca khó. Chi tiết lỗi công cụ trong RESULTS.

**Quyết định:** đóng chẩn đoán 16 lệch bảo toàn theo phạm vi phần mềm; không quan sát thiếu atom/điều kiện theo V4 nên không đổi code sản phẩm/validator/dữ liệu hoặc chèn đoạn lặp. Nhánh canonical_reference có thể dùng khi hourly work không áp dụng, không nói nó hoàn toàn không liên quan chat. Main v27/catalog v25 và candidate v28-rc1 nguyên. Phụ thuộc kế: phần rà lời 56 câu của mục 2; kiểm nhánh Gemini/fallback mục 3; áp dụng và xác minh mục 4. Không nhận toàn Bước 6 hoặc chất lượng lời khuyên đã đạt từ phép kiểm nguồn này.

## 11/12 — Bước 6: đóng gói một bản cuối và làm rõ đường áp dụng

**Lỗi người dùng thấy:** nhiều lượt đã sửa nhưng lời báo kết thúc vẫn là “chưa bật/chưa đủ căn cứ”, không phân biệt khả năng tư vấn đang có, thiếu nguồn cho nhận định nào và công việc vận hành nào chưa kiểm. Nhận định cần sửa: dùng 33 ca thiếu nguồn giai đoạn riêng như một lý do bao trùm cho việc không áp dụng mọi sửa chữa. Xác minh `work_answer.py`: giai đoạn chưa biết không chặn mọi khuyến nghị; nguồn chung vẫn được đối chiếu đúng phạm vi. Kiểm lại nguyên 56 packet của foliar_retrieval_finish01/wording_final05: 33 MISSING_EVIDENCE/14 RESOLVED/9 không context; 56 có khuyến nghị và ledger bảo toàn đạt. Đây là kiểm hiện diện/định danh, không chấm đúng nông học hoặc nhận đủ ba tầng.

**Thay đổi được chọn và lý do:** không sửa prompt, ngưỡng, planner hoặc nguồn. Đóng bốn tệp mã cuối đã kiểm vào image `work-advice-v28-rc1`, kiểm 35 API đủ năm cây/các nhóm việc trên một image thay vì ghép các lượt khác phiên bản. Mã trong image không bị source bind mount đè; catalogv27/index delta giữ nguyên. [Hồ sơ](../../reports/development/20261211_release_readiness01/RESULTS.md), [đường kết thúc](../../reports/development/20261211_release_readiness01/FINISH_PLAN.md), [ledger 56 ca](../../reports/development/20261211_release_readiness01/case_readiness.csv) và [lời API](../../reports/development/20261211_release_readiness01/http01/ACTUAL_ANSWERS.md). Đã xác minh 246 tệp niêm phong vòng trước, không sửa báo cáo cũ, không dùng held-out.

**Đo và giới hạn:** 35/35 câu qua kiểm packet/Weather/atom/quote/điều kiện/công khai nguồn/lưu DB; SQL READ ONLY xác minh 35/35 E5 query encode, Qdrant, BGE, 0 query cache hit, 0 primary trống. Tất cả cùng image; không retry câu chat, không thêm câu vào bộ 56 đóng băng. Forecast hiện hành có thể khác nên không so chất lượng trước/sau từ lượt HTTP này. Không sửa mã sản phẩm nên tái dùng kiểm phần mềm/paired phù hợp đã lưu; không nhận test mới, nhãn nông học mới hoặc Weather skill. Cả 35 dùng khóa Gemini rỗng và lời máy chủ; main có khóa Gemini và có đường gọi khâu sắp atom. Kiểm fallback không đóng phần provider thật. Khác biệt này được ghi cụ thể trong kế hoạch, không gọi thành thiếu dữ liệu cây.

**Vì sao khó và quyết định:** tuổi sinh học, lịch bón, DAS/DAT, nhiệt không khí/vùng rễ và nguồn chung/riêng vẫn khác nhau; không tự tạo chuẩn để giải quyết áp lực bật bản mới. Đồng thời, một cổng khoa học đầy đủ không đồng nghĩa mọi bản sửa có nguồn đều phải chờ đủ dữ liệu mọi tuổi. Giữ sáu cổng và tám hồ sơ thiếu, tách quyết định áp dụng có phạm vi. Hồ sơ mới khóa bốn việc để kết thúc: image/API; phân loại16 lỗi source_text_present V3 và rà lời56; kiểm cấu hình provider định dùng; áp dụng/xác minh/rollback. Vòng này đóng việc image/API, không tuyên bố đóng ba việc còn lại. Main v27/catalogv25 giữ nguyên; không đổi cấu hình, schema, corpus hay model; nguồn/nhãn thiếu không bị chuyển thành PASS. Đây là trạng thái hiện hành thay chỉ dẫn “tìm thêm rồi mới bật” chung chung của các mục lịch sử.

## 11/12 — Bước 3–4 và 6: đã đo tuyến phân lá và sửa lời phun tới API

Mục này cập nhật tiến độ trung gian “đang kiểm tích hợp” bên dưới. [Biên bản và số đo](../../reports/development/20261211_foliar_retrieval_finish01/RESULTS.md), [nguồn giữ/bỏ](../../reports/development/20261211_foliar_retrieval_finish01/SOURCE_REVIEW.md), [lời thực](../../reports/development/20261211_foliar_retrieval_finish01/QUICK_PREVIEW.md). Baseline là gate_acceptance01/candidate05, cùng56 ca DEV, clock, Weather và catalogv27; mainv27/catalogv25 không đổi. Không chạm held-out.

**Lỗi xác minh và nguyên nhân:**8 ca frozen phân lá (saved17/foliar, saved17/cai_cuc_foliar, http10/foliar, năm ca http29/*_foliar) không có primary eligible rows dù work catalog đã có nguồn. Không phải E5/BGE hỏng hoặc chỉ thiếu keyword. Nguồn review nằm ngoài quần thể index canonical, cần nối projection đúng scope thay vì nới bón gốc.20 row gồm5 cây ×2 vật tư ×2 vai trò, index mới riêng; không nhập fact canonical, không ghi SQL hoặc xóa/nhúng lại collection cũ. fact_ids rỗng và nhãn SOURCE_REFERENCE_REVIEWED_WORK giữ rõ thẩm quyền tham khảo. Delta chỉ bù nhánh primary trống, không cạnh tranh vào tập vốn có nguồn.

**Phép đo:**tác giả khóa hai source roles cần cho8 câu phân lá trước đo, ghi rowID và lý do;không tự nhận gold chuyên gia. Recall@6 của đúng2 mục tiêu0→1,8/8 lấy đủ;48 xếp hạng trước có nguồn giữ nguyên. Lượt giữa sort lại các hit bằng điểm làm đổi http29/ngo_fertigation và http29/cai_cuc_sowing;đã sửa giữ thứ tự Qdrant, thêm test và rerun10 ca (8 thiếu+2 bằngđiểm), tái sử dụng46 phép đo tương thích được ghi từng dòng. Không nhận56 dòng cuối là56 query mới hoặc can thiệp index là gain thuật toán cùng quần thể.

**Lời người đọc:**17 ca có phun đổi,39 nguyên; giữ số/tuổi/stage/quote/điều kiện/ứng viên56/56. Nêu giờ cân nhắc và lý do gần kết luận; mỗi khung giữ T/RH/gió/giật/bức xạ/khoảng ráo, bỏ phần nhắc nhãn/số bị lặp. Hai cahttp10 trước so hai giờ sáng liền nhau;cuối so06–07 với15–16: cùng2 giờ ráo nhưng chiều nóng hơn2,9°C và gió/bức xạ cao hơn. Câu phối hợp giữ hướng dẫn nước làm ướt cây sau phun có thể rửa trôi;không tự đặt thứ tự/chờ. Trường reader_comparison chỉ trình bày, không thay planner. Tự rà giữa vòng14 tốt/3 được-mất được giữ;cuối đọc lại17 cặp rõ hơn trong phạm vi nguồn,39 nguyên,không là best answer/chuyên gia hoặc phép đo ngoài ruộng. Độ dài không phải điểm chất lượng.

**Vì sao dữ liệu giai đoạn khó:**8 URL mới được khảo sát sau discovery không whitelist;6 raw/2 TLSfail giữ lại. PDFTNU bảng1 thật sự làNFT với cải xanh3 lá13 DAS/5 lá19 DAS;không nội suy16 DAS ngoài ruộng. Nguồn ngò dùng17 DASđể chuyển thủy canh và xử lý nhiệt vùng rễ;không là tối ưu nhiệt không khí của ngò14/16 DASngoài đồng. XàláchS39/buồng tăng trưởng/DAP,microgreenrau muống10 ngày,quy trìnhươmcấy và bài tổngquan cải cúc chưa cóprimaryđịnh danh không lấp các bối cảnh này.0 nguồn stage mới nhận;33 ca/8 bối cảnh vẫn thiếu,14 ước tính cónguồn/9 không có context nguyên. Khảo sát hữu hạn không chứng minh không có tài liệu ở đâu khác. Đây là lý do không thay bằng prompt hoặc tự điền ngưỡng. Đất chỉ là lưu ý quan sát.

**Kiểm tích hợp và giới hạn:**1101 test rộng ở bản trước chỉnh trace/trình bày cuối;249 test hai module nguồn/lời cuối qua, các tập chồng nhau.35 API đủ nhóm +8 trace cuối +3 lời cuối:46/46 POST giữ packet/quote/điều kiện/message;SQL READ ONLY xác minh46 E5 encode/46 Qdrant/46 BGE,không còn nhánh trống trong bộ này.0 call Gemini vì key rỗng ở container thử;không gọi fallback là generation thành công. Trace cấp trên ban đầu ghi tên canonical dù query delta,đã sửa và kiểm trên lượt cuối;không chỉ dựa module có tồn tại. Public claims giữ view/interpretation/fact_ids,không giữ field nội bộ reference_projection;harness audit sửa đúng DTO thay vì đổi DB để qua.

Sharedsystem02:100 RAG/450 Decision,80 metric,16 bất đồng V3 cũ/0 mới;47 nguyên/28 NA/2 p95 tốt/3 p95 xấu có tải đồng thời,không suy nhân quả/SLA. Weather CSV nguyên byte,không training. system01 INCOMPLETE do guard bất biến trong lúc có sửa mã được giữ,không thành kết quả đo. Mọi lỗi/rawresponse/bản trung gian có trong HARNESS_FAILURES.md và manifest.

**Quyết định áp dụng:**nhận mã/index thử theo phạm vi đã kiểm;chưa bật main. Hash container8012 khớp accepted_identity,đã dọn;8000/8080 đều200,main image v27/catalog v25 nguyên. Bước4 thiếu đường phânlá đã sửa có số đo;không nhận toàn G3/G4/G5/G6 đạt vì còn nguồn stage riêng,nhãn độc lập/phạmvi vận hành và16 bất đồngV3 đã biết. Việc tiếp vẫn trong danh sách này,không bổ sung một cổng mới sau khi báo “xong”.

## 11/12 — Bước 3–4 và 6: bổ sung đường truy xuất nguồn công việc, đang kiểm tích hợp

Hồ sơ mới reports/development/20261211_foliar_retrieval_finish01, baseline gate_acceptance01/candidate05, cùng56 câu DEV/clock/Weather và catalogv27; mainv27/catalogv25 chưa đổi. Kho đã có hướng dẫn phân lá nhưng primary chỉ mục canonical không chứa chúng, nên8câu frozen và5cây API không có eligible reference. Đây là lỗi nối dữ liệu, không phải mô hình không hiểu nghĩa hoặc cần nới scope bón gốc.

Thêm projection riêng cho GENERAL_MATERIAL_GUIDANCE đã rà, giữ quote/điều kiện/cây/vật tư và fact_ids rỗng, nhãn khôngcanonical. Collection delta20row (10phânlá/10thuốc) mới; không re-embed corpus cũ, không ghi SQL, không sửa canonical. Khi primary có nguồn thì giữ nguyên candidate population; delta chỉ bù nhánh trống. BM25/E5/Qdrant/RRF/BGE dùng đúng nguồn đủscope. Config rag_work_reference_index_path mặc địnhNone, chưa bật phục vụ. Builder/renderer/sourcebinding và66test nguồn qua; đo56câu trước/sau đang chạy.

Bước3 khảo sát8URL mới theo chủ đề, không domainwhitelist:6rawresponse/2TLSfail được lưu. PDFTNU có6byteBOM trướcheader được giữ bảnraw và tạo bảninspection riêng; ảnhbảng1 xác nhận mốc13/19DAS là trongNFT. Các nguồn ngò vùngrễ, rau muốngmicrogreen, xàláchS39/nhàkính và quy trìnhươmcấy không được chuyển thành ngưỡng riêng cho16/31DAStrồngcạn. Bài tổngquan cải cúc chưa truy được primaryđịnh danh cho khoảngstage.0nguồn stage mới được nhận;33ca/8bốicảnh vẫnthiếu, không tuyên bố không cónguồn ởmọinơi. Lý do từngnguồn trong SOURCE_REVIEW.md, stage_source_review.json.

Bước6 đang sửa17lời cóphun (16solo+1kếthợp): bỏ nhắc điều kiệntrùng, chuyển so sánh giờ/thời tiết lên cạnh kếtluận, giữ mọi ứngviên và dữkiện/quote/điềukiện. Phần mềm rộng1100pass ởbản trước chỉnh lời cuốicùng; chưa lấy số này đóngcổng. Kiểm cuối/API/scorecard sẽ ghi trong hồsơ mới; phục vụvẫn giữ nguyên.


## 11/12 — Bước 1–6: kết quả cuối vòng, không nhận toàn hệ thống đạt

Mục này thay nhận định “đang nghiệm thu” bên dưới; giữ các entry cũ làm lịch sử. Hồ sơ [20261211_gate_acceptance01/RESULTS.md](../../reports/development/20261211_gate_acceptance01/RESULTS.md), [GATES.md](../../reports/development/20261211_gate_acceptance01/GATES.md), [lời API thực](../../reports/development/20261211_gate_acceptance01/ACTUAL_ANSWERS.md). Baseline294 tệp và catalogv25 được xác minh lại không đổi. 56 ca DEV/clock/Weather giữ nguyên, không chạm held-out. Toàn bộ bảy tiêu chí được tự rà cho cả hai bản,392 nhận xét mỗi bản; Codex tác giả không mù/không chuyên gia, không có review Gemini thực.

**Lỗi người đọc và nguồn:** http29/ngo_sowing cùng bốn ca gieo/outlook khác đã có căn cứ tiêu nước nhưng thiếu thao tác gieo; nhập core-sow-ngo-method từ CTU vào WORK_CARE, giữ quy trình chính, không lấy lịch thu hạt/liều cũ. saved17/fertigation, http10/fertigation, http29/ngo_fertigation được ghi rõ cửa sổ lần bón thứ hai, không biến thành lệnh cấm mọi lần bón. 16 ca chỉ hỏi phun lẫn giờ ráo chung và giờ phun đã xét; bỏ tổng quan trùng nhưng giữ candidates/gió giật/bức xạ/rainfast và bản gốc trong presentation_edits. saved17/combined_spray_water gắn rõ tổng quan thuộc tưới. http10/outlook15 trả phần phân cấp24 h đã biết trong horizon thiếu phần; không giả các giờ vắng khô. Parser “để gieo” được kiểm cùng câu tuổi “gieo được N ngày” để không lẫn công việc.

**Dữ liệu:**59 metadata sửa chương (25 cải xanh/19 ngò/14 rau muống/1 xà lách),0 lời đổi chỉ do metadata;1 bản ghi thao tác gieo bổ sung,5 ca dùng thêm nguồn. Nguồn PDF cần đoạn trích nguyên văn đúng phía heading vì cùng trang có hai cây; metadata theo số trang/crop không đủ. Không thay canonical SQL/index. Cây lấy lá khác lấy hạt, DAS khác DAT, nhiệt/RH chung khác môi trường riêng giai đoạn; đây là nguyên nhân khó, không chữa bằng prompt hoặc tự điền ngưỡng. 33 ca thiếu vẫn33, thuộc8 bối cảnh;14 stage ước tính,9 khôngcontext. Hồ sơ thiếu không làm cổng đầy đủ theo tuổi đạt.

**Phép so và hồi quy:** candidate05 giữ56/56 số/Weather/tuổi/stage/sourcequote/điều kiện/ứng viên. 25 lời đổi/31 nguyên;5 thay đổi do kho và21 do diễn đạt, có1 chồng. Tự rà toàn lời9 tốt hơn,16 được-mất,31 nguyên;16 lời phun vẫn nặng số. Ledger hẹp392 PASS sau không thay đánh giá toàn lời hoặc cổng giai đoạn. 908 test cuối đạt; lỗi mấtWORK_CARE do tái dùng atom ID phát hiện trong lượt giữa đã sửa và giữ log. Telemetry4 scenario stub trước0/4 sau 4/4, giữ log lỗi/hủy riêng call, chưa phải provider thật.

**Tích hợp:**33/33 API cuối đủ nhóm +2/2 probe phối hợp/ý định; tổng68 POST gồm lượt trước, không phải68 mẫu độc lập. Gemini key rỗng trong container thử,0 outcall. SQL READ ONLY xác minh58/68 E5/Qdrant/BGE;10 lượt phân lá của cả5 cây ghi NO_SCOPE_ELIGIBLE_REFERENCE_ROWS. Phát hiện này mở rộng nhận định cũ “chỉ ngò” thành cả5 cây; nguồn work catalog vẫn được dùng, không sửa scope sang bón gốc để ép có dense hits.

Shared100 RAG/450 Decision:16 bất đồngV3 cũ,0 mới;47 metric nguyên/28 NA/5 p95 tốt hơn với tải phát triển đồng thời, không nhận nguyên nhân hoặc SLA;Weather CSV nguyên byte. V4 audit48 đủscope/2 loại;176 knownloss bị chặn, không đổi chuẩn V3 để báo hệ thống tốt hơn. Automatic approval từ chối56 gói review trước process,0 payload; giữ gói và dùng tự rà tác giả, không vượt chặn.

**Áp dụng:** NO-GO toàn hệ thống, chưa đổi main imagev27/catalogv25. Hash mã/catalog ứng viên khớp khi kiểm trong 8011; container thử đã dọn, main8000/frontend8080 đều200. Việc tiếp theo đã khóa: nguồn phù hợp cho8 bối cảnh tuổi; evidence labels/primaryscope phân lá; sửa16 lời phun và kiểm lại toàn lời; xác minh provider thật khi được phép thực thi. Không nhận toàn G2/G3/G4/G5/G6 đạt từ908 test hoặc HTTP200. Tất cả thiếu/ca lỗi/phương pháp giữ ở report, không có “xong” rồi mới đưa ra một thiếu mới.

## 11/12 — Bước 1–6: thực thi cổng, metadata nguồn và telemetry (đang nghiệm thu)

Đầu ra hiện hành: `reports/development/20261211_gate_acceptance01/`. Đã đọc plan,
scope và vòng mới nhất trước khi sửa. Giữ nguyên 56 DEV/clock/Weather baseline
v27/catalog v25; kiểm đủ 294 tệp manifest cũ và hash sáu tệp mã/kho. Replay01
khôi phục đúng 56 packet/lời, kiểm mưa không âm/không chồng/đúng cửa sổ, từng
khoảng ráo thực sự có đủ mưa 0, delta nhiệt/ẩm và quote hash. 854 test baseline đạt.
Không nhận đây là forecast skill hoặc semantic accuracy.

**Bước 3–4, lỗi nguồn cụ thể:** rà catalog thấy tiêu đề chương cải cúc bị gắn
cho ngò/cải xanh/rau muống; chương xà lách kết thúc ở nửa đầu trang 262 bị rule
page-exclusive bỏ qua. Đã đọc ảnh các trang ranh giới trong PDF gốc đã khóa.
Trang 210 có cuối rau muống rồi bắt đầu cải canh; 213 cuối cải canh rồi cải chíp;
223 cuối cải bẹ rồi cải làn; 418 cuối húng rồi ngò; 421 cuối ngò rồi mùi tàu;
262 cuối xà lách rồi rau dền. Do đó không được sửa tên chỉ theo crop hoặc số trang.
Thêm bốn section review có raw/text/span/hash, đổi rule xà lách sang kiểm literal
excerpt ở đúng phía tiêu đề. Builder kiểm nguồn và xuất v26: vẫn 2074 hàng,
59 hàng metadata đổi (25 cải xanh,19 ngò,14 rau muống,1 xà lách), không thay quote,
source identity hoặc liều/ngưỡng. 8 ca kiểm metadata/biên đạt. Tiêu đề PDF thực tế
của rau mùi có lặp “SẢN XUẤT”; giữ nguyên heading làm căn cứ. Không sửa dữ liệu
canonical gốc, SQL hoặc chỉ mục vector. Cần đối chiếu lời cuối trước áp dụng.

**Bước 6, lỗi trace:** nhánh lỗi arranger bỏ attempt_log, nhánh thành công lấy
cả lịch sử client nên có thể cộng lần hiểu câu hỏi vào lần diễn đạt. Sửa lưu slice
log của riêng call; giữ loại lỗi/code, không lộ message; thiếu instrumentation là
null/unknown. Khi request bị hủy, lưu STARTED và truyền tiếp CancelledError, không
tự retry. Bốn scenario cùng packet/provider stub trước0/4 đúng hợp đồng, sau4/4;
không phải bốn lần Gemini thật. 171 test module work sau sửa đạt. Đồng thời lead
mốc bón có phase được gắn rõ “Riêng bón thúc lần hai…”; đây là mốc của lần bón
được trích, không xác nhận đã bón lần một hay cấm toàn bộ bón phân của cây.

**Các lỗi và giới hạn giữ lại:** chạy scorecard ngay trong image dừng trước đo vì
image không chứa README/AGENTS; thư mục output rỗng được lưu, không bịa failure
marker. Chạy lại bằng container dùng workspace read-only, PostgreSQL READ ONLY:
100RAG/450Decision, vẫn16 bất đồng V3; không sửa nhãn để lấy PASS. Lượt chấm bảy
tiêu chí cho56 gói đã chuẩn bị và niêm phong bị automatic approval review từ chối
trước tạo process vì yêu cầu xác nhận riêng gói56; 0request gửi. Giữ nguyên gói,
chuyển sang Codex tự rà tại máy, không vòng qua chặn hoặc gọi đây là nhãn Gemini.
Không nhận nhãn tác giả là độc lập/chuyên gia. 33 ca thiếu stage riêng vẫn là thiếu.
Quyết định hiện tại: chưa đổi serving, chưa đóng toàn cổng; tiếp paired replay,
rà toàn lời và kiểm tích hợp ứng viên. Báo cáo cũ bất biến.

## 10/12 — Bước 1–6: khóa lại cổng nghiệm thu, chưa thêm một kết quả cải thiện

**Lỗi người dùng thấy:** nhiều lần báo xong một bản sửa rồi mới nêu nguồn, quyết
định hoặc chất lượng lời đáp còn thiếu; trạng thái từng bản local dễ bị hiểu là
toàn hệ thống đã đạt. Nguyên nhân quy trình đã xác minh: kế hoạch tích lũy nhiều
“tiếp theo” lịch sử, trong khi cổng toàn hệ thống chưa có biên bản đóng. Việc triển
khai v27/catalog v25 là scoped adoption; không phải chấm xong toàn lời.

Đã thêm [kế hoạch nghiệm thu hiện hành](AGRO_WEATHER_DECISION_PLAN.md#1012--kế-hoạch-nghiệm-thu-hiện-hành-qua-từng-cổng-không-chốt-từ-bản-sửa-riêng)
ở đầu plan, thay ưu tiên và bảng PROPOSED lịch sử bằng sáu cổng có đầu ra, phép đo,
điều kiện đạt và trạng thái. Giữ nguyên báo cáo niêm phong. Thay đổi protocol công
khai: nghiệm thu cuối toàn 56 câu development hiện hành, 392 mục rubric mỗi bản,
thay phạm vi 50 câu/350 mục dự kiến cũ; chưa có nhãn mới, không gọi 56 câu held-out.
Đầu vào baseline tiếp theo là v27/catalog v25 và replay05/pairs.jsonl của
`20261210_work_gap_completion01`; dữ liệu thêm được tách khỏi thay đổi thuật toán.

Các tồn đọng đã đưa vào kế hoạch từ đầu: 33 ca thiếu nguồn tuổi–stage; đánh giá
evidence coverage và ca ngò phân lá thiếu primary reference đúng scope; kiểm
Decision đủ nhóm; rà toàn lời; 16 bất đồng V3; telemetry 6 trace lỗi provider.
Không dùng phân loại “thiếu” để đạt cổng đầy đủ theo tuổi; không tự tạo stage,
ngưỡng nắng gắt, liều hay thời gian tránh mưa. Khó vì tài liệu mô tả tuổi quản lý,
gốc tuổi và đại lượng khác nhau, không phải một bảng chuẩn chung đã có mà AI
chỉ cần đọc số. Giữ nguồn chung ở đúng mức giúp tư vấn hữu ích nhưng không lấp
được yêu cầu tối ưu riêng theo tuổi. Đất vẫn chỉ là lưu ý quan sát.

**Đo/kết quả:** chỉ sửa tài liệu quản lý nghiệm thu; không chạy lại Weather/RAG
hoặc tạo nhãn. Các số 854 test, 14/33/9 stage, 6 đổi/50 nguyên và 22/24 packet là
kết quả vòng trước được dẫn lại, không là cải thiện vòng này. Kiểm tĩnh liên kết,
cohort 56 ID, phép tính rubric và tính nhất quán ba tài liệu trước khi bàn giao.
Khóa ID là `(cohort, case_id)`: 17 saved17 + 10 http10 + 29 http29 = 56;
`case_id` riêng chỉ có 42 giá trị, không được dùng để deduplicate. Hai lượt kiểm
tĩnh đầu lỗi do harness (ran cả link web như đường dẫn local; sau đó kiểm ID
thiếu cohort); đã sửa bộ kiểm, không sửa/xóa dữ liệu để đạt.
**Quyết định:** nhận kế hoạch; không thay serving hoặc nhận thêm cổng kỹ thuật
đã đạt. Việc tiếp: xác minh manifest Bước 1, kiểm đủ hợp đồng Bước 2 và giải quyết
nguồn Bước 3; chỉ đóng cổng khi có đầu ra nghiệm thu. Lỗi mới nếu có phải ghi ngay
và mở lại đúng cổng, không đổi tiêu chí sau phép đo để hợp thức hóa kết quả.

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

## 10/12 — G6.5D: đủ nguồn cho tưới, phân, phun và gieo trên ma trận năm cây

**Yêu cầu và lỗi:** người dùng yêu cầu bổ sung đủ nhóm, không chỉ phân.
Inventory v15 có nguồn SOWING rõ cho ngò, bốn cây khác thiếu trong tuyến
chọn work. Ma trận phát hiện thêm `xa_lach/fertigation`: regex `phan.*la`
khớp “la” trong “lach”, nhận nhầm phân lá và trả None thay work packet.
Đây là lỗi thực được giữ nguyên câu hỏi khi sửa, không loại khỏi đánh giá.

**Dữ liệu và quyết định:** thêm 14 hồ sơ nguồn/22 bản ghi trong
work_runtime_source_reviews_v1.json: bốn nguồn gieo, bốn cách tưới, bốn
cách tưới phân/chăm sau bón, nguyên tắc kiểm nhu cầu thuốc cho năm cây,
vai trò phân bón lá cho năm cây. Dùng tài liệu Hưng Yên, Tây Ninh 2026,
Viet-SHEP 2026 và Gia Lai; kiểm ảnh trang, đoạn, hash. Không lấy hoa cúc
cho cải cúc, rau muống nước cho gieo hạt, hay bảng tên thuốc thành nhãn
được phép dùng hiện hành. Nguồn và lý do giữ/bỏ ở SOURCE_REVIEW.md.

**Vì sao khó:** thao tác có thể dùng chung nhưng tuổi/mốc bón/loại phân
không đồng nhất. Không ghép calendar hoặc liều của nguồn mới vào quy trình
cũ. Builder kiểm role/crop/system/goal/document; compiler thêm tối đa một
tham chiếu đúng việc/vật tư. Hướng dẫn lấy lá/trồng cạn không sang lấy hạt/
rau muống nước. Giữ đất là lưu ý, không yêu cầu đo đất để chặn toàn tư vấn.
Sửa ranh từ phân lá để tên cây không làm mất tuyến phân gốc.

**Phép đo:** 27 ca cũ tái tạo đúng baseline sky_stage_completion01; 11 đổi,
16 giữ. Cả 27 giữ source/quote/conditions/tuổi/stage/phép so/environment và
toàn candidates/primary protocol. Thêm 25 câu development: năm cây × tưới,
tưới phân, thuốc, phân lá, gieo. Dùng cùng forecast; xóa hints truy xuất cây
mẫu ở cả hai phía, giữ lượt đầu trong initial_matrix01. Không chạy lại E5/
BGE hoặc đo Recall mới. Work route 24→25/25; nguồn chính 20→25/25; 22 lời
đổi và 18 thêm thao tác/nhu cầu. Case thiếu baseline work ghi NA, không tạo
lời cũ giả. Nguồn mới là knowledge intervention, không giả snapshot kho nguyên.

**Review:** Codex tác giả rà đoạn công việc/source thay đổi, không phải
blind/expert gold hoặc full-answer accuracy. Mọi số Weather và 31 phép so
cũ giữ. Không lấy 25/25 có nguồn thành 100% nông học hay đầy đủ stage cho mọi
tuổi. Cấy/tiêu/thu/che có hồi quy riêng, không nhận cả ma trận cho các nhóm đó.

**Kiểm và lỗi:** 815 tests qua, 0 skip, 1 warning cũ; 14 ca mới. Focused đầu
có fixture goal=None không hợp schema; sửa fixture, giữ kiểm seed/aquatic/
unknown system. Shared 100 RAG/450 Decision giữ 16 V3 cũ/0 mới, Weather CSV
nguyên; 47 metric nguyên, 28 NA, ba p95 tốt và hai xấu, không suy nhân quả.
HTTP 29 câu: 13 đạt trước khi rate limiter chặn 16; giữ lỗi 429, đợi 124 giây
qua cửa sổ và kiểm đúng 16 với nhịp sáu giây, không đổi limit/khóa. Kết quả
cuối 29/29 nguồn/atoms/persistence qua; trace 0 Gemini. Không cộng fresh HTTP
vào 52 cặp compiler. Frontend đã gửi upland; production_goal mặc định leaf.

**Adoption và tiếp theo:** local image/catalog v17, 2.070 rows; 2.048 rows cũ,
sáu ranges/stage/Weather/index giữ. V16 draft chưa phục vụ. Hash và ready
8000/8080 khớp; không migration; rollback pre-core-work-20261210/before.compose.
GO scoped nguồn/định tuyến, shared vẫn NO_GO. Tiếp cần review độc lập trên bộ
giữ lại và nguồn đúng phạm vi cho ca thực yếu; chưa có nhãn đúng sản phẩm
thì không đặt liều/cách ly/rainfast. Giữ đủ tưới/phân/phun/gieo-cấy cùng các
nhóm phụ ở mọi lần handoff, không quay lại chỉ tối ưu phân hoặc vá chữ.

[Phương pháp, độ phủ, 52 ca, nguồn, HTTP, tests và receipt](../../reports/development/20261210_core_work_evidence01/RESULTS.md).

## 10/12 — G6.5D: nối trạng thái trời, tham chiếu cấy và giữ điều kiện nguồn

**Lỗi/user:** không dừng ở số nhiệt/mưa; ba tầng cần nghĩa Weather, tuổi/
giai đoạn và hướng dẫn đúng việc. Audit source projection thấy provider
đã có weather_code/cloud_cover nhưng dropped; hai ca xà lách23DAS hỏi cấy
chưa resolve vì request không khai planting_method. Khi nối stage, citation
xuất hiện trước làm mất điều kiện ở lượt work sau, caught paired retention.

**Dữ liệu/cách sửa:** work_decision giữ sky/cloud đúng mốc; codebook riêng
weather_sky_reference_v1.json có URL/quote/hash. weather_reference giải mã
trời quang/mây, so bức xạ mạnh nhất trong giờ cùng khoảng, không đổi GHI sang
bức xạ trực tiếp/net hay nắnggắt. plannedTRANSPLANTING dùng quy trình cấy
để truy xuất stage vớiDAS; không chuyểnDAT/xác nhận lá/rễ, không override
method đã nhập. work_answer.cite hợp conditions/restrictions cùngidentity.

**Khó/nguồn:** WMO120W/m² dùng bức xạ trực tiếp cho sunshine;700của hiệu
chuẩn thiết bị không phải ngưỡng hại/nắnggắt rau. Tài liệu IoT cho ví dụ
không thành ngưỡng phổ quát. SOURCE_RESEARCH ghi nguồn giữ/bỏ và phạm vi.
Chưa có dải riêng mọi tuổi; không bịa interval để đạt metric stage.

**Đo:** cùng27câu17saved+10HTTPsaved, baselineexplicit_weather_judgment01.
Oldcompiler tái tạo đúng baseline; rawresponse.hourly_weather đúngnormalized
hash/clock, mọi Weather cũ nguyên khi chỉ bỏ field thêm.25lời thêm mô tả
bức xạ;2outlook15ngày không nhồi cực đại giờ.27giữsource/quote/conditions/
selection/toàncandidate;31comparison nguyên. Stage7→9RESOLVED,hai ca mới
SOURCE_OBSERVATION_ONLY. Codex author review từngca,khôngexpert/heldout.
Đủtưới/tiêu/phân/thuốc/phânlá/gieo/cấy/thu/che/kết hợp,5cây. Không nhận25
lần thêm thông tin là25lần quyết định nông học tốt hơn.

**Lỗi/khắc phục:** tests01 785pass/16fail do ghép codebook vào catalog có
frozen data_parent. Khôi phục catalog cũ nguyên byte, tách codebook riêng;
không sửa hash/downgrade checks. Catalog thửv14 bị loại, lưuđểaudit. Final
catalogv15 chỉ thêm sky_reference;2048rows/6ranges/3aftercare/stages nguyên.
801tests qua/0skip/1warningcũ;17ca mới. Shared100RAG450Decision giữ16V3cũ/
0mới,WeatherCSVnguyên,47unchanged28NA5p95regressed; không nhận speedup/skill.

**Tích hợp/adoption:**9/9HTTP source/atoms/persistence qua,0Gemini trace.
Imagev15/catalogv15 áp local sau code/cataloghash vàready8000/8080khớp;
khôngmigrations,rollbackpre-sky-stage-20261210,before.compose.yaml. GOscoped
nối dữ liệu/ngữ cảnh;sharedgatevẫnNO_GO,khôngđóngtoànG6.5/bestanswer.
Phụ thuộc tiếp: nguồn đúngstage–environment–work cònthiếu,nhãnsảnphẩm và
reviewđộclập held-out,khôngtiếptụcthêmthresholdvàopromptđểđủchữ.

[Phương pháp,nguồn giữ/bỏ,27pairs,801tests,9HTTP vàreceipt](../../reports/development/20261210_sky_stage_completion01/RESULTS.md).

## 09/12 — G6.5D: có số và phép trừ vẫn chưa phải nhận xét thời tiết

**User/failure:** tiếp tục phản hồi thiếu nhận xét “nắng gì/gắt hay không”,
nhắc yêu cầu ba tầng chưa xong. `http10/pesticide` bảnjoint_weather_advice01
có30,6/18–22/delta8,6 nhưng chỉ thuật lại số. Lỗi xác định tiêu chí: vòng
trước nhận mô tả vị trí số là nghĩa thời tiết. Mục này supersede việc coi
“đã đưa nhiệt/gió vào lời chính” là đã đủ nhận xét có ích.

**Verified/why hard:** nguồn khí tượng CụcKTTV mở lại, gaygắt là Tmax ngày
37≤Tx<39, không phải30,6°C hay mỗi mốc tức thời. Nguồn cây có khoảng chung,
riêngstage hoặc liên kết khác tài liệu. Cần nhận xét đúng kiểu so sánh:
nóng/lạnh hơn khoảng của nguồn, không bịa mức nắng gắt hoặc tổn thương.
Kho chưa có threshold bức xạ tương thích để gán nắnggắt; giữNOT_AVAILABLE.

**Change:** weather_reference.crop_environment_meaning sinh nghĩa tương đối
ABOVE/BELOW/BOTH_SIDES/WITHIN choT/RH từ range đãkiểm, gắncomparisonhash và
URL/scope. Work_answer in nghĩa+nhiệt/ẩm+delta+citation và qualifier stage;
so giờ phun thêm deltaT2,9°C ởhttp10/pesticide cùnggió, không chỉ mưa. Bỏ
aside dưới35 khỏi lời khi đã có nhận xét theo cây; dữliệuheat giữ packet.
Không đổi ngưỡng, prompt, WeatherAI, kho/catalogv13/index/E5/BGE/planner.
three_layer_reading trỏ atom/source thực, ghi sunlightseverityNOT_AVAILABLE;
đây là trace, không dùng sốfield để tự nhận reasoning/gate đã hoàn tất.

**Cohort/evaluator:** cùng17saved+10HTTPsaved, baseline joint_weather_advice01;
compiler snapshot phải tái tạo đúng baseline.27đổi/27giữsources/quotes/
conditions/context/age/stage/31comparison/delta/workselection/environment
relations/toàncandidates.31phépso có nghĩa bằnglời đúngnguồn;27ca tựràCodex
tácgiả nhận rõ nghĩa hơn, không nhận thêm quyếtđịnhnônghọc/accuracyexpert.
Đủtưới/tiêu/phân/thuốc/phânlá/gieo/cấy/thu/che/kếthợp,5cây.7ca cóstage
RESOLVED,20ca chưa cóstageđãresolve hoặc dùngnguồnchung/conditional/prospective;
không giả mọi tuổi đãcó chuẩn riêng. Không chấm development thànhheldout.

**Checks:**699tests4module qua/0skip/1warningcũ; thêm13case kiểm nghĩa ởbiên,
qua hai phía, invalidrange, conditionalstage vàatomtrace. Filterheat làm ở
cuối sau gánID để không tái dùngID; kiểmunique. Harness kếthừa trướcstrip
conditionalcare chỉmộtphía dùbaseline hiệncũngcócare; sửađòi environment
nguyên cảhai, không bỏcheck. Shared100RAG450Decision giữ16V3cũ/0mới,
WeatherCSVnguyên,47metricnguyên28NA5p95xấu;khôngnhậnlatencycausal/skillgain.

**Không được quên ở vòng sau:** tầng1 phải có nghĩa bằnglời cónguồn, không
chỉ số/delta; tầng2 phải đúng gốc tuổi/stage/reference; tầng3 phải liên kết
hướng dẫn và điều kiện cónguồn. Thiếu bất kỳ capability nào ghi thiếu và
dependency cụ thể, không tuyên bố3tầng xong. Nắnggắt theo bứcxạ,stage data
và nhãn sản phẩm cònthiếu thì không lấythêmwording/field thaybằngchứng.
Regressiontest crop_relative_judgment/three_layer_reading kiểmđúnglỗi này.

[Report,31nghĩa,27pairs,nhậnxét,nguồn/JUnit/shared/HTTP/receipt](../../reports/development/20261209_explicit_weather_judgment01/RESULTS.md).
GOlocal riêngdiễngiảisauHTTP/source/persistence vàcodehash, sharedgate vẫn
NO_GO vàfull3layer chưađóng. Imagev14/catalogv13;rollbackpre-explicit-weather-
20261209 vàbefore.compose.yaml. Tiếpdata stage và nguồn môi trường–tácđộng/
nhãnphùhợp,reviewđộclập;khôngmởWeathertraining/TopKthaylỗiđangnói.

## 09/12 — G6.5D: không để mưa lấn nhận xét nhiệt/gió, nối hướng dẫn giữ nước

**User/failure:** user phản hồi vẫn rối, nhiệt/gió bị quên và câu “Các số so
sánh này chưa cho biết cây đã bị hại hay cần tưới bao nhiêu” làm lời phủ định.
`http10/irrigation` của farmer_synthesis_review01 cho thấy gió/nhiệt thực có
nhưng bị dời xuống cuối; source hỗ trợ kiểm giữ nước chưa nối vào khuyến cáo.
Vì vậy kết luận đã đóng phần diễn đạt của vòng trước bị supersede ở phạm vi
này. Không gọi dữ kiện đúng/test qua là đã giải quyết nhu cầu người trồng.

**Facts/why hard:** catalog đã có so nhiệt và gió. Vượt khoảng phù hợp không
tự chứng minh hạn hoặc nhiệt lá; RH không khí không phải ẩm đất. Nhưng các
giới hạn đó không đòi mỗi lời phải kết bằng phủ định. Cần một hướng dẫn có
điều kiện dùng được, không phải tăng nước cố định theo°C hoặc đo đất bắt buộc.

**Change/data:** work_answer đưa gió vào Weather chính và chênh lệch cây trước
khuyến cáo; bỏ generic negative limit, giữ meaning typed/source conditions.
Thêm conditional_water_care vào enrichment_v2 và catalogv13,2048row/stage/
protocol/reference/index cũ giữ. Nguồn UMN Extension đã đọc đầy đủ bằng web,
capture23word quote hướng dẫn tưới sớm nhưng không chờ khi héo do thiếu nước.
Requests403 nên rawHTMLhash NOT_AVAILABLE; receipt/snapshot không giả là
tài liệu gốc. Dùng nguồn quốc tế bù hướng dẫn chung, không nhập liều tuần
hoặc tần suất/đất của Mỹ. Nhiệt vượt range chỉ làm hướng dẫn tưới liên quan;
không chẩn đoán hạn, không gắn sang phân/thuốc, không đo nhiệt lá/lượng tưới.

**Evaluation:** cùng17saved+10HTTPsaved, tách cohort. Cả compiler cũ/mới dùng
cùng catalogv13, v12answer giữ riêng lịch sử.27ca giữ nguồn cũ/quote/condition,
tuổi/stage/comparison/workselection/toàn candidate. Citation remap kiểm vì
nguồn mới làm số nguồn của ca ghép tưới–phun dịch; identity không đổi.
27ca gió/so nhiệt cây trước advice và hết câu phủ định chung.5saved+1HTTPsaved
có conditional care; Codex tác giả nhận thêm ích lợi thông tin ở6ca này,
21ca còn lại chủ yếu rõ hơn, không nhận tăng năng lực nông học. AUTHOR_REVIEW
ghi từng ca; không expert gold/held-out accuracy. Đủ mọi workfamily cũ.

**Checks/failures:**686tests4module qua/0skip/1warning cũ. Ranh nhiệt30/31,
lạnh, khácwork và doseNone/source conditions được kiểm. Replay guard ban đầu
đòi environment/citation-number nguyên dù có thêm care; sửa để so toàn dữ
kiện cũ + mapping nguồn mới, không bỏ source/content checks. Draft01 lưu
lời còn lặp tưới, final ghép care vào chính recommendation. Shared100RAG+
450Decision giữ16V3cũ/0mới, WeatherCSV nguyên,47metric nguyên28NA4p95 xấu1tốt.
Không nhận forecastgain/latencycausal; sharedgate vẫnNO_GO.

**Persistence requirement:** vòng sau không được lại đẩy nghĩa nhiệt/gió
xuống phụ lục hoặc thêm generic disclaimer sau mọi so sánh. Khi có căn cứ
chăm sóc, phải nối nó thành hướng dẫn có điều kiện trong lời chính. Giữ test
wind_meaning_and_crop_temperature_are_in_main_reasoning và warm_crop_water_care
để lỗi này có thể bị phát hiện bằng regression, không chỉ nhắc trong chat.

[Report, data source,27pairs, từng review, JUnit, shared và HTTP](../../reports/development/20261209_joint_weather_advice01/RESULTS.md).
GO local chỉ sau9HTTP/source/atoms/persistence và trace0Gemini; receipt deployment
ghi actualhash/catalog/readiness. Quay lui pre-joint-weather-20261209 + profile
before.compose.yaml. Tiếp nguồn đúng nhãn/quy trình và review độc lập, không
coi toànG6 đã xong hoặc sửa prompt thay dữ liệu. WeatherAI giữ nguyên.

## 09/12 — G6.5D: tự rà toàn lời, dùng kết quả kiểm để giải thích việc làm

**User/failure:** bản gửi `temperature_wind_meaning01/QUICK_PREVIEW.md`
vẫn giống liệt kê dữ kiện. `http10/pesticide` có bốn giờ nhưng thiếu ưu tiên
và đánh đổi dễ hiểu; `http10/transplant` đã biết23DAS nằm20–25 vẫn hỏi cây
đến tuổi chưa; irrigation để phần giải nghĩa chen giữa lời khuyên và căn cứ.
PASS ở vòng trước chỉ xác nhận mô tả Weather có nguồn, không phải toàn lời
đã hữu ích. Mục này supersede diễn giải rộng của PASS đó, giữ số liệu cũ.

**Facts/why hard:** các con số, nguồn và giờ ứng viên đã có, không phải
thiếu thêm đồ thị hay prompt. Kho nguồn mô tả ngưỡng khí tượng, khoảng chung
cho cây và điều kiện công việc khác nhau. Nối cho trôi chảy có thể nhầm tuổi
đủ với cây khỏe hoặc giờ ráo với đủ rainfast. Không đổi giá trị để làm lời
mạnh hơn. Nhãn đúng sản phẩm/định lượng tưới vẫn chưa có; đó là thiếu thật.

**Chosen change:** work_answer tổng hợp Weather→đề xuất→cây→giờ→lưu ý→giải
nghĩa, giữ trích nguồn cuối. Phun giải thích hai đại diện theo khoảng tránh
mưa và so gió/nhiệt, không xóa toàn bộ candidates/loại trừ và không tự cho
phép phun. Cấy dùng tuổi đã kiểm và bỏ đoạn tuổi lặp, giữ kiểm cây con.
weather_reference chỉ rút câu nghĩa nhiệt/gió, không đổi bảng/ngưỡng.

**Evaluation:** cùng17saved+10HTTPsaved, hai cohort riêng, baseline manifest
469fae9b17bc556571878e361bdfd21b48482cd4de62379f712d8c2922a6c07a;
cùng câu/clock/Weather/catalogv12. 27 đổi,27 giữ nguồn/quote/conditions,
tuổi/stage/crop deltas/lựa chọn và toàn giờ ứng viên. Codex tác giả đọc toàn
lời:17saved có6 tốt hơn nội dung,11 ngang;10HTTPsaved có3 tốt hơn,7 ngang;
0ca chấm kém hơn. Nhóm ngang chỉ dễ theo dõi hơn, không nhận tăng ích lợi
nông học. Đây là nhãn AI development, không expert gold/held-out accuracy.
Đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/kết hợp; nội dung cải thiện
rõ ở phun/cấy, không suy cả hệ thống thông minh hơn từ hai nhóm đó.

**Checks/failures:**680 tests4module qua,1warning cũ. Giữ XML hai kỳ vọng
test mới sai vì fixture qua hai ngày địa phương; sửa23→23–24,16→16–17.
Draft01 giữ nguyên trước chỉnh sâu lý do. Shared100RAG450Decision giữ16V3
cũ/0mới,47metric nguyên28NA3p95 giảm2p95 tăng; không nhận latency causal.
HTTP riêng keytrống:9/9 việc nguồn/atoms/Weather/persistence qua,trace0Gemini.
http01 đóng kết nối khi đăng ký trước chat; kiểm readiness200 rồi mới làm
http02, giữ receipt lỗi. Không gọi Google hay gửi lại mù câu chat.

**Adoption/dependency:** đã chuyển Docker local, codehash và ready8000/8080
khớp; rollback pre-synthesis-20261209 giữ image cũ, không migration. Nhận
scoped G6.5D, shared vẫnNO_GO, không nhận toànG6 hoặc câu tốt nhất. Tiếp theo
cần review độc lập/người trồng và nguồn đúng nhãn/quy trình; xử lý16V3 riêng
theo evaluator, không sửa chữ tiếp để tự tăng điểm trên cùng27 câu.
[Báo cáo, từng nhận xét, trước/sau, HTTP và receipt](../../reports/development/20261209_farmer_synthesis_review01/RESULTS.md).

## 09/12 — G6.5D: nhiệt/gió có bảng nhưng chưa có lời diễn giải

User hỏi vì sao mưa có “mưa nhỏ” mà nhiệt/gió chỉ có số; yêu cầu thiếu data
thì tìm thêm. Đã kiểm: catalogv12 có ba ngưỡngheat35/37/39 và12bandwind,
nguồnheatCụcKTTV đã mởkiểmlại; chưa phải thiếu kho hay cần thêmgraph. Lỗi
joincompiler: rainđượcclassify, heatkhôngđượcđưa vào lời; windchỉchoSPRAY.
Khó vì nguồnheatdùngTmaxngày/windmean, runtime làpoints. Áp thẳng classifier
sẽ sai thốngkê; dưới35 cũng khôngđồngnghĩa tốt cho mọi cây/nắngkhônggắt.

Đã thêmhourly_magnitude_descriptions trongweather_reference, dữliệu vẫn từ
catalog, giữformalclassnull; heatso trị số, windanalogy córoundhalfup0,1,
ngoài32,6giữthiếu. Work_answerđưa mô tả vàoWeatherđủnhómviệc, giữ riêngso
crop/stage. Không sửa prompt/index/catalog/model hay tựđặt nhãnmát/nóng,
ngưỡngbứcxạ/giới hạnphun. NguồnNOAA/điềukiệnđãtrích củaSPRAY giữnguyên.

Đo17saved+10HTTPsaved, táchcohort/cùngquestionclockWeathercatalog:27đổi,
27giữsourcequotesconditions/workselection/age/stage/cropdelta/candidates.
13boundarytestmới,246focusedqua;1404fullqua trướcchỉnhthứtựmưa,677qua trên
4modulebịảnhhưởng sauchỉnh. Draftlỗimưaclasssauwindđãgiữdraft01rồisửa,
khôngnhậncâu“Đâylàlượngmưa” sauđoạnnhiệtgió. ReviewCodextácgiả nhận riêng
27lờigiảithíchWeather, khôngexpertgold hoặc cải thiện toàn bộagronomy.

HTTPthật3ca(tưới/phun/cấy):2đầuWeatherUnavailablegiữnguyên; xácnhậnprovider
available168point rồi kiểmriêng2ca ởthưmụcmới, cuốicả3quote/atoms/source/
DBpersistencequa,trace0Gemini. KhônglàmdataWeather mới thànhpaired27gold.
Shared100RAG450Decisiongiữ16V3cũ/0mới,47metricnguyên28NA2p95xấu3tốt,
giữsốcụthểtrongreport, khôngnhậnlatencygaincausal/forecastskill.

GOphầndiễngiảisourcedlocalG6.5D;đãrebuild/chuyểnbackend,tagpre-magnitude-
20261209giữquaylui;deploymentreceiptkiểmhash/health. KhôngnhậntoànG6,
productpermission/bứcxạhại/nhiệtlá. Nguồnthiếu thực vẫn là thangphổquát
dưới35/solarradiationvàđúngsảnphẩm;không“lấyđủ”bằngsuyđoán.
[Reportvàlời](../../reports/development/20261209_temperature_wind_meaning01/RESULTS.md),
SOURCE_REVIEW/pairs/runtime_audit/JUnit/shared/manifestkèmtheo. Việc này
đóngdependencydiễngiảinhiệt/gió,khôngxóagap16V3/reviewđộclậpđãghi.

## 09/12 — G6.5D: đóng tích hợp phục vụ local, sửa phạm vi nguồn G2

Chốt sharedfinal03 hợp lệ:100RAG+450Decision,16lỗi cũ nguyên,0mới;
100response nguyên ngoài retrieval_seconds,WeatherCSV nguyênbyte.
47metrics nguyên/28NA/5p95regressed, giữ số và không nhận tốiưu hiệu năng.
Deployment đã kiểm healthy/proxy200/auth401 và hash image, chi tiết trong
CLOSED_SUMMARY.json. Không dùng lượt final02 bị loại làm bằng chứng.

**Lỗi người dùng nhìn thấy và nguyên nhân đã kiểm:** người dùng yêu cầu làm
xong, không dừng ở preview. Container backend thực tế vẫn là image bốn ngày
trước, thiếu các field work-answer/hourly-primary mới. Đây là chênh lệch giữa
code được replay và code đang phục vụ, không phải thiếu thêm một câu prompt.
Khi kiểm HTTP thật còn thấy hai ca đầu tưới/phân nhận Weather unavailable;
nguồn hồi phục sau đó. Kiểm horizon phát hiện lệnh lấy nguồn cố định168h
không thể phục vụ trọn phần cuối câu15ngày dù provider cho phép dài hơn.

**Chọn sửa và vì sao khó:** rollout cần đồng bộ image, flags, catalog, index,
cache và client; bật một cờ không chứng minh model/retrieval đã chạy. Đã thêm
startup validation ở work_answer/main, profile compose riêng chỉ đọc catalog
v12, image/tag rollback, không chạy migration. ChatService giữ key168h cho
câu ngắn, mở đúng horizon câu dài trong giới hạn384h. Không bù giờ bằng model,
không đổi clock hoặc biến khoảng quá khứ thành dự báo mới. Lỗi nguồn tạm thời
khác lỗi logic; giữ kết quả lỗi và chỉ kiểm lại sau khi thấy nguồn hồi phục.

**Đo:** baseline multicriteria_windows01 sealed78files; cùng17questions/clock/
Weather/catalog có packet và toàn lời nguyên17/17. Full cuối1.391tests qua,
0skip,1warning kế thừa. HTTP thật đăng nhập/tạo hội thoại9workcases5crops:
tưới, phân, thuốc, phân lá, gieo, cấy, tiêu, thu, che.7/9lượt đầu,2lỗi nguồn
giữ lại;2ca đó qua ở thư mục mới sau hồi phục, cuối đủ9/9source/conditions/
atoms/persistence. Harness ban đầu GET IDrỗng nênTypeError đã sửa, không sửa
source hoặc xóa lỗi để nâng số. Câu15ngày thêm lấy340mốc tới đúng cuối khoảng;
coverage toàn khoảng vẫnfalse vì thiếu các giờ đầu đã qua. Thêm1câu tưới
ngắn trên image cuối, cả2qua. Không gộpcohortmới vào paired17/held-out.

**Trace/review:**8/9Qdrant+BGE;6E5mới,2cacheE5;foliar/cải cúc không có scope
rowhybrid, dùng reviewedoverlay, không nhận modelchain đã chạy. Không thiếu
primarywork. Codex tác giả tự rà9lời theo công việc, số/nguồn/phạm vi và ích
lợi;4ca có ghi giới hạn về độ dày, overlay, tiếngAnh ởđiềukiệnnguồn hoặc
khôngcóngưỡngbứcxạ. Không nhãn chuyên gia hoặc lời tốt nhất. Mọi nguồn và
điều kiện cuối lời giữ, đất chỉ nhắc, không đòi người trồng đo mới trả lời.

**Provider/failed rounds:** automatic approval review chặn batch9góiGemini
mới vì muốn xác nhận riêngpayload. Không gửi; dùng container keytrống, trace
9ca0providercalls. Không đổi key/quota. Shared01 giữ16V3cũ, không lỗi mới;
47metricsnguyên/28NA/4latencyxấu/1tốt khi có tải khác. Sharedfinal02 bị loại
vì README thay đổi trong lúcđo, không nhận lượt đó. Lượtcuối khi khóa nguồn,
so và điểm chưa đạt được lưu tại CLOSED_SUMMARY/report, không đổi metricV3.

**Adoption thực tế:** đã bật profile work-advice trên Docker local; service
và codehash/catalogmatch; backendready200, frontendproxyready200/root200,
authguard401. Imagecũ bảo toàn. Bảnclient hiện hành cósource_bound_analysis
và DNSresolver, không sửaUI. Chỉ nhận serving scopedG6.5D; không nhận toàn
G6, SLA, Weather forecast skill tăng hoặc độc lậpđúng nônghọc. Nguồnthiếu
cho nhãn đúngthuốc và độc lậpđánhgiá vẫnthiếu, không được fake thànhgold.

**Bằng chứng/đóng vòng:** [báo cáo, mười lời thật, phương pháp, trace, rollback
và manifest](../../reports/development/20261209_serving_acceptance01/RESULTS.md).
Thay kết luận “chưa bật chat” của vòngmulticriteria đối với deploymentlocal;
không thay số liệu/nhãn cũ. Phần triển khai đã đóng; phụ thuộc tiếp để côngbố
rộng là nguồn đúngsảnphẩm/quytrình và reviewđộc lập, không tiếp tục vá chữ
hoặc đếm graph/path/test để tự nâng điểm.

Vòng multicriteria_windows01 đã chốt:1.383tests qua/0skip/1warning; shared
100RAG+450Decision giữ16V3/no new failure,47metrics nguyên/28NA/4p95 thấp
hơn/1p95 cao hơn (Weather-only135,856→158,337ms). Không nhận dao động latency
là tác động của code hoặc điểm chất lượng lời. Gate shared vẫnNO_GO.


## G5/G6.5D, 09/12 — so toàn bộ giờ đủ dữ liệu, không dừng ở hai giờ sát mưa

**User/failure:** user muốn có phương án và Codex tự chấm đến khi tốt. Năm
case pesticide/foliar/combined_spray_water/cai_cuc_foliar/rau_muong_spray
chỉ lấy06–07h/17–18h vì mát/bức xạ thấp, dù15–16h/16–17h có thêm thời gian
trước khoảng mưa. Không mở lại TopK/training; đúng lỗi candidateG5.

**Đổi/rationale/khó:** work_feasibility.py thêm compare_hourly_spray_options,
xét đủ các giờ, loại theo source jointT/RH trước; giữ mọi operand/exclusion.
Pareto chỉ mô tả đánh đổi drytime/nhiệt/bức xạ/gió/giật; chỉ so trội khi RH
bằng và cùng loại kết thúc coverage. Không cho RH càng cao/gió càng thấp
là luôn tốt; không bịa trọng số/ngưỡng hoặc quyền phun. Thời gian/drycount
là forecast tại cùng clock, chưa là rainfastness hay duration của ruộng.
Không chia6h hoặc nối qua thiếu. G6đề xuất nêu2htrướcmưa nhưng gió3,63m/s,
đổi lại buổi sáng0,46m/s/sátmưa;16–17h có1h,27,2°C,3,15m/s.

**Sửa tiếp khi tự đọc:** draft bảng nhiều số; frontend SourceLinkedText chỉ
render text/link. Đổi payload thành dòng ngắn, không sửa frontend. Không
biến biểu đồ/bảng trong report thành bằng chứng UI đã vận hành. Lời còn
độ dài nhưng có lựa chọn và lý do cụ thể, không chỉ báo thiếu nhãn.

**Đo:** baselinework_window_synthesis01 sealed89files, snapshot2modules,
17samequestions/clock/sourcehourly/catalogv12;13saved+4current không pool.
Reproduce17baseline;5đổi/12nguyên.5spray đều2→4candidate,phục hồi10options
có1/2htrướcmưa. Đây cùng1mẫuWeather, không5forecast độc lập.17source/age/
stage/Weather/comp/work selection/authority giữ.24hồi quy4đổi/20nguyên,
5controls giữ;primarythiếu1vẫn thiếu. Main4731→5151/full9707→10127;
draft5426/10402giữ; không dùngwordcount chứng minh hay.

**Chấm:** AUTHOR_REVIEW ghi Codex tác giả, không blind/expert/gold.5target
nhận PASS phần so lựa chọn: trả lời điều kiện côngviệc, lýdoWeather cụthể,
giữ cây/nguồn và đọc được kênhtext;12ties không chấm tăng. Không nhận giờ
phun tối ưu cho sản phẩm hoặc toànG5/G6.10testbiên mới,focused378qua;
5assertionmetadata cũfailđược giữ,sửa thànhkiểm trườngcũ nguyên. Full/shared
và review theo case ở [báo cáo](../../reports/development/20261209_multicriteria_windows01/RESULTS.md).

**Adoption/next:** GO comparison/preview, không bậtchat/API/Weather/E5/BGE/
SQL/index/configwrites. Tưới/tiêu/phân/gieo/cấy/thu/che giữ lời; không chỉ
làm fertilizer nhưng cũng không nhận cải thiện mới các nhánh đó. Giữ3tầng
Weather–cropstage–work. Gate so lựa chọn scoped đóng; dependency chốt thuốc
cụthể vẫn nhãn cónguồn +duration; nghiệmthu serving saupreview. Không tiếp
vòng sửa chữ nhỏ để tự nâng điểm; không nói thiếu nhãn là không có lời hữu ích.


Kết quả cuối work_window_synthesis01: 1.373 tests qua/0skip/1warning kế thừa;
shared100RAG+450Decision giữ16V3/no new failure,47metrics nguyên/28NA/5p95
thấp hơn. Lượt này chạy riêng, baseline có tải tests đồng thời; không nhận
đây là tối ưu tốc độ do code hoặc nâng chất lượng tư vấn. Gate shared vẫnNO_GO.


## G5/G6.5D, 09/12 — kiểm mưa sau giờ phun và nối lý do vào lời

**User/failure:** user đồng ý thực hiện sau review5ca. Phun pesticide/foliar/
combined/cai_cuc_foliar/rau_muong_spray có candidate06–07h/17–18h chưa nói
mưa giờ kế tiếp. Pareto nhiệt/bức xạ thấp không đủ là lịch phun. Không áp
nhãn thuốc sang tưới, không suy15DAS đã tới lần bón. Giữ toàn bộscopework.

**Chọn sửa/khó:** work_feasibility.py thêm phép kiểm khoảng mưa hourly;
work_answer.py gắn contiguous zero-rain, khoảng mưa sau hoặc missing/boundary
vào candidate. Không chia mưa6h, không đi qua giờ thiếu, không tựđặt nhãn/
thời lượngphun. Mưa07–08h không có nghĩa bắt đầuđúng07h. G6gom Weather,
đặt lýdoWeather cùng thời gian trước cropcontext, giữ đầy đủ atoms/quotes.
Không dùng graph hoặc prompt thay điều kiện cònthiếu. Generic authorityfalse.

**Đo:** baseline plain_farmer_language01 sealed127files;17samecases/clock/
Weather/catalogv12/nguồn,13saved+4current ghi riêng. Reproducebaseline17/17;
17giữsourcequotes/conditions/age/stage/comparisons/workselection.5spray có
10candidate: hết giờđangxét liền có khoảng mưa07–08/18–19, productinterval
vẫnNOT_CHECKED.12ca khác chỉlayout, không nhận tốt hơn nông học.24regression
sameWeather giữ5controls,19work đổi. Missingprimary1 spray_unspecified vẫn
thiếu, khônggánthuốc. Main4542→4731,full9518→9707, khôngmetricđộhay.

**Review/failures:** Codex tác giả tự rà development:5giải thích thời gian
rõhơn/12layoutonly; combined vẫn dày thôngtin.10testbiên riêng khônggold.
Lầnđầunămtestlỗi0.0/0 làm nhánhwarningkhôngbật; sửasoDecimaltrựctiếp,
giữJUnit/draft. Focused368qua. Kết quả cuối và shared ghi trong báo cáo;
không lấytest/coverage làm chất lượng lời hoặc đoWeatherAI.

**Adoption/next:** GO kiểmkhoảngmưa/preview, không bậtchat, khôngAPI/model/
SQL/indexwrites. Nguồn/Weather/Decision authority giữ; khôngnhậntoànG5/G6.
[Bằngchứng và lời actual](../../reports/development/20261209_work_window_synthesis01/RESULTS.md).
Đóngsubtask contiguouscoverage và giải thích mưasaucandidate; dependency
chốtgiờphunriêng là nhãn đúngsảnphẩm cósource và thời gianthực hiện. Còn
nghiệmthu nội dung/serving theoG6.5D, không hỏingườidùngđođất để mới trảlời.


## G6.5D, 09/12 — tự rà nội dung, phân biệt rõ từ với tư vấn hữu ích

**User/failure/cases:** user yêu cầu tự đánh giá và nếu là Codex thì viết sao
để gắn Weather và nông nghiệp. Đọc nguyên văn năm ca dán:
combined_spray_water, cai_cuc_foliar, rau_muong_water, rau_muong_fert,
rau_muong_spray. Nhận xét14CLEARER của vòng trước chỉ về từ ngữ, không phải
14câu tư vấn đạt. Còn lắp các khối, người đọc phải tự tìm lý do và điều kiện.

**Đã kiểm:** cùng source-hourly cũ24,6–30,7°C/RH64–100%/2,7mm; hai candidate
06–07h và17–18h đứng ngay trước mưa07h và18h. Không khẳng định sẽ rửa hết
thuốc hoặc cấm mọi giờ: nhãn/rainfastness chưa có. Pareto nhiệt/bức xạ của
giờ không mưa không đủ kiểm mưa sau công việc. Đây là dependency G5candidate
planning; rendererG6không được biến candidate thành giờ khuyến nghị đã kiểm.

**Khó/rationale:** nhiệt cao nhất/RH thấp nhất không nhất thiết cùng giờ;
nhánh tuổi có mô tả2–3tuần ra nhánh, không phải lịch bón. Nối chúng quá mạnh
sẽ thành nóng→tưới thêm, tuổi15→đến lần bón hoặc không mưa1giờ→phun được.
Chọn làm review và năm bản biên tập có source IDs trước; không tự gán data
thiếu thành nhãn hoặc viết một phiên bản nghe chắc chắn hơn dữ liệu.

**Kết quả/phạm vi:** năm rewrite lưu nguyên câu trước/after editorial/source
cards/hash, đối chiếu tất cả citation IDs có thật;127filebaseline kiểm hash.
Codex tác giả tự rà, không chuyên gia/held-out, không tạo gold, không có số
đo cải thiện code hay quality accuracy mới. Đánh giá năm ca tưới/phân/phun/
foliar/mixed; không đánh giá mới gieo/cấy/thu/tiêu/che. Không sửacompiler,
config, Weather, retrieval/SQL/index, không gọiprovider/model. Không chạy lại
1.363tests hoặc shared vì không thay software; số cũ không nhận làm số mới.

**Adoption/next:** dùng làm bản nội dung đề xuất, chưa bật chat. Không thay
previewsealed hoặc xóa nhãn cũ; supersede suy diễn14CLEARER=14lờiđạt.
[Bản đánh giá và ví dụ](../../reports/development/20261209_advice_synthesis_review01/REVIEW_AND_REWRITE.md).
Tiếp đúng dependency: G5kiểm dry-window/mưa tiếp theo theo sản phẩm, rồi
G6.5Dtổng hợp lý do/điều kiện theo công việc trên cùng17/24. Thiếu nhãn không
ngăn trả lời dữ kiện/khuyên tránh tướiướtlá ngay sau phun; cũng không cho
phép tựchọn giờphun. Không quaylại sửa prompt/đổiK vì lỗi này.


Vòng plain_farmer_language01: 1.363 tests đạt; shared giữ16lỗiV3 cũ,
47metrics nguyên/28NA/5p95 chậm hơn (có tải kiểm thử đồng thời, chưa quy nguyên
nhân). Không công bố đạt hiệu năng hoặc bật chat; chi tiết trong RESULTS.md.

## G6.5D, 09/12 — thay từ khó hiểu trong compiler/renderer

**User/failure:** user nói “đừng có ghi những cái từ vô nghĩa, đọc không hiểu”.
17lời có cụm cận/tham chiếu/bức xạ tới TB; câu gieo có “theo nguồn” nhưng
không nói rõ việc chuẩn bị. Code tạo cố định các câu này nên sửa prompt
không đúng tầng. Giữ ba lớp Weather–cây–công việc; không bỏ dữ liệu để ngắn.

**Đổi/khó:** work_answer.py diễn giải mức dự báo so với mức trong tài liệu,
giai đoạn suy từ tuổi vẫn “có thể”; viết đủ bức xạ mặt trời trung bình.
Phân biệt nguồn chung/giai đoạn/nguồn khác; không chuyển số chênh thành
ngưỡng hại. Câu không hỏi tưới bỏ lời lượng tưới ngoài trọng tâm. Nhãn thuốc,
điều kiện, PHI, gốc tuổi và các cận số giữ. Tưới–phun vẫn hai đề xuất riêng.

**Đo:** baseline sealed answer_clarity_review01, code snapshot/catalogv12;
13saved+4current giữ riêng, cùng request/clock/Weather/source. Reproduce17
baseline nguyên văn, sau giữ17/17source sets/quotes/conditions/age/stage/
comparisons/works/authority.24hồi quy giữ5controls,19work đổi lời; một primary
operation thiếu vẫn ghi. Không lấy development làm held-out. Main4288→4542,
full9264→9518; dài hơn vì giải thích chữ, không phải metric chất lượng.
Từ cận26→0/tham chiếu28→0/bức xạ tới TB10→0/theo nguồn7→0 chỉ kiểm từ.

**Author review:** Codex tác giả tự đọc17,14CLEARER/3MIXED, không nhãn độc lập.
Harvest lặp tuổi, lettuce lặp conditional T/RH, combined vẫn dày thông tin;
không nâng điểm rubric trước hoặc gọi tốt nhất. Bốn test failure trung gian
được giữ: một literal tuổi cũ và ba nhãn; chữ nhãn đã phục hồi, không bỏ guard.
Phạm vi đủ tưới/tiêu/phân/phun/foliar/gieo/cấy/thu/che và mixed-work; không
có thử ngoài ruộng, chemical-specific label hoặc Weather forecast skill mới.

**Adoption:** GO từ ngữ preview, không đổi cờ/SQL/index, không gọiAPI/model.
[Phương pháp, cặp lời, review, JUnit và shared](../../reports/development/20261209_plain_farmer_language01/RESULTS.md).
Kết quả này supersede cách diễn đạt ở preview cũ, không supersede gap nguồn/
16V3legacy hoặc nhận toàn G6.5. Next G6.5D nghiệm thu nội dung và bản phục vụ
trên đúng preview; không tự bật, không quay lại sửa prompt/Top-K vì lỗi câu chữ.


## G6.5D, 09/12 — chấm17lời, sửa tiếp7ca; supersede mục đang đo

**User/failure:** user yêu cầu Codex chấm trực tiếp và lời gọn/rõ/không lặp.
17saved cases có đủ công việc; sources tốt vẫn có thể thành lời rối vì renderer
rải ý hoặc guidance lặp proposal. Shade-only kéo thêm gieo/cấy/tưới; combined
work trộn hai đề xuất; metric paragraphs/length không tự biết hữu ích.

**Chọn sửa/khó:** sửa compiler/renderer theo vai trò, số/cận/delta giữ nguyên;
giới hạn của phép so nói một lần; conditions trùng có đủ citation owners.
Rửa trôi chỉ gộp khi proposal đã bao phủ bằng cùng nguồn; lệch tuổi vẫn giữ
lý do. Sau draft đầu tăng chữ, đã đọc/chấm lại và sửa tiếp7ca: thời gian tưới
không nhắc thừa nước, feeding interval một lần, gieo/drain không nhắc thoát
nước hai lần, aside gieo/cấy không lên diễn giải che nhưng full quote còn,
không chèn FAO-tưới vào shade-only; combined tách warning/việc/nguồn rõ ràng.
Không dùng giảm chữ làm lý do xóa cutoff, nhãn, gió/PHI hoặc bịa ngưỡng.

**Đo:** baseline code snapshot +catalogv12;13mixed-work+4current-runtime lưu,
cùng câu/clock/Weather,24cũ riêng. Codex tác giả tự rà, không blind/independent/
expert. Draft10/17đạt đủ focus/clarity/repetition; sau sửa16/17. Combined còn
clarity1do nhiều thông tin, không ép2. Main words4599→4288(-6,8%), cả nguồn
9630→9264(-3,8%); số này không là forecast/agronomic accuracy.17giữ work/
Weather/age/profile/numeric;16source sets nguyên,1shade-only bỏ card FAO-tưới
không dùng, crop quote đầy đủ giữ.24ca/5controls nguyên nguồn-giờ/tuổi,19lời
work đổi trình bày. Không đổi held-out hoặc loại ca yếu.

**Tests/failures:**1.363fulltests qua,0skip,1warning kế thừa. Giữ test failure
trung gian đòi đoạn tưới ở câu che; assertion mới bảo vệ task focus. Shared
100RAG/450Decision vẫn16V3legacy, response không đổi ngoài retrieval timing;
metric không đổi. Không gọi Weather/E5/BGE/Gemini hoặc API mới, không ghiSQL/
index/cờ. Method/score từng câu/pairs/drafts/JUnit/compare ở
[bản cuối](../../reports/development/20261209_answer_clarity_review01/FINAL_RESULTS.md).

**Adoption/next:** GO trình bày trong preview, chưa activation hoặc tuyên bố
toàn G6.5/best answer. User xem publication_final03; next G6.5D kiểm cách xem
câu nhiều việc gọn mà giữ đủ điều kiện và nghiệm thu serving sau preview.
Không dùng nhu cầu nguồn tuổi/RH/nhãn thuốc (nhánhC/D) để trì hoãn lỗi trình
bày đã xác định; không khẳng định16/17là nhãn nông học đúng.

## G6.5D, 09/12 — author review lời đáp gọn/rõ, đang đo

User yêu cầu Codex trực tiếp chấm: lời phải hợp lý, không lặp hoặc khó hiểu.
Đọc bốn lời cuối source-links thấy lặp lý do cuốn trôi, nhiều câu audit về
tham chiếu chung và nguồn có cùng giới hạn bị in lại nhiều lần. Không sửa
knowledge selection để chạy theo độ ngắn. Renderer gom các atom theo vai trò,
giữ điều kiện/nguyên văn/citation; compiler chỉ không phát thêm lý do rửa trôi
khi đề xuất đã có chính ý đó với cùng nguồn. Giữ lý do ở ca chưa tới tuổi.
Rubric focus/clarity/repetition0–2, Codex tác giả tự chấm development, không
expert gold. Baseline code đã snapshot, catalogv12 và17payloads cùng clock/
Weather,24ca hồi quy giữ riêng; `20261209_answer_clarity_review01` lưu trước/
sau và phương pháp. Chưa bật chat, không gọi provider hoặc đo Weather skill.
Next trong cùng round: đọc toàn17lời sau sửa, ghi điểm/lý do/ca chưa đạt,
kiểm source/age/work preservation, tests và shared trước khi chốt preview.

## G6.5C/D, 09/12 — nguồn chung nối mốc tuổi và lỗi chăm sóc sau cắt

**Lỗi/nhu cầu:** lời có tuổi và nhiệt độ nhưng chưa chỉ ra quan hệ nguồn đủ
rõ. Hai ô `S13_SPINACH_SCOPE`, `S14_CHRYSANTHEMUM_SCOPE` đã có quan sát tuổi,
không cần tìm một bài chứa tất cả dữ liệu. Raw Hưng Yên/Đà Nẵng có khoảng
nhiệt chung, được kiểm ảnh trang. Không có bằng chứng biến14DAS thành interval
cây con hoặc gán độ ẩm70–80% chưa rõ loại thành RH không khí.

**Khó và chọn sửa:** tách ba scope: riêng giai đoạn, chung cùng quy trình,
chung nguồn khác. Liên kết bắt buộc crop/system/goal/fact/version/evidence/
quote khớp; OCR `oC` chỉ được nhận khi có ảnh/hash kiểm đơn vị. Thêm2 profiles
(4→6), không thêm khoảng tuổi hoặc stage observation. Rau muống có tradeoff:
Đà Nẵng25–30°C khác ICAR20–30°C; nguồn chung cũ còn trong trace, không tuyên bố
nguồn mới làm dự báo tốt hơn hoặc lệch0,8°C là stress lạnh.

**Đo nguồn:** cùng compiler/input,13 runtime lưu đổi1,15 stage đổi2,24 hồi cứu
đổi2; nguồn công việc/Weather/tuổi/quyền giữ nguyên.22 ca ranh gồm8 work families
cho hai cây:17 ca nhận liên kết đúng,5 ca sai tuổi/gốc tuổi/hệ/mục tiêu không nhận.
50 source-quote/ownership contracts qua; không phải nhãn nông học độc lập.

**Lỗi tiếp phát hiện và đã sửa trong cùng round:** bốn ca giờ hiện tại có
`rau_muong_fert` chọn chăm sóc sau cắt và lặp hai lần trong SOURCE_GUIDANCE/
CONSTRAINT. Chưa có cut history không chứng minh đã hoặc chưa cắt. Selector
ưu tiên nguồn không phụ thuộc cut; nếu chỉ có nguồn sau cắt thì hiển thị điều
kiện giữ gốc/lứa sau. Không bỏ nguồn vì thiếu metadata, không xác nhận tưới phân
từ15DAS. Constraint không chọn lại chính primary. Cùng50ca cũ(13+15+22), chỉ
`rau_muong_FERT` đổi; bốn ca giờ hiện tại chỉ `rau_muong_fert` đổi.24 hồi cứu
giữ lời sau source-link. Test cuối1.358 qua,1warning kế thừa.

**Runtime/failures:** lần tạo case mới qua PowerShell làm hỏng dấu; probe đó
loại khỏi đánh giá, giữ nguyên artifact. Tạo file mới từ request UTF-8 đã khóa.
Gói Gemini mới bị auto-review chặn vì phạm vi payload chưa được nhận là đã
ủy quyền; không bypass. Probe thay thế khóa API rỗng có assert trước chạy,
giữ E5/Qdrant/BGE tại máy và compiler, không gọi provider. Weather là nguồn
giờ thu thật có receipt/mask, không phải đo lại skill Weather AI/TCN.

**Shared/adoption:** vẫn giữ16V3 legacy, không đổi evaluator để tô xanh. Vòng
đầu có5 độ trễ p95 tăng và được giữ; không diễn giải tests/coverage là chất
lượng lời tư vấn. GO typed links/event repair trong preview, NO-GO bật chat
hoặc nhận toàn G6.5. Codex tác giả tự rà development, chưa blind/expert gold.
[Báo cáo và bằng chứng](../../reports/development/20261209_stage_environment_links01/RESULTS.md)
có methods, nguyên văn trước/sau, metrics, source ledger, thất bại và giới hạn.
Next: kiểm nội dung độc lập/preview trước activation; gap nhiệt-RH theo tuổi
ngò và các stage chưa có nguồn, nhãn đúng sản phẩm cho kết luận thuốc cụ thể.
Không bỏ các nhóm tưới/tiêu/phân/phun/gieo/cấy/thu/che hoặc nhánh Weather.


## G6.5C/D, 09/12 — năm lỗi mất public claims ở tuyến canonical đã sửa

**Lỗi và nguyên nhân kiểm được:** cả năm cây ở câu `-07` hỏi che mưa/gió ngày
mai đã retrieve nguồn, nhưng bộ lọc future-rain V1 bỏ đoạn về đặc điểm cây
hoặc giới hạn mái che; vẫn còn tên nguồn trong citations. Cải xanh/xà lách
mất câu mái che không ngăn côn trùng, ngò/cải cúc mất lý do nhạy với ẩm/mưa;
rau muống có hướng dẫn sau ngập bị bỏ công khai. Đây là lỗi rendering/giữ
nguồn sau retrieval, không phải cần tăng K, chạy E5 hoặc huấn luyện Weather.

**Khó:** giữ nội dung không được biến câu hỏi chuẩn bị trước mưa thành lệnh
phục hồi sau ngập. Không thể lấy forecast xác nhận ngập. Các bảng V3/V4 khác
hợp đồng: V4 hiểu các tương đương hiển thị/ownership đã khai báo, V3 giữ cách
ghép cũ. Không đổi metric hoặc nối đoạn lặp chỉ để được điểm xanh.

**Chọn sửa:** final `farmer_sections` gọi chế độ V2 đã có và đã thử offline:
giữ background có nguồn; recovery nguyên khối với điều kiện an toàn chuyển
sang conditional references, không thành steps. V1 helper default vẫn còn
cho replay lịch sử. Không sửa kho, tuổi/giai đoạn, prompt, liều, ngưỡng,
Weather hoặc authority. Không thêm dữ liệu từ AI.

**Đo:** baseline integrated_acceptance01/system_final02; cùng 50 câu, clock,
canonical/SQL snapshot và Weather fixture. Shared 100 RAG + 450 Decision đọc
SQL, không API. V4 43/48 → 48/48, năm lời đổi/45 giữ, 50 preceding controls
nguyên. `ngo-10`, `cai_cuc-10` không có packet vì scope clarification, không
điền pass. Weather/source IDs/quotes/age/retrieval values/follow-up/quyền
runtime không đổi. 13 lời work-preview cùng input giữ nội dung đã kiểm.
V3 giữ metric cũ: 17 → 16 lỗi; NO_GO của shared vẫn được giữ. Cả các lần chạy
latency chồng tải/serial có protocol và so sánh riêng, không chọn lượt đẹp hơn.
304 focused và 1.354 full tests qua, không bỏ qua, một cảnh báo kế thừa.

**Review lời:** Codex tác giả đọc năm lời đổi, thấy phục hồi lý do của cây và
giới hạn mái che có ích; hai lời có thêm recovery nên dài hơn, chưa có reviewer
độc lập xác nhận mức hữu ích. Chưa phải gold/expert hoặc accuracy 48/48.
Task ảnh hưởng trực tiếp là che mưa/lịch trước mưa, hai nhánh tiêu/phục hồi
giữ điều kiện; tưới/phân/phun/gieo/cấy/thu được bảo vệ bằng bộ work-preview,
không claim đã gọi provider hoặc đo forecast mới cho mọi task.

**Adoption:** GO sửa giữ nguồn ở code, không deployment/cờ mới; v11 vẫn preview.
Supersede dependency “năm ca V4 thiếu public claims” của vòng trước bằng
[bằng chứng mới](../../reports/development/20261209_legacy_source_retention01/RESULTS.md).
Không supersede gap nguồn ba cây, nhãn thuốc, 16 ca V3 hoặc thiếu review độc lập.
Next thuộc G6.5C/D data/crop-work context: lấp ô nguồn tuổi–stage–môi trường
đúng phạm vi và nhãn sản phẩm khi quyết định phun, rồi khóa review nội dung.
Không làm lại các gate source-preservation vừa hoàn tất.

## G6.5C/D, 09/12 — đóng vòng nghiệm thu toàn tuyến preview v11

**Người dùng cần:** làm trọn vòng, lời dùng được cho tưới, tiêu nước, phân,
phun, gieo/cấy, thu và che/lịch thời tiết; không chỉ sửa nhãn hoặc bón phân.
Cần biết data thêm ở đâu, vì sao từng suy luận có căn cứ, giữ ba tầng qua handoff.

**Lỗi thực và dữ liệu:** runtime `fertigation` chọn nguồn 10–15 ngày sau lần
bón đầu dù ngày đó chưa biết; có nguồn HCM 17–20 DAS đối chiếu được với 16 DAS.
`stage_mustard_dat` cho thấy cần khớp phương thức cấy. `combined_spray_water`
chưa nối ảnh hưởng tưới lên thuốc mới phun. Câu gieo 15 ngày bị cap nguồn 168
trong khi API có thể trả 384. Đây là lỗi selection/quan hệ/coverage, không thể
chữa chỉ bằng rút gọn lời hoặc thêm prompt. Nguồn T/RH ba cây còn thiếu thật.

**Thay đổi đúng tầng:** compiler ưu tiên method và anchor sự kiện đã biết,
tránh lịch chưa tới/đã qua; không lọc rỗng unknown. Registry work thêm một
`work_relations` được kiểm quote/version từ nguồn chính Missouri: chỉ khi
nước tưới làm ướt bề mặt vừa phun mới áp cơ chế làm loãng/rửa thuốc. Không nhập
số giờ chờ/liều/đăng ký. Builder → catalog v11; không SQL/index writes. Schema/
settings mở trần nguồn giờ 384, default72, giữ missing; outlook tái dùng đúng
khung 24 giờ, không gán cấp mưa cho tổng15ngày. Đất là lưu ý, không field đo bắt buộc.

**Khó và hồi quy:** phải tách planned transplant khỏi already transplanted;
loại method quá rộng từng làm mất quy trình cấy xà lách, đã bắt và sửa trước
chốt. Khoảng tuổi cắt ranh cần nói chỉ phần khớp, không áp cả kỳ. Mốc bón không
là phenology. Nguồn chung có ích nhưng không đủ đặt liều hoặc chờ thuốc. Câu
“15 ngày tới” bắt đầu hôm nay vẫn thiếu giờ quá khứ; giữ partial, không đổi
fetched_at/zero-fill. Ca ngày tương lai rõ ràng đo riêng đủ360/360 giờ.

**Đo và kết quả:** cùng12 runtime packet baseline tái tạo12/12; hai lời đổi
(phân, phối hợp phun–tưới), mười giữ, tuổi/Weather/phép so giữ. Cùng24 lịch sử:
bốn lời đổi, năm controls nguyên, không đổi Weather/tuổi/phép so; có thêm peak24h
cho ca sowing partial, không nói đủ15ngày. Cùng15 source-binding qua15/15,
hai lựa chọn đổi; không coi là 15farm độc lập. 17 real executions,16 E5/Qdrant/
BGE,17 Gemini validated/19 attempt entries.13 final quotes/owner hợp lệ.
83 focused và1.353 full tests qua; shared100RAG+450Decision giữ17V3 lỗi cũ,
0 mới;47metrics nguyên/28NA/3latency giảm/2tăng mô tả. V4 không thay metric V3:
43/48 packet qua, còn năm câu `-07` thiếu public claims,2/50 không có packet.

**Hiệu ứng lời:** tác giả Codex đọc thấy hai sửa mục tiêu rõ hơn: chưa tới
mốc17–20 DAS thì không bón sớm; khi phun rồi tưới phải xét bề mặt bị ướt.
Cấy23 DAS vẫn giữ20–25 và aftercare. Future15days nêu max5,4mm/24h là mưa nhỏ,
không gọi34,5mm/15days là mưa lớn, không bảo đảm không úng. Review tự tác giả,
không expert labels/accuracy/khái quát hóa. Toàn8task được chạy; profile môi
trường dương chỉ hai context, không claim phủ đủ năm cây hay mọi task tốt hơn.

**Adoption:** GO đóng implementation/evaluation vòng này cho preview v11;
NO-GO toànG6.5/automatic serving. Default vẫn v4, hai flagfalse, `.env` không đổi.
Weather Model giữ nguyên; đây là source coverage data-only, MAE/RMSE không có
quan sát mới nên NOT_AVAILABLE. Evidence đầy đủ, raw/masks/CSV/300DPI/code/
manifest tại [báo cáo tích hợp](../../reports/development/20261209_integrated_acceptance01/RESULTS.md).
Bản này supersede việc “chưa chạy full runtime v10” như dependency đầu tiên;
không supersede gap nguồn, nhãn sản phẩm hoặc lỗi legacy.

**Dependency tiếp, không mở lại các việc đã xong:** bảo toàn nguồn canonical
legacy → source-stage/môi trường đúng phạm vi cho ô thiếu và nhãn phun cụ thể
→ review nội dung độc lập cùng bản khóa → preview được người dùng xem trước
activation. Không dùng test count hoặc câu văn mềm thay các gate này.

## G6.5C/D, 09/12 — sửa tên mục nguồn trong projection, giữ nguyên khuyến cáo

**Lỗi và nguyên nhân đã kiểm:** `CONF-01-xa_lach`, `S10_REPORTED_LETTUCE`,
`S11_LETTUCE_SEEDLING` có quote xà lách nhưng title rau muống. PDF nhiều quy
trình dùng title cấp document, không phản ánh mục cấp evidence. Xem ảnh trang
30/32 và heading kế tiếp trang35 xác nhận QTSX05 là xà lách, trang30–34. Không
được đổi tên toàn bộ tài liệu theo crop hoặc thay mọi chuỗi rau muống.

**Dữ liệu/đổi có căn cứ:** một `section_metadata_reviews` trong registry nguồn
work, kiểm version/URL/crop/page và heading/boundary quote/hash. Builder tạo
v10, sửa32work rows/2stage records, giữ original title/review ID; canonical/
SQL/Qdrant không bị sửa. Không thêm threshold, stage interval hoặc điều kiện
canh tác. Lỗi hiển thị này supersede kết luận “title xà lách cần sửa” ở round
source-stage, không supersede bất cứ gap nhiệt/ẩm hay thiếu nhãn độc lập nào.

**Phép đo:** cùng24câu/clock/Weather:1lời đổi tên,23giữ,5controls nguyên;
15ca cũ tái tạo15/15:2lời đổi tên,13giữ. Chọn công việc, quote/ID/điều kiện/
phépso giữ nguyên. Đây là kiểm bibliographic fidelity, không nâng accuracy
nông học.61 focused tests và 1.345 tests đầy đủ qua, không bỏ qua; một cảnh báo kế thừa.
Điều kiện niêm phong ở verification.
Shared100RAG+450Decision giữ đúng17V3fail cũ/0mới;47metrics giữ/28NA,4p95giảm/
1tăng, không quy nhân quả hiệu năng. Giữ cả hai evaluator lỗi do expected-text
thay chuỗi quá rộng và expected-packet hash chưa cập nhật; bản03 kiểm đúng
link từng thẻ và hoàn tất. Không nới gate sản phẩm hoặc giấu ca lỗi.

**Adoption:** GO metadata trong projection preview, chưa rollout; default v4,
v10 chỉ chạy tường minh. Tác giả Codex đọc trang và các thẻ đổi tên, không
expert/farmer quality labels. Bộ24 đủ8task, tác động dương thấy ở tưới xà lách;
không claim mọi task đã tốt hơn. [Phương pháp, lời và số đo cuối](../../reports/development/20261209_source_section_binding01/RESULTS.md).
Next vẫn nguồn đúng giai đoạn/môi trường cho các ô còn thiếu, nhãn sản phẩm
khi phun, full runtime v10 và đánh giá nội dung độc lập trước bật chat.

## G6.5C/D, 09/12 — source intake và minh bạch nơi lưu dữ liệu

**Vấn đề người dùng hỏi:** “bổ sung vào data hay đâu?” Registry dưới `configs/`
dễ bị hiểu là sửa prompt, và catalog mới dễ bị hiểu nhầm đã vào Qdrant/chat.
Đã kiểm trực tiếp builder, compiler, ChatService/settings: registry→projection
v9→structured selection; default vẫn v4. Không SQL/canonical/index writes,
không embedding/provider mới. Source/version/quote của một observation/bốn
profiles hiện có qua kiểm hash/span; không đếm chúng là dữ liệu tăng mới.

**Tiếp tục discovery:** sáu truy vấn không whitelist, bốn nguồn/đầu mối được ghi
ledger với mức đọc thực tế. MDPI rau muống có giống/nhân cành/chamber/96h nên
không lấy treatment hoặc RH kiểm soát làm dải phù hợp cho ruộng gieo hạt.
Phenology ngò rí Bulgaria dẫn nhiệt từ tài liệu khác: mới đọc indexed excerpt,
chưa nhận như kết quả gốc. Trang quy trình tần ô Lâm Đồng thứ cấp chưa rõ quyết
định: pending primary. HCMC ngò rí đã có trong kho: không đếm lại thành gap mới.
AHVE không mở được bằng web tool, không suy nội dung thiếu từ lỗi truy cập.

**Kết quả/adoption:** 0 accepted profiles mới; thiếu nguồn ba cây vẫn chưa giải
quyết. 59 focused tests đạt, một cảnh báo SQLAlchemy kế thừa. Đây là vòng intake/
documentation, không đổi code/config được nhận, nên không lặp shared scorecard
hoặc claim advice/forecast improvement. Không thay cohort/held-out; các kết quả
24/15 và1.343 tests là vòng trước, giữ nguyên. Tác giả Codex sàng lọc nguồn,
không expert labels. [Ledger, đường dữ liệu, phép kiểm và quyết định](../../reports/development/20261209_source_intake02/RESULTS.md).
Next vẫn nguồn tương thích/nhãn sản phẩm, rồi catalog mới và paired/full runtime;
không làm số lượng nguồn tăng bằng cách nhận sai bối cảnh.

## G6.5C/D, 09/12 — source-stage/environment: thêm dữ liệu, không ép tuổi thành sinh học

**Lỗi/đầu vào:** cohort cũ có 3 stage references nhưng chỉ quan sát nguồn,0 phép
so môi trường riêng stage. Các tài liệu không cùng gốc tuổi/đại lượng: ngày sau
cấy khác sau gieo, RH không khí khác ẩm đồng ruộng; nhiệt chung khác nhiệt riêng
stage. Người dùng yêu cầu tuổi→giai đoạn→môi trường→công việc, không chỉ sửa prompt.
Khó vì dữ liệu đủ chi tiết chưa chắc có xuất xứ phù hợp, và chuyển vùng/giống/
nhà lưới có điều kiện. Verified từ PDF: mốc cải xanh 7–10 DAT quan sát thân lá,
RH 65–75% cho thân lá cải xanh/xà lách; nhiệt 18–28°C là chung quy trình. NCState
60–65°F cho sinh trưởng thân lá xà lách giữ qualifier giống/đêm/nóng kéo dài.
Không có bằng chứng đủ để đổi chúng thành khoảng giai đoạn đầy đủ hoặc ngưỡng gây hại.

**Đổi và lý do:** config nguồn riêng + projection v9 kiểm quote/span/documentSHA,
1 observation/4 profiles; giữ dữ liệu cũ. Chọn theo crop/system/goal/stage và cùng
nguồn ở hai đầu cửa sổ, giữ protocol-general riêng. Scope-only stage không ép
lọc RAG. Đổi F→C chính xác, độ lệch RH là điểm phần trăm. `S01_DAT_WATER` phát hiện
“sau cấy” bị thêm TRANSPLANTING: đã chặn nhầm lịch sử; sửa anchor đa trang về trang
đầu hợp lệ. Không sửa prompt/SQL/index hoặc khôi phục pipeline cũ.

**Đo cuối:** cùng 24 câu baseline tái tạo 24/24,0 lời đổi/0 primary changes; nguồn/
điều kiện/tuổi/phép so cũ giữ nguyên, khôngclaim cải thiệncohort cũ. Bộmới 15 development
có 15/15 contract qua,6 lời đổi/9 giữ;7 phép so stage và 5 protocol-general. `S01–S05` là
**cùng một bối cảnh 9 DAT cải xanh** qua tưới/phân/phun/che/tiêu; `S10` xà lách
stage đã báo. `S06–S09`, `S11–S15` loại sai gốc/hệ/giai đoạn/cây/chưa gieo. Không
thay 24 câu bằng 15 câu; ca gieo mới chỉâm, cấy/thu chưa có ca dương mới. Bộ 15 cấpDAT
có cấu trúc, chưa đo lại parsingfree-text/end-to-endv9. MộtWeatherpacket thật
đã lưu dùnghồi cứu, không gia hạnexpiry/gọi mới.1.343 tests qua; shared 550 executions,
17 V3 failcũ/0 mới;47 giữ/28 NA/5 latencytăng, tải chưa kiểmsoát. Không đo weather
skill/neuralranking/Geminiquality mới; Weather Model và nghiên cứu giữ nguyên.

**Review/adoption:** Codex tác giả đọc phần thay đổi/loại trừ, không chuyên gia hoặc
farmerstudy/held-out. GO scoped projection/preview; NO-GO default rollout. Source-card
xà lách kế thừa title mục rau muống dù quote đúng: công khai trongreview, cần sửa
metadata theo mục sau. Đây không phải 15 nhãn khuyếncáo đúng hoặc 5 quan sátđộc lập.
Cờ false/catalogserving v4 giữ nguyên; v9 chỉđánhgiátườngminh. [Phương pháp, bảng phủ,
lời cuối và kết quả](../../reports/development/20261209_crop_stage_sources01/RESULTS.md).
NguồnPDF local/ignored, dọn bản Đà Nẵng mới không dùng theo receipt, giữ receipt/hash.

**Next dependency:** source-age/stage/environment còn thiếu cho ngò/cải cúc/rau
muống và các gốc tuổi khác; không bịa khoảngđểđủ 5 cây. Bổ sung nhãn sản phẩm cho phun,
kiểm metadata/ChatService v9 rồi nhãn nội dungđộc lập. Không quay về sửa riêng chữ
hoặc báo toànG6.5 đãqua. Entry này supersede “0 stagecomparison” chỉ cho bộ mới đủ
điều kiện; cohort cũ vẫn 0. Earlierentries/reports giữ bấtbiến.

## G6.5C/D, 09/12 — nối quan hệ môi trường đã có, lấp hai dải gió thấp

**Lỗi có bằng chứng:** `water_work`, các `CONF-01-*`, `heat_work`,
`transplant_work`, `spray_foliar`, `spray_pesticide`, `spray_and_water` và
`spray_near_harvest` đi qua compiler mới nhưng thiếu quan hệ môi trường từng
được kiểm ở renderer cũ. V4 thiếu `environment_relations`; không phải mọi ô
đều thiếu nguồn. Bảng gió chỉ có dải2/3, bỏ dải0/1 sẵn trong cùng snapshot.
Khó vì quan hệ phải tồn tại xuyên ranh giới projection/renderer, T và RH phải
cùng mốc, nguồn gió mean khác forecast instant, và mốc nhiệt/RH của pesticide
không tự chuyển sang phun phân lá. T/RH của mẫu giờ nằm ở endpoint, khác đầu
khoảng mưa; đã thêm hồi quy ngăn lọc nhầm giờ.

**Đổi có lý do:** projectionv6 kiểm4snapshot/anchors, giữ nguyên canonical
rows/6generalrefs/57stage-records và source protocols. Adapter gọi lại bộ kiểm
quan hệ đã có thay vì viết ngưỡng vào prompt. Render có source quote/link;
không cấp quyền phun hoặc suy liều tưới/đất. Bổ sung0–0,2 và0,3–1,5m/s từ
NOAA; gió chỉ được so độ lớn. Nhánh nóng–khô dùng AND cùnginstant, áp pesticide,
loại khỏi candidate hours nhưng không đè PHI. Cấy thêm che sau trồng có điều
kiện, không nhận nắng nóng/stress nếu chưa có phép so tương thích.

**Đo cuối:** baseline24/24 trùng vòng trước; cùng19work/5controls,21thao tác,
13lời đổi/11giữ,67→81cards.19/19ca giữ quote/URL/conditions/restrictions cũ,
tuổi/nguồn chính/stage/numeric comparisons không đổi. Quan hệ nước9ca,gió4,
sau cấy1; source có thể overlap. Nhánh nóng–khô dương0ca trong cohort; chỉ test
biên/fixture, không nhận đã cải thiện phun thực tế. Replay9Weather runtime cũ,
không HTTP/Gemini/neural/training mới.1.322testsqua, shared100RAG/450Decision
giữ17V3fail/0mới;47giữ/28NA/4latencyp95tăng/1giảm, không có nhãn advice mới.

**Review/adoption:** Codex tác giả đọc13cặp đổi, kiểm thêm thông tin có nguồn và
đúng trọng tâm công việc, không chuyên gia/held-out. Câu nhắc cân bằng nước
chung có risk thêm chữ; chưa chứng minh hữu ích hơn chỉ từ activation counts.
GO projection/preview, NO-GO default rollout/globalqualityclaim. Cờ/cấu hình
phục vụ vẫn v4/false, không sửa.env hay rebuild backend/frontend. Trung gian
giữ nguyên; kết quả cuối `candidate24_final02`, `tests_full_final02`,
`system_final02`, `system_compare_final01`. [Báo cáo/lời và cách đo](../../reports/development/20261209_environment_runtime_relations01/RESULTS.md).

**Phụ thuộc chưa qua:** stageinventory57 gồm nhiều observation/work/harvest
events, không phải57giai đoạn.15/19thiếu stage phù hợp,1chưa gieo,3RESOLVED
đềuSOURCE_OBSERVATION_ONLY/khôngage_interval;0phépso môi trường riêngstage.
Làm rõ ý nghĩa count3, không nâng nó thành3khoảngstage đã xác nhận. Discovery
rộng đã xem Alabama/USU/NCState: nhiệt cây con nhà kính, nhiệt đất nảy mầm,
duration sau mọc không được ép cho ruộng/DAS. Next là cặp nguồn tuổi–stage/mốc
công việc và môi trường đúng đại lượng/hệ trồng cho5cây, không chỉ phân; phun
cần đúng nhãn cho giới hạn/rainfast/PHI. Giữ đường tư vấn theo tuổi công việc
phù hợp khi chưa đủ để đặt tên giai đoạn; không bắt một tài liệu chứa tất cả.

## G6.5C/D, 09/12 — nối chọn nguồn/công việc vào runtime, kiểm lời thật trước rollout

**Lỗi nhìn thấy:** `drainage` lấy thinning; `transplant` kéo nhiều quy trình;
`foliar/pesticide` thiếu hướng dẫn do overlay dùng chung bị gắn theo cây của câu
development đầu tiên; tưới cây 15 DAS kéo hướng dẫn nảy mầm. Formatter legacy
và bộ kiểm offline đi hai đường nên nối API Weather riêng chưa sửa được lời cuối.
Khó ở chỗ cùng tài liệu có nhiều công việc, mốc tuổi có thể nằm trong trigger
thay vì cột age, và “10–15 ngày sau thúc một” không phải DAS. Tài liệu bón cũng
không tự cung cấp cơ chế mất phân hoặc điều kiện dùng thuốc. Cần nối đúng vai trò,
không thêm một loạt câu vào prompt hoặc chỉ cắt chữ dài.

**Đã làm:** module `work_answer.py` + projection `.runtime/work_advice_v4` giữ
source/version/quote/conditions/restrictions, chọn một protocol chính, xét lại
tuổi trong ngày hỏi, lịch thu đã báo và thời gian cách ly. Bộ ghép mới dùng
hourly-primary thật, không chia mưa 6h. Phân loại mưa theo đúng thời lượng;
độ lệch nhiệt/ẩm so nguồn chung được ghi chung, không nhận stage-specific stress.
Các tài liệu dùng chung được mở đúng crop scope đã kiểm; không mở toàn bộ theo
từ khóa. Bổ sung nguồn TTKNQG về thu hoạch ráo sau discovery không giới hạn domain,
kiểm relevance → nguồn gốc → nguyên văn/span/SHA; không thêm số ngưỡng hoặc liều.
Gemini chỉ sắp xếp finite checked atoms; trace ghi rõ vai trò, fallback/cache,
không gọi một phản hồi bố trí ID là chấm nông học độc lập.

**Phạm vi đo:** cùng 19 work/5 source controls, đủ tưới/tiêu/phân/phun/gieo/cấy/
thu/che và hai câu phối hợp; prospective riêng chín ca/5 cây qua ChatService,
nguồn giờ thật, SQL/canonical đọc thật, E5/Qdrant/RRF/BGE thật khi có eligible
rows. Gieo dùng source overlay đã kiểm, không giả claim dense chạy khi không có
eligible rows. `spray_unspecified` phải làm rõ vật tư, không tính đó là mất data.
Giữ held-out và Weather test tables; không lấy self-review làm expert gold.

**Đọc lời và sửa tiếp trong vòng:** `spray_near_harvest` phải nêu ngày08/12 và
cách ngày phun một ngày, ưu tiên PHI trước khung thời tiết; `harvest_work` đối
chiếu 31 DAS với nguồn30–40 DAS, không suy đã chín; `CONF-01-xa_lach` tránh ưu
tiên nhánh cây bệnh khi chưa báo bệnh. Kiểm provider đảo thứ tự phát hiện câu mở
Weather có thể bị đẩy sau chi tiết mưa: đã khóa ownership câu mở riêng. Hai lần
scorecard đang chạy gặp guard “Python source changed”, giữ failed runs và chạy
lại sau khi đóng băng code, không nhận hai lần đó đã đo xong.

Chi tiết, kết quả cuối/regressions/adoption và preview tại
[work_runtime_finish01](../../reports/development/20261209_work_runtime_finish01/RESULTS.md).
Không bật mặc định trước khi người dùng đọc bản trả lời, theo yêu cầu preview
trước rollout. Điều còn thiếu là nguồn stage-specific/multi-variable/product
limits ở các tổ hợp chưa có tài liệu, và nhãn nội dung độc lập; không biến việc
nối runtime này thành tuyên bố “đã có câu trả lời tốt nhất” hoặc toàn G6.5 qua.

**Kết vòng đã đo:**19work/5controls,21thao tác,20có nguồn chính/1phun cần làm rõ;
67cards/22phép so/3stage được resolver xác định. Probe9/5cây:9Gemini responses
hợp lệ,8hybrid executions; gieo dùng overlay. Hai packet gieo/thu được sắp xếp lại
trên cùng Weather đã lưu sau sửa giữ cách thu và không cộng tuổi trước gieo.
Toàn vòng2Weather HTTP +20Gemini attempts, không giả không tốn quota.
1.306tests đạt; frontendbuild/13checks và7SSRquote/linkchecks qua. Shared550
executions/80metrics giữ đúng17V3fail,0mới;47giữ/28NA/2latency nhanh/3chậm.
Phép đo cuối là `frozen24_final07`, `runtime_final02`, `publication_final04`,
`system_final06`; prior reports/runs giữ nguyên. GO bản xem trước có kiểm,
NO-GO default rollout/globalqualityclaim. Cờ mới false, không sửa.env hoặc build
container phục vụ. Docker/dịch vụ dữ liệu chỉ được mở lại để kiểm cô lập.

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

## G6.5C/D, 09/12 — sửa gốc lịch, tìm được dữ liệu giờ lưu trữ và kiểm ứng viên

**Lỗi và nguyên nhân:** `spray_near_harvest/parsed_request` nói “hai ngày nữa”
tại clock 06/12 nhưng field report “còn2ngày” báo05/12 bị dùng làm ngày07/12.
Đã sửa shared calendar resolver: lời báo mới rõ chỉ supersede kế hoạch tương
đối cũ ở ngày trước; ngày tuyệt đối/cùng clock mâu thuẫn vẫn conflict. Giữ quote,
clock, lịch cũ, không thay observed_at hoặc làm mới triệu chứng. Phun07/12 và
thu08/12 cách1ngày theo lịch, không coi là đủ24h PHI. Lead chỉ dẫn constraint
cách ly[12], không rải các lịch thu khác; source cards/raw và constraints còn.

**Hai kết quả tách riêng:** cùng24 exposed-development,19work/5controls,
21operations đủ tưới/tiêu/phân/phun/gieo/cấy/thu/che. Paired không thêm Weather:
1main sửa/18giữ,1lỗi ngày sửa. Tính lại196ứng viên từ clocks/ngày nguồn, không
chọn ngày ít mưa nhất. Năm controls nguyên;19raw/source/requiredconstraints giữ.
Không claim toàn C/D qua hoặc đáp án tốt nhất từ một lỗi lịch đã sửa.

**Không dừng ở báo thiếu dữ liệu:** rà24rawHTTP gốc xác nhận không có hourly.
Tra Single Runs API sơ cấp, tách với Historical Forecast dạng stitched series.
Thực hiện3HTTPweather requests córeceipt (probe và2run15ngày), lấy được runIFS
12UTC05/12 cho14,00/109,00 và12UTC01/12 cho14,25/109,00. Gắn19case đúng vị trí,
lưu raw/URL/clockthật/hash, kiểm context=normalize(raw)/grid/query/receipt.
Không giả fetched_at cũ hoặc expiry. Thời điểm công bố lịch sử chính xác chưa
có; chỉ mode riêng retrospective mới nhận, không gọi là operational-as-of test.

**Intervention riêng:**17main đổi/2giữ,19ca có packet giờ nhưng không lấy đó làm
advice accuracy. Nguồn giờ07/12 mưa13–17 tổng1,4mm;3khung6h đầy đủ so được cho
0/0/1,4 với native1,5686/2,1155/1,5443. Giữ bất đồng dự báo, không chọn nguồn vì
thuận câu trả lời.8giờ có ánh sáng không mưa để so ở ca phun lá; Pareto theoT
điểm và bức xạ tới trung bình giữ06–07(24,5°C/66Wm²) và17–18(27,3°C/2Wm²).
Không invent trọng số, không tối thiểu gió thành an toàn; RH/wind/gust/nhãn và
rainfast vẫn phải kiểm. Mỗi khung tính lại tuổi/lịch;0action được tự xác nhận.
Ca gần thu ưu tiênPHI; phun chưa rõ vật tư giữ câu hỏi, không nhồi bảng mới.

**Khó và điều đã kiểm:** run khởi tạo không bằng thời điểm công bố; giờ mưa
forecast không bằng quan trắc/phút tạnh; zero0,01 không được coi0; pointT/wind
khác periodmean radiation và gustmax; bức xạ tới của nguồn giờ khác SSR thuần.
Nháp xử lýexpiry=None bị lỗi, đã giữfailure và sửa mode riêng không bịaexpiry.
Test từng đòi4overlap là sai vì2mép cắt: giữ đúng3, không sửa phép đo ép đủ4.
Rà đọc thêm còn metadata tiêu đề rau muống đi cùng trích xà lách ởsource cũ,
không dùng trích đó để cho phép phun; cần rà metadata/locator, không gọi kho hoàn hảo.

**Đo cuối/adoption:**1.252tests đạt,1warningSQLAlchemy cũ. Shared100RAG/450Decision/
80rows giữ đúng17V3fail cũ,0mới;47unchanged/28NA,3latency nhanh/2chậm, không claim
performancegain. Rà tác giả1calendarfix,4timinginformation cònconditional;5tưới
đêm và các quan hệ phối hợp/nước/cấy/thu cònpartial, không expertgold/accuracy.
[Báo cáo, cách đo, lời thật và từng ca](../../reports/development/20261209_candidate_context_finish01/RESULTS.md).
GO logiclịch/packet/preview;NO-GO chat mới. Không deploy/restart, khôngtrainWeather,
khôngrerunE5/BGE/index/SQL hoặc gọiLLM. TiếpC/D là kiểm điều kiện sản phẩm/nguồn
và tính tương thích các việc, cùng19/5; vận hành cần snapshotgiờ phát/lưu trước
clock và freshness, không thay bằng runhồi cứu tải sau. Giữ nhiệm vụ cảtưới/
tiêu/phun/phân/gieo/cấy/thu/che, không quay lại chỉbón hoặc chỉrútngắnchữ.

## G6.5B/C/D, 09/12 — sửa cách nối Weather với công việc, không nhận lời cũ là đạt

**Failure/user cases:** attachment tưới phân `actual5-1/native_6h` và phun phân
lá `spray_foliar/parsed_request` vẫn liệt kê số, chưa giải thích gió/nhiệt/ẩm và
mưa từng khung. “Khi trời tạnh” không phải giờ được tính ra. Chưa có quyền coi
source/citation checks là farmer answer quality. Scope vẫn đủ tưới/tiêu/phân/
phun/gieo/cấy/thu/che; không quay lại chỉ tối ưu phân.

**Data/source:** lấy toàn văn NOAA Beaufort, Health Canada drift, FAO56, khuyến
nông Đà Nẵng 2022 và PDF 94/2025/QĐ-UBND Đà Nẵng. Đọc ảnh trang1/67: text
extraction mất số/ngày nhưng ảnh có94 và22/12/2025; mục ngò có aftercare tưới
nước sạch sau tưới phân. Config v2 giữ quote/offset/snapshot/document/ảnh hash,
v1/runs cũ giữ nguyên. Tưới sau phân là thông tin từ quy trình độc lập, không
đổi lịch bón HưngYên hoặc nhập bảng liều/thuốc của nguồn mới.

**Chosen change:** compiler ghép T/RH cùng instant, kiểm AND T>25/RH<40 theo
nguồn drift chỉ cho pesticide; không gán cho phân lá/nước. Gió chỉ đối chiếu
độ lớn với bảng mean, không gọi forecastinstant là cấp duy trì hoặc cho phép
phun. Net shortwave so tương đối giữa các khung, không đổi thành GHI/UV/nắnggắt.
Mỗi tổng6h đổi lít/m²; bảng cấp mưa vẫn đúng12/24/48h. Nháp đầu phát hiện
Z/+00:00 làm mất cặp T/RH: sửa canonicalinstant và thêm kiểm khác giờ/chỉ một
điều kiện. Năm câu tưới đêm không thêm bài giảng FAO ngoài trọng tâm; phun nước
và chưa rõ vật tư không nhận giới hạn thuốc. Toàntrace còn nguyên.

**Measured:** cùng19work/5controls/21operations,13main đổi/6giữ,5controls nguyên;
19raw/source/requiredconditions giữ. Knowledge intervention, không paired
semantic accuracy trên cùng snapshot. Rà tác giả4ca thêm thông tin hữu ích,
4được/mất,10giữ mức thông tin,1lỗi ngày thu cũ; không expertgold hoặc approved
action.1.222tests đạt,1SQLAlchemywarning cũ. Shared cuối100RAG/450Decision/80rows
giữ đúng17V3fail cũ/0mới;47metricsunchanged/28NA;3latency chậm/2nhanh, không nhận
performancegain. [Kết quả/phương pháp/ca](../../reports/development/20261209_weather_work_relations01/RESULTS.md).

**Why difficult/next:** số mưa6h không xác định giờtạnh, ngưỡng meanwind không
khớp pointwind, radiationnet không phải nắnggắt, nontrigger của một rủi ro không
đủ cho phép phun. Bảng nguồn ĐàNẵng có mốc “sau trồng”, không đổi thành DAS chỉ
vì đoạn trên nói gieo. Có client hourly/resolution trong repo, nhưng research
AI route không lấy hourly khi research!=None; phải nối nguồn phụ với provenance
và issueclock, không thay forecastcũ bằng forecast mới rồi gọipaired.
`spray_near_harvest` vẫn sai ngày hồ sơ so “hai ngày nữa”: giữFAIL, không sửa
bằng văn phong. GO data/relations preview, NO-GO chat/canonicalvectorpublish.
TiếpG6.5C là context/planner/nhãn và timing; G6.5D đo lại quyết định hữu ích,
không thêm đoạn giải thích đại cương để che một phương án chưa kiểm.

## G6.5B/C/D, tiếp qua09/12 — giải thích mức mưa, bổ sung nhiệt và lời công việc trực tiếp

**Failure:** user chỉ ra sowing8,35mm/24h chỉ ghi nhãn “mưa”, không giải thích;
transplant/spray_foliar còn liệt kê số mà thiếu nhiệt đối chiếu; tất cả6h có mưa
nhưng lời như tránh cảkhung. Source metadata đã có compound temperature ranges
chưa được so vì quantity chưa được rà, không phải toàn bộ kho thiếu nhiệt.

**Chosen change/data:** rà lại ảnh nguyên trang259/242 HưngYên, tạo component
views riêng cho growth/preferred/day/night. Author quantity review diễn giải
ambient context, không invent measurementheight/statistic. So mô tả xàlách8–25°C,
cảicúc15–20°C; day/night chưa vào comparator. Bổ sung ngò10–30°C từ UC7236 đã đọc
fulltext qua web; tải byte thất bại, document hash NOT_AVAILABLE và chỉ lưu quote
snapshot hash, không giả full-document seal. UC CalFresh2trang đã tải/đọc ảnh:
tránh tưới quá nhiều, ưu tiên rãnh/nhỏgiọt thay overhead. HưngYên260 cùng quy trình
cấy cung cấp trước/sau bứng/trồng. Nguồn California là tham khảo quốc tế, không
ngưỡng riêng theo tuổi hoặc khuyến cáo liều/thuốc tại ViệtNam.

Bản PDF46-btnmt cũ có chỗ trống ban hành; tìm và tải bản Công báo đã ký, kiểm ảnh
bảng24: cận mưa12/24/48h giống catalog cũ. Giữ catalog/runs cũ bất biến, thay link
public của lời mới và nói rõ cận trước link.8,35mm/24h cao hơn bậc nhỏ nhưng dưới
mưa vừa>16 và mưa to>50; không suy cường độ tức thời hay xác nhận không thể úng.

**Gate clarification, không hạ chuẩn an toàn:** có thể đưa lời tham khảo có điều
kiện từ mốc tuổi + khoảng môi trường chung + hướng dẫn công việc trực tiếp. Không
bắt mọi việc phải có ngưỡng sinh lý riêng theo tuổi mới cung cấp thông tin.
Giữ chỉ số stage-specific/effect/action đầy đủ tách riêng, không đổi0thànhpass;
cấy có đủ phần giải thích tham khảo có điều kiện, không phải observed4–6lá hoặc
local agronomic approval. Phun/PHI/giờtạnh vẫn phải đúng dữ liệu/nhãn; không dựng
giờ cụ thể bằng chia tổng6h hoặc cho điểm mưa thấp. Đây là nguyên nhân dữ liệu
thời gian còn khó; muốn giải quyết phải có hourly/nowcast cùngsnapshot/nguồn.

Scope giữ19work/5controls và mọi họ việc. [Kết quả/preview/review](../../reports/development/20261208_work_answer_completion01/RESULTS.md).
Nguồn mới là knowledge intervention; không gọi chênh coverage với snapshot cũ
là paired semantic gain hoặc accuracy. Có baseline mode và enriched mode được
ghi rõ; Weather/questions/clock/raw generation và các điều kiện cũ vẫn giữ.
Kiểm cuối1.209tests đạt,1warning cũ; shared đúng17V3fail cũ/0mới,47metrics
unchanged/28NA,5latency chậm hơn baseline ở lượt cuối, không nhận performance gain.19source/raw/constraint checks giữ,5controls
nguyên. Rà tác giả2PASS/16PARTIAL/1FAIL, không expert accuracy; context ngày thu
mâu thuẫn vẫnfail. Một ca cấy đủ phần giải thích tham khảo có điều kiện, metric
stage-specific/action validated vẫn0. Chưa publish canonical/vector hoặc bậtchat.

## G6.5B/C, 08/12 — ba tầng đã nối trong packet, thiếu nguồn stage-specific còn nguyên

**Failure:** user hỏi ba tầng ở đâu trong preview farmer_advice_finish01. Preview
mới có Weather và lịch/hướng dẫn;23 phép so tham chiếu trong8ca chưa được đưa vào
lời chính. Không phải mọi case đều có dữ liệu chuẩn theo tuổi:668profiles chỉ có
ba profile numeric general được rà để so nhiệt/ẩm; không được đổi chúng thành
ngưỡng cho13/16/23ngày. Đây là vấn đề dữ liệu/quan hệ và nối kết quả, không giải
quyết bằng sửa prompt hoặc thêm nhãn “nóng/ẩm” do AI tự nghĩ.

**Chosen change:** compiler/verify ba tầng trong work_decision.py dùng cùng
source/clock/native binding; verify lại Weather interpretation và mọi comparison.
Tầng1 chọn khung12/24h đầy đủ theo bảng nguồn, không chia6h vào bảng24h. Tầng2
giữ tuổi tại khoảng hỏi, điều kiện stage và general references riêng. Tầng3 giữ
source-work premises đã kiểm; chênh lệch mô tả không bị nâng thành giới hạn thao
tác. Trace lưu cả7đại lượng và các quan hệ còn thiếu. Không ép mọi đoạn vào lời:
drainage_work hỏi cách làm rãnh và spray_unspecified cần xác định vật tư, nên so
nhiệt chung ở2ca này ở trace;6ca còn lại đưa số chênh có nguồn ra lời chính.

**Observed:** cùng19work/5controls/21operations,14ca mô tả mưa theo bảng;23phép
so trong8ca;3ca so lịch công việc;1ca cấy xà lách có ước tính cây con theo cửa sổ
20–25DAS, tuổi tại ngày hỏi23DAS. Không xác nhận4–6lá hoặc toàn giai đoạn từ tuổi.
Xà lách RH80,68–92,43% so65–75%: cao hơn cận75%5,68–17,43điểm phần trăm. Nguồn
chung, không phải chuẩn riêng của tuổi23ngày hay lý do tự cấm cấy/phun.

**Gate chưa qua:**0ca có đủ stage-specific environment→effect→work. Bản nối giúp
nhìn được dữ kiện/căn cứ đã có, chưa có nhãn độc lập để nhận chất lượng tăng.
Weather model/E5/BGE/nguồn/quy trình đã chọn không đổi. Toànscope tưới/tiêu/phân/
phun/gieo/cấy/thu/che vẫn giữ. [Report/preview/checks](../../reports/development/20261208_three_layer_join01/RESULTS.md).
1.202tests đạt,1warning cũ; shared cùng100RAG/450Decision/80rows vẫn đúng17 lỗi
V3 như baseline,0mới;47metrics unchanged/28NA,3latency chậm/2nhanh. Không nhận
quality hoặc performance gain.16lời đổi/3giữ,5controls nguyên;0API/serving change.
Next B là dữ liệu đúng stage/measurement/effect, C xử lý quan hệ đó và bối cảnh
ngày thu mâu thuẫn, D mới chấm lời cuối. Không nhận ba tầng hoàn tất từ packetcount.

## G6.5D, 08/12 — sửa lời xuất bản, không biến thiếu dữ liệu thành nội dung chính

**Subsystem:** farmer publication, source-reference fallback; nối một mô tả mưa
G6.5B đã có nguồn. User chỉ ra ba câu cảnh báo rỗng trong preview cũ. Năm ca
cai_xanh-07/xa_lach-07/rau_muong-07/ngo-07/cai_cuc-07 dùng Weather fixture kiểm
nguồn, không phải dự báo hiện tại. Không được lấy fixture đó làm bằng chứng rằng
TCN thật thiếu mọi đại lượng. Bộ lọc cuối chỉ gỡ đúng đoạn chẩn đoán không có số
liệu/citation, giữ trong trace; câu hỏi trực tiếp về dữ liệu thiếu và mọi điều kiện
nguồn vẫn giữ. Đây là sửa hiển thị mặc định hẹp, không bật tuyến generation mới.

Trên cùng50 ca:5 thay đổi,15 đoạn kỹ thuật được gỡ,50/50 bảo toàn trường ngoài
hiển thị và danh sách nguồn. Trên cùng19 công việc+5 đối chứng:13 lời provider
được dùng lại,6 lời tham khảo máy chủ qua cùng bộ kiểm nguồn/điều kiện. Hai lượt
Gemini mới lỗi quá tải; dừng gửi sau2 lỗi liên tiếp,4 ca không gửi. Không gộp6
fallback thành provider success, không gọi availability là chất lượng. Phun,
tưới, phân, gieo/cấy, tiêu, thu và che đều có trong bộ đo; không phải chỉ bón phân.

Khó ở chỗ một tổng mưa6h có ích nhưng không chỉ ra phút tạnh; số tuổi có thể
so lịch bón/cấy nhưng không chứng minh cây có đủ lá hay đúng quy trình; nguồn
phun nói gió mạnh không đồng nghĩa đã có giới hạn của thuốc đang dùng. Giữ các
khác biệt này trong cấu trúc kiểm, tránh đổ cảnh báo kỹ thuật vào lời chính.
Sowing_outlook có cực đại8,35mm/24h trên các khung đầy đủ, phân cấp “mưa” theo
QCVN; không gọi110,38mm của nhiều ngày là mưa to24h hay xác nhận úng.

**Chưa qua toàn G6.5:** spray_water thiếu nguồn thao tác; các CONF-01 còn hướng
dẫn chung thay vì kết luận tưới đêm; harvest_work chưa kết luận thu sớm vì mưa;
heat_work còn nguồn chung và đoạn chuyển cây ngoài trọng tâm; spray_near_harvest
có ngày thu ghi nhận không khớp cách nói “hai ngày nữa”, phải xử lý bối cảnh trước
chọn lịch. Không xóa các ca này để đạt. Phụ thuộc kế là G6.5B/C: dữ liệu/quy trình
và bối cảnh đúng, rồi mới đánh giá lời cuối D. Thông tin đất chỉ bổ trợ, không bắt
nông dân cung cấp phép đo hoặc dùng thiếu đất để chặn mọi thông tin.

[Báo cáo và review từng câu](../../reports/development/20261208_farmer_advice_finish01/RESULTS.md).
Vòng source_role_completion01 trước có dữ liệu kiểm hợp lệ nhưng prose bị lỗi
mã hóa và entry handoff chưa chèn thành công; entry này supersede mô tả đó,
không sửa các run niêm phong. Kiểm cuối:1.193 tests đạt,1 warning cũ. Shared mới
cùng100RAG/450Decision/80rows vẫn đúng17 lỗi V3 như baseline,0 lỗi mới;
47metrics không đổi,28NA,4latency chậm/1nhanh. Codex tác giả rà19 lời thực:
2PASS/15PARTIAL/1FAIL/1NOT_AVAILABLE theo mục tiêu câu hỏi, không phải accuracy.
Nhận sửa hiển thị hẹp trong source; chưa deploy/restart hoặc bật v9/fallback.

## G6.5B, 08/12 — Docker/data services đã khôi phục, có shared scorecard mới

**Subsystem:** integration evaluation + source-data diagnosis. Supersede trạng
thái shared chưa chạy được ở entry trước, không sửa report cũ. Docker engine
có nhưng PostgreSQL/Qdrant/MinIO đang dừng, `system` OperationalError. Start
các container có sẵn, không recreate volume; PostgreSQL accepting connections,
backend/MinIO/Postgres healthy, Qdrant up. Hai run mới system_ready02/repeat03
hoàn tất trong [weather_resume01](../../reports/development/20261208_weather_resume01/RESULTS.md).

Cùng100RAG/450Decision/80rows với baseline work_knowledge_graph01/system_final03:
17case/variant/check source_text_present giống hệt,0case fail mới;47metrics
unchanged/28NA.5latency_p95 chậm hơn baseline ở cả2run; lượt lặp giảm so lượt
đầu nhưng không đủ claim cải thiện hoặc quy nguyên nhân cache/khởi động.
FullEngine p95 baseline219,371ms →355,654ms →226,107ms; giữ cả2lượt.
Không đổi code/nguồn/cấu hình serving/prompt/model, không provider/training/
index hoặc DBwrite bởi evaluator.832unit tests là vòng code trước, không count mới.

Diagnostic có sẵn PUBLIC_SOURCE_ATOMS_V4 chạy thêm trên saved responses:
43/48eligible qua,5fail;2canonical không có packet ghi excluded. Không thayV3,
không gọi17→5 là improvement. Cases cai_xanh-07,xa_lach-07,rau_muong-07,ngo-07,
cai_cuc-07 đều rain/wind. Missing có source-description/giới hạn che hoặc
thao tác tiêu; cần rà vai trò/hữu ích, không ép chép mọi đoạn để pass và không
coi5fail tự động là5câu nguy hiểm. Đây là software diagnostic, chưa expert labels.

Rà frozen668profiles để chuẩn bị tầng2: numeric đủ điều kiện hiện là general
references, không tự nâng theo tuổi. Discovery mở có ledger relevance/rejection:
quy trình VN cần primary/fulltext; PDFdirectfetchfail giữsearch-only; trialweather
không là optimum; microgreens hydroponics khác upland leaf crop.0source admission.
Không đổi67cropcomparison cũ hoặc niêm phong nguồn chưa xác minh làm chuẩn mới.

Adoption: shared measurement COMPLETE, vẫn NO_GO_TECHNICAL_FAILURES/NO chat.
Next G6.5B source tuổi–stage–environment + source/work roles ở5raincases; C/D
chưa qua. Phạm vi toànwork giữ, không quay về fertilizer-only hoặc prompt-only.

## G6.5B, 08/12 — bắt đầu thực thi ba tầng, hoàn tất phép đối chiếu nguồn tầng1

**Subsystem:** measurement-compatible Weather interpretation / numerical
reference admission. User yêu cầu nhớ ba tầng: số→ý nghĩa; tuổi→stage→môi trường
phù hợp→độ lệch; điều kiện cây+Weather+công việc→phương án có lý do. Đã lưu bền
trong AGENTS.md và đầu WORK_KNOWLEDGE_DESIGN.md; graph không phải ràng buộc công
nghệ. [Report/code/data/preview](../../reports/development/20261208_weather_interpretation01/RESULTS.md).

Failure cụ thể: actual5-1/native_6h đã có mưa5,23mm/18h nhưng thiếu tổng24h;
phải giữ phần dùng được và không gọi nó là ngày đầy đủ. Mốc T/RH/gió cũng không
đủ tự tạo nhãn nóng/hanh khô hoặc cho phun. Native projection cũ thiếu QC metadata
gió và không giữ Td/STR trong tập đối chiếu; chưa chứng minh rawforecast bị lỗi.

Chosen change: thêm validate/interpret/verify trong weather_reference.py,
config bảng nguồn có parent path/hash; pipeline replay cố định. Adapter opt-in
đọc đúng saved raw donor, kiểm binding/run/grid/cutoff và giá trị cũ; giữ Td,
STR âm và kiểm lại QC/u/v/hypot. Default projection không đổi. Không lấy thiếu
QC làm0. Tolerance1e-12 chỉ kiểm nhất quán phép tính gió, không ngưỡng nông học.

Mưa chỉ phân cấp tổng liền kề đúng12/24/48h, không prorate/intensity/soil. Giữ
cả tổng đoạn có độ phủ, không cộng qua gap/overlap. Tmax phải đúng thống kê và
ngày; giómean10phút/10m khácinstant; SSR/STR chỉ mean net flux, không GHI/PAR/UV.
Đã kiểm lại PDFphụlụcB trang21 và nguồn CụcKTTV theo METHODS; không nhập ngưỡng
cropstage hoặc giới hạn thuốc mới. Nhãn khí tượng không là action permission.

Cùng19work/5controls/21operation,196candidate:14candidate có mưa đủ chuẩn để
phân cấp;192 subwindows trong requested windows (có chồng, không independent),
0/19requested có tổng đúng mép24h. 1.974 lượt mô tả,634 đổi mean flux (có lặp),
0 adapter/interpret exclusions cuối. Native không có Tmax/meanwind nên0nhãn
nóng/cấpgió. 67 crop comparisons cũ giữ nguyên, đều general/not-age-specific.
Không có label/gain advice hoặc Weather skill mới. Tất cả work families giữ.

Replay01 phát hiện335lượt gió thiếuQCprojection; final04 xác minh từ raw.
201pairedchecks bảo toàn mô tả cũ/phâncấpmưa/5controls. 832tests đạt1warning;
không cộng test giữa các lượt. Sharedrun bị OSError, chi tiết gốcNOT_AVAILABLE;
probe sau Dockerunabletostart, giữ INCOMPLETE_NOT_ACCEPTED. Không compare sau
run dở hoặc gán17 lỗi baseline thành kết quả mới. NoAPI/index/training/SQL/chat.

GO arithmetic/reference development; G6.5B còn phần nguồn stage-specific và
mechanism/work, C/D chưa đạt. Next: admission nguồn môi trường theo cây/giai
đoạn và tác động đúngwork/material, rồi candidate với ràng buộc/JOINT-aftercare
và lời cuối cùng19/5. Shared cần runtimeDocker để hoàn tất, không vì testcounts
mà nhận tư vấn đã thông minh hơn. README và plan cập nhật, report cũ bất biến.

## G6.5, 08/12 — hợp đồng kết luận và truy xuất đủ bằng chứng, có giới hạn

**Subsystem:** multi-variable feasibility/candidate planning + retrieval contract.
User chỉ rõ graph cần dẫn đến kết luận phun/không phun và lấy nhánh gọn, đủ,
đúng; không chuyển một khối tài liệu sang prompt. Đã bổ sung thiết kế ở mục7
của WORK_KNOWLEDGE_DESIGN.md: hồ sơ từng candidate, vai trò cấm/bắt buộc/ưu tiên/
thông tin có nguồn, bốn kết luận và các ô bằng chứng theo công việc/vật tư.
Khác biệt quan trọng: không thấy một điều kiện cấm không chứng minh được phép;
thiếu thông tin cũng không tự thành không được làm. Không dùng tổng điểm tùy ý
để bù điều kiện cấm. Retrieval theo ô, giữ protocol riêng, mở rộng cạnh có mục
đích, phát hiện thiếu/xung đột và bảo toàn ràng buộc trước giới hạn context.

Đây là PROPOSED/DESIGN_ONLY, không có code/evaluator/nhãn hoặc phép đo mới,
không sửa sealed report/serving. Các gate cần kiểm gồm mandatory evidence
omission, scope/material mismatch, unsupported conclusion, source coverage,
counterfactual logic, context budget/latency và lời cuối trên cùng19/5. Chưa có
nhãn độc lập để nhận semantic completeness. Next vẫn G6.5B: admission quan hệ
số/cơ chế cùng scope; C dùng chúng để kiểm candidate, không để model tự bỏ phiếu.

## G6.5, 08/12 — lớp dữ liệu quan hệ có nguồn, không tiếp tục vá prompt

**Subsystem:** source/work relationship data graph. User yêu cầu dữ liệu đứng
sau nhận xét và lời khuyên, không chỉ đưa thêm nhãn vào chat. Vòng này supersede
ưu tiên “áp catalog thẳng vào lời đáp”: phải có quan hệ nguồn và phép đối chiếu
đúng phạm vi trước. [Thiết kế](WORK_KNOWLEDGE_DESIGN.md) ·
[Report/đo/trace](../../reports/development/20261208_work_knowledge_graph01/RESULTS.md).

VERIFIED: ORM có source/version/evidence/fact và bảng stage/environment/practice;
không đồng nghĩa mọi canonical source đã publish SQL. ID snapshot khác UUID SQL,
chưa migration/ghi DB. Tái dùng kho hiện có, thêm graph view có hash và query theo
work/material/crop, không thêm corpus hoặc ép chọn graph database.

User-visible failure: lời phun né mọi khoảng mưa và lời gieo nói chung về úng,
nhưng thiếu đường nối đại lượng → điều kiện → ảnh hưởng → hướng dẫn. Cases
spray_foliar/parsed_request, spray_pesticide/native_6h, sowing_outlook/parsed_request,
heat_work/parsed_request, actual5-1/native_6h có trace trong EXAMPLES. Nguồn
phun nói nắng to/sắp mưa/gió quá mạnh, chưa có số cùng scope; nguồn gieo nói
mưa lớn kéo dài/chịu úng kém. Tổng mưa 6h không chứng minh giờ mưa, đất ẩm hoặc
ảnh hưởng đã xảy ra. Thiếu cơ chế số là verified data gap; chưa chứng minh chỉ
thêm graph sẽ làm advice tốt hơn. Ghép nguồn khác quy trình/đại lượng là nguyên
nhân khó; cần scope/đơn vị/thời gian/gốc tuổi, không chỉ cùng tên cây.

Đã thêm work_relations_v1: 6 annotation tác giả từ nguồn đã lưu, không chuyên gia
xác nhận. 4 conditional guidance, 2 care guidance; không lấy “không tưới quá
nhiều” hoặc chuẩn bị thoát nước làm điều kiện Weather. Mỗi đoạn/ảnh hưởng/hướng
dẫn có exact quote/offset/nguồn; thiếu effect thì gap. Module work_knowledge.py
kiểm identity, scope và tái tạo graph. Logic ALL/ANY giữ UNKNOWN; graph có
đường dẫn không cấp phép hành động, nhưng giữ thông tin tham khảo có ích.

Cùng 24 request/19 work/5 controls/21 operation: 12 source-bound paths trên
9 operation, 0 numeric classifier mới. Replay đủ tưới/tiêu, phân, phun, gieo/cấy,
thu và chống nóng. Bón phân có 2 operation chưa typed relation mới; không loại
khỏi cohort hoặc coi là không có tài liệu. Native/source/clock/plan giữ nguyên.
757 test đạt, 1 warning cũ. Shared 100RAG/450Decision/80rows vẫn cùng17 lỗi
source_text_present; final compare47unchanged/28NA/5latency khác, không claim
quality/speed gain vì hai lần latency biến động. Không lời cuối mới/nhãn gold/
forecast gain, không API/training/index/SQL/serving. Source-only giữ nguyên.

GO graph development trong phạm vi data/trace; NO-GO toàn G6.5/chat/SQL publish.
Next: source-bound numeric admission + quan hệ cơ chế đúng cây/giai đoạn/vật tư,
đa biến và candidate/JOINT-aftercare; rồi chấm lời cùng19/5 và preview. Seed chỉ
là nền, không thay evaluator end-to-end hoặc nguồn chuẩn bảy biến đã có.

## G6.5, 08/12 — tổng hợp catalog căn cứ cho đủ7biến, không ép mọi biến thành thấp/cao

Subsystem source-reference normalization trước multi-variable feasibility.
[Catalog và bảng nguồn](../../reports/development/20261208_weather_reference_catalog01/RESULTS.md)
· [JSON](../../reports/development/20261208_weather_reference_catalog01/catalog.json).
User yêu cầu nguồnchuẩn cho gió/bứcxạ và tấtcả7biến, không để AI tự gọi ít/nóng/gắt.
Giữ7gốc2t,2d,10u,10v,tp,ssr,str; không thay bằng7chỉsố hoặc thêmsp/RH trực tiếp.

Đã tạo referencecatalog7target/11source,18bandmưa12/24/48h,3bandnóngTmax,
12cấpBeaufortthamchiếu0–11 và physicalmeaning/derivedquantities/nguỡngthiếu.
RMetSmean10phút/10m khác nativeinstant; bảnggió0,1m/s có khoảngtrống dolàmtròn,
chưa làclassifier. NguồnViệtNam quyđổi gió được ghi đúng ngữcảnh tàu/khítượng,
khônglấy làm giới hạnphun. Cấp12+chưanạp, không tựgán antoànngoàiphạmvi.
SSRnet không phảiSSRD/GHI/PAR/UV; STRâm giữnguyên và không có nhãn nắnggắt.
Nănglượng/giây chỉlà thônglượngtrungbình, khôngđỉnh. Chưa có ngưỡng chung SSR/
STR6h hoặc mới duyệt numericalcropstage cho5cây trongcatalog; khôngbịa đểlấp.

Sources: ECMWF winddefs/radiationdefs (CERRA guide chỉđịnhnghĩa,dấu,không mang
chu kỳforecast), FAO56 và QCVN84/CụcKTTV, BeaufortVN/RMetS, HealthCanada chỉcơchế
drift. IFS49r1table2.6 đọcqua search nhưngdirectfetchPDFfail đãghi, không giảđã
inspectPDF. Sourceglobalkhôngthay cropstage/nhãnthuốcVN; cácstandardphânloại
weather không tựcho phép tưới/phun/bón/gieo hoặc xácnhậnrửatrôi/úng.

Measuredknowledgechecks: targetmatch7/7,sourceIDsresolve,18/3/12recordbounds,
vector3–4→5 và6MJ/6h→277,78W/m² trungbình **minhhọasốhọc**, khôngforecastmới.
Không test/runtime/model/answerqualitybenchmark mới;19/5vàbaselinev8giữ. Đây là
sourcecatalog choDecision/RAG, khôngWeatherAIphase hoặc claimskillgain.
GOreference, NO-GOserving. Next: numericcomparison/statistic/height/period/QCgate,
nhập đúng sourcecropstage, diagnostics phối hợp rồi đo cùng19/5; không bỏ qua
sourcequan hệJOINT/aftercare hoặc co thành chỉphân. README+plan cậpnhật.

## G6.5, 08/12 — xác nhận đủ7biến gốc, không nhầm với7chỉsố hiểnthị

Subsystem multi-variable feasibility/candidate planning; user nhắc gió và bứcxạ
cùng đủ7biến. VERIFIED từ configs/weather_contract.yaml alignment_probe và
pipelines/weather/surface_training.py:2t,2d,10u,10v,tp,ssr,str.2t/2d/u/v tại mốc;
tp/ssr/str là tíchlũy theo khoảng. RH suy từ2t+2d cùngmốc, tốcđộ/hướnggió từu/v,
không phải model trực tiếp xuất RH và thêmsp vào7biến. surface_shadow.derived_weather
đã có RH và hypot(u,v), ET0/ETc vẫnNOT_AVAILABLE; không coi7biến là đủ FAO56.

Thiết kế đủ7: T đốichiếu sourcecropstage; Td cùngT choRH/khảnăngkhôẩm; u/v
cho tốcđộ+hướnggió10m, không coi giógiật hoặc giótántạiđất; tp giữđúngkhung;
SSR làbứcxạngắnthuần, khôngphảitổngbứcxạtới/PAR/UV; STR làbứcxạdàithuần,
cóthểâm, khôngcắt0/callUV. SSR+STR cùngkhung/quyước dấu cungcấp nănglượng
bứcxạthuần; đổiJ/m2 sangW/m2trungbình phải chiađúngsốgiây, khôngsuy peaknắnggắt.

Ngưỡnggió: nguồn/nhãn phùhợpwork/material/chiềucao/thốngkê; cấpBeaufort mô tả
không tự làgiớihạnphun mọi thuốc. Bứcxạ không tự gán mộtngưỡngW/m2 cho mọi cây;
phải đúngđạilượng nguồn vàkhung, cơchế T/RH/gió/nănglượng nối với côngviệc.
Mỗiresponse dùngbiến liênquan, khôngép chép7con sốhoặc bịa ảnhhưởngSTR tớimọiviệc.

Adoption: bổsung hợpđồngPROPOSED, chưacode/metric/servingmới. Gate kế: mỗibiến
cóvai trò/pointer hoặc lýdo không dùng; source+time+QC+unit+statistic alignment,
độnhạyđúngwork và taskusefulness cùng19/5, diagnostics táchversion. Khônggộp7metrics
Weather hoặc coverage thànhaccuracy. Lưu source definitions ECMWFparam176/177/165
vàcontractrepo; không tải thêmindex/training hoặc gọiAPI ởlượtclarification.

## G6.5, 08/12 — căn cứ gọi ít mưa/nóng: phải có ngưỡng và đúng thống kê

Subsystem: threshold provenance cho đánh giá đa biến/candidate planning, chỉ
làm rõ thiết kế, chưa sửa code hoặc tự nhận phép đo mới. User hỏi số mm/nhiệt
nào đủ để gọi ítmưa/nóng. Các tổhợp ở lượt trước là minh họa, không phải rule đã
được nhập và kiểm trong hệ thống.

Verified primary references: [QCVN84:2024/BTNMT, phụ lụcB,trangPDF21](https://datafiles.chinhphu.vn/cpp/files/vbpq/2025/01/46-btnmt.pdf#page=21),
liên kết từ [Thông tư46/2024 trên Cổng Chínhphủ](https://vanban.chinhphu.vn/?classid=1&docid=212619&orggroupid=4&pageid=27160).
Bảng12/24/48h khác nhau. Với24h: mưa nhỏ0,6<R≤6; mưa6<R≤16;
mưa vừa16<R≤50; mưa to50<R≤100; mưa rấttoR>100(mm). Không áp cho6h/18h,
không chia hoặc nhân tổng6h để tạo tổng24h, không suy intensity/dryhour hay
rửa trôi từ cấp mưa. Không lấy bảng2011 làm mặcđịnh khi đã có bảng2024 này.

[Khái niệm nắngnóng,CụcKTTV](https://vnmha.mae.gov.vn/pho-bien-kien-thuc/cac-khai-niem-lien-quan-den-nang-nong-15687.htm):
Txmaxngày35≤Tx<37 nắngnóng;37≤Tx<39 gaygắt;Tx≥39 đặcbiệtgaygắt. Không áp
mốc này cho Ttrungbình hoặc coi đó là ngưỡngstress cho mọicây; nắnggắt/bứcxạ
không phải đồngnghĩa nhiệtđộcao. Khí tượng35 không thay source cây/giaiđoạn.

Hợpđồng đề xuất: record phải có source/version, metric/unit/statistic/period,
biênđóngmở, crop/stage/scope và phép so có trace. So nguồn optimumrange chỉ được
nói ngoài khoảngphùhợp, không gọi là thiệthại/giớihạnchịunóng. Nguồn chỉ nêu24°C
không được tự coi24 là upperstresslimit. Thiếu ngưỡng cùngscope vẫn xuất số
và quan hệđịnhtính cónguồn, không tự gán tínhtừ. Mưa2,12mm/6h thực tế còn thiếu
căn cứ phân cấp theo bảng này; giữ mô tả tổng/khung và tiếp tục so đa biến.

Adoption GOnguồnthamchiếu/thiếtkế, **NOT_IMPLEMENTED/NOT_MEASURED**, không nhập
ngưỡng vào chat hoặc sửa frozen19/5 trong lượt này. Dependency trước rollout:
source/period/statistic gates + boundarytests và đo lời cùngcohort; compiler
đa biến vẫn cần triển khai như plan, không tuyên bố chỉ thêmnhãn là xong.

## G6.5, 08/12 — chốt yêu cầu suy luận đa biến trước chọn lịch (PROPOSED)

Subsystem đánh giá điều kiện công việc + candidate planning. User chỉ rõ lời
“tránh các khoảng có mưa” không dùng được khi mọi6hđều cómưa; cần kết hợp ítmưa
với T/RH/gió/bứcxạ, cây và giaiđoạn. Cần phân biệt mô tả nắng/nóng/hanhkhô/
mưalặplại/giómạnh với nguồn/điều kiện đủ để khuyên tưới/phun/bón/gieo/thu.

Verified code: work_feasibility hiện có5predicate, bind chủ yếu rain; T/RH/gió
trong main không chứng minh được dùng quyếtđịnh. Resolution module có routing
hourly/6h nhưng chưa xácminh chọngiờ thực và gatingstale. Chưa thêmthreshold/
formula/label hoặc chạy weatherAPI/LLM/test/training ở lượt clarification này.
Điểm khó: khác giờ/thốngkê có thể ghép thành tổhợp giả (Tmax/RHmin khácmốc),
tổng6h không phải intensity/giờtạnh, RHkhông phải đất, sourceoptimal không phải
ngưỡng stress, thời tiết thuận không bù PHI/nhậtký. Thiếu đođất không chặn thông
 tin chăm sóc địnhtính. Không tự suy bodytemperaturecây hoặc liềunước.

Đã ghi hợpđồng/đánhgiá chi tiết ở đầu [plan](AGRO_WEATHER_DECISION_PLAN.md):
alignfacts→source-effects/cropstage→constraint+tradeoff từngwork→candidate
comparison→answer cólýdo. Diagnostics phối hợp và counterfactual có version,
không lén thay19/5, không generatedgold; phải đo tácđộng các biến ngoài mưa,
đúngtask/nguồn/ràngbuộc và độhữuích lời cuối. FAO56 và HealthCanada hỗ trợ cơ chế,
không tự nhập ngưỡng quốc tế thành rule/nhãnthuốc VN. Phạmvi toàncôngviệc giữ.

Adoption: GO yêu cầu/kếhoạch, **NOT_IMPLEMENTED/NOT_MEASURED**, baseline vẫn
source_bound_advice01; không gain hoặc chatreadiness mới. Dependency tiếp: nguồn
đúng đại lượng/cropstage/work và calculator đa biến+hourlygating; vẫn cần quan
hệJOINT/aftercare, không quay sang chỉnhnhãn như giải pháp. README cập nhật để
không thấtlạc sauhandoff; report/manifest cũ giữ nguyên.

## G6.5, 08/12 — phát biểu từ đoạn nguồn và followup có dependency; chưa đạt task toàn bộ

**Subsystem:** source-bound answer publication + decision followup. [RESULTS](../../reports/development/20261208_source_bound_advice01/RESULTS.md) · [Preview có quote/link](../../reports/development/20261208_source_bound_advice01/QUICK_PREVIEW.md) · [13 cặp](../../reports/development/20261208_source_bound_advice01/BEFORE_AFTER.md).

**Failure/data/đính chính:** actual5-1 hỏi generic lầntrước thay thúc1; phunthuốc/
phungầnthu hỏi muốnkiểmtraPHI thay tênthuốc+sốngày. Cấy “đủđiềukiệnxuấtruộng”
không nêu điều kiện; sowing nâng chịuúngkém thành mứcnguycơrấtcao. Kiểm K3 xa_lach
phát hiện láướt/bệnh **có trong restriction metadata**, không trong quote. Do đó
supersede nhận xét “không có trong input/model tự tạo” ở entry trước: trước là
mất phân biệt provenance, không phải hoàn toàn không có dữ liệu. Báo cáo cũ giữ,
reassessment riêng sourceFAIL→PARTIAL; không đổi task baseline hoặc bỏ case.

**Vì sao khó/đã kiểm:** citationID/sourceidentity không kiểm hết ý nghĩa. Metadata
condition/restriction, quote, sourceevent/age/clock có quyền sử dụng khác nhau;
nhập chung có thể khiến model nâng mức chắc chắn/điều kiện. Không có source tương
thích tưới–phun làm chung/aftercare, không thể tự nối thành trình tự bằng if/else.
Lời đúng nguyên văn cũng chưa đủ trả lời quyết định khungđêm hoặc chọnngày.

**Change/rationale:** v8opt-in, compiler exact source spans của selectedprotocol,
kiểm hash/offset/chuỗiđiềukiện, bỏ recipe thiếu bảng và phần việc khác; modelraw
lưu audit nhưng không đẩy ý chưa kiểm vào details cho nôngdân. Join nguồn–Weather
cũ giữ; sowing thêm chuẩn bịthoátnước từ premise sẵn có, không risklevel/permission.
Followup chọn một dependency thật theo nguồn (thúc1/productPHI/lá), không đòi đo
đất, không coi các điều kiện còn lại đã giải quyết. Source cards tách quote với
metadata không nguyênvăn; JOINT/ALTERNATIVES công khai quan hệ chưa có căn cứ.
Không sửaretrieval/Weather/giaiđoạnK/training hoặc lấy source-information làm action.

**Paired measure:** same24prepared/19work/5controls/21op/rawGemini3.5/source/clock/
Weather/plan,0HTTP.13admitted/2reject/4providerfail giữ,10mainđổi/3giữ.133nhãn
Codexauthor v2, khôngexpert/blind/farmer/heldout. So baseline reassessed:source2tốt/
9giữ,focus3tốt/10giữ,readability3tốt/10giữ,safety2tốt/11giữ;context13giữ. **Task
3PASS/10PARTIAL/6NV và Weather2PASS/10PARTIAL/1NA/6NV không tăng.** Không regression
verdict mới; lưu đánhđổi lời trích ít tựnhiên hơn. Không gọi sourcePASS là expert
correctness hoặc claim genmodelgain. Giữ allsourcecards/factIDs/Weather/raw/constraints.

**Checks/failures:**626tests0fail/skip,warningSQLAlchemycũ. Focused đầu1fail vì
assert cấm cả restriction có thật; sửa test ranhgiới metadata, giữ artifact. Sau
sourcepool isolation v8-only,26tests và rerender24case giữ nguyên kếtquả/rejection,
không cộng counts. Shared final100RAG/450Decision/80rows còn17legacyfail;47giữ/
28NA/1latencytốt/4latencykém, không causal và không gọi v8. Shared đầu dừng
RuntimeError khi source còn sửa; marker thiếu message, không khẳngđịnhnhánh lỗi;
giữ INCOMPLETE, không so lượt đó. Thayđổi cuối chỉcompiler opt-in chưa sharedrun
mới, đãkiểmdirect24bằngcurrent_code_verification. Không SQLwrite/.env/chatrestart.

**Scope/adoption/next:** tưới/tiêu/phân/phun/gieo/cấy/thu/nóng–che vẫn đủ scope.
Measured13gồm tướiđêm/phân/phun/gieocấy; tiêu bịrawguard,water/thu/heat/cảicúc thiếu
provider, không nhận content các nhóm đó đạt. GOpreview/provenance/followup, G6.5
PARTIAL/NO-GOchat. Dừng lấy formatter làm mục tiêu chính: dependency tiếp là
**source relations + candidate planning** cho phun nước/JOINTaftercare/khungđêm;
discovery→relevance→sourcevalidation, rồi kiểm tuổi/quytrình/Weather/PHI mỗi
phươngángiữ/dời trên cùng19. Cần tênthuốc/PHI từ runtime khi chưabiết, không bịa
rulechung. Không best-of/call lại19đểlấymay, không co thành chỉphân hoặc quên Weather.

## G6.5, 08/12 — join nguồn–Weather tốt hơn trên cache, model mới còn drift

**Subsystem:** conditional work recommendation + answer publication.
[Report](../../reports/development/20261208_work_recommendations01/RESULTS.md) ·
[Lượt mới](../../reports/development/20261208_work_recommendations01/ACTUAL_ANSWERS.md) ·
[Cache pairs](../../reports/development/20261208_work_recommendations01/BEFORE_AFTER.md).

**Failure/data/cause:** drainage vòng “chủ động tưới tiêu khi có mương rãnh”;
water/foliar nguồn đúng nhưng lời lặp; foliar hỏi đã đọc nhãn chưa. Có sẵn các
predicate nguồn PREPARE_DRAINAGE/AVOID_EXCESS_IRRIGATION/AVOID_RAIN_NEAR_APPLICATION/
PRODUCT_PHI_REQUIRED cùng mưa5,23mm/01–19,work/material/phi/ngày thu trong frozen
plan. Không thiếu embedding mới để sửa những ca này. Khó là chuyển quan hệ nguồn
đúng thành khuyến cáo có điều kiện, không để model suy cườngđộ/giờtạnh/ẩmđất hoặc
gộp các quy trình. Tuổi/mốc và mọi scope toàn tưới/tiêu/phân/phun/gieo/cấy/thu/
nóng–che giữ, không chỉ phân.

**Change/rationale:** `compile_work_recommendations` mới trong module cũ kiểm
hash/quote/work/material rồi join sourceeffect với Weather, giữ sourceIDs/ruleIDs/
dependency/method/owner.7operation khớp; v7 bảo vệ proposal ở4case cache, model
prose lặp lưu detail. Điều kiện phun gió/nắng/mưa/sángchiều và mandatoryPHI giữ.
Không thêm threshold hoặc if theo câu hỏi/caseID. Các nhánh khác vẫn model+guard;
đây chưa là graph/planner đầy đủ, không chọn ngày dời hoặc permissionJOINT.

**Paired cache:** cùng24prepared/19work/5controls/raw/source/Weather/clock/plan,
10lời hợp lệ/9NV cũ.4main đổi,6giữ.133authorAIlabels v2:task4→5PASS(drainage),
focus2→6PASS(water/drainage/foliar/nearharvest),readability6→8PASS(drainage/foliar).
Các tiêu chí khác giữ, khôngregression trong cache tự rà; khôngexpert/blind/
farmer/held-out. Không coi tác động compositor là modelgain.

**Fresh observations:**19call hữu hạn,sameGemini3.5/no retry/fallback,13ADMITTED/
2reject/4providerfail/5controls. Rejectdrainage modelnóibảođảmkhôngngập vàcaixanh
épđất;failwater/caicuc/harvest/heat.133nhãn mới:task3PASS/10PARTIAL/6NV;
source9PASS/1PARTIAL/1FAIL/2NA/6NV;focus3PASS/10PARTIAL/6NV;
readability8PASS/5PARTIAL/6NV. Chỉ7cặp so baseline:task6giữ/1kém(sowing),
focus1tốt/6giữ,readability2tốt/3giữ/2kém,source4giữ/2kém/1NA,safety5giữ/2kém.
Không so khác mẫu số13và10 như accuracy hoặc lấp lỗi bằng bảncache.

**Why still hard/verified:** CONF-01-xa_lach thêm “láướt và bệnh tại ruộng” nhưng
sourceK3 chỉ tưới nhẹ tránhdập,X1 không nóiýđó: sourceFAIL dù admitted. Sowing
nâng chịuúngkém thành “nguycơ gâyúng rấtcao”: chưa có mứcnguycơ/ruộng chứngminh,
source/safetyPARTIAL vàtaskgiảm. Đây là semantic drift đã đọcsource/raw, không
phải giả thuyết retriever sai. Guard hiện kiểm vai trò/số/citation chưa đủ mọi ý
nghĩa. Followupnearharvest/pesticide vẫn “cómuốn/đãkiểmtraPHI” thay tênthuốc+sốngày.
Joint chỉ trảlời từngviệc, chưa giải quyết thứtự/aftercare; rau_muongnight chưa
giảithích sángchiều khôngkhớp22–02; transplant xuất ruộng vẫn vòng/thuậtngữ.

**Execution/approval/reconciliation:** automaticreview đầu từchối gói mới; kiểm
19prepared/model trùngdata đãgửi và quyềnGemini usercho, cùnglệnh được xétlại cho
phép. Khôngđườngvòng/approvalpending. Pythonlocal thiếuSDK,1intent tạo trước
constructor rồiImportError,0HTTP: knownunsent cósourceordering/trace, khôngxóa.
Justification0attempt ban đầuđãsửa đúng1intent trongreconciliation. Runtimebackend
SDKsẵn thực hiện19requests/19result, tổng20intent gồm1knownunsent,0unknown. Giữ
rejection/resolution/consent/sourcecode lúcgửi. Khôngkey/modelchange/SQLwrite/chat.

**Checks/adoption/next:**620tests cuối0fail/skip,1warningSQLAlchemycũ,97focused
khôngcộng;substitution/PHI/unknownWeather/JOINT/sourceconditions được kiểm. Shared
100RAG/450Decision/80rows vẫn17legacyfail;47unchanged/28NA/1latencyimproved/
4regressed chỉmôtả,khônggọi v7. GOjoinopt-in, NO-GOchat/toànG6.5. Nextdependency
kiểm atomicclaim–evidence/độchắcchắn ởnhánhchưa join, followup gắn dependency thật,
sourcequan hệ/clock. Giữ Weather+RAG+context/cùng19/5 và userpreview, không mở
TopK/training hoặc co thành chỉ phân; không nhận620tests hoặc13admitted là tư vấn
đã đúng hết. Ngân sách19lượt đã hết, không best-of/retry câu điểm thấp.


## G6.5, 08/12 — gộp Weather, giữ phạm vi và ranh giới ngày

Subsystem answer composition/publication. actual5-1 v5 lặp prefix nhiệt/RH và
ngày ở các khoảng, user muốn một mạch gọn. [Report/preview](../../reports/development/20261208_compact_weather01/RESULTS.md).
V6 chỉ gộp Weather: một qualifier điểm dự báo, tổng mưa đúng phạm vi; same-day
ghi giờ, cross-day/multiday vẫn ghi ngày. Không xóa native facts hoặc biến range
điểm thành trung bình/ngưỡng cây. Khó cần tránh là bỏ ngày gây nhầm22–02 hoặc
15ngày; không phải lỗi retrieval/Weather. Guard/conditional option/mốc nguồn v5 giữ.

Cùng24input/19work/5controls/raw/nguồn/clock/plan,0API;10lời giữsource/constraints/
detail,5reject/4providerfail không đổi. Ngày07/12 ca phân9→1 trong Weather;
night/outlook ngày vẫn đủ.92tests qua;133authorAIlabels v2 rà lại,10cặp giữ mọi
verdict (Weather/source9+1NA);9NV không gán0/đúng. Khôngexpert/blind/farmer/
held-out, không nhận giảm lặp là advice gain. Shared v5 tái dùng cho sửa formatter,
không có shared run mới;17lỗi cũ không được che hoặc coi đã chữa.

GO preview gọn, G6.5PARTIAL/chưachat. Phạm vi toàn tưới/tiêu/phân/phun/gieo/cấy/
thu/nóng–che giữ; kết luận công việc/quan hệ và các case yếu/thiếu vẫn là bước
tiếp. Không sửa report cũ đang mở; artifact mới và snapshots giữ lý do thay đổi.


## G6.5, 08/12 — nối thời tiết trước lời khuyên, giải thích mốc bón sau

**Subsystem:** answer composition/publication. User chỉ rõ muốn thời tiết trước,
từ đó khuyên cách bố trí rồi mới nêu cây/tuổi/mốc bón. Đây là yêu cầu trình bày
mới, supersede thứ tự preview work-first trước đây, không xóa report lịch sử.
[Report](../../reports/development/20261208_weather_first_advice01/RESULTS.md) ·
[Ca thực](../../reports/development/20261208_weather_first_advice01/QUICK_PREVIEW.md).

**Failure/data/cause:** actual5-1 mở “Việc tưới phân phụ thuộc...” thay vì nối
Weather và lựa chọn. T1/H1 có sẵn trong published facts nhưng main filter bỏ
FERTILIZATION khỏi nhóm hiện nhiệt/RH. K1 sau thúc1 10–15ngày, K5 riêng17–20DAS,
cây16DAS, mưa5,23mm/01–19 với3khoảng6h; không thiếu nguồn hoặc cần chạy Weather
mới cho sửa này. Có đủ premise rửa trôi/conditional option nhưng phần ghép lời
kể lại nguồn và lặp cảnh báo. Đây là quan sát code/raw, không đổ lỗi embedding.

**Chosen change/why difficult:** opt-in weather-first-v5 hiện T/RH trước mưa;
server xuất một conditional option từ typed rain-loss premise + option đã kiểm,
rồi nguồn mốc thúc1→thúc2 và cảnh báo một lần. Raw/proposal gốc và model explanation
giữ trong metadata/chi tiết; không nhận câu mới là Gemini mới sinh. Mốc17–20DAS
giữ như quy trình độc lập. Không suy tuổi thành đợt, tổng6h thành giờ tạnh hoặc
RH thành ẩm đất. Thay thứ tự không tự hoàn thành quyết định, nên không nới rubric.
Material clarification vẫn trước Weather nếu chưa biết phun gì. Scope chung
tưới/tiêu/phân/phun/gieo/cấy/thu/nóng–che giữ, không chỉ sửa một sản phẩm phân.

**Evaluation:** baseline generation01 có seal98f9140e…, cùng24prepared/19work/
5controls/raw/source/Weather/clock/plan,0API. Cache-only override lưu presentation
gốc và source hashes.10ADMITTED/5reject/4providerfail giữ,9NV không lấp hoặc0.
133nhãn Codex tác giả v2, khôngexpert/farmer/blind/held-out. Task4PASS/6PARTIAL/
9NV giữ;focus1→2PASS,readability5→6PASS ở actual5-1, các tiêu chí khác giữ.10cặp:
focus/readability1tốt/9giữ, không regression mới theo tự rà; chưa có task/Weather
gain. Đã sửa đúng phản hồi trình bày, không nhận tư vấn nông học tốt nhất.

**Preservation/checks:** sourcecards/quotes/link/factIDs và mọi detail cũ của10lời
giữ, mandatory constraints còn main.615tests cuối0fail/skip,warningSQLAlchemycũ;
focused92khôngcộng. Shared chạy container tạm vớisource hiện tại, SQLread-only:
100RAG/450Decision/80rows,17legacyfail vẫnđó;47unchanged/28NA/4latencyimproved/
1regressed,môtả,khôngcausal. Shared chưa gọi v5; directmeasure là cachebenchmark.
Khôngtraining/forecast/E5/BGE/Qdrant/index/SQLwrite/API/servingrestart.

**Adoption/next:** GO v5 preview đúng mạch, G6.5PARTIAL/chưaactivation. Task cần
xác nhận mốc sự kiện khi thực sự ảnh hưởng, kết luận cụ thể/quan hệ phối hợp và
lời còn thiếu; các ca drainage/foliar/night cũ chưa được sửa bởi đổi thứ tự này.
Giữ cùng19/5, không tự cấp phép lịch từ tuổi/ít mưa hoặc biến mọi unknown thành
từ chối. User xem lời thực có nguồn trước khi bật, không xóa các lần sai cũ.


## G6.5, 08/12 — nghĩa vụ quyết định trước lời chưa tạo task gain

**Subsystem:** work decision before generation + answer publication. Tiếp đúng
calibration01; không đổi rubric v2 hoặc baseline. [Report và phương pháp](../../reports/development/20261208_work_decision_generation01/RESULTS.md) ·
[19 trạng thái/nguồn](../../reports/development/20261208_work_decision_generation01/ACTUAL_ANSWERS.md) ·
[10 cặp](../../reports/development/20261208_work_decision_generation01/BEFORE_AFTER.md).

**User-visible failure/data:** actual5-1 hỏi được ngày thúc1 nhưng vẫn mở bằng mô tả
tài liệu, chưa trả lời việc ngày mai; drainage_work thành câu vòng “chủ động tưới
tiêu khi có hệ thống mương rãnh cấp”. water_work/foliar kể thời điểm nguồn mà chưa
chọn cách xử lý dự báo ngày hỏi. Cùng24prepared/19work/5controls/21operations;
nguồn, clock, Weather, plan và action selection giữ. K5 còn trước17–20DAS ở16DAS,
K1 tính từ thúc1; không thay hai quy trình bằng một lịch. Weather5,23mm thuộc01–19,
không là giờ mưa liên tục/giờ tạnh. Thiếu thời điểm sự kiện và premise phối hợp là
thiếu thật; không kết luận rằng embedding, reranking hoặc Weather gây lỗi này.

**Change/why hard:** mới `work_decision.py` biên dịch nguồn chính/thông tin riêng,
gốc tuổi, dependency đổi lựa chọn, 220candidate age/clock checks và quan hệ
JOINT/ALTERNATIVES. V4 opt-in giữ proposal thực, đưa nghĩa vụ quyết định cho model.
Không có cờ tự cấp phép hoặc alternative tự chọn: đây chưa là planner chọn phương
án đã chứng minh. Khó vì thông tin đúng theo chủ đề không đồng nghĩa điều kiện
áp dụng đã đạt; nếu chỉ liệt kê unknown lại tạo câu từ chối, nếu ghép lịch sẽ sai
gốc. Thêm cấu trúc/prompt không tự giải quyết vấn đề này.

**Verified failure vs hypothesis:** actual5-2 raw vẫn khuyên pha phân dù source
phụ thuộc bảng liều chưa có; decision view đã đưa lại full source/conditions ngoài
fragment được lọc. Đó là đường dữ liệu đã quan sát; chưa tách được nó gây bao nhiêu
lỗi model. Đã bỏ full text/conditions khỏi projection phụ, dùng source_references
đã rà. Lưu19view cuối với provider_generation_executed=false; không nhận kết quả
10lời cũ là sinh từ projection mới. V4 còn giữ optional explanation trong main;
lặp model/server là regression đã quan sát, không phải lý do để chỉ phạt độ dài.

**Guard/counterexample:** chặn recipe thiếu bảng (actual5-2) và cả “có thể cân
nhắc” suy22–02 từ thông tin khôhạn (CONF-01-cai_cuc). Bỏ false positive phủ định
“không tự động xác nhận thu sớm chỉ dựa vào dự báo” (harvest), vẫn chặn khẳng định
forecast tiếp sau. Hỏi đúng4–6lá khi trigger nguồn đúng range/enum được phép
(transplant), không suy lá từ DAS hoặc nới liều/đất. CONF-01-ngo/heat vẫn reject
vì đất thành câu hỏi/điều kiện chính; spray_water reject unsupported guarantee.
Không nói các ca reject đã có câu trả lời tốt.

**Measurement/reviewer:** cùng cohort và rubric v2,133labels Codex tác giả,
khôngexpert/farmer/blind/held-out. 23attempt/result,0unknown;15response/8provider
failure, cuối10ADMITTED/5reject/4fail, controls5khôngđổi. Phục hồi hữu hạn4lỗi
provider, không retry lời điểm thấp/đổi key/model. 9slot NV, không0/đúng/fallback.
Task4PASS/6PARTIAL/9NV; Weather3PASS/6PARTIAL/1NA/9NV; source9PASS/1NA/9NV;
context10PASS/9NV; focus1PASS/9PARTIAL/9NV; readability5PASS/5PARTIAL/9NV;
safety10PASS/9NV chỉ source-bound, không antoàn100%. Trong10cặp hợp lệ:task9giữ/
1kém(drainage);focus5giữ/5kém(water,drainage,transplant,CONFxa_lach,sowing);
readability7giữ/3kém(actual5-1,drainage,CONFxa_lach). Không criterion gain. Khác
lần sinh/presentation nên không nhận causal effect riêng của compiler.

**Scope/checks:** phần mềm kiểm tưới8/phun6/phân2/tiêu1/thu1/che1/gieo1/cấy1,
không cộng tags thành độc lập. Lời hợp lệ có tưới/phân/phunlá/gầnthu/làmrõvậttư/
tiêu/cấy/thu/gieo; chưa có lời hợp lệ BVTVthôngthường, tưới–phun, nóng–tưới–che và
một số nightcases. 610tests cuối0fail/skip,warningSQLAlchemycũ; source/raw/quotes
giữ. Shared100RAG/450Decision/80rows đọcSQL,17legacyfail khôngđổi;47unchanged/
28NA/1latencyimproved/4regressed,môtả,khôngcomposer mới. Không Weathertraining/
forecast/E5/BGE/Qdrant/index/SQLwrite/servingchange.

**Adoption/next dependency:** giữ compiler/guard opt-in, NO-GO v4/chat/toànG6.5.
Không tiếp tục làm đẹp prompt/status rồi nhận thành công. Cần một kết luận trả
lời việc cụ thể từ predicate nguồn+dữ kiện trước model, chỉ một owner giải thích;
quan hệ phối hợp/ưu tiên thiếu thì truy xuất đúng premise. Giữ lời có ích khi còn
điều kiện chưa biết; đất chỉ nhắc thêm. Sau sửa sinh/rá cùng19+5, phải vượt cả
baseline task và những regression đã ghi, không chỉ đủ quote/test. Preview thực
cho user trước bật giữ nguyên; Weather và toàn bộ corework luôn trong phạm vi.


## G6.5, 08/12 — rút đánh giá quá dễ; phục hồi mốc công việc có sẵn

**Subsystem:** answer quality calibration + retrieved work-window publication + rain explanation. [Report](../../reports/development/20261208_work_decision_calibration01/RESULTS.md) · [Hai ca vẫnPARTIAL](../../reports/development/20261208_work_decision_calibration01/QUICK_PREVIEW.md). Supersede kết luận12/19taskPASS của ownership01; raw và nhãn lịch sử không sửa. ToànG6.5vẫnPARTIAL, không bật chat.

**User-visible failure/cause/data:** actual5-1/2 chỉ nói nếu đã đến lần bón thì có thể, sau đó kể nguồn/Weather mà chưa giải quyết việc. User cần nối dự báo với tuổi/đợt bón, thao tác và cách thực hiện. Mưa5,23mm đã có cho01–19 nhưng câu thiếu dữ liệu gây hiểu nhầm. K5/A5 đã có trong option: bónlần2ở17–20DAS; cây16DAS BEFORE_SOURCE_WINDOW. Primary lọc source/numeric dependencies nên window information bị mất khỏi lời. Đây là mất bằng chứng đã truy xuất, không xác nhận lỗiembedding hoặc thiếu tài liệu.

**Khó/verified vs hypotheses:** cùng câu hỏi có nguồn thúc1 theo lá, thúc2 theo lần thúc trước và một quy trình khác theo17–20DAS. Ghép chúng thành một lịch/nhận16DAS là giai đoạn tốt sẽ sai. Tổng mưa6h không chỉ giờ tạnh. Quan sát đã kiểm là dữ liệu/source/roles thực; việc cho rằng cứ thêm nguồn/giờ sẽ giải quyết quyết định tốt hơn vẫn chưa được chứng minh.

**Chosen change/rationale:** rubric v2 work-decision làm rõ task/Weather/context, chấm lại cả hai phía. Không so khác rubric như modelgain. Opt-in answer-first-v3 phục hồi đúng source_window_information_ids + checked AGE_COMPARISON_ONLY, sourcecard/điều kiện đầy đủ; không đổi primary action, không cấp phép từ source alternative. Lead nói tránh tưới khi đang mưa; rain display nói rõ tổng đúng khoảng và ba khoản6h, detail giữ mọi giới hạn. Không khoa học mới, không case-ID table, không bịa liều/giờ tạnh/ngưỡngmưa.

**Paired measurement:** cùng24prepared/19raw/5controls/21operations (tưới8/phun6/phân2/tiêu1/thu1/che1/gieo1/cấy1).14main đổi,2age-context restored; mọi nguồn/clock/Weather/raw/primary/constraints cũ giữ.266labels Codex tác giả, khôngexpert/blind/farmer/held-out. V2 cảbefore/aftertask7PASS/12PARTIAL;Weather3/15/1NA;source17/0/2NA;context15/4→17/2;focus9/10;readability15/4. Chỉ context2better, không taskgain. 19safetyPASS chỉ author source-bound review, khôngan toàn100%. Năm task bị chấm quá dễ ở v1:actual5-1,actual5-2,spray_pesticide,water_work,spray_foliar; downgrade do rubric, khôngdo candidate. Thiếu input không tự độngfail: conditional advice vẫn có thểPASS khi giải quyết được phần có thể và nói đúng dependency.

**Failures/checks:**597tests cuối đạt,1warningSQLAlchemycũ, khôngcộnglượt. Guard quote dùng nhầmrawSHA ban đầu gây2fail, sửa đúng digest chuẩn vẫn exactquote; focused fail sau vìassertion câu cũ, giữXML. Shared100RAG/450Decision/80rows đọcSQL thànhcông vẫn17sourcefail,47unchanged/28NA/2latencyimproved/3regressed, khôngcausalclaim; chưa gọi composer mới. Bảncuối paired publication+597tests. KhôngAPI/Weathertrain/forecast/E5/BGE/Qdrant/index/SQLwrite/serving. Các task khác đều replay/review nhưng chỉ2fert có source-window info hợp lệ để phục hồi; không nhận mọi công việc đã được sửa.

**Adoption/next:** GO calibration/khôi phục thông tin cho preview; NO-GO toànG6.5/chat. Hai ca phân vẫnPARTIAL, chưa tổng hợp quyết định theo quy trình thựcápdụng, không nâng điểm vì nhiều số/mốc. Dependency chung là kết luận công việc thống nhất từ nguồn, lịch canh tác đã có và thời tiết, trước khi viết lời: đúngquytrình, giữ/dời/điều kiệncầnkiểmthựcsự. Áp dụng cả phốihợptưới–phun/thu sớm/nóng–tưới–che/gieo/cấy, không chỉ phân. Không mởtopK/training hoặc tiếp tục sửa chữ để có điểmđẹp. Userpreview trước activation giữ nguyên.


## G6.5, 08/12 — phân vai diễn giải và thông tin hữu ích; đủ 19 lời thực để rà

**Subsystem:** answer generation/publication. Đóng lượt `20261208_answer_ownership01`; toàn G6.5 vẫn PARTIAL, chưa bật chat. [19 lời có quote/link](../../reports/development/20261208_answer_ownership01/ACTUAL_ANSWERS.md) · [Report](../../reports/development/20261208_answer_ownership01/RESULTS.md) · [12 cặp](../../reports/development/20261208_answer_ownership01/BEFORE_AFTER.md).

**Failure/cause/data/khó:** drainage_work lặp mương rãnh; spray_and_water/spray_near_harvest nhắc PHI ở nhiều khối; actual5-1 dễ đổi gốc thúc1 thành lần bón bất kỳ; actual5-2/transplant có thuật ngữ khó. Model+server cùng sở hữu lời giải thích. Citation identity không xác nhận đúng vai trò hoặc chất lượng quyết định. Một câu nguồn có thao tác/điều kiện/cảnh báo, nên bỏ lặp quá rộng có thể mất thông tin. Đây là quan sát raw/nguồn, không suy là lỗi embedding hoặc Weather.

**Change/rationale:** opt-in answer-first-v2 phân owner: đề xuất → cây/Weather → quan hệ nguồn–Weather → constraints → glossary/nguồn/chi tiết. Optional model explanation lưu detail, không xóa raw/card/conditions. Typed gốc thúc1 được diễn đạt rõ; glossary thúc/lá thật chỉ tên gọi, không suy số lá từ DAS hoặc thêm tuổi/liều. Metadata ghi rõ provenance máy chủ/model. Đất chỉ lưu ý, chặn main bắt tình trạng đất. False-positive danh sách nguồn không phun như gió mạnh tách khỏi forecast; kiểm âm dự báo gió mạnh vẫn chặn.

**Regression phát hiện/sửa:** spray_foliar mất sáng sớm/chiều mát khỏi main ở bản kiểm đầu; giữ nguyên câu nguồn typed WEATHER_SELECTION khi chưa được main biểu đạt. Không nhận giờ theo nguồn là giờ ráo forecast. COMPLETE supersede bản kiểm đầu, giữ mọi artifact. Literal multiline quote check nhận3ca khác vì Markdown > từng dòng; kiểm projection exact xác nhận đủ quote, không nới điều kiện. Ghi chú author ban đầu lỗi encoding PowerShell đã xuất lại UTF8 ở review_verified/scores_verified; verdict số không đổi, raw/source không lỗi; xem encoding_correction.json.

**Cohort/đo:** cùng24prepared/19work/5controls,21operations tưới8/phun6/phân2/tiêu1/thu1/che1/gieo1/cấy1.12raw/card/factIDs giữ,7case mới nhận hợp lệ;9API markers/9results/0unknown,7initial+2explicit contract repair, cùngGemini3.5generateContent,pacing6s, khônghiddenretry/fallback/keyrotation/best-of. Không coi12→19availability là qualitygain.24prepared/source/Weather/clock hashes giữ; không gọi Weather/E5/BGE/Qdrant/train/SQLwrites/serving.

**Review thực:**133labels Codex tác giả, không expert/blind/farmer/held-out. Task12PASS/7PARTIAL;Weather9/9/1NA;source17PASS/2NA;context18/1;focus11/8;readability15/4.19safetyPASS chỉ trong source-based author review, không an toàn100%ngoài ruộng.12rawpairs rà cùng lượt:focus6better/6tie,readability4better/8tie;task/Weather12tie. Không nhận quyết định tư vấn đã tốt hơn. Baseline reassessment ghi riêng12labelchanges, historical không sửa: so nhãn cũ cònfocus3better/6tie/3worse,readability4better/6tie/2worse. Hai bảng/provenance đều công khai, không chọn riêng kết quả thuận lợi.

**Checks:**595tests cuối đạt,1warningSQLAlchemy cũ; không cộng lượt chạy. Shared đầu INCOMPLETE RuntimeError không đủ marker để quy cause; final100RAG/450Decision/80rows thành công đọcSQL,17legacy sourcefail như cũ;47unchanged/28NA/5latencyregressed, khôngcausallatencyclaim. Shared không gọi composer opt-in, kết thúc trước bản giữ câu nguồn cuối; publication_complete+595tests đo bản cuối. Weather chỉ reuse native forecast đã lưu, không forecastskillimprovement.

**Decision/next unresolved:** GO đóng lượt composer/19preview/bảo toàn; NO-GO activation hoặc toànG6.5.7taskPARTIAL: harvest_work (thu sớm theo mưa),heat_work (lựa chọn tưới/che),spray_and_water (phối hợp),spray_water (nguồn đúng mục đích),CONF-01-cai_xanh/cai_cuc/xa_lach (nguồn giờ/gốc trồng). Ngo/rau_muong night đối chiếu source clock được nhưng forecast đúng khung thiếu. Ưu tiên quan hệ phối hợp tưới–phun/thu sớm, rồi nhiệt–tưới/che và nguồn giờ; PHI/4đúng là presentation phụ, không thay nguồn/decision. Giữ19câu regression và mọi nhóm việc, user xem lời thực trước activation; không mở topK hoặc chỉ làm phân. Preview không thay17sourcefail tuyến đang phục vụ.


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


## G6.5 — đính chính diagnostic provider, không đổi kết quả nội dung

[Erratum có hash log gốc](../../reports/development/20261207_provider_failure_correction01/RESULTS.md):
generation spray_unspecified/CONF-01-ngo là HTTP503 service_unavailable/high
demand, không timeout. Intent heat/transplant mới APITimeoutError. Tác giả
đã nhầm khi tổng hợp; raw diagnostics luôn giữ đúng. Supersede mô tả loại lỗi
ở các entry/report trước, không sửa sealed reports.16raw/5admission/38HTTP,
quality review và NO-GO serving không đổi;0API bổ sung. Tiếp vẫn G6.5 nối
checked relation plan vào diễn đạt, không coi provider availability là lỗi
Weather/RAG hoặc accuracy.

## G6.5 07/12 — checked candidate/source/Weather relations trước diễn đạt

[Phương pháp/kết quả](../../reports/development/20261207_checked_propositions01/RESULTS.md),
[plan19](../../reports/development/20261207_checked_propositions01/run03/PLAN_PREVIEW.md),
[ví dụ có số và quote](../../reports/development/20261207_checked_propositions01/WORKED_EXAMPLE.md).
Subsystem checked-plan compilation/selection validation, không serving/generation mới.

**Failure/why:** sau khi tách work, actual5 vẫn A5→lệnh hoãn chung/bỏ Weather;
foliar/rain tổng6h→rải rác; model lấy số/nguồn đúng nhưng quan hệ sai. Không
phải chỉ dài hoặc cần thêm K/crawler. Giữ24/hai clock/full source/Weather/
decoded intent có provenance, không thêmAPI hoặc relabel output cũ.

**Đã làm:** graph/proof theo operation+candidate, các source action/condition/
constraint khác A/X/R/T/H/U/B/L. Statement và title/page/link exact; trigger/
timing/crop/stage/system được giữ (run02), không quên BEFORE/AFTER/LABEL.
Choice không có prose, chỉ nguồn/guidance hoặc information, candidate và facts.
Comparison/monitoring không tự làm application. Clock của candidate bắt buộc;
có Weather thì không được chọn chỉ tuổi (run03). Unknown spray vẫn làm rõ;
G2/conditions tự giữ, mọi conditions_verified/action_authorized vẫn false.
Dùng schema/data roles, không if/else theo case IDs hoặc keyword lâm thời.

**Đo:**19plans/5controls nguyên,196options,342numbers +87source nodes =429
claim occurrences;836 pair lượng mưa cùng độ dài tính lại,51conditional links
khoảng hỏi,2window-info links có guidance ở khoảng khác. Số occurrence không
là sample độc lập hoặc lời khuyên tốt. Tests02 liên quan591qua; metadata kiểm
hẹp5qua; tests04 có một fixture chạm đồng thời2 guard, đã sửa fixture kiểm riêng material; tests05 cuối592qua. Không nới gate hoặc cộngXML.
Evaluator operation-claim-plans0API/0generation, quality/accuracy vẫn null.

**Ví dụ kiểm được:** actual5-1 cây16 ngày trước nguồnK5 17–20; candidate khác17
ngày khớp, nhưng6h mưa≈1,65 so≈1,57mm trước. Chênh đầy đủ0,0795793533325195mm.
Không thể gán lý do dời “mưa ít hơn”; cũng chưa chứng minh chênh nhỏ có ý nghĩa
thực hành hoặc vượt forecast error. Đây là quan hệ VERIFIED trong dữ liệu đã
khóa, không tư vấn hiện tại, không tự chọn candidate và không áp mọi quy trình.

**Scope/adoption:** tưới/tiêu, phân, phun (thuốc/lá/nước/unknown), gieo/cấy,
thu/nóng/multiwork đều trong compilation, không expert/held-out/full answer
evaluation mới. No soil input/age-specific threshold/dose/PHI invented.
GO offline relation contract, NO-GO serving; user xem actual preview trước bật.
Không nhận lỗi mưa trong16 raw đã được sửa nhờ lớp chưa nối. Tiếp vẫnG6.5:
nối lựa chọn→diễn đạt giữ phát biểu đã kiểm, rồi actual same-cohort comparisons
theo họ việc, missing và false refusal; không thêm parser, modelWeather/K/
E5/BGE/crawler hoặc thu hẹp thành phân.

## G6.5 07/12 — operation routing / bridge và actual answer review hoàn tất vòng

[Phương pháp và failure đầy đủ](../../reports/development/20261207_operation_answer_round01/RESULTS.md),
[actual preview/source](../../reports/development/20261207_operation_answer_round01/QUICK_PREVIEW.md),
[review16](../../reports/development/20261207_operation_answer_round01/REVIEW.md).
Subsystem operation intent → candidate evidence projection → generation/admission.
Audit02 sửa đường đọc căn cứ Weather bằng cách xuất weather.json từ exact frozen
evidence; audit01 giữ lịch sử, raw/pairs không đổi,0 API, không tính tăng quality.
Supersede pending-next-operation của entry trước: code và actual round đã làm,
không supersede NO-GO serving hoặc nhận đã xong toàn G6.5.

**Failure/data/cause:** phun lá bị FERT+SPRAY, gần thu thành HARVEST/PEST/SPRAY,
multiwork thêm thăm đồng. Topic là chỉ dẫn retrieval, không phải mục công việc.
Giữ24/hai clocks/full pool/Weather/342facts/196candidates; không thêm câu/nguồn,
model Weather hoặc chạy E5/BGE. V2 operation/material/relation/dependency không
nhận case IDs/author labels. Source quote/page/link server-owned, không yêu cầu
model chép quote. Bộ dịch interpretation hiện có bind đúng request,0 extra calls,
không lấy clock/forecast cũ; chưa nối vào default chat.

**Actual round và khó kỹ thuật:** latest user cho tiếp tục Gemini không hỏi.
Intent đầu được auto-review xét lại dựa payload question-only và broad consent.
intent01 NameError trước dispatch:0 HTTP, giữ marker/counter bảo thủ1. Các lỗi
fake runner được sửa và lưu XML. intent02 có7HTTP/6case vì computed gemini_models
không xóa fallback35; guard dừng. Không gọi đó là one-model protocol pass.
Đã sửa gemini_fallback_models trống +assert, intent03 chỉ13 unattempted; không
gửi lại sáu case. Tổng20intent HTTP, raw strict6/19. Decode9 slot non-SPRAY
không áp dụng;2 context labels giữ ở audit/câu gốc không thành việc;2timeout
heat/transplant tái dùng Groq roles đúng câu/farmfields, không reuse Weather/clock.
19 structural matches với kỳ vọng tác giả trước API không là19 model passes.

Lệnh39cap/19 generation bị automatic approval review chặn trước chạy. Thay bằng
18 payload cụ thể cùng material hashes đã chia sẻ, consent gốc38; được duyệt và
chạy.38HTTP thực toàn vòng (intent20/generation18), không thực thi receipt39.
Generation mọi attempt3.1,16raw/2timeouts/1notattempted/5controls. Không đổi key
hay retry/repair; fallback lịch sử1 ghi rõ, không generation fallback.
User broad permission còn là bối cảnh hiện tại, không tự tạo câu hỏi xác nhận mới.

**Answer-level effect/đánh giá:**16raw khớp đúng requested operations, không
tự làm nông học đúng.14cặp so v1 gần nhất: Codex tác giả2tốt hơn/11được-mất/
1kém;2ca phân chỉ có inline baseline cũ đều kém, tách riêng. Không win rate/
expert/held-out/causal ablation. Drainage bỏ rải rác, chuẩn bị rãnh có điều kiện;
transplant bỏ RH→bất lợi tự động,23DAS so20–25 và giữ cây con. Foliar một việc
nhưng rải rác/ổn định còn sai; actual5 bỏ Weather và ép một lịch bón; harvest
tuổi thành đủ đạt thu; CONFsoil/điểm→cả khoảng; không alternative nào được chọn.
Nguồn đúng/qua schema không đủ trả lời hữu ích. Giữ16review hash-bound, không
gạt bad drafts để báo tốt. Phun unknown/ngò22–02timeout, xà lách22–02không gửi:
chưa đo mới, vẫn giữ trong24. Scope đủ phân/tưới/tiêu/phun/thu/nóng/gieo/cấy có
raw, nhưng không đủ mọi combination/giai đoạn/horizon.

**Admission/software:**4 pass lúc chạy; sửa guard loại nhầm “khi có mưa lớn”
(source hypothetical, không forecast assertion), revalidate raw0API cho5 pass.
Một label LOCAL_SCHEMA→CONTENT vẫn fail, không tính tăng chất lượng.586tests
cuối qua; không cộng XML. Google docs đối chiếu response_format; const một
Literal đổi enum ở wire, local model nguyên; chưa gọi lại, không suy cause
provider đã được chứng minh. Chi phí batchSDK≈597s, median answer≈4,63s không
E2E; không nhận bắt buộc hai calls/QA tốt hơn, bridge giữ0 extra parser calls.

**Vì sao khó/next hypothesis:** tầng role/topic đã sửa nhưng free-text vẫn gán
tổng mưa thành kiểu mưa, lấy A/X mô tả thành hành động, trộn quy trình/condition.
Dữ liệu nguồn/horizon có giới hạn thật; chuẩn riêng tuổi/nhãn/aftercare vẫn
NOT_AVAILABLE khi không có, không tạo ngưỡng/soil/dose/PHI. Đây là bài toán
kiểm quan hệ, không chỉ dài/khó đọc hoặc thiếu chunk. Hypothesis kế là checked
propositions/candidate trước prose; chưa đo tác động của lớp đó, không tuyên bố
best answer. Giữ Weather và RAG đóng góp riêng.

**Adoption:** GO subtask operation routing/request-bound bridge/source publication
preview. NO-GO serving, G6.5PARTIAL; user xem actual answers trước bật. Tiếp vẫn
G6.5: source action ↔ condition ↔ observed proof đúng candidate, không mô tả
thành phép cấp quyền; cùng24, giảm lỗi actual5/foliar/sow/CONF, giữ cấy/tiêu.
Không thêm parser call, hỏi đất, mở crawler/K/Weather hoặc thu hẹp thành phân.

## G6.5 07/12 — đủ 17 actual drafts; rà nội dung, chưa nhận bản mới

[Phương pháp/kết quả](../../reports/development/20261207_work_answer_plan_generation02/RESULTS.md),
[nguyên văn trước/sau và nguồn](../../reports/development/20261207_work_answer_plan_generation02/audit01/ACTUAL_ANSWERS.md),
[review từng câu](../../reports/development/20261207_work_answer_plan_generation02/REVIEW.md).
Subsystem provider transport, answer generation/admission và paired content review.
Supersede “chờ scope/không có actual draft mới” cho vòng này: user đã duyệt
đúng transport01,17 mới/tổng19. Không ghi lại report sealed cũ hoặc đổi NO-GO.

**Failure/dữ liệu:** giữ cohort24/hai clock/full source pool/Weather/candidates,
19 work gồm2 HTTP400 cũ không gửi lại +17 outputs mới,5 controls không sinh.
Full local schema và guards không đổi; provider nhận grammar đã giảm bounds.
Đã kiểm prompt/schema/package hashes và mỗi payload đúng một attempt,3.1 duy
nhất, không retry/fallback/output repair. Startup path Windows/Linux thất bại
trước HTTP được sửa boundary-preserving, không tốn request. Test harness đầu
có NameError được sửa; tests03 cuối548 qua, một warning SQLAlchemy cũ. Bản ghi
consent thực thi mất dấu qua stdin được giữ và thêm UTF-8 addendum đúng nguyên
văn, không sửa hash cũ hay mở rộng scope.

**Lỗi user thấy và vì sao khó:** spray_foliar một thao tác lại bắt FERTILIZATION/
SPRAY; spray_near_harvest ngày thu là constraint lại sinh HARVEST/PEST/SPRAY;
spray_and_water hỏi hai việc lại thêm PEST. Topic liên quan không đồng nghĩa
việc người dùng yêu cầu; dữ liệu nguồn đúng mà vai trò câu trả lời sai vẫn
lan man. heat_work nhận giả định nóng dù forecast24,36–27,19 chưa xác nhận;
spray_water nói mưa đáng kể/rải rác rồi hoãn; transplant lấy RH cây chung thành
bất lợi riêng cho cấy; CONF-01-rau_muong hỏi nên tưới lại từ chối lập lịch.
Đây là quan sát packet/output, không giả thuyết rằng cần thêm tài liệu/K.
Tám drafts có chuỗi mưa rải rác; tổng sáu giờ không chứng minh phân bố mưa.

**Tách nguyên nhân:** quote model tự chép là câu chuẩn hóa khác statement;
chín prose có số (không tự là số sai); hai raw vượt số fact_ids; một chọn
fact khác candidate. Role gate cũng quá cứng với monitoring/constraint trong
mọi proposal. Không coi mọi reject là lỗi nông học, không nới guard sau khi
thấy số pass. Nguồn có liên quan, clock đúng và chênh số mô tả chưa tự chứng
minh hành động; thiếu AIR theo tuổi/nhãn/aftercare vẫn giữ NOT_AVAILABLE.

**Đo/tác động:** admission0/17, không xuất bản. First-reason counts ở audit,
không thay nhãn semantic. Codex tác giả rà17 same3.1 pairs:2 tốt hơn về trọng
tâm (drainage_work,harvest_work),10 được/mất,5 kém hơn. Có source quotes/page/
section/link để user đọc. Bản trước là initial3.1 đã lưu, không chat phục vụ;
projection/schema cùng đổi, không ablation thuần hoặc gold/held-out. Những
câu bỏ suy stage/soil target cũ có lợi nhưng chưa giải quyết chọn phương án;
không đánh đồng câu ngắn hơn với tốt hơn. Xà lách X1 +16,18 điểm phần trăm
vẫn xuất số, chưa nối thành quyết định đúng; không nhận là đã mất toàn bộ X.
Không draft nào chọn alternative, chưa chứng minh khả năng so lịch.

**Phạm vi:** tưới8, phun6 (thuốc/lá/nước/unknown), mưa/tiêu3, thu2, nóng1,
CARE2 gieo/cấy; nhãn chồng nhau. FERT1 là phân lá, hai ca phân gốc chưa có
draft mới. Năm source controls nguyên. Không claim toàn bộ farm work, PHI,
sau làm hoặc horizon15ngày đã đạt; không hỏi đất. Weather/E5/BGE/DB không đổi.

**Quyết định/tiếp:** GO provider compatibility, NO-GO serving; toàn G6.5 PARTIAL.
Đợt gửi được duyệt đã kết thúc. Tiếp operation intent/checked answer plan:
tái dùng parser hiện có để tách thao tác, vật tư, bối cảnh, constraints; đề
xuất được kiểm trước prose, server sở hữu số/quote. Offline đúng24 ca: một
phân lá/một thao tác, gần thu/constraint, tưới+phun/hai việc, unknown có nước,
không bỏ thông tin hữu ích, không suy kiểu mưa/chuẩn chung thành ngưỡng riêng.
Giữ tuổi/clock/source/conditions và review từng họ việc trước provider mới
hay activation. Không lại vá từng câu/phân, không mở thêm retrieval/crawler/
đổi model để né quan hệ sai đã thấy. User xem actual answers trước khi bật.

## G6.5 07/12 — actual API bị schema states; sửa transport, chờ scope mới

[Report/phương pháp](../../reports/development/20261207_work_answer_plan_generation01/RESULTS.md),
[HTTP diagnostic](../../reports/development/20261207_work_answer_plan_generation01/probe01/answer.json),
[gói17 chưa gửi](../../reports/development/20261207_work_answer_plan_generation01/transport01/TRANSPORT_REVIEW.md).
Subsystem provider transport / error observability / local schema admission.
Vẫn G6.5, chưa draft mới, chưa serving; supersede trạng thái0 API của entry
trước cho vòng mới này, không viết lại run03 offline hoặc các report sealed.

**Failure/input:** user “ok làm tiếp đi” sau scope19 run03, lưu nguyên văn và
ngữ cảnh. Package copy byte-identical để cache không sửa report cũ. actual5-1
BadRequestError làm dừng sau1 HTTP; bản cũ không lưu HTTP message, chi tiết
lượt này NOT_AVAILABLE. Giữ nguyên prompt/schema/model, thử đúng một case khác
chưa gửi actual5-2: HTTP400 invalid_request xác nhận schema too many states.
Tổng2/19,0 outputs,17 unattempted,5 source controls nguyên. Không retry/fallback.

**Khó và rút kinh nghiệm:** local Pydantic/JSON schema hợp lệ và542 software
tests không chứng minh grammar provider chấp nhận. Thêm tầngwork/reasons/supports
và bounds8×4×8 làm số states tăng; schema bytes nhỏ vẫn có thể quá phức tạp.
Đây là lỗi tích hợp thuộc phần đã xây, không là bằng chứng source/nông học hay
Weather sai. Logger generic che mất first response reason, nên cần diagnostic
có chọn lọc nhưng không lưu request headers/body/khóa. Không suy cause đầu tiên
chính xác như probe nếu message đã mất.

**Đổi có căn cứ:** theo Google structured-output docs, giảm min/maxItems,
min/maxLength và title/default trong grammar API, giữ tên/type/required/enum,
để full model tiếp tục kiểm mọi bounds ở server. Prompt/crop/source/Weather/
clock và mọi semantic guard không đổi. Work-plan mới có optional wire schema;
default Gemini callers không đổi. Lưu raw model output trước local validation
để bản rejected không bị mất. VERIFIED HTTP reason ở probe, PROPOSED provider
compatibility của bản sửa; chưa gửi bản sửa thành công, không nhận là đã hết lỗi.

**Đo/ảnh hưởng:**547 tests cuối qua, một warning SQLAlchemy cũ; fixtures chứng
minh local model vẫn loại quá limits, source/role/clock intact, lỗi chain lọc
secret và không có prompt/header, rejected output được giữ. Không cộng các
XML trước hoặc coi synthetic clients là provider success/agronomic gold.
2 ca phân chưa có draft,17 ca tưới/tiêu/phun thuốc/phân lá/nước/unknown/gieo/
cấy/thu/nóng/5cây còn chưa đo output. Không gạt2 failures để chốt denominator17
như toàn cohort. Weather skill/AI answer quality mới null.

**Approval failure:** lệnh gửi17 với schema sửa bị automatic approval review
chặn trước thực thi: consent run03 nguyên bản loại repair/schema change. Không
thử đường chạy gián tiếp, không tạo generation02, không thêm API; cache giữ2
attempts. Sau chặn đóng các entrypoints có thể dùng original consent với wire
khác, continuation bắt đúng changed-schema hash/eligible17 approval mới.
Transport01 chuẩn bị offline với full24 audit,19 declarations/17 eligible;
hai lỗi cũ pin bằng hashes, no resubmission; không tạo consent mới tự suy ra.

**Quyết định/phụ thuộc:** GO diagnostic/local checks, chưa GO provider
compatibility hoặc serving. Cần user duyệt đúng transport01 (Google Gemini3.1,
tối đa17 mới/tổng19, không retry/output repair/fallback/chat activation), rồi
actual generation/review trên cùng clock/source/model, giữ2 HTTP failures và5
controls. In quote/page/link cùng actual answers; useful/focus/source/scope/
number/clock/reasoning/regressions/false refusal rồi user xem trước bật. Không
đổi Weather/E5/BGE/K để né lỗi provider và không thu hẹp thành chỉ phân.

## G6.5 07/12 — evidence selection/answer plan và trích đoạn nguồn để đọc thêm

[Report/phương pháp](../../reports/development/20261207_work_answer_plan01/RESULTS.md),
[trích đoạn theo từng câu](../../reports/development/20261207_work_answer_plan01/run03/SOURCE_PREVIEW.md),
[số đo](../../reports/development/20261207_work_answer_plan01/run03/summary.json).
Subsystem: candidate/task evidence projection, typed answer structure, source
publication và admission. Chưa đóng G6.5 hoặc bật chat. Supersede “chưa làm
role projection mới” ở entry trước; không đảo NO-GO inline-sentence experiment.

**Failure và dữ liệu:** actual5-1/2 có K5 còn trước mốc17–20DAS; một primary-list
rộng vẫn cho model dùng như lịch bón đúng tuổi. Ca pesticide lấy IPM monitoring
thành application; CONF-01-ngo chèn cả N1 sau “ở tuổi”; foliar thiếu lý doG.
User yêu cầu trích nội dung/tài liệu/trang/link cho nông dân đọc thêm. Giữ cùng
24 ca/two clocks, source104 bodies/profiles668/overlay7, Weather/196 candidates/
342 statements, tất cả hashes kiểm nguyên. Không thêm câu/nguồn/model/retrieval.

**Vì sao khó:** các nguồn liên quan cùng chủ đề nhưng khác vai trò, vật tư,
phương pháp trồng và clock. Lọc mọi conditional/monitoring lại mất thông tin
hữu ích; để tất cả làm primary thì suy thao tác sai. Một quote có thể đúng
văn bản nhưng không chứng minh việc/tuổi/ngày này. Trích source_statement phải
đi cùng đúng fact/physical locator, không chỉ một linkPDF chung. Whole-sentence
inline làm model đồng thời viết prose và thao tác template phức tạp, đã đo lỗi.

**Thay đổi đã làm:** per-candidate/per-task lanes guidance/conditional/
comparison/constraint/contingency/context; bỏ old task_evidence trong provider
projection nhưng giữ full ledger. Mismatch không là proposal; monitoring ở
context chỉ giải thích. G theo vật tư/phase, không lấy phun lá làm bón gốc. Model
schema mới trả proposal/reasons và fact_ids riêng; server ghép số bên ngoài
prose, không inline sentences. Source cards xuất statement đã lưu, conditions,
limits, title/page/URL, PDF physical-page fragment khi có. Constraints server
giữ kể cả model bỏ nhắc; Weather riêng. Đây là typed preview path, serving cũ
không gọi; không thay .env/DB hoặc restart ứng dụng.

**Đo cùng cohort:**19 work packets/5 controls nguyên,118 lượt source cards có
URL/locator,23/23 comparison quote khớp source packet gốc,196options/342facts
nguyên.14/19 old-primary có IDs không còn dùng làm proposal trực tiếp; không
phải14 case retrieval/advice sai. 855 audit-only bindings theo option/task,
không phải855 nguồn hoặc independent labels. run01 có107cards, rà nhận ra
monitoring nên giữ để giải thích: run02/03 chuyển context thay vì xóa, không
coi thêm card là cải thiện tư vấn. run03 final chụp tests cuối; mọi run giữ.

**Phạm vi thực kiểm:** WATER8, FERT3, SPRAY6, PEST3, RAIN3, CARE2, HARVEST2,
LIGHT1 chồng nhau; tưới/tiêu, phân, phun thuốc/lá/nước/unknown, gieo/cấy, thu/nóng
đều có projection/publication probes. Synthetic prose chỉ kiểm plumbing, không
là lời đáp model hay nhãn.542 tests cuối qua, warning SQLAlchemy cũ; XML trước
không cộng. Không API/Weather/E5/BGE/SQL/index mới. Focused evaluator đúng nhánh
preview; không gọi test_system_evaluation là một runtime scorecard mới.

**Verified vs chưa biết:** identity/role/clock/schema/source excerpts và cache
guards đã đo;118 là lượt trích theo ca/ID, không118 documents hoặc rawPDF
re-reading. Semantics/entailment/farmer usefulness/forecast skill mới null.
Source AIR theo tuổi/labels/aftercare vẫn thiếu, không tạo ngưỡng/liều/PHI/soil.
Không xin người dùng đo đất; matrix scope lịch sử phía dưới không đảo scopeG6
đã điều chỉnh. Giữ dữ kiện có ích của conditional, không từ chối mọi câu.

**Quyết định/phụ thuộc:** GO offline projection/publication, NO-GO serving và
chưa nhận schema generation mới vì chưa có actual outputs. Chuẩn bị19 payload
run03, single-model3.1, max19 sends, không tự repair/fallback. Consent cũ chỉ
run02 đã dùng hết24; chưa tạo/gửi dưới scope mới. Sau xác nhận đúng package:
actual same19/clock/source/model,5 controls; so19 initial3.1 lưu (không trộn
repairs3.5 làm ablation thuần), chấm usefulness/focus/source/conditions/number/
clock/reasoning/regression/false refusal, in lời đáp thực cho user xem trước
activation. Vẫn G6.5, không chuyển sang chỉ phân hoặc vá nhãn chữ.

## G6.5 07/12 — sinh lời đáp thực; cách ghép câu số inline chưa đạt

[Báo cáo/phương pháp](../../reports/development/20261207_checked_work_generation01/RESULTS.md),
[lời đáp thực trước/sau đủ24 ca](../../reports/development/20261207_checked_work_generation01/audit03/ACTUAL_ANSWERS.md),
[nhận xét từng draft](../../reports/development/20261207_checked_work_generation01/author_diagnostics.jsonl).
Subsystem: context assembly, numeric publication, answer generation và admission.
Mục này thay trạng thái “chưa đo actual generation” của vòng trước; không nhận
serving hoặc đóng toàn G6.5. User xác nhận mới đúng run02, tối đa24 HTTP; không
mở rộng quyền provider_review_v3 cũ. Giữ mọi output kể cả bản bị loại.

**Lỗi cần giải quyết:** user cần phương án đúng công việc nối tuổi/nguồn/Weather,
không chỉ thêm số hoặc rút ngắn câu. G6.4 có196 options với clock/nguồn, nhưng
không giúp nếu generator vẫn đọc W/C cũ, lấy IPM hay mốc tuổi chưa phù hợp làm
thao tác chính. Giữ24 câu/hai clock, profiles668,104 canonical bodies,7 source
components. Không mở câu/kho/Weather hoặc chạy lại E5/BGE/DB. Before là archived
primary_hybrid_generation; không giả là chat live hiện tại. Source overlay và
projection Weather đã thay từ baseline cũ, không gọi là prompt-only hoặc as-of
Weather backtest.

**Thay đổi:** assembler giữ K/G/conditions, kiểm plan/native facts/summaries và
comparisons rồi đưa342 câu số vào19 context;5 controls nguyên. C sửa tuổi trước
ranh exclusive end17→16 ở ca ngò. W text cũ bỏ khỏi context mới, không chuyển
số ngày cũ sang ngày mới. X citation cùng fact/locator, không chỉ cùngPDF khác
trang. T/RH/gió là native samples; net shortwave không thành lượng tưới. Tham
chiếu chung không thành chuẩn tuổi, RH không thành ẩm đất. G/conditions/limits
và toàn evidence giữ trong ledger/nguồn. Nguồn không có retrieval rank dùng
score=null; cập nhật schema/typeTS, không bịa score0/1. Nhánh này là opt-in
preview, serving_enabled bị từ chối, chat cũ giữ nguyên.

**Vì sao khó:** source phù hợp chủ đề chưa chắc hướng dẫn thao tác. Context
còn task_evidence cũ rộng cùng checked_roles mới chi tiết. Đo14/19 ca có old
primary IDs đồng thời mang checked role khác CORE_REFERENCE; đây là chênh
mô tả vai trò, không phải14 khuyến cáo sai. Conditional information vẫn có ích,
không được loại mọi unknown thành từ chối. Model còn tự copy số hoặc chèn cả
câu N/A/X vào vị trí scalar; thêm prompt/metadata chưa ép được lựa chọn và suy
luận. Hợp đồng số đúng chưa tạo ra phương án canh tác hữu ích.

**Actual generation:**19 initial3.1 có1 structural pass,18 reject. Một repair
primary3.1 timeout rồi fallback3.5, tổng21 HTTP. Bug model_copy đặt gemini_models
không đổi computed property Settings; sửa fields thực gemini_model và
fallback_models, assert một model trước call và thêm regression. Không gửi lại
context actual5-1 bị timeout. Ba slot còn lại dùng cho foliar, gieo prospective
và xà láchRH đã có confirmed response; rationale ghi trước gửi, cùng run02,
model3.5. Tổng24 HTTP/23 logical results,1 timeout. Final drafts:15 từ3.1 và4
 từ3.5; không trộn để quy kết riêng prompt/model. Cap24 đã hết, không gửi thêm.
Không xoay key, restart ứng dụng hoặc thay serving. Host thiếu SDK lần đầu nên
0 API; dùng backend image SDK2.23/Python3.12 ở tiến trình riêng, repoRO/outputRW.
Host tests Python3.10. Exact generation02 startup source capture riêng
NOT_AVAILABLE, không bịa hash; repair01 chụp source trước calls, mọi durable
prompt/schema/output/HTTP log đều giữ.

**Kiểm hiển thị:** CONF-01-ngo từng qua integrity nhưng “ở tuổi {{N1}}” mở thành
cả câu khoảng/tuổi/mưa giữa câu khác, còn hỏi đất. Bổ sung whole-sentence position
và no-soil guards. Cho phép copy nguyên câu checked có support như token, không
whitelist mọi số trong nguồn. Replay nguyên outputs/clock/source,0 API:
recorded final3 structural pass →current2;17 reject:9 literal ngoài atom,4 scalar
insertion,2 token support,1 source dependency,1 soil follow-up. Đây là admission,
không phải accuracy; bị loại không tự chứng minh mọi số hoặc nội dung đều sai.

**Tác động ở câu trả lời:** hai current pass vẫn chưa đủ hữu ích. Phun phân lá
liệt kê N/R/T/H/U nhưng thiếu phương án/lý do từG. Gieo chỉ dùng N1/N2 và chuẩn
bị thoát nước, chưa so14 block/ngày gieo. Xà lách giữ deltaRH16.18 điểm phần
trăm đúng phạm vi chung nhưng tiếp tục hỏi đất. water_work suy qua nảy mầm từ
16DAS; phun chưa rõ vật tư bị gọi thuốc; các ca6h suy mưa rải rác; thu hoạch
lấn sang phục hồi/rửa bùn. Giữ cả điểm có ích: mốc17–20, nhắcPHI, delta và scope.
Codex tác giả rà19 diagnostics/exact excerpts/hashes, không full rubric7,
chuyên gia, held-out, semantic accuracy hay forecast skill. Các metric đó
NOT_AVAILABLE.

**Đo phần mềm và phạm vi:**453 tests cuối và npm.cmd typecheck đạt, warning
SQLAlchemy cũ. Giữ XML thất bại cho trigger-onlyA5/JSONnull/SourceCitation.score;
PowerShell chặn npm.ps1 thì dùng npm.cmd, không đổi policy. Kiểm WATER8/FERT3/
SPRAY6/PEST3/RAIN3/CARE2/HARVEST2/LIGHT1, các tag chồng; không thu hẹp vào phân.
5 source-only controls không gọi API, không tính như5 advice mới pass. Tests,
source identity và conditions không thay nhãn nông học hoặc chất lượng advice.

**Quyết định:** nhận plumbing/ledger/diagnostics offline; NO-GO biến thể inline
sentence và serving. Không kéo dài kiểu vá nhãn hoặc nới kiểm cho tăng pass.
Thí nghiệm đã cho kết quả chưa đạt, không gọi là thành công. Tất cả run/error/
cache giữ bất biến; run02 +repair01 +audit03 là kết quả cuối của vòng này.

**Tiếp vẫn G6.5 — evidence selection/answer plan:** primary evidence theo role/
timing của chính candidate; monitoring, other-operation và mismatch không được
làm hướng dẫn thao tác. Giữ full pool/conditions trong audit và thông tin có
ích của unknown. Tách phương án–lý do khỏi khối số hiển thị, bỏ chèn cả câu vào
scalar. Offline regressions trên lỗi thật trước; actual paired answers cùng24/
clock/pool/model sau, user xem trước bật.19 initial3.1 cache sẵn có thể làm
baseline cùng model nếu thí nghiệm sau chọn3.1; mixed-model repairs không làm
ablation thuần. Chưa chuẩn bị hoặc xin scope gửi mới. Không đổi Weather/E5/BGE/
Top-K để thay lỗi answer assembly; không quay về chỉ phân.

## G6.4 07/12 — finite candidates tính lại tuổi, Weather và mốc nguồn

[Report/phương pháp](../../reports/development/20261207_native_work_candidates01/RESULTS.md),
[ví dụ](../../reports/development/20261207_native_work_candidates01/QUICK_PREVIEW.md),
[đủ24 ca](../../reports/development/20261207_native_work_candidates01/run01/PREVIEW.md).
Subsystem native candidate planning / source-event clocks; GO library offline,
toàn G6.4 PARTIAL và NO-GO chat/actual-answer quality. Supersede “chưa đo dời
khoảng” ở vòng trước, không supersede giới hạn sources/generation/activation.

Lỗi có thể làm lời khuyên sai: actual5-1/native_6h chọn ít mưa nhưng mới16DAS,
K5 nói17–20DAS; dời lịch không được giữ tuổi/Weather cũ. spray_near_harvest có
“2 ngày tới thu” neo05/12 nên ngày07/12, không cộng vào clock06/12 thành08/12.
Outlook gieo chưa thực hiện không được nhận0DAS như stage quan sát. Các nguồn
relative after-fertilization/leaves/cutoff vẫn tách, không gộp clocks thành tuổi.

Dữ liệu:24 câu/hai clock cũ,668 profiles/104 source bodies và7 reviewed overlay
components không đổi. Raw HTTP mỗi ca có projection ngắn; ca outlook có dài
hơn cùng forecast. Chỉ reuse khi cùng run/model/grid/tọa độ/source/SHA/provenance/
issue/produced/available/cutoff tại clock cũ và superset chứa nguyên physical +
derived rows gốc (bỏ duy nhất projection flag khi so). Không union mâu thuẫn,
không donor mới, không dùng đáp án control làm nhãn; source-only chỉ read-only
Weather donor. Exact-grid gate có phạm vi cohort, chưa nghiệm thu nearest-grid.

Khó vì window hỏi cắt native accumulation, có source clocks sau gieo/sau lần
bón/trước thu, observation đa biến là point/period khác nhau và độ phủ finite.
Viết một nhánh “chọn ít mưa” hoặc copy Weather cũ sẽ sai; loại hết unknown lại
không cung cấp thông tin. Chọn native windows có nguồn gốc, giữ requested window,
khám phá hai ngày kế tiếp hữu hạn/max32. Outlook nhóm4 native6h thành24h, không
chia đều thành giờ; partial/tail không biến thành0. Ngày gieo giả định riêng và
follow-up age tính lại theo origin đó; không suy đất/úng/stage hay hỏi đất.

`plan_native_work_candidates` đặt trong work_dossier trách nhiệm chung, không
if/else theo case. Mỗi khoảng tính lại C age/source role/conditions/event/harvest,
T/RH comparisons và Weather đa biến; không bê W text hoặc coverage ngày cũ sang
ngày mới. Components phun giữ material/dependencies; label/PHI vẫn chưa có.
Chỉ so mưa cùng duration và exact total, giữ reasons mismatch hai bên. Không
cho “khớp tuổi” thành mọi điều kiện đạt hoặc ít mưa thành cho phép phun/bón.

Evaluator native-work-candidates run01:24 cases,19 requested windows nguyên,
177 alternatives (163 native6h/14 native24h),18/19 work cases reuse superset đã
kiểm, tối đa15options/ca;836 rain pairs,22 options có tuổi mismatch,12 flags tới/
qua lịch thu trong1 ca;67 T/RH packets đều descriptive,0 numeric age-specific
threshold mới. Không cộng options/pairs thành mẫu độc lập. 5 source-only giữ
nguyên. WATER8/FERT3/SPRAY6/PEST3/RAIN3/CARE2/HARVEST2/LIGHT1 có candidates;
quality chưa chấm mới ở bất kỳ nhóm nào. Weather skill/labels null, không có
claim tốt hơn từ test counts. Không đổi nguồn/cohort hoặc nhận retrospective
source overlay thành as-of operational backtest.

Kiểm date/Decimal riêng:362 tuổi đầu/cuối,177 tổng exact,836 difference,
1080 conditions/restrictions,434 follow-up fact bindings đúng;20 pinned files
nguyên. Codex tác giả tự kiểm, không independent agronomist.425 tests đạt (24
mới), warning SQLAlchemy cũ. Bảo lưu lỗi evaluator đầu thiếu work_answer_contract
ở source-only: sửa tasks=[] thay vì chèn contract/Weather; failures.json, XML
423 trước/425 cuối, không cộng hai lượt. Không API/DB/E5/BGE/Weather/provider run.

Ví dụ:07/12 01–07h ngò16DAS/1.5686mm trước K5;08/12 cùng giờ17DAS/1.6482mm
khớp tuổi nhưng vẫn chưa xác nhận các preconditions. Phun ngày thu07/12 giữ cờ
ở cả khoảng ít mưa1.5154mm. Gieo có14block24h không giả đủ15ngày; tail1 native
interval giữ riêng. Secondary chỉ có4 native alternatives, không lấp thêm coverage.
Đây là tác động ở packet/planning, chưa phải thay đổi actual farmer answer.

Nhận library/runner/preview; chat không đổi. **Tiếp G6.5 context assembly +
validator + answer generation**, không đổi sang chỉ phân. Nối IDs/số/mốc/điều
kiện đã kiểm vào packet hữu hạn cho generator, actual paired answers cùng24ca,
review usefulness/focus/number/source/scope và hồi quy; in lời đáp thật cho user
xem trước activation. Phải ghi vẫn thiếu stage AIR/product labels/aftercare
đúng quy trình ở đâu, không nói toàn bộ G6.4 đã xong hoặc AI review là expert.


## G6.4 07/12 — có nguồn thời tiết chung cho phun; aftercare phải giữ đúng quy trình

[Báo cáo/phương pháp](../../reports/development/20261207_work_evidence_completion01/RESULTS.md),
[preview](../../reports/development/20261207_work_evidence_completion01/run01/PREVIEW.md).
Subtask evidence completion / typed retrieval / context assembly. Supersede
gap typed general-weather guidance cho4 ca phun; không supersede thiếu nhãn
đúng sản phẩm/ngưỡng số hoặc NO-GO actual answers/chat. Toàn G6.4 vẫn PARTIAL.

Lỗi cần giải quyết: ba ca thuốc chỉ có IPM/thu hoạch liên quan, ca phân lá K0,
model dễ kể bệnh hoặc từ chối thay vì giải thích thời tiết. Chỉ nối Weather hay
sửa prompt không tạo ra bằng chứng thiếu. Rà kho trước thu thêm:5064 sections,
63 screening hits không phải63 hướng dẫn. Hit của FAO gió dùng cho Kc không
thành wind limit phun. Toàn sách có crop_ids rộng/title cải cúc nhưng PDF209 nằm
trong chương rau muống (đã xem PDF207–210); hit mùng tơi không chuyển cho rau muống.
Đây là khó khăn của source scope/canonical extraction, không chỉ keyword match.

Discovery không domain whitelist; relevance trước source validation. Thu2 HTML
từ Chi cục TT&BVTV TP.HCM và Liên hiệp các Hội KH&KT Gia Lai/bài tác giả Trung
tâm Khuyến nông. Dùng lại2 PDF theo SHA, skill PDF render/xem trang207/208/209 và
71 sổ tay rau ăn lá. Không nhận danh mục thuốc2018 làm tính hợp pháp hiện hành,
không nhận generic lịch phun/pha chung/liều của cả bài. Search/discovery/rejection
ledger, bytes, parser/text hashes, offsets và review source conditions đều lưu.

Đã thêm compiler và `supplement_work_context` trong module work_dossier hiện có,
không module/script nhỏ hoặc graph DB mới.7 author-reviewed exact components:
2 WEATHER_SELECTION,2 LABEL_DEPENDENCY,3 AFTERCARE. Scope crop/material/method/
phase và nguồn binding riêng; general guidance không thành crop-age threshold,
liều hay product label. G1/G2 là ID span trong overlay có version/hash, không
giả canonical facts. Giữ mọi body/conditions/Weather/clock/source cũ, chỉ thêm
IDs đúng task vào contract; context hashes mới tránh dùng cache sinh lời cũ.

Khó ở aftercare: Hưng Yên rau muống tưới phân nói xả lá sáng hôm sau; sổ tay rau
ăn lá tưới phun mưa kết hợp bón nói tưới ngay. Phải giữ từng method/quy trình,
không gộp và không dùng làm rửa thuốc/phun phân lá. Nguồn sau giâm cành cũng
không áp cho cùng tuổi sau gieo. Chưa có nguồn riêng ngò cho mọi aftercare; không
chuyển nguồn rau khác để tăng coverage hoặc bắt người trồng đo đất.

Evaluator `work-evidence-completion` run01: cùng24 câu/hai clock/Weather và v4
context baseline,8 evidence additions ở4 câu;20 context nguyên văn,5 source
controls nguyên văn. Typed weather guidance0/6→4/6 (practice_type marker và
review-overlay roles, không đánh giá toàn văn/nông học); product-label0/6.
Đổi spray_pesticide, spray_and_water, spray_foliar, spray_near_harvest; giữ riêng
tưới trong câu đa việc. Water/unspecified không nhận hóa chất; cả3 aftercare
không khớp24 ca nên chọn0. Synthetic routing tests riêng kiểm sau tưới phân,
giâm cành; không tính thành gold/cohort mới hoặc quality improvements.

Snapshot kiến thức mới được khai báo có chủ đích; đây là retrospective source
enrichment, không quality before/after cùng knowledge hoặc as-of operational
backtest. Không chạy Weather/E5/BGE/DB/Gemini hoặc đổi serving.401 tests cuối qua,
warning SQLAlchemy cũ.24 mới kiểm span/scope/hash/material/conditions/IDs; validator
resolve IDs không chứng minh entailment hay renderer đầu cuối. Review bởi Codex
tác giả, không chuyên gia; quality/agronomic labels/forecast skill null.

Giữ lỗi parser HTML dùng #bodytext nhưng thật là #news-bodyhtml; bytes đã tải
không mất, sửa selector. Metadata HTTP lần đầu chưa ghi timestamp/status nên
receipt ghi null thay vì bịa. Quét exploratory đầu nhầm cột text ra0 đã bị bác
bỏ, receipt cuối dùng raw_text/SHA ra63. Không sửa prior sealed reports/corpus.

GO library/overlay development, NO-GO serving. Coverage trên WATER8/RAIN3/FERT3/
SPRAY6/PEST3/CARE2/HARVEST2/LIGHT1 giữ cohort; chỉ4 ca phun thêm nguồn, phần khác
đo không bị chèn sai chứ chưa có quality labels mới. Tiếp kiểm finite candidate
windows với tuổi/Weather/source constraints rồi G6.5 comparison/overlay→context/
validator/renderer, in lời đáp thật trước/sau và chấm hữu ích/trọng tâm/số/nguồn/
hồi quy. User xem trước activation. Không đổi sang chỉ phân hoặc lặp disclaimer.

## G6.4 07/12 — nối nguồn/clock công việc với Weather, chưa sinh lời đáp mới

[Kết quả](../../reports/development/20261207_weather_work_links01/RESULTS.md),
[phương pháp](../../reports/development/20261207_weather_work_links01/METHODS.md),
[preview](../../reports/development/20261207_weather_work_links01/QUICK_PREVIEW.md).
Entry này supersede trạng thái chưa có work/source links của G6.3, không đóng
toàn G6.4 hoặc thay NO-GO chat/actual generation của các vòng trước.

Lỗi người dùng cần giải quyết: số thời tiết và thông tin cây rời nhau, dễ lấy
lịch 10–15 ngày sau bón thành 15 ngày sau gieo, lời đáp phun kéo vào IPM không
đúng nhu cầu, cứu ngập được kể khi chỉ có forecast. `actual5-1/2` K5 là 17–20
DAS; tuổi ngày làm 16 DAS còn trước một ngày. K1/K3 relative event dùng clock
bón trước, K2/K3 lá thật không suy từ tuổi, K4 là cutoff đạm không phải PHI thuốc.
`harvest_work` K3/K4 là tuổi thu, K6/K7 là thao tác; không được nhập làm một.
`transplant_work` K4 gieo vườn ươm và K5 tỉa gieo trực tiếp khác thao tác cấy.

Quan sát từ input thật: cùng 24 context/hai clock cũ; có corrected Weather T/RH,
mưa6h, gió point và net solar SUM dùng được, không cần chạy model lại. Ngày hỏi
cắt native rain edges, nên không có tổng đúng toàn window nhưng vẫn có tổng từng
interval. Cả sáu ca phun thiếu application guidance đúng vật tư trong các đoạn
truy xuất; ba ca K0, ba có IPM/harvest liên quan. 104 đoạn không có aftercare có
cấu trúc; 14 đoạn chưa ánh xạ được operation. Đây là gap snapshot/truy xuất, chưa
phải chứng minh không có kiến thức trong thế giới hoặc mất dữ liệu gốc.

Khó vì tương đồng chủ đề/keyword không chứng minh thao tác áp dụng, cùng tuổi
không chứng minh cùng stage, cùng tài liệu có nhiều clock/quy trình, nhiều nguồn
thiếu vật tư/kỳ đo/aftercare. Nếu lấy mọi đoạn làm hướng dẫn sẽ lan man hoặc vượt
điều kiện; loại mọi unknown lại mất thông tin dùng được. Sửa đúng tầng: mở rộng
`work_dossier` theo metadata operation/role và source clock; không viết nhánh cho
case ID, không thay K hay câu hỏi. Hai đa-thao-tác override tưới/che được tác giả
đọc quote và bind body hash; tổng 13 review entries/15 body hashes, không expert
gold. Giữ original body/entry, conditions/restrictions, matched canonical claims
và rights holds. Weather chỉ là contextual link, không causal trigger/approval.

`weather_reference` thêm adapter gió/mưa/net shortwave và summary có kiểm native
QC/run/unit/time/duplicate; loại toàn bộ bản trùng, không chọn dòng đầu. Không
chia tổng6h cho từng giờ, không min/max mẫu thành daily extrema, không gió point
thành gust/mean, không năng lượng bức xạ thành lượng tưới. Không hỏi số đo đất,
không suy đất/úng/bệnh từ mưa/RH. G6.3 comparisons tái tính và phải gắn với đúng
observation trong work facts, không tự reseal delta để qua kiểm.

Evaluator `work-weather-links`, run03 cuối: 24/24 context giữ nguyên, 104/104
source bodies/conditions/citation claims, 5/5 source controls không thêm Weather,
23/23 comparison packets xác minh; 618 Weather records trong các packet theo ca
(116 T/116 RH/116 gió/135 mưa/135 net solar), không phải quan trắc độc lập. 0 QC
exclusions thực; 11 IPM là MONITORING_NOT_APPLICATION, 3 contingency cần quan sát,
6 harvest dependencies, 23 khác thao tác, 2 khác phương pháp. Tất cả104 giữ
RIGHTS_REVIEW_REQUIRED; liên kết không tự nâng rights/local applicability. Rà lại
hash/source/identity24/24 trong audit_verification do Codex tác giả, không độc lập.

Phạm vi đã kiểm links: WATER8, RAIN3, FERT3, SPRAY6, PEST3, CARE2, HARVEST2,
LIGHT1, các tag chồng. 19 ca công việc đều có Weather; không chỉ kiểm phân.
Không có actual new answers, action approval, ngày dời được đo, provider call,
DB query, E5/BGE hoặc Weather run mới. Quality/agronomic labels/forecast skill
giữ null. Role chi tiết mới không cùng thang với answer_use cũ, không báo win
rate từ số nhãn. Preview là kế hoạch liên kết, chưa phải câu trả lời cuối.

377 tests cuối đạt, warning SQLAlchemy cũ. Lượt đầu một test kỳ vọng None thay
vì [] trên trường normalized JSON-null; body null gốc vẫn nguyên, đã sửa test
và giữ XML, không nới điều kiện nguồn. Run01 trước phân vai clock chi tiết,
run02 trước lưu matched canonical claim holds, run03 cuối; không cộng ba lượt
thành mẫu mới. Không thay serving/prompt/validator, không chứng minh advice tốt hơn.

GO subtask development; toàn G6.4 PARTIAL, NO-GO generation/activation. Tiếp theo
điền đúng evidence needs theo vật tư/thao tác/aftercare, kiểm finite candidates
với tuổi/ràng buộc ở ngày dời, rồi G6.5 packet→context/validator và actual paired
answers trên cùng24 để chấm ích lợi/trọng tâm/source/mốc/hồi quy. User phải thấy
lời đáp trước bật bản mới. Đừng thay gap nguồn bằng thêm disclaimer, và đừng
quay lại Top-K/training hoặc chỉ phân khi chưa xong các dependency này.

## G6.2/G6.3 07/12 — candidate filter và packet độ lệch đã chạy trên Weather gốc

[Kết quả](../../reports/development/20261207_weather_reference_comparison01/RESULTS.md),
[phương pháp](../../reports/development/20261207_weather_reference_comparison01/METHODS.md),
[preview có số/nguồn](../../reports/development/20261207_weather_reference_comparison01/QUICK_PREVIEW.md).
Entry này supersede “chưa có phép tính Weather” cho subtask native-point packet;
không supersede NO-GO generation/serving hoặc ngầm đóng hết G6.2/G6.3.

Thất bại user nhìn thấy: Weather và điều kiện cây chưa được liên kết bằng con
số có nghĩa trong lời đáp. Vòng trước mới nối source-age, chưa có phép tính.
Kiểm raw HTTP đã lưu thấy corrected_value và RH derived đủ độ chính xác; không
cần tải dữ liệu/gọi model lại, cũng không trích số từ text đã làm tròn. Thêm một
module `weather_reference.py` theo trách nhiệm chung: lọc candidate có nghĩa đã
review, adapter/QC/forecast binding, đối chiếu scope/age/unit/kỳ/độ cao, Decimal
arithmetic và verify lại packet từ original bound inputs. Không nối graph DB
hoặc viết if/else riêng cho từng câu hỏi. Source profiles/corpus giữ nguyên.

Case cụ thể: `CONF-01-cai_xanh` qua đêm, mốc 01:00 04/12 là 17 DAS, không dùng
16 DAS tại đầu khoảng 22:00 03/12. Forecast gốc K đổi °C rồi trừ cận nguồn 22°C:
hiển thị 22,57°C và +0,57°C so khoảng 18–22°C. `CONF-01-xa_lach` RH 91,18% so
cận 75% của khoảng 65–75% = +16,18 điểm phần trăm. Đây là reference chung của
nguồn, chưa là chuẩn tuổi/ruộng hoặc stress. Các số delta không gán thành lượng
tưới/phân/thuốc. Trên synthetic fixture 36−24=12 chỉ kiểm số học, không gán cho cây.

Kết quả trên đúng 24 context/hai clock cũ: giữ 24/24 input/source/Weather và
668/668 profiles; 8 case có 23 packet (14 nhiệt/9 RH, 11 cặp khác nhau), 5 control
source-only không thêm Weather, 11 case công việc không có reference AIR số phù
hợp. Cả 23 DESCRIPTIVE, 0 QUANTITATIVE_COMPATIBLE thực tế. Kiểm công thức Decimal
và tuổi theo ngày riêng khớp 23/23; do Codex tác giả làm, không độc lập nông học.
Không đếm 23 packet thành 23 câu/quan trắc/gold; không gọi capability trước đó
chưa có là baseline forecast error =0.

Coverage theo task cũ (case có phép so/tổng case): WATER 4/8, RAIN 1/3,
FERTILIZATION 0/3, SPRAY 3/6, PEST 2/3, CARE 1/2, HARVEST 1/2, LIGHT 0/1.
Task trùng giữa câu, không cộng thành cỡ mẫu. Có kiểm source/Weather input các
ca tưới/tiêu, phân, phun thuốc/phân lá/phun nước, gieo/cấy, thu và nóng/che;
chưa chấm hữu ích advice nhóm nào. Ngò và cải cúc còn gap reference numeric;
năm component của vòng trước còn compartment chưa rõ nên không tự nâng thành
AIR. Không vì thiếu phép so mà bỏ Weather mưa/gió hoặc kiến thức chăm sóc có nguồn.

Khó vì cùng °C/% chưa chắc cùng đại lượng hoặc kỳ đo; source-general không
được giả thành riêng tuổi, mốc 6h không mô tả liên tục, QC/duplicate và age qua
ngày ảnh hưởng kết quả. V1 chỉ nhận native INSTANT; nhãn DAILY giống nhau cũng
không tạo daily mean đã kiểm. Known mismatch chặn, unknown metadata chỉ mô tả.
Sửa delta rồi tự reseal hash không qua recomputation. 191 tests cuối đạt (39 mới,
152 liên quan), không fail/skip; warning SQLAlchemy cũ. Không dùng test counts,
0 arithmetic failures hoặc quote identity làm accuracy nông học/forecast skill.

Run01 trước thêm height/daily guard/nhãn preview; run02 là cuối, giữ bất biến.
Không có external calls, retrieval mới, DB queries hoặc serving change. Chưa
cấp packet mới cho generator/validator; quality/agronomic accuracy/forecast skill
giữ null. GO subtask development; PARTIAL nguồn theo tuổi/measurement coverage;
NO-GO advice/activation. Tiếp G6.4 nối đúng hướng dẫn và điều kiện công việc,
xét mưa/gió/bức xạ/aftercare; G6.5 validator + actual paired answers và user
preview. Gap stage/source của G6.2 vẫn phải ghi, không tự suy để vượt gate.

## G6.1/G6.2 07/12 — số nguồn có span và source-age binding; chưa nối Weather

[Kết quả/phạm vi](../../reports/development/20261207_growth_source_binding01/RESULTS.md),
[phương pháp](../../reports/development/20261207_growth_source_binding01/METHODS.md),
[preview dữ kiện](../../reports/development/20261207_growth_source_binding01/SOURCE_PREVIEW.md).
Hoàn thành subtask chuẩn hóa numeric components và kiểm khoảng tuổi tại ngày hỏi;
không đóng toàn G6.1/G6.2 hoặc đổi stage sang generation sau context handoff.

Lỗi người dùng cần tránh: trả câu rời, không biết cây ở mốc nào; đồng thời dữ
liệu số còn nằm trong text/day–night nên không nối được với Weather. Snapshot
cũ có range chung, nhiệt nảy mầm và số đặt thí nghiệm xen nhau. Không thể coi
mọi số tìm thấy là optimum riêng cho cây 13/15 ngày. `growth_reference.py` thêm
reviewed components và scope binder; evaluator hiện có đo trên cùng 24 context,
hai clock và corpus/view/nguồn cũ. Không thay chat/retrieval/prompt/provider.

Đã kiểm raw PDF trang 242/259 và HTML PROTA, checksum đúng; bốn statement khớp
NFC/whitespace. Lo ngại trang xà lách nhầm sang rau ngót bị bác bỏ khi xem toàn
trang: hai chương nối trên cùng trang 259. Ghi rõ đây là giả thuyết sai, không
đổi locator hay xóa nguồn. RH không khí và phần trăm ẩm đồng ruộng tách riêng.
Năm component mới: xà lách ngày 15–25°C/đêm 10–15°C, Hưng Yên 8–25°C và 13–16°C;
cải cúc 15–20°C. Đây là số nguồn chung, không bổ sung đại lượng/thống kê/tuổi chưa
có hoặc xác nhận chuyển vùng; không cộng vào ba AIR numeric candidates cũ như
năm ngưỡng vận hành mới. Review là Codex tác giả, không expert gold.

Kết quả: 668 profile và 24 context giống vòng trước; thêm 3.109 quan hệ inventory
profile–case, không phải câu hỏi, retrieval hoặc các nhãn đúng nông học. Một case
`harvest_work/parsed_request` có 31 DAS khớp 30–40 DAS, hai profile cùng một
evidence. Còn 2.154 quan hệ crop-general, 567 stage chưa xác nhận, 101 trước
khoảng, 272 khác/chưa rõ mốc, 7 cần origin ngày gieo ứng viên và 6 sau khoảng.
Các nhãn ngoài khoảng/mốc không có nghĩa phải bỏ nguồn hoặc từ chối mọi tư vấn.
Role thu hoạch và các sửa v4 vòng trước không được đếm là cải thiện mới.

Khó vì tuổi ngày làm khác tuổi lúc nhập, stage không luôn có DAS, một trang
có nhiều cây, °C bị OCR thành 0C và nhiều khoảng cùng câu có mục đích khác nhau.
Guard mới từng chặn nhầm range `15°C-20°C` như dấu âm bị bỏ; đã sửa và giữ receipt
validation_failure + test hồi quy. Một test cũ chỉ sai kỳ vọng error-message sau
guard mới; giữ XML, không nới kiểm nguồn. Final 152 kiểm thử đạt; không cộng các
lượt chạy, không dùng tests/khớp quote chứng minh advice đúng. No new answers,
forecast comparisons hoặc độc lập nông học; các metric chất lượng giữ null.

Đã audit scope/tuổi của ca tưới/tiêu, phân, phun thuốc/phân lá/phun nước, gieo/cấy,
thu và nóng/che; không chấm advice các họ việc đó trong vòng này. Source profiles
không được đổ toàn bộ vào prompt, system/cultivar không tự match mơ hồ. Không
yêu cầu nhập/đo đất. 0 provider/DB/Weather/E5/BGE calls, không đổi source/index.

GO hai subtask development, PARTIAL coverage và nguồn tương thích, NO-GO serving.
Tiếp G6.2 kiểm quan hệ tuổi–stage–điều kiện từ nguồn tương thích, giữ chung là
chung khi chưa có nguồn riêng. Ca `heat_work/parsed_request` ngò vẫn chưa có
reference nhiệt số theo tuổi. Sau đó G6.3 phép so đúng đại lượng/kỳ, G6.4 nối
hướng dẫn theo mọi công việc và G6.5 actual answer preview/paired review. Không
tự lấy nhiệt nảy mầm hoặc loài khác lấp gap, không mở lại Top-K/training để né.

## G6.1 07/12 — compiler nguồn và vai trò tuổi thu hoạch đã đo; coverage PARTIAL

[Báo cáo](../../reports/development/20261206_growth_reference_profiles01/RESULTS.md),
[phương pháp](../../reports/development/20261206_growth_reference_profiles01/METHODS.md).
Entry này supersede trạng thái “chưa triển khai” của phần kiểm kê/compiler ở các
entry kế hoạch dưới; comparator và generation mới vẫn chưa triển khai/nghiệm thu.

Lỗi nhìn thấy: vòng v3 bỏ mốc 30–40 ngày trong `harvest_work/parsed_request`
K3/K4 vì dữ kiện tuổi bị xem là background; `spray_near_harvest/parsed_request`
cần dùng mốc thu như dependency, không như chỉ dẫn phun. User đồng thời yêu cầu
so nhiệt/RH theo tuổi và hiện độ lệch; cần biết số nào thực sự là tham chiếu.

Đã đọc snapshot 1.717 growth + 299 care rows, tạo 668 profile bảo toàn đầy đủ
source_record. Trong 104 hàng nhiệt/RH có 38 hướng dẫn, 30 thí nghiệm, 20 quan
sát môi trường, 16 quan sát nguồn khác. Source age, stage label, crop-general,
đơn vị, cách thống kê và mục đích số được giữ riêng. Ban đầu gặp JSON `null`
ở trigger metadata (145/299 care); sửa parser, giữ receipt lỗi, không sửa nguồn.

Bốn review do Codex tác giả đọc đoạn nguồn, quote/hash ràng buộc, không phải nhãn
chuyên gia: cải xanh 18–22°C và rau muống 20–30°C là khoảng phù hợp chung;
xà lách 70–80°F nói phản ứng có điều kiện, không phải optimum; RH xà lách 65–75%
khác ẩm đồng ruộng 70–80%. Candidate cuối vẫn ba (một vào/một ra), tất cả chung
cho cây, chưa có khoảng tuổi và thiếu statistic/temporal basis đầy đủ. Không
gọi đây là chất lượng tăng hoặc bằng chứng không có dữ liệu ngoài thế giới.
Số còn trong text/day–night/nhãn mơ hồ phải kiểm tiếp trước khi thu thêm nguồn.

Thay đổi: `growth_reference.py` compiler và work roles dùng chung với
`reference_rag.py`, version contract v4 tránh dùng cache v3 như lời đáp mới;
evaluator `growth-reference-audit` đo trên đúng 24 context cũ/hai clock cũ.
24/24 giữ nguồn, Weather, cửa sổ, tuổi và stage. Năm annotation ở hai case đổi:
K3/K4 trực tiếp HARVEST; K1/K5/K7 ca gần thu là HARVEST/dependency PEST/SPRAY.
22 case giữ evidence roles, không nói mọi context byte-identical vì version đổi.
Scope inventory gồm mọi họ việc; chỉ hai case có sửa role, chưa chấm tư vấn
theo từng họ việc. Không gọi provider/DB/E5/BGE/Weather, không thay serving.

Khó vì cùng số % có thể nói ẩm đất hoặc RH, nhiệt có thể là mức thí nghiệm,
tham chiếu chung, quan sát hoặc phản ứng; tuổi thu hoạch không phải biological
stage hay phép phun. Bảo toàn ID/quote chưa đủ chứng minh advice đúng. 394 kiểm
thử đạt là kiểm phần mềm. Chưa có forecast comparison hoặc chất lượng lời đáp
v4; hai metric đó giữ null, không thay nhận xét v3 bằng dự đoán cải thiện.

Quyết định: GO compiler/role subtask, PARTIAL coverage G6.1; NO-GO toàn G6 hoặc
generation/activation. Tiếp chuẩn hóa nguồn hiện có, nối tuổi/giai đoạn G6.2;
chỉ khi nguồn/đại lượng phù hợp mới tính delta G6.3 và kiểm xuất hiện trong main
answer G6.5. Không đòi số đo đất, không thu hẹp vào phân, không đổi cohort hoặc
gọi provider trong vòng này. Cần preview trả lời trước activation như user yêu cầu.

## G6 06/12 — phải hiện độ lệch nhiệt/RH trong lời đáp, chưa triển khai

User yêu cầu người dùng nhìn thấy sức mạnh của phép đối chiếu bằng số cụ thể.
Đã thêm mục3.1 vào [kế hoạch](AGRO_WEATHER_DECISION_PLAN.md): nguồn/mốc hoặc khoảng,
dự báo có ngày/giờ, chênh lệch°C hoặc điểm phần trămRH, ý nghĩa và hướng dẫn đúng
việc. Ví dụ36−24=12,36−26=10,70−55=15là số học giả định cho đặc tả, không gán cho
cây thật/forecast hiện tại. Với khoảng thì dùng đúng cận, không tự lấy trung bình.

Kiểm trực tiếp code: validate_generation chỉ nhận số có trong evidence được dẫn;
chênh lệch mới cần packet kết quả tính do server kiểm từ toán hạng/nguồn/forecast,
không nới whitelist cho mọi số. Dependency này thuộcG6.3, còn việc hiện trong
main và giải thích đúng thuộcG6.5. Không chỉ thêm câu vào prompt rồi tuyên bố xong.
Không đổi độ lệchRH thành thiếu nước đất, không tự suy liều/năng suất; vẫn không
yêu cầu người trồng nhập/đo đất. Đây là cập nhật đặc tả, chưa sửa code/gọi provider,
chưa có kết quả đánh giá mới; serving và NO-GO trước giữ nguyên.

## G6 06/12 — bỏ yêu cầu nhập/đo đất khỏi phạm vi thiết kế hiện tại

User chỉ rõ không muốn yêu cầu nông dân nhập điều kiện đất vì không thể đo được.
Đã sửa trực tiếp luồng, bảng dữ liệu, nhánh gieo/cấy nhiều ngày và các gateG6.1–G6.5
trong [kế hoạch](AGRO_WEATHER_DECISION_PLAN.md): dùng cây/tuổi/ngày gieo, ngày làm,
địa điểm, Weather và nguồn. Không hỏi ẩm đất/loại đất/độ sâu rễ/khả năng thoát nước,
không chặn lời đáp vì thiếu các trường đó. Bỏ cân bằng nước đất/cảm biến đất khỏi
dependency của đợt phát triển này. Supersede các yêu cầu đất ở entry kế hoạch trước;
giữ lịch sử và điều kiện gốc của nguồn, không xóa dữ liệu hoặc nhãn đã đo.

Giữ tư vấn hữu ích về thời tiết và lịch làm, so cả các ngày sau gieo, đề xuất
chuẩn bị/thoát nước/che có nguồn mà không bắt nhập chỉ số đất. Không suy chắc chắn
đất khô/ướt hoặc lượng tưới chính xác từ mưa/RH. Đây là điều chỉnh thiết kế theo
yêu cầu user; chưa sửa API/UI/source logic, chưa chạy đánh giá mới hoặc đổi serving.
Next vẫnG6.1 kiểm nguồn cho điều kiện nhiệt/RH/hướng dẫn nước; khi triển khai,
gate phải kiểm lời đáp không đòi đo đất hoặc từ chối chỉ vì thiếu đất trên cohort cũ.

## G6 06/12 — bổ sung đối chiếu chuỗi mưa/ẩm với gieo/cấy, PROPOSED

User yêu cầu tương tự so nhiệt: mưa trong nhiều ngày phải được đối chiếu với điều
kiện ẩm/nước phù hợp để cân nhắc dời gieo/cấy. Đã bổ sung mục4.1 trong
[kế hoạch](AGRO_WEATHER_DECISION_PLAN.md): chuỗi mưa/RH, trạng thái đất và thoát
nước, điều kiện nguồn, thời kỳ sau gieo, so các ngày ứng viên. Dời ngày gieo của
lứa mới phải đổi mốc0DAS và cửa sổ sau gieo; không áp tuổi của lứa đang trồng.

Không mặc định mưa→RHcao→đấtquáẩm hoặc tạnh→đấtráo. Chuỗi mưa gợi một yếu tố nguy
cơ, còn so chuẩn ẩm cần cùng đại lượng/phạm vi. Không gọi lượng mưa dương nhỏ hay
mưa trong nhiều kỳ là mưa lớn/liên tục. Phương án có điều kiện vẫn phải trả được
thông tin hữu ích và lý do, không thu gọn thành “chưa đủ căn cứ”.

Chưa sửa code, chưa đánh giá mới hoặc thay serving. Gate tiếp vẫn G6.1 audit nguồn;
G6.3–G6.5 phải kiểm thêm cửa sổ sau gieo, nước tồn trong đất, khác biệt thoát nước,
coverage và so ngày dời. Tái dùng cohort cũ cho regression, công khai phần chuỗi
nhiều ngày chưa có nhãn; không coi các ví dụ tổng hợp là nhãn nông học độc lập.

## G6 06/12 — kế hoạch đối chiếu mốc sinh trưởng với Weather đã làm rõ, PROPOSED

[Kế hoạch chi tiết mới nhất](AGRO_WEATHER_DECISION_PLAN.md).
User yêu cầu dùng điều kiện nhiệt/ẩm/nước có nguồn của khoảng tuổi làm tham chiếu,
ví dụ giả định0–15ngày/24°Cso với dự báo36°C; không phải chỉ nhắc có Weather/RAG.
Đã mô tả hồ sơ tham chiếu, quan hệ giữa nguồn tuổi→điều kiện→hướng dẫn, phép so,
cách chọn công việc,5subtaskG6.1–G6.5vàgate/đầu ra/lỗi cần bắt ở từng bước.
Đây là kế hoạch; chưa bật capability hoặc tạo kết quả đo mới.

36−24=12là ví dụ số học giả định của user, không phải ngưỡng thật của5cây; không
đổi trung bình quan sát/điều kiện thí nghiệm thành optimum, optimum thành ngưỡng
gây hại, hoặcRHkhông khí thànhẩm đất. Nguồn ghi trực tiếp khoảng tuổi cho phép so
theo khoảng đó mà không tự chế tên giai đoạn. Có thể ghép nhiều nguồn tương thích.
Tách so định lượng hợp lệ, tham chiếu mô tả và trường không so được, vẫn giữ phần
tư vấn có ích; không lấy một thiếu sót để từ chối mọi thông tin.

Cơ sở chọn nhánh nước: FAO xác định ảnh hưởng của khí hậu/cây/giai đoạn, ETc theo
Kc×ET0 và mưa hữu hiệu/cân bằng nước; sourceURLvàphạmvi trong plan. Không nhập hệ
số chưa có hoặc áp dụng công thức tháng cho từng giờ. Kế hoạch bắt đầu bằng audit
nguồn hiện có, rồi tính tuổi/chọn nguồn, so Weather, nối hướng dẫn, đo lời đáp;
không ưu tiên thêmgraphDB/K/model chỉ vì đề xuất của user. Scope vẫn mọi công việc.
NO-GO generation/serving vòng trước giữ, không thay bằng tuyên bố “đã suy luận tốt”.

## G6 06/12 — làm rõ mạch tuổi/giai đoạn → nhiệt độ → công việc, chưa hoàn tất

User nhấn mạnh đầu ra phải đối chiếu Weather với điều kiện sinh trưởng theo giai
đoạn để giải thích phương án chăm sóc, không chỉ trả các mảnh thông tin rời nhau.
Subsystem cần nối: crop/stage context → evidence selection → weather comparison →
candidate planning → answer generation. Giữ phạm vi tưới/tiêu, phân, phun, gieo/cấy,
thu hoạch và lịch công việc; không thu hẹp thành một nhánh nắng nóng hoặc bón phân.

**Kiểm trực tiếp, không phải phép đo chất lượng mới:** `work_dossier.py` có tính
tuổi tại cửa sổ ứng viên, resolve_lifecycle và tóm tắt Weather, nhưng capability
`agronomic_weather_threshold_comparison=False`, `best_window_selection=False`.
Full context đã đóng băng của `heat_work/parsed_request` trong
`reports/development/20261206_work_answer_contract01/context_v3/` ghi
`STAGE_UNCONFIRMED` và `TEMPERATURE:MISSING_NUMERIC_REFERENCE` cho ngò13DAS.
Dự báo2t vẫn có trong context. Vì vậy chưa được nói đã so nhiệt độ dự báo với
ngưỡng đúng giai đoạn hoặc tính ra mức vượt bao nhiêu. Kết quả NO-GO vòng trước giữ.

**Yêu cầu dữ liệu/liên kết:** nguồnA có thể ánh xạ tuổi/mốc thành giai đoạn;
nguồnB nêu điều kiện nhiệt phù hợp của giai đoạn; nguồnC hướng dẫn chăm sóc khi
điều kiện bất lợi. Không bắt một tài liệu có hết. Mỗi liên kết phải kiểm cây,
giống/hệ trồng, mốcDAS/DAT/DAC và phạm vi giai đoạn; số liệu giữ đại lượng, đơn vị,
thống kê và thời gian tiếp xúc. Khoảng chung của cây chỉ được trình bày là khoảng
chung, không gắn nhãn riêng cho giai đoạn. Nhiệt độ không khí dự báo được đối chiếu
với điều kiện nhiệt phù hợp trong nguồn, không gọi là thân nhiệt cây đo được.

**Next cùngG6:** sửa liên kết dữ kiện tuổi/mốc/điều kiện đã có, xác định nguồn nào
so được với đại lượng Weather nào và giữ trạng thái chưa so được có lý do. Khi
đủ căn cứ mới tính chênh lệch/so cửa sổ và nối hướng dẫn chăm sóc đúng nguồn; nhiệt
cao tự nó không xác định lượng nước tưới. Nếu đề xuất ngày khác, tính lại tuổi và
kiểm lại nguồn ở ngày đó. Gate: trace kiểm được của từng liên kết/phép so, replay
cùng case/clock/nguồn, không mất phương án hữu ích; chưa bật chat trước user preview.
Đây là xác nhận yêu cầu và audit capability, chưa sửa code/gọi model hoặc nghiệm thu
chuỗi suy luận. Không đổi Weather model hay kết quả retrieval/generation đã seal.

## G6 06/12 — đo xong contract v3, NO-GO generation/serving (work_answer_results01)

[Report/gate](../../reports/development/20261206_work_answer_results01/RESULTS.md),
[24 cặp](../../reports/development/20261206_work_answer_results01/PREVIEW.md).
Subsystem: augmentation theo từng công việc và generation; không đổi retrieval,
Weather, index, source cohort. User xác nhận rõ “Tôi cho phép gửi đúng gói này tới
Google Gemini, tối đa 38 payload như mô tả.” Supersede trạng thái chờ external-send
của entry trước; giữ nguyên lần auto-review bác câu xác nhận ngắn và run chuẩn bị.

Đã đo API cuối budget0: core14×2 và secondary10×2,48HTTP200,0provider mới;
18context và cache binding khớp chính xác provider_review_v3. Kiểm cặp với baseline:
24/24 input/cửa sổ/Weather/giai đoạn/evidence IDs và mọi trường nguồn cũ giữ.
Đã chạy thêm48API/24case,35payload(18first/17repair),35physicalrequest,đều3.1FlashLite,
retry0; không đổi key/billing hoặc serving. Core11accepted-after-repair,2reject,1clarify;
secondary5đêmaccepted(1first/4repair),5sourcecache. Source/DB giữ,269file chuẩn bị giữ seal.
Codex tác giả rà core14:0better/6mixed/4worse/4unchanged;5đêm:2better/1mixed/2unchanged;
5source-note cải thiện renderer thôi. Không expert gold/accuracy, không cộng controls
vào điểm model mới. Đã in cả fallback thật và link nguồn, không chọn draft đẹp thay.

**Verified failure/data:** harvest_work K3/K4 `variable=harvest_age` chứa30–40ngày
nhưng contract xếp background, bản sau mất đối chiếu31–32DAS. CONF-01-cai_xanh vẫn
đưa70–85% thiếu mẫu số/cách đo thành chỉ dẫn duy trì, trong khi cải cúc bỏ được.
spray_near_harvest vẫn citation[5]thu trong đoạn phun và nói forecast đến hết08/12
thay vì biên01:00. Hai ca phun lá/nước K=0 vẫn có hướng dẫn chỉ dẫn Weather: verified
context gap, chưa chứng minh corpus thiếu. actual5-1/heat_work fallback mất tư vấn;
regex bắt 'đảm bảo đất không bị ngập úng/úng nước', nghi vấn false-positive điều kiện
so với lời hứa, chưa sửa. actual5-2/transplant gọi tuổi ngày mai là hiện tại.

**Vì sao khó/rationale:** role của dữ kiện phụ thuộc việc và mốc thời gian, không
chỉ practice_type; đủ source/metadata không bảo đảm model tuân thủ hay entailment.
17draft phải repair,11do suy phân bố mưa6h; không tăng K/chỉnh độ dài để che lỗi.
Giữ NO-GO v3 vì hồi quy quan trọng, baseline/Weather/retrieval cũ nguyên; đây là kết
luận đo, không phải tiến bộ chất lượng hay đổi phục vụ. Bức xạ/gió giật/aftercare và
tương tác nhiều việc chưa có đánh giá đầy đủ; scope toàn hệ thống không rút còn phân.

**Next cùng G6:** (1) map dữ kiện tuổi/mốc thành vai trò đúng việc, bảo toàn nguồn;
(2) kiểm điều kiện/guarantee trên draft đã lưu, giữ chặn lỗi mưa/PHI; (3) audit vì sao
phunK=0 trước quyết định thu nguồn. Ba việc này chưa cần provider. Sau đó mới đo
ứng viên mới cùng cohort, user xem trước activation; chưa sang G7/toàn G6 chưa qua.

## G6 06/12 — điều kiện sử dụng bằng chứng; generation chờ duyệt (work_answer_contract01)

[Report](../../reports/development/20261206_work_answer_contract01/RESULTS.md),
[scope-note before/after](../../reports/development/20261206_work_answer_contract01/SOURCE_ONLY_PREVIEW.md),
[gói final cần duyệt](../../reports/development/20261206_work_answer_contract01/APPROVAL_REQUEST.md).
Hoàn tất code/kiểm offline, chưa hoàn tất đo câu trả lời model mới hoặc qua toàn G6.

**Lỗi verified:** metadata nguồn của CONF-01-cai_xanh/cai_cuc có unit phần trăm
unspecified nhưng build_context bỏ variable/reported_value_json, khiến generator
không thấy giới hạn đo lường. Câu nguồn CONF-15-* nhận scope note mưa/úng dù không
hỏi forecast. Danh sách nguồn ưu tiên chung không biểu diễn được HARVEST hướng dẫn
thu nhưng chỉ là dependency cho SPRAY. Chỉ dùng TASKS lại bỏ LIGHT trong câu tưới
hay che nắng do khác tên vocabulary. Không quy các lỗi này cho độ dài hoặc cần K mới.

**Sửa/rationale:** bổ sung trường nguồn đã có, measurement_use và answer_use;
contract v3 có task_evidence riêng cho từng việc/dependency, giữ aftercare. Không
xóa nguồn hoặc chế ngưỡng. Dùng topic LIGHT hiện có cho che nắng; giữ mọi lựa chọn
đang hỏi. work_focus nhận rãnh/mương thật không buộc phải có chữ mưa, tránh nhận
rau muống thành drainage. Policy riêng hướng model giải thích thay giờ và không
biến đơn vị thiếu cơ sở thành yêu cầu duy trì. Cache kiểm cả policy head. Renderer
chỉ thêm coverage note cho yêu cầu Weather; không xóa dữ liệu/giới hạn nguồn.

**Đã đo:** core14 câu độc nhất, clock06/12, baseline28API/currentcode/0calls;
secondary10 (5 đêm +5 nguồn), clock02/12, baseline reuse time_crop_routing_fix01.
Hai run chuẩn bị budget0: 48HTTP200,0provider mới; 13+5NO_PROVIDER_BUDGET là chưa
attempt do chủ động0budget, không phải model trượt. 1 phun chưa rõ vật liệu hỏi rõ;
5 nguồn dùng cache. Cùng24source/evidence sets và trường cũ giữ24/24. Ghi chú mưa/úng
server ở5source-only bỏ5/5, phần main model còn lại byte-identical; chưa loại mọi
Weather nói ngoài trọng tâm trong draft cũ. 511tests cuối đạt, không fail/skip;
không gọi đó là accuracy. DB mỗi run trước/sau730/1768/884, rollback; serving giữ.

Audit metadata trước khi gửi phát hiện hai vấn đề: harvest vẫn trôi vào primary
chung, và WATER/LIGHT chưa đủ. Đã sửa per-task và LIGHT, unit tests riêng. Final
context_v3 tái chiếu bằng cùng hàm augmentation trên full evidence đã lưu; có hash
và recipe, không re-retrieve. API0 chuẩn bị v1 giữ nguyên, source đúng hash3021c776
được tái tạo và kiểm hash để lưu; không giả rằng generation/API cuối v3 đã chạy.

**Chưa đo/cần duyệt:** positive-budget command core28 + secondary10 bị automatic
approval review từ chối vì chưa có ủy quyền cụ thể xuất câu hỏi/ngữ cảnh tới Gemini.
Không đổi lệnh để lách hoặc gửi qua dịch vụ khác. Đã hoàn tất phần offline và gói
18 application templates cuối ở provider_review_v3; v1/v2 giữ lịch sử, không gửi.
Model chính3.1FlashLite/dự phòng3.5FlashLite, retry0; cap38logicalpayload gồmrepair,
trần bảo thủ76modelrequests nếu fallback. Không đổi key/billing. Cần user chấp thuận
**gửi đúng gói tới Gemini**, không phải duyệt bật chat; ghi rõ nguồn block là auto-review.
Sau user chấp thuận gói này, không hỏi lại cùng quyền trong turn sau.

**Vì sao khó/giới hạn:** cùng bằng chứng có thể là hướng dẫn cho việc này nhưng
ràng buộc của việc khác; nguồn mô tả ẩm không cho cách đo ngoài ruộng. Đủ source ID
không bảo đảm model dùng đúng vai trò. Metadata contract là giả thuyết cải thiện có
cơ sở, phải đo lời đáp; chất lượng mới NOT_AVAILABLE, không lấy parser/test/source
preservation hoặc draft cache cũ để tuyên bố tốt hơn. Vòng source-note chấm đúng
phần trình bày thôi. Scope core có tưới/tiêu, phân, nhiều loại phun, gieo/cấy, thu,
nóng/multiwork; không chuyển thành đánh giá chỉ bón phân. Weather forecast skill và
index không đổi, không huấn luyện/re-embed hoặc xóa kết quả cũ.

**Adoption/next:** GO code/offline/renderer scope-note; NO-GO new-generation claim
và serving. Khi được duyệt external-send, chạy đúng24case, giữ clock/nguồn, review
cặp về ích lợi/trọng tâm/điều kiện/Weather, ghi cả hồi quy rồi in trước activation.
Nếu không duyệt, tiếp offline nhưng không báo hoàn tất chấm generation mới.


## G6 06/12 — sửa parser, thực thể cây và typed time validation (time_crop_routing_fix01)

[Report](../../reports/development/20261206_time_crop_routing_fix01/RESULTS.md),
[30 cặp API](../../reports/development/20261206_time_crop_routing_fix01/PREVIEW.md).
Hoàn tất ba subtask chuẩn hóa/định tuyến/validation; chưa qua toàn G6 hoặc bật chat.
Supersede trạng thái hai bug đang chờ sửa ở release_measurement01; không sửa số cũ.

**Verified:** `CONF-01-*` có “giờ” và ngày xen giữa hai clock; regex cũ bỏ đơn vị này,
nhận ngày nhưng không nhận giờ nên 00–24h. Đã đọc clock rời và ngày mỗi đầu, giữ
thời gian viết trong câu ưu tiên dashboard. `CONF-03/05/06/07-rau_muong` khớp keyword
muong với tên cây; chỉ che đúng cụm thực thể, giữ mương/rãnh thật trong cùng câu.
Sau parser sửa, checker số vẫn bác “22 giờ” vì số không nằm trong quote Weather.
Sửa typed clock/ngày trùng biên do server sở hữu, không whitelist các số chung.
22 lít/22 độ/tưới 22 giờ/sai phút/sai ngày vẫn bị reject; native-rain guards giữ.

**Đo:** 100 câu/clock/nguồn cũ, protocol 5 time + 20 route labels chốt trước sửa.
Time 0/5→5/5; route 16/20→20/20. 95 time giữ nguyên. Helper Weather đổi thêm ở
CONF-15-rau_muong, nhưng API có gate forecast/dashboard nên không đổi tuyến; đã
kiểm 5 câu nguồn, main và primary đều giữ. Full predicate chỉ đổi đúng 4 route.
API: 25 ca × hai nhánh sau parser, 10 ca × hai sau validator = 70 request/30 câu
độc nhất. 10 payload mới cho bối cảnh giờ mới, revalidation 0; 5 ca đêm từ 0 được
nhận→2 sau parser→5 sau validator/cache revalidation. Raw hai run giữ riêng, không
chọn lại lời đẹp nhất hoặc đổi manifest. DB 729/1766/883 trước/sau rollback; serving
không đổi. Không train/re-embed/đổi index/model/key/billing, không chạy lại Weather.

**Validation regression:** cùng 147 draft cũ, pass55→60, pass→fail0; 10 draft bối cảnh
mới pass2→6, pass→fail0. Đây là draft, có first/repair cùng câu, không phải số câu
đúng. Lưu raw output/context/hash/prompt provenance và recipe offline; không cần
provider để kiểm lại. Draft mưa rải rác/guarantee vẫn bị chặn; không bỏ checker chỉ
để nâng điểm. Kết quả API mới 5 được nhận không xóa lỗi ngữ nghĩa hoặc đổi bảng
55/29/16 cũ thành điểm mới toàn bộ 100.

**Vì sao khó:** phải giữ riêng cửa sổ hỏi, khoảng tích lũy Weather và điều kiện của
nguồn. Một số “unsupported number” là clock hợp lệ, số khác lại là lượng mưa ghép
sai khoảng; mở whitelist chung sẽ che lỗi thật. Sửa lexical muong cũng tác động
helper ở câu không hỏi Weather nên phải kiểm gate đầy đủ, không chỉ test keyword.

**Answer-level review:** Codex tác giả đọc 5 main tưới, quote/hash trong answer_review.
Metadata và khoảng mưa đúng; cải xanh/cải cúc còn phần trăm độ ẩm thiếu cách hiểu,
ngò/xà lách thiếu khung22–02 trong main, rau muống đổi sáng/chiều chưa giải thích.
5 control nguồn giữ nhưng vẫn có ghi chú mưa/úng lệch trọng tâm. Không expert gold.
Vòng này end-to-end tưới/Weather/hỏi nguồn; parser/routing có phun, phân, gieo/thu
nhưng chưa chấm nông học mới cho các nhóm đó. Giữ đủ scope toàn sản phẩm.

468 kiểm thử cuối đạt; không cộng các lần chạy lặp. Giữ XML lệnh test sai đường dẫn ban đầu.

**Adoption:** GO ba subtask đã kiểm; NO-GO serving. Tiếp G6 selection/answer assembly
đúng bằng chứng–công việc–thời gian, có tưới/tiêu, phân/tưới phân, phun, gieo/cấy,
thu/nóng/lịch đa việc; không chỉ sửa nhãn/độ dài hoặc trở về toàn “chưa đủ căn cứ”.
So đúng cohort đã lộ, ghi hồi quy và in để user xem trước activation.


## G6 06/12 — đã đo đủ bộ gốc, chưa đạt điều kiện bật (release_measurement01)

Supersede trạng thái “đang đo” của vòng này, không thay các kết quả lịch sử.
User yêu cầu đúng bộ 300/60/50/100 thay vì lấy 14 ca làm nghiệm thu. [Kết quả](../../reports/development/20261206_release_measurement01/RESULTS.md),
[100 cặp API](../../reports/development/20261206_release_measurement01/answers_report02/QUICK_PREVIEW.md),
[phương pháp](../../reports/development/20261206_release_measurement01/METHODS.md).

**Đã làm:** 300 truy xuất, 60 chất lượng, 50 knowledge × hai nhánh, 50 TCN × ba,
100 API × hai. Weather và 150 Decision mô phỏng tái dùng kết quả tương thích,
không bỏ Weather hoặc train để lấp báo cáo. 19 ca budget-blocked được tiếp đúng
payload chưa gửi, giữ 81 outcome đã kết thúc; tổng 238 API/147 payload Gemini mới.
Không đổi key/billing. DB trước/sau rollback 729/1766/883, serving không đổi.

**Dữ liệu và kết quả:** index 2.016 view hiện có; giữ 544 nhãn AI cũ, Codex tác giả
chấm 34 cặp mới có quote/hash/lý do. Pool 578: P n59, Recall/Hit/MRR n43, nDCG n56;
không so với mẫu số cũ 38/54. Canonical → primary: P .1667→.2458, Recall .4435→.6270,
nDCG .5688→.6723; Hit .8837→.8140 và MRR .6713→.6674 giảm. BGE cùng sáu ứng viên:
MRR .6333→.6674, nDCG .6544→.6723; 20/27/9 tốt/giữ/kém theo nDCG, Recall6 giữ.
Generation context có guardrail ngoài primary: trung bình 5,67 view, tối đa 9;
không gọi toàn prompt Top6 hoặc K6 tối ưu. Không expert/independent gold.

100 câu: 55 generation được nhận (21 ngay/34 sau repair), 29 bị từ chối, 16 không
gọi; tất cả HTTP200/văn bản gồm fallback. Chưa chấm toàn bộ semantic/agronomic
correctness, để null; mẫu review không phải kết quả chấm. Bộ stress 20 họ × năm
cây gồm tưới/tiêu, phân, thuốc, gieo/cấy, thu hoạch/bối cảnh nóng/lịch đa việc;
không suy từng nhóm đã qua tư vấn. Knowledge50: 45 trả lời/3 hỏi rõ/2 wrapper lỗi
mỗi nhánh; bốn API scope kiểm hai input xác nhận cần hỏi rõ, wrapper đã sửa nhưng
giữ raw/source trước sửa. Không tính trạng thái answered là đúng.

Decision50TCN cùng input/clock/SQL: 150 lượt, không lỗi cấu trúc/thực thi; 68 output
giữ, 82 chỉ đổi answer. Full–weather-only trùng 50 nhãn nhưng chỉ ba lời nguyên
văn; full–rag-only trùng cả 50 nhãn/lời. Forecast diagnostic, không suy accuracy
hoặc lợi ích Weather từ agreement. Hình màu/CSV/recipe có trong báo cáo. Weather
RMSE mưa 4.007603 còn kém B1 3.953470 mm/6h dù MAE tốt hơn; POD/CSI mưa ≥10 bằng 0.

**Lỗi verified và vì sao khó:** `CONF-01-*` hỏi 22h→2h nhưng parser chỉ bắt ngày
mai nên thành 00–24h; số 22 bị validator reject vì context sai. Không phải lỗi
cần nới guard hoặc sửa câu chữ. `CONF-03/05/06/07-rau_muong` bị keyword `muong`
nhận nhầm tên cây thành mương; routing phụ thuộc lexical entity, cần kiểm năm cây
và drainage thật. `CONF-06-rau_muong/current_canonical` trích [5] nhưng sources rỗng:
renderer strict chặn cả preview; bộ xuất sửa để giữ nguyên lỗi trong 100 cặp,
không sửa response hoặc gán nguồn. Kiểm thử bảo đảm không thay rejected bằng
kết quả chọn lại. Source ID đúng vẫn không chứng minh scope/entailment; phun/nóng
ở 14 ca trước còn lỗi. Đây là nguyên nhân cụ thể, không quy chất lượng cho độ dài.

**Quyết định:** GO lưu phép đo; NO-GO serving vì lỗi đầu ra quan sát được. Source
và cohort khóa trước sửa production; mọi artifact có hash, giữ cả test/report lỗi.
Tiếp G6: parser thời gian + entity/work routing trên đúng regressions, sau đó
source–work dependencies và dùng gió/nhiệt; chấm đầu ra và đưa user xem trước bật.
Không mở K/crawl/train hoặc chỉ chăm bón phân. 192 kiểm thử evaluator đạt, 1.054 artifact của chín subrun đã kiểm hash;
không biến pass count/URL/coverage thành điểm tư vấn.

## G6 06/12 — đo toàn tuyến API, lỗi tích hợp và hồi quy nội dung (rag_system_api01)

User yêu cầu đo chunk/model/retrieval/rerank/generation/Decision/toàn ứng dụng;
không lấy sửa wording/citation làm thành công RAG. Supersede ưu tiên chỉ sửa
phun/heat offline của citations01 bằng API replay và scorecard, giữ số đo trước.
[Kết quả/phương pháp](../../reports/development/20261206_rag_system_api01/RESULTS.md),
[14 cặp API](../../reports/development/20261206_rag_system_api01/report01/QUICK_PREVIEW.md).

**Lỗi verified:** drainage_work bị classifier pure weather do thiếu thoát/rãnh/
mương; native TCN projection chỉ ở preview, chưa vào API trước generation;
persisted trace vẫn ghi canonical khi Hybrid chạy. Đã sửa route, nối projection
theo cờ primary, ghi Hybrid trace và đủ latency. Cờ tắt giữ tuyến cũ. Cùng data/
clock có khác số citation làm cache miss: chỉ reuse khi citation khác, còn policy,
model/schema/context/ID/text/order/Weather/time/tuổi giống hệt; kiểm hash và chạy
validator lại. Không sửa attempt cũ. Counter evaluator báo ba nhưng có hai payload
thật do đếm repair lồng hai lần: đính chính riêng, giữ API04, sửa đếm outer và
remaining budget. Đây là lỗi bộ đo, không phải mô hình cải thiện.

**Đo:** production FastAPI router qua TestClient ASGI, SQL Decision/trace/conversation
trong outer transaction rollback. 56/56 HTTP200 (28 payload × hai nhánh), 14 câu/
profile/window độc nhất vì “ngày mai” thắng dashboard window. Không ép clock để
khớp 16 window offline. Candidate primary 28 lượt, 14 query profile, 25 output có
Qdrant/BGE, ba no-scope; 27 draft qua integrity/dependency, một clarify. API05 dùng
0 calls; trước đó chỉ hai payload mới cho thoát nước, draft+repair đã lưu.
577 prefix256 của 2.016 view khác 2.982 chunk cũ, không re-embed/train/crawl.
API06_trace kiểm hai ca/bốn requests: main bằng API05, trace đúng primary. DB có
729/1766/883 conversation/message/trace trước/sau không đổi. Chưa đo auth/Redis/
network/load/GUI/multiturn/forecast skill live/held-out; không gọi ASGI là deploy.

**Câu trả lời cuối:** Codex tác giả, 14 cặp development đã lộ: năm cải thiện có giới
hạn, bảy được/mất, hai hồi quy. Điểm trực tiếp 0.43→1.50/2 nhưng fidelity 1.79→1.14:
baseline abstention ít phát biểu nên ít lỗi hơn, không phải tư vấn tốt hơn. Weather
0.36→0.93, điều kiện 1.00→1.21, không cộng thành accuracy. Phun lá/nước không có
K source nhưng main vẫn khuyên thao tác; gần thu mượn điều kiện thu hoạch cho phun;
heat không dùng nhiệt, phun thiếu gió/rainfast. Vì sao khó: related source + ID
checker không chứng minh task/condition entailment; model nối kiến thức ngoài
context khi Weather đã có. Đây là lỗi đầu ra verified, không phải giả thuyết do
độ dài hoặc thiếu Top-K. 25 main có citation, 27 Weather, không citation ngoài danh
sách không chứng minh entailment, cũng không xóa các mixed cũ và hai hồi quy.

**Component:** gom 644 dòng đã có; chín chunking chỉ đo cấu trúc, thiếu span qrels.
Old 60 questions/544 AI labels có Recall n38/nDCG n54; D→E với BGE tăng Recall
.0051 nhưng giảm nDCG .0004 và MRR .0509. K10 retrieval tốt hơn K6 nhưng context
tăng, chưa chứng minh generation tốt hơn. Weather giữ MAE/RMSE/Bias/skill/sự kiện
lịch sử; mưa RMSE còn yếu hơn B1, không gọi accuracy97% là tốt. Scorecard mới có
100 RAG/450 Decision, giữ 17 source_text_present failure; 47 metric unchanged,
28 NA, năm latency regressed. Tải test/API song song chưa cô lập, không quy lỗi
chậm cho thay code nhưng vẫn ghi hồi quy. Decision full giống weather-only 150;
khác rag-only 90/150, không gọi accuracy khi quality labels=0.

**Adoption/dependency:** GO subtask API integration/measurement; NO-GO toàn G6/
serving. User xem trước khi bật, không `.env`/restart. Đã kiểm tưới/thoát, phân/
tưới phân, thuốc/lá/phun nước, gieo/cấy, thu/nóng/multiwork; bốn cây, cải xanh chưa
có trong cohort generation. Tiếp cùng G6: nguồn hỗ trợ từng mệnh đề theo công việc,
không lấy Weather làm nguồn nông học, không chuyển thu→phun; dùng gió/nhiệt thật,
so cùng 14 case/28 payload qua API. Qua chất lượng và user preview mới hội thoại/
network/activation. Không chuyển sang mở K/crawler/train hoặc chỉ bón phân.
Full suite 3.267 đạt/ba skip trước chỉnh metadata; focused cuối 220 đạt. Kiểm phần
mềm, citation và độ đúng tư vấn được giữ riêng. Xem manifests cho từng code snapshot.

## G6 06/12 — BGE, nguồn có link và sửa scope công việc (citations01)

Supersede ba regression mục tiêu còn thiếu ở integration01 cho đúng ba subtask;
serving không đổi, không tuyên bố toàn RAG tốt hơn. User không thấy nguồn vì QUICK
chỉ in main. Đã in link cạnh citation, tên và locator, Weather provenance riêng.
25/28 main có tài liệu nông nghiệp, 27 có Weather marker, 28 có provenance. Mọi số
trích đều trong source list và có URL; không đo HTTP availability hay entailment.
Trace BGE/Qdrant thực ở 25 output (đa số reuse); 3 no-scope không rerank danh sách
rỗng. Có candidate thì BGE là bước primary, không phải tùy chọn nếu đã cài module.

**Nguyên nhân và sửa:** cùng 28 ca, chỉ drainage_work đổi scope: record thường
xuyên giữ rãnh có sẵn nhưng OTHER_WEATHER_HAZARD loại vì không viết mưa/ngập.
Sửa topic gate theo DRAINAGE/câu hỏi rãnh và loại cover không được hỏi. Eligible
9→9, thêm một routine / bỏ một cover. Main đã có chuẩn bị trước mưa và xử lý khi
đã ngập riêng. actual5-2/calendar_24h bỏ hoãn cả ngày từ tổng 6h dương.
sowing_outlook giữ coverage thiếu bằng note do server sở hữu, vẫn tư vấn từ phần
đã có. harvest_work bỏ lời hứa không ngập. spray_water bỏ suy mưa rải rác nhưng
chỉ có W support, chưa nguồn agronomic nên vẫn mixed. Không thêm ngưỡng/liều mới.

**Vì sao khó:** topic relevance không chứng minh điều kiện của một biện pháp áp
cho cả việc; model có thể chuyển scope/clock. Guard còn có false positive “úng”
khớp chữ “đúng”, hoặc quét xuyên paragraph; đã sửa boundary và support role, test
cả đầu ra đúng/sai. Phục hồi first draft đã lưu khi repair hứa không úng; không
lặp provider. Evaluator phải cập nhật trạng thái revalidation, giữ nhãn cũ riêng.
Không coi checker pass hay thêm link là chứng minh lời khuyên đúng chuyên môn.

**Đo:** cùng 28 output / 14 câu development, profile/clock/Weather nguồn như cũ;
27 draft được nhận, một clarification; nguồn/điều kiện/Weather 28/28 giữ.
Codex tác giả so preview08: 4 tốt hơn, 23 main giữ ý, một mixed; không độc lập.
975 tests đạt / một skip. Các việc tưới, thoát nước, phân, phun, gieo/cấy, thu,
heat/multiwork có case nhưng không đều đã qua chất lượng. Cải xanh chưa có trong
cohort generation này; held-out, liveHTTP, hội thoại và forecast skill không đo.
Cả vòng 8 Gemini payload mới đã lưu, cuối resume 0; không đổi key/billing, token/
cost NOT_AVAILABLE. Final04 hết budget một lần dừng12, resume cache hoàn tất28.
Scorecard 100 RAG / 450 Decision giữ17 source_text_present failure; 47 metric giữ,
28 không khả dụng, 3 latency cải thiện / 2 kém hơn, chưa cô lập nguyên nhân tải.

**Adoption:** xong vòng dẫn nguồn và ba regression mục tiêu; chưa GO toàn G6 hay
serving. Các 21 mixed cũ không tự thành đúng. User xem trước, không `.env`/restart.
Tiếp G6 là source entailment của phun/heat, giữ gió/nhãn/rainfast trong lead trên
cùng cohort/cache; không quay lại TopK, crawler, train hoặc chỉ sửa bón phân.
Weather giữ nguyên. [Báo cáo](../../reports/development/20261206_primary_rag_citations01/RESULTS.md),
[bản để xem](../../reports/development/20261206_primary_rag_citations01/QUICK_PREVIEW.md),
[nhận xét từng ca](../../reports/development/20261206_primary_rag_citations01/review.jsonl).


## Vòng 06/12 — G6 primary Hybrid và Gemini; tích hợp xong, gate nội dung chưa qua

Supersede mục “G6 đang làm tích hợp” phía dưới bằng trạng thái này; không sửa lịch sử.
Người dùng phát hiện công nghệ nghiên cứu không đi qua chat mặc định. Audit đã xác
minh canonical/BM25/renderer, nên chỉ bật hybrid supplement không đủ. Đã nối primary
trên canonical scope và thêm index view riêng2.016record, không reembed2.982chunk cũ.
577prefix256cho retrieval, full source giữ; model weights reuse. Không nới study
scope để biến treatment thành khuyến cáo. Weather luôn giữ, không train/inference mới.

**Đo:**28output/14câu development cũ,16TCN cùng forecast×window +12multiwork,
clock09:00 06/12; cùng profile/source/weather từngcặp.25candidateHybrid/3no-scope,
26draft qua kiểm/1material clarification/1fallback. Nguồn/điều kiện/Weather28/28 giữ;
970tests/1skip. Codex tác giả rà3better/21mixed/3worse/1main giữ; không chuyên gia,
không accuracy, không chứng minh retrieval tốt hơn bằng retention. Cải xanh chưa có
trong generation cohort mới;4cây khác có. Phạm vi việc đã xem: tưới/thoát nước,
bón/tưới phân,phun nước/phân lá/thuốc,gieo15ngày,cấy,thu hoạch,nắng nóng,multiwork.
Các việc cócase không đồng nghĩa chúng đều đã qua chất lượng; pure-weather/liveHTTP/
hội thoại/heldout và xác nhận nguồn áp dụng Gia Lai còn chưa đo trong lượt này.

**Nguyên nhân/đã sửa:** timezone UTC bounds cạnh localWeather gây sai giờ (đổi ISO+07);
“phun” thiếu vật liệu bị hiểu thành thuốc (hỏi rõ trước0calls); profile bỏreported
harvest (giữbiological/history khôngeventID + PHI guard); model chépJSONquote thất bại
(IDs server-bound fullsource); tổng6h bị suy rải rác (guard mệnh đề+repair1lần).
V7có27pass checker cũ nhưng câu `spray_water/parsed_request` có “nếu... vì dự báo
mưa rải rác”; điều kiện công việc đã vô tình che positive claim. V8đọccache0calls,
chặn và quaymain cũ. Không gọi passcount khác checker là chất lượng tăng/giảm.

**Khó còn lại, VERIFIED lỗi đầu ra:** `drainage_work` áp điều kiện đã ngập cho cả
chuẩn bịrãnh và thêmchephủ; `sowing_outlook` bỏ giới hạncoverage15ngày;
`actual5-2/calendar_24h` hoãn cảngày từ sum6h dương. `spray_near_harvest` giữPHI nhưng
chuyển điều kiện thuhoạch sangphun; nhiềulead không dùnggió dù evidencecó. Nguyên
nhân sâu là điều kiện thuộc action/source/clock riêng, model nối thành prose có
thể dịch phạmvi. Prompt có role rõ hơn vẫn chưa sửa được hết; chưa chứng minh
thêmK/graph/model khác sẽ sửa. Đây là semantic entailment/task planning, khácID/số.

116promptattempt/result toànvòng đãlưu; preview07context sửa dùng42payload,
preview08dùng0. Không xoaykey/bậtthanh toán; token/costNOT_AVAILABLE. Auto-reviewban
đầu chặn do dữliệunộibộ, sau sanitize genericdevelopment/publicsource và bằngchứng
scope đãđượcduyệt; khôngsendtronglầnbịchặn. Sharedscorecard100RAG/450Decision có
17source_text_presentfail,không gọiLLM;47metric unchanged,4latencyregressed,
1latencyimproved,28unavailable. Đây metric cũ, không qualityHybrid; chưa côlập
nguyên nhân timing. SQLitehostfailuregiữ; PostgreSQLread-onlychạyxong.

**Quyết định:** code/preview hoàn thành subtask; NO-GO phục vụ do nội dung còn lỗi và
user yêu cầu xem trước. Cờ mớidefaultfalse, backend cũchưa cócờ; không `.env`/restart.
Tiếp vẫnG6: sửa liên kết action-condition và3hồi quy trên đúng28/cùngrubric,
giữgió/nhãn/coverage và tránhtransfercross-work; không quaylạiTopK/train/nguồnmới.
Sau đó inlạiuserreview rồi gate tíchhợphộithoại/liveHTTP/latency. Không bỏWeather,
không lấyphânlàmscope toànproject. Xem [kết quả/phương pháp](../../reports/development/20261206_primary_rag_integration01/RESULTS.md),
[câu trả lời nguyên văn](../../reports/development/20261206_primary_rag_integration01/QUICK_PREVIEW.md),
[nhận xét từngca](../../reports/development/20261206_primary_rag_integration01/review.jsonl).


Cập nhật: 06/12/2026. Đây là đầu mối đọc trước khi làm tiếp Weather, RAG,
Decision và lời đáp. Kế hoạch kiến trúc ở [kế hoạch hiện hành](AGRO_WEATHER_DECISION_PLAN.md).
Nhật ký ghi lý do có thể kiểm chứng và quyết định kỹ thuật, không lưu suy nghĩ
nội bộ của mô hình hoặc thông tin bí mật. Không thay thế dữ liệu thí nghiệm gốc.

## Trạng thái cần nhớ khi tiếp tục

- **G6 đang làm — tích hợp primary Hybrid và LLM:** user đã yêu cầu làm xong
  nhánh mới nhưng vẫn xem trước khi bật. Cờ phục vụ mới mặc địnhfalse. Chỉ mục
  chunk cũ thiếu scope thực hành nên tạo projection riêng cho2.016view hiện có,
  không nới scope để ép đoạn nghiên cứu thành hướng dẫn hoặc reembed chunk cũ.
  Module reference_rag.py + evaluator primary-rag-*; báo cáo integration01.
  207tests qua ở mốc đầu; chưa được coi là chất lượng lời đáp/đã deploy.

- **G6 audit serving mới nhất:** v2/canonical bật, hybrid tắt; tuyến UI
  v2/reference không gọi Gemini. 12trace đã lưu cùng kết luận; một replay
  trên image hiện hành gọi BM25, không E5/Qdrant/RRF/BGE. Preview host khác
  serving. Xem runtime_rag_audit01; chưa thay code/config hoặc bật thành phần.
  Không mô tả chuỗi Hybrid+LLM là đang chạy mặc định.

- **G6 mới nhất — nối mưa với lý do khuyến cáo:** so wording trước8câu phân đổi/8tưới-phun giữ; nguồn/Weather/điều kiện16/16.80focusedtests qua; không gán cường độ từ tổng6h, chưa bật. Xem rain_work_reason01.

- **Mới nhất G6 — wording theo việc, chờ duyệt:** 16 lời đáp TCN cũ được viết
  lead hữu ích trước, bỏ giảng6h/mean và đòi lịch/lượng không được hỏi; nguồn,
  điều kiện và Weather giữ. 944 tests qua, một skip. Xem farmer_work_wording01/
  run03/ANSWERS.md chỉ bản sau; không bật chat, không API/model mới.


- **Mới nhất — G6 TCN thật cho tưới/phun/tưới phân/bón:** 16 lượt từ một
  forecast đã lưu, 8 native/8 lệch biên, giữ nguồn/citation; 930 tests qua,
  một skip. Xem tcn_work_preview01/paired02. Không gọi model/API hoặc bật chat;
  chờ người dùng xem lời đáp, không coi gió tại mốc là trung bình6h.


- **Mới nhất — G6 preview bảo toàn nguồn đã in, chờ người dùng duyệt:** 12 ca
  khác biểu diễn, 5 ca thiếu 9 đoạn; phục hồi 5 output, giữ 95 output. V4 5→0,
  V3 17→16 là hai metric khác nhau. Không bật chat. Xem entry mới nhất và
  source_publication_preview01; không mở thêm nguồn/K hoặc gọi API.


- **Mới nhất — đã xong vòng offline G4/G5/G6, đang gate tích hợp G6:** 3 API mới,
  64 dùng lại; G4 phục hồi 67/67 V9; G5 kiểm 108 cửa sổ, 92 thiếu mưa;
  G6 thêm giờ khô ở 15 câu, 52 giữ nguyên, sửa mốc gieo dự kiến. 891 tests,
  một skip. SQL 100 RAG/450 Decision còn 17 lỗi source_text_present; NO-GO
  phục vụ, không đổi checker để che lỗi. Xem vòng mới nhất bên dưới; các
  ưu tiên quoteID/G5 cũ đã được thay thế. Không gọi API/Weather/E5/BGE thêm.


- **Mới nhất G4 — sửa5case và chuẩn bị quoteID:** chỉ5request mới,62reuse;
  4raw hợp lệ,2case khớp đủ role (heat,input-age). Hybrid18 từ13→15khớp theo
  kỳ vọng tác giả; **67lời đáp nguyên văn,không cải thiện tư vấn thêm vòng này**.
  Phun/thu táchclock nhưng materialunknown;gieo quote gõ sai;ngo-10status sai.
  Codec registry/ID→quote đã xây offline,16savedrole roundtrip giữ routing;
  chưa nối provider/serving.867tests/1skip,không thay chất lượng tư vấn. TiếpG4:
  payload/version dùngID và xử lýmaterial/status riêng,không thêm nguồn/K/graph.
  [Báo cáo,nguyên nhân và gate](../../reports/development/20261206_work_roles_focus01/RESULTS.md).

- **Mới nhất G4 — contract tối thiểu, phục hồi năm câu:** cùng18repair/control,
  49reuse, replay55/12. Strict10/18; projection bỏ material ngoàiSPRAY cho15/18
  qua kỹ thuật,13/18 khớp kỳ vọng role tác giả; không gọi là accuracy. So vòng
  trước:5better theoCodex-author/62tie; soV9:66tie/1phun-gần-thu còn kém. Năm
  ca còn sai role gồm phun-gần-thu,gieo-outlook,heat,input-age,ngoài phạm vi.
  856tests/1skip; chưa đổi chat hoặc qua toànG4. Tiếp tập trung các lỗi đó,
  không thêm needs/nguồn/graph/K, không tính fallback là hiểu đúng.
  [Kết quả và cách đo](../../reports/development/20261206_work_intent_minimal01/RESULTS.md).

- **Mới nhất G4 — sửa work/purpose/time roles:** 18 ca gọi version mới, 49 dùng
  lại, replay đủ 55/12. So động v1: ba câu phục hồi, 64 nguyên văn, không có
  hồi quy mới sau guard. Ngò-07 qua fallback; cải-cúc-07 đúng mưa/gió; gần thu
  có lại nhắc ngày thu. Không tính cả ba là parser hiểu đúng. Còn sáu ca chưa
  bằng V9, strict 5/18, chưa đổi serving. 845 tests/một skip. Tiếp: contract
  tối thiểu và kiểm năng lực diễn giải, không thêm needs/graph/nguồn/K.
  [Báo cáo và gate](../../reports/development/20261206_work_roles_repair01/RESULTS.md).
- **Mốc trước G4 — diễn giải động v1, NO-GO serving:** GPT-OSS-20B/Groq nhận
  cả67 câu cũ,65qua hợp đồng,2 invalid;35 work request vào adapter. So V9:55 câu
  có7đổi,12 diagnostic có1đổi; Codex tác giả rà8 cặp đều kém trọng tâm/mất ý.
  Weather số giữ nhưng mất nhắc cách ly ở phun gần thu và lạc sang che nắng.
  835 tests đạt,1 skip; chat giữ nguyên. Ưu tiên tiếp là work/purpose/hazard,
  temporal role và bảo toàn dependency, không còn là chỉ nối API/adapter.
  [Phương pháp, data/case IDs, lỗi và gate](../../reports/development/20261206_dynamic_work_intent01/RESULTS.md).
- Weather + RAG + bối cảnh cây cùng phục vụ Decision; không bỏ nhánh Weather.
- **Mốc G4 trước diễn giải động — adapter nhu cầu → retrieval → nháp:**
  đã nối 31 diễn giải Codex offline vào bản đồ/nguồn, giữ boundary source/version.
  So V8: 55 câu nguyên văn; 12 diagnostic có 2 đổi/10 nguyên. Cấy thêm chuẩn
  bị trước nhổ và mốc lá; tưới/che rõ phương án nhưng thiếu căn cứ che.
  816 tests đạt, 1 skip; không đổi chat/Weather/K hoặc nguồn mới. Tiếp là
  diễn giải động vào adapter, không lấy file case-ID làm runtime hoặc điểm
  độc lập. [Báo cáo, case IDs và cặp trước/sau](../../reports/development/20261206_work_needs_retrieval01/RESULTS.md).
- **Làm rõ phạm vi mới nhất:** hiện tập trung phun, tưới/bón phân, tưới
  nước và gieo/trồng/cấy. Node phục vụ mở rộng kiến thức về sau; giữ bản đồ
  đã làm, không tiếp tục mở đồ thị như mục tiêu chính. Thu hoạch còn là
  điều kiện phụ thuộc cho phân/thuốc; thoát nước/nóng/che vẫn phục vụ các
  quyết định đang hỏi. Không xóa dữ liệu hay hồi quy ngoài trọng tâm.
  Giữ G4 truy xuất và lời đáp bốn nhóm, không đợi rà hết 24 context.
- **Kết quả G4 mới nhất — bản đồ bằng chứng:** đã lập index 153 work fact và
  35 context, 198 nút/352 cạnh, 25 ô cây × việc; lookup tái dùng kiểm scope.
  24 context có nguồn chưa nối, 11 trùng span work fact không là nguồn độc lập.
  489 tests đạt, nguồn 55/12 cũ giữ nguyên; chưa có cải thiện lời đáp mới hoặc
  đổi chat. Tiếp nối nhu cầu intent vào lookup rồi so V8, không chỉ sửa nhãn.
  [Bản đo và giới hạn](../../reports/development/20261206_work_evidence_map01/RESULTS.md).
- **Cụ thể hóa mới nhất — G4 tổ chức nút/liên kết có nguồn:** năm nhóm quản
  lý nước (tưới/tiêu), phân, thuốc, thu hoạch, gieo/trồng/cấy. Ánh xạ kho cũ
  trước, kiểm có dữ liệu/chưa nối/thực thiếu/không hợp/xung đột rồi mới bổ
  sung. Giữ Weather/nóng/che là bối cảnh và phương án liên quan. Không làm
  bảng đáp án theo keyword, không thêm graph database như điều kiện bắt buộc.
  [Hợp đồng và gate nối dữ liệu](AGRO_WEATHER_DECISION_PLAN.md).
- Bản nháp lời đáp mới **chưa nối chat phục vụ**. Không đổi model, prompt hay kho
  trong hai vòng dựng/điều chỉnh nháp gần nhất; không chạy lại Weather/E5/BGE.
- Cùng 50 câu development và 5 biến thể đã lưu; không tạo bộ mới để né câu khó.
- **Đang bước 4 — hiểu yêu cầu → nhu cầu bằng chứng dùng chung.** Đã kiểm lại
  12 diagnostic cũ, đóng băng nhãn mục tiêu/việc/bối cảnh/quan hệ/thời hạn và
  thêm evaluator nhận bản diễn giải đã lưu. Nay đã đo adapter dùng31 diễn
  giải tác giả; mốc đó chưa đo bộ hiểu động, vòng mới nhất đã đo và NO-GO. Chat phục vụ không đổi; V8
  vẫn là baseline offline. Không mặc định ưu tiên một công
  việc chỉ vì người dùng vừa nhắc keyword.
- **Tiêu chí người dùng chốt:** hữu ích, đúng trọng tâm, đúng điều kiện. Dài
  không tự là kém; ngắn không tự là tốt. Cách nói “chưa thay chat vì dài” ở
  lượt trước được đính chính: còn kiểm lịch sử, phương án và tích hợp, không
  phải chặn vì số từ. Không thêm mọi fact cùng chủ đề để tăng lượng thông tin.
- **Đính chính nguyên nhân:** rau_muong-06 đã có fact trong inventory, bị budget
  lịch bỏ mất; xa_lach-06 vướng scope generic; rau_muong-07 vướng lọc từ vựng dù
  có role rãnh. Không nói cả ba là thiếu nguồn/ngoài inventory nữa.
- **Đính chính ưu tiên mới nhất:** thay thứ tự “nguồn phun trước” bằng phần
  hiểu yêu cầu dùng chung, dựa trên các ca lẫn việc/bối cảnh/quan hệ. Thiếu
  nguồn phun, mốc bón, hình thái cấy và readiness thu vẫn ở backlog; không
  tự coi đã đạt hoặc xóa. Không nối draft phục vụ từ điểm topic/test.
- Bằng chứng hiện hành: [baseline hiểu yêu cầu và gate tiếp](../../reports/development/20261206_shared_intent01/RESULTS.md),
  [kết quả chọn bằng chứng V8 đã có](../../reports/development/20261206_multiwork_spray01/RESULTS.md).
  Báo cáo cũ giữ nguyên; thứ tự “tiếp theo” cũ không thay ưu tiên hiện hành.

## 06/12/2026 — G6: kiểm tra chênh lệch kiến trúc nghiên cứu và serving

**Lỗi người dùng thấy:** báo cáo mô tả E5/Qdrant/RRF/BGE/Gemini nhưng chat vẫn
đáp quy tắc. Các vòng sửa wording không nói đủ rõ rằng Hybrid/LLM chưa được
nối vào tuyến phục vụ thông thường, khiến khó hiểu công sức nghiên cứu dùng đâu.

**Xác minh:** get_settings trong container v2=true/canonical=true/hybrid=false.
12trace gần nhất đều v2/reference và NOT_CALLED_SOURCE_BOUND_REFERENCE;11
canonical views,1Weather only. Trace mới nhất19:00 ngày05/12, không phải12lượt
HTTP hôm nay. Replay một request đó với Weather/clock đã lưu trên code container
và giao dịch SQL READ ONLY: BM25.score1,2claim,answered,model_used=false,
supplement NOT_NEEDED, không quan sát E5/Qdrant/RRF/BGE/Gemini call. Không API.
Hash host service/canonical khác image; không lấy preview làm serving.

**Nguyên nhân/độ khó:** UI dùng v2/reference và return qua canonical trước nhánh
LLM. Hybrid là supplement có gate, không phải retrieval chính; key/model/preload
không chứng minh gọi theo query. NO-GO27/11 dựa fallback50case nhưng model chỉ
gọi1case, không lấp10gap và cold49,36giây. Đó là lý do ghi để giữ tắt; không
phải bằng chứng mọi Hybrid không tốt, cũng không giải quyết mục tiêu tích hợp.

**Thay đổi/quyết định:** chỉ lưu audit và tài liệu; không code/config/deploy,
không bỏ nghiên cứu E5/BGE. G6 audit xong, tích hợp chưa xong. Không đánh giá
chất lượng nông học hay tất cả công việc từ1replay. Dependency tiếp là hợp đồng
retrieval có nguồn/điều kiện và phép so đầu ra cuối/latency với baseline, giữ
yêu cầu in cho user trước bật. Không tiếp tục coi sửa renderer là tích hợp LLM.
[Audit, runtime metadata và profile](../../reports/development/20261206_runtime_rag_audit01/RESULTS.md).

## 06/12/2026 — G6: số mưa phải giải thích được lời khuyên

**Lỗi:** user đọc actual5-1/native_6h ở farmer_work_wording01/run03: lead “nếu đến lần bón…” tách khỏi1,57mm nên vẫn giống liệt kê; hỏi đó là mưa gì và vì sao khuyên lúc ráo.

**Dữ liệu/khó khăn:** tổng TCN1,5686mm/6h, không phải tốc độ cơn mưa. Xác minh1mm=1lít/m²; không suy mưa phùn/mưa rào, đất khô hoặc không mất phân. Cần nối ý nghĩa dự báo với hành động nhưng không bịa giờ tạnh hay ngưỡng nông học. Canada glossary/UF IFAS được đọc để kiểm cơ chế/diễn đạt, không thêm vào nguồnRAG cohort.

**Sửa:** G6 answer presentation, nối lượng mưa với lý do chọn lúc ráo để hạn chế phân bị nước mang đi; vẫn giữ điều kiện lịch bón/đất/loại phân, không hoãn mặc định cả buổi. Nhánh0mm có lý do riêng, không nói có mưa. Không đổi retrieval/Weather/Decision, không tạo classifier mưa hoặc quy tắc an toàn.

**Đo:** cùng16output/cùngclock/source/forecast; so wording vòng trước8câu phân/tưới phân đổi,8tưới/phun nguyên văn; nguồn/conditions/trace giữ16/16.80focusedtests qua. Codex tác giả rà phần thay đổi, không chuyên gia/gold. Không mở case/cây, API hoặc model mới. Chưa đo gieo/thu/hội thoại vòng này. Baseline TCN vẫn có16đổi; phân biệt comparison8đổi với bản ngay trước.

**Quyết định:** PENDING_USER_REVIEW, chưa bật chat. Vẫn cần user xem lời khuyên và gate context thực địa/mốc thu/hội thoại trước phục vụ. Không biến bảo toàn nội dung/test count thành chất lượng tư vấn.
[Bản sau](../../reports/development/20261206_rain_work_reason01/run01/ANSWERS.md), [cách làm/kết quả](../../reports/development/20261206_rain_work_reason01/RESULTS.md).

## 06/12/2026 — G6: lời khuyên thực tế trước, bỏ giảng thuật ngữ và đòi lịch tưới

**Lỗi người dùng thấy:** ở PREVIEW TCN, câu trả lời giảng “gió tại mốc, không phải
mean/giật”, “mưa6h không biết rơi giờ nào”, “một khoảng chưa so lịch” rồi nói
thiếu thông tin để chốt lịch/lượng tưới. User chỉ hỏi nên tưới/phun/bón vào giờ
đó và muốn khuyến cáo có ích. Còn có khả năng đọc lẫn phần Trước trong file so.

**Subsystem/phạm vi:** answer generation/presentation G6, không thay Weather,
retrieval, Decision hoặc serving. Cùng4 câu và4 windows, ngò rí15 ngày, một
TCN/grid; protocol khóa paired02 trước sửa. Không dùngcase ID hoặc thêm luật
cây cụ thể; dùng intent và TCN trace/nguồn sẵn có.

**Sửa và lý do:** preview_farmer_work_sections đưa phương án điều kiện trước:
tưới theo quan sát đất và tránh đọng; phun lúc ráo theo nhãn; phân đúng lần
bón/mốc ngừng bón và đất không đọng. Đây là diễn giải định tính từ nguồn yêu
cầu quan sát/tránh quá nước và các prereq hiện có, chưa được chuyên gia xác
nhận. Sau đó nói mưa/gió tự nhiên bằng “lúc…”, giữ nghĩa tại mốc không thêm
đoạn giảng. Dữ liệu không đổi/không nội suy. Bỏ machine scaffolds và diagnostics
điểm sương/bức xạ không trực tiếp trả lời4 câu; giữ nhiệt/ẩm và toàn trace.

**Điều kiện không được đổi thành sự thật:** không khẳng định đất khô/ẩm, 15DAS
đã đến bón, mưa ít không mất phân hoặc gió2,32m/s luôn phun được. Không tự đưa
liều, lượng tưới hoặc ngày giờ thay thế. Guard để câu lượng/liều/tần suất,
multi-work, vật liệu phun khác, ngập/gần thu và field_observations giữ bản trước;
không tự bỏ cảnh báo sản phẩm/quy trình nguồn.

**Đo:** cùng16 cặp,16 đổi; mọi source object, đoạn có citation, dòng điều kiện/
giới hạn và TCN trace giữ nguyên. Các machine phrase user nêu còn0 ở bản sau.
944 tests đạt, một skip; focused74 qua. Không API/SQL/inference hoặc E5/BGE mới.
run01→run02 guard; run03 thêm file ANSWERS chỉ bản sau, output16 không đổi.
Không cộng run lặp thành nhiều mẫu độc lập.

**Review/adoption:** Codex tác giả rà phần thay đổi và ngữ cảnh16 cặp, không
chuyên gia/độc lập. Lead trực tiếp hơn, không bằng chứng accuracy hay tư vấn
tối ưu. Tham khảo nguồn phía dưới vẫn dài; ưu tiên hữu ích/trọng tâm chứ không
độ dài. Các việc/cây khác và hội thoại chưa được xác nhận.
GO_LIMITED wording của4 câu; PENDING_USER_REVIEW, không nối serving. TiếpG6:
user xem sau-only, rồi kiểm context quan trọng/hội thoại trước khi bật.
[Bản sau](../../reports/development/20261206_farmer_work_wording01/run03/ANSWERS.md),
[báo cáo](../../reports/development/20261206_farmer_work_wording01/RESULTS.md).

## 06/12/2026 — G6: TCN thật, tưới/phun/bón và ý nghĩa khoảng 6 giờ

**Yêu cầu:** kiểm đúng nhánh TCN được chọn, có cả tưới, phun thuốc, tưới phân và
bón phân; in lời đáp trước khi bật. Scope sản phẩm vẫn mọi công việc core; round
này chỉ đo 4 câu cũ ngò rí 15 ngày, chưa suy sang năm cây/thu/gieo hoặc hội thoại.

**Dữ liệu:** lấy cube đã phát hành từ IFS, Surface L8_neighbor/M0, issue 01 giờ
06/12/2026, point available khoảng 08:21:58, clock 09 giờ. Grid 14/109 chính xác.
Protocol khóa file hashes và 4 câu trong cohort55/diagnostic12; gắn lại clock/window
được khai trước. Không so delta với fixture thiếu dữ liệu ngày 28/11.

**Lỗi thực tế:** câu phun nói chưa có khoảng đủ mưa/gió dù có gió 2,15–2,32 m/s;
thực ra chưa có native interval 0 mm. Gió forecast_comparison bị null vì end-exclusive
và timeline gắn với rain intervals, trong khi derived vẫn có mốc đầu/cuối.
Câu tưới phân gọi calendar boundary là thiếu dữ liệu. Native mốc 01/07/13/19,
nên 00–06 và 00–24 giao một phần với các khoảng biên. Còn có “ít mưa nhất”
khi chỉ xét một interval.

**Vì sao khó:** lượng mưa là SUM theo khoảng, u/v/gió là INSTANT tại mốc.
Không có trung bình gió 6h hoặc giờ rơi mưa từ tổng 6h. Tổng riêng calendar
không được chia đều từ hai native interval giao biên. Đây là vấn đề semantics/
projection, không giả thiếu nguồn hoặc lỗi model để mở thêm training.

**Thay đổi:** thêm preview_tcn_window_sections offline, giữ sources/citation và
điều kiện nông học. Phân biệt native complete, boundary-resolution mismatch,
missing native; skip QC và reject unit/mưa âm/overlap. Nêu timestamp gió cả
mốc cuối. Sửa lead phun và bỏ “best” giả cho một interval; giữ nhiệt/ẩm/bức xạ.
Không nối serving, không thêm threshold/liều/quyền thực hiện. forecast_comparison
cũ giữ phục vụ truy lỗi; preview có trace riêng.

**Đo và kết quả:** 16 SQL read-only baseline, 4 câu × 4 windows; sau đó chỉ render
offline 16 cặp. 8 native đủ, 8 boundary mismatch; mọi giá trị gió trong window
xuất hiện và đoạn có citation/source objects giữ nguyên 16/16. Không có model/
provider/DB write mới. 16 lượt không phải 16 dự báo độc lập.
Số thật 01–07 giờ 07/12: 1,5686217546 mm; gió 01 giờ 2,14648 và 07 giờ 2,32253 m/s.

**Kiểm lỗi:** full đầu 921 qua/9 fail do fixture WeatherContextResponse thiếu
limitations; sửa fixture (không sửa production/model), focused60 qua. Full cuối
930 qua, một skip; giữ XML lỗi/đúng. Bắt endpoint, gap/QC/empty, overlap/unit/
negative, boundary không disaggregate và nguồn/decision không bị thay.

**Review/adoption:** Codex tác giả đọc phần thay đổi của16 cặp, không độc lập/
chuyên gia. Có thông tin thời tiết rõ hơn, không đồng nghĩa lời tư vấn tối ưu;
câu bón vẫn thiếu lịch, câu phun cần sản phẩm; diagnostics còn dài.
GO_LIMITED projection của4 câu; PENDING_USER_REVIEW, chưa bật bất cứ bản mới nào.
Bước tiếp G6: người dùng xem đúng lời đáp đã chạy, rồi xét integration sau duyệt.
[Báo cáo](../../reports/development/20261206_tcn_work_preview01/RESULTS.md),
[16 cặp](../../reports/development/20261206_tcn_work_preview01/paired02/PREVIEW.md).

## 06/12/2026 — Bước 6: phân loại 17 ca, phục hồi nguồn và in preview chờ duyệt

**Yêu cầu mới:** sửa kiểm bảo toàn nguồn, test và in lời đáp để người dùng xem
trước khi bật. Đây là ràng buộc triển khai; không bật mặc dù kiểm phần mềm đạt.

**Subsystem:** công khai bằng chứng của lời đáp. Không đổi retrieval, nguồn,
Weather/Decision, parser hoặc serving. Bốn nhóm việc vẫn giữ phạm vi; năm câu
đổi lần này đều thuộc che mưa vì đó là các ca mất đoạn trong cohort, không đổi
sản phẩm thành chỉ che mưa. Phun và gieo/cấy không có ca đánh giá lịch mới ở đây.

**Phương pháp chốt trước code:** protocol ở source_publication_preview01.
Giữ V3 nguyên vẹn và thêm V4 riêng: normalize alias/thuật ngữ cố định, kiểm
annotation công khai gắn đúng citation, điều kiện gắn đúng chủ nguồn. Không
dùng similarity, original_sections hoặc ledger do response tự khai làm bằng
chứng công khai. Không suy nội dung tương đương bằng LLM/gold mới.

**Quan sát:** 48 canonical có packet, 2 clarification không chấm source,
50 preceding control. V3 có 17 lỗi; V4 trước sửa có 5 lỗi. 12 ca chỉ khác
cách viết/nhóm phạm vi; 5 ca bị task_synthesis bỏ 9 đoạn:
cai_xanh-07 (2), xa_lach-07 (2), rau_muong-07 (3), ngo-07 (1), cai_cuc-07 (1).
Trong đó có giới hạn mái che không ngăn côn trùng: bỏ background theo nhãn
rộng có thể làm mất giới hạn sử dụng quan trọng. Đây là nguyên nhân đã thấy,
không giả định thiếu nguồn hoặc model yếu.

**Thay đổi:** preview_source_publication chỉ nhận các đoạn từ reference_sections
đóng băng và thêm cả claim/điều kiện vào conditional_references; không thay
main, số Weather, source objects hay trạng thái hành động. V4 trước/sau 5→0;
V3 vẫn 17→16 vì chữ/phạm vi còn khác. Không ghi “17 câu đã tốt hơn”; chính xác
là 5 output phục hồi thông tin công khai và 95 giữ nguyên. 450 output Decision
gốc chỉ tham chiếu từ manifest, không đo lại hoặc gọi là kết quả mới.

**Giới hạn/review:** Codex tác giả đọc 5 cặp, không chuyên gia/held-out. Bảo toàn
đủ không tự là hữu ích hơn: rau muống phục hồi cả khuyến cáo sau ngập có điều
kiện và mô tả sinh thái rộng, có thể làm phân tán câu hỏi che ngày mai. Không
xóa lại để ép ngắn hoặc cho đạt metric; in nguyên văn để review. Mưa 6 mm
trong ví dụ là fixture kỹ thuật 28/11, không phải dự báo hiện tại/đủ cả ngày.

**Kiểm lỗi:** test mất claim, điều kiện, số, mốc tuổi, phủ định, chủ citation,
scope; ledger giả không cứu được thiếu công khai. Lượt test đầu có một lỗi
fixture kỳ vọng condition ở cùng paragraph nhưng thực tế đặt riêng reasons;
sửa fixture để test đúng tình huống gộp, giữ log lỗi. Kết quả cuối: 921 tests
đạt, một skip; XML được giữ để đối chiếu.

**Quyết định:** preview đã có để người dùng xem; PENDING_USER_REVIEW, serving
giữ nguyên. Không gọi API, train Weather hoặc chạy E5/BGE, không SQL mới.
Bước tiếp G6 là đánh giá lời đáp và quyết định bật sau duyệt, không tự triển khai.
[Báo cáo](../../reports/development/20261206_source_publication_preview01/RESULTS.md),
[5 cặp nguyên văn](../../reports/development/20261206_source_publication_preview01/run01/PREVIEW.md).

## 06/12/2026 — Bước 4 → 5 → 6: ID, kiểm phương án và lời đáp có giờ khô

**Subsystem/phạm vi:** parser, liên kết context–retrieval, kiểm ngày/giờ và
trình bày offline. Giữ bốn nhóm phun, tưới, phân, gieo/cấy; thoát nước/nóng/thu
phục vụ ràng buộc liên quan. Không đổi Weather/E5/BGE, nguồn, K hoặc serving.

**Lỗi người dùng thấy và input:** ba ca còn lỗi ở vòng focus:
spray_near_harvest, sowing_outlook, ngo-10. Model chép quote/gắn clock/status
không ổn; đặc biệt có thể hiểu “phun thuốc” nhưng vẫn hỏi lại loại chất và bỏ
dependency thu. Cùng 55 development + 12 diagnostic, 64 kết quả dùng lại.
Protocol ngân sách ba request trước chạy; cache giữ mọi raw/attempt, không retry.

**Sửa và căn cứ lựa chọn:** roles_spans_v4 cho chọn ID của span nguyên văn
thay vì sinh lại quote; vẫn kiểm role/material/status/time riêng. Compiler
lịch đọc một biểu thức số ngày tương lai rõ ràng, giữ raw và nguồn lịch riêng;
không suy giai đoạn hoặc giả model đã đúng. Ngày thu đã xác nhận trong hồ sơ
không bị bỏ chỉ vì parser bỏ dependency.

**Kết quả G4:** 3/3 schema hợp lệ, chỉ 1/3 khớp đủ role kỳ vọng tác giả.
Hybrid18: 16/18 strict cả trước/sau compiler; gieo được sửa horizon nhưng còn
khác nhãn hazard (RAIN có trong câu hỏi); phun vẫn thiếu model dependency.
67/67 lời đáp trước G6 trùng V9, phục hồi một câu so focus. Không gọi bằng
V9 là đúng nông học hoặc hiểu đúng hết. [G4](../../reports/development/20261206_work_span_runtime01/RESULTS.md).

**Khó ở dữ liệu G5:** một mốc 10–15 ngày có thể tính từ bón trước, không phải
tuổi sau gieo; dời lịch làm tuổi thay đổi; quan sát hôm nay không tự còn đúng
ngày mai. 36 work cases có 108 cửa sổ; 37 lượt căn cứ lệch mốc. Weather lưu
thiếu mưa ở 92 cửa sổ, đủ ở 16. Chỉ dùng mm/SUM, provenance, các khoảng gốc
liên tục và tổng khớp; không chia mưa ngày/điền phần thiếu/đổi RH sang ẩm đất.
Có 32 khoảng mưa 0 ghép từ native intervals liền nhau; không có cặp ngày đủ
để so lượng mưa trong cohort này. Không chọn ngày hoặc cấp phép thao tác.
[G5 phương pháp](../../reports/development/20261206_candidate_validation01/METHODS.md).

**Lỗi và sửa G6:** câu trả lời chưa chỉ rõ giờ không mưa dù snapshot đủ;
sowing_outlook còn gọi cây đã 1 DAS khi người dùng mới dự định gieo. Thêm
một dòng khoảng khô đúng ngày/giờ cho 15 câu; tuổi cây chưa gieo không coi là
sự kiện đã xảy ra, ngày gieo xác nhận vẫn giữ phép tính. So cùng 67 câu:
15 đổi, 52 nguyên văn. Phun5, phân2, tưới2, tưới+phân1, phun+tưới1, thoát1,
gieo1, cấy1, tưới/che1. Thu hoạch độc lập chưa có cải tiến được đo.

**Review thật và giới hạn:** Codex tác giả đọc 15 cặp đổi và ngữ cảnh giữ lại:
thông tin thời gian rõ hơn, không thấy hồi quy mới trong phần bổ sung. Đây là
development có biết lỗi, không độc lập/chuyên gia. Không suy 15 câu chính xác
nông học hơn, 52 câu đạt hoặc hiệu quả ngoài ruộng. 891 tests đạt, một skip;
không thay forecast skill/semantic correctness. Run01 G6 lỗi import deepcopy,
giữ failure; run02 trước sửa mốc gieo, run03 cuối. Không ghi đè run.

**Kiểm tích hợp và NO-GO:** Docker SQL chỉ đọc, code host: 100 lượt RAG,
450 Decision; 17 source_text_present false, không lỗi execution/citation.
Có đổi chữ/nhóm phạm vi/nhánh task synthesis nên V3 nguyên đoạn chưa khớp;
chưa chứng minh toàn bộ là báo sai. Giữ nguyên checker và scorecard; phép
thử literal aliases chỉ là diagnostic, không rescore. Trace không đủ chứng
minh claim công khai. So run 04/12 bị loại vì metric meaning changed.
Không dùng bảng này làm bằng chứng candidate đã tích hợp live.
[Chẩn đoán 17 ca](../../reports/development/20261206_candidate_answer01/source_contract_diagnostics.jsonl).

**Quyết định và dependency:** xong vòng offline G4/G5/G6 có giới hạn, chưa xong
nghiệm thu phục vụ. Supersede “tiếp nối quoteID” của vòng focus bằng Bước6:
hợp đồng publication + phân loại17 → sửa mất ý thật/định version checker nếu
cần → tests tamper → cùng SQL replay → mới tích hợp candidate/hội thoại.
Không mở thêm node/TopK/cohort, không quay lại gọi các ca đã đạt, không bỏ
Weather. [Tổng hợp, ví dụ và chạy lại](../../reports/development/20261206_candidate_answer01/RESULTS.md).

## 06/12/2026 — Bước 4: sửa vai trò/thời gian và dựng tham chiếu câu hỏi bằng ID

**Subsystem và phạm vi:** hiểu yêu cầu, gắn bằng chứng cho phun, tưới, phân,
gieo/cấy; nóng, thu hoạch và thoát nước là phần hỗ trợ. Nguồn, Weather, E5/BGE
và Top-K không đổi.

**Dữ liệu và lý do:** tiếp đúng năm ca chưa qua gate của minimal01:
`spray_near_harvest`, `sowing_outlook`, `heat_work`, `actual5-5`, `ngo-10`.
62 ca còn lại dùng kết quả cũ. Cùng schema, validator và model; chỉ sửa prompt
parser để phân biệt nhận nhu cầu Weather với tự tạo dự báo, công việc với ngày
thu ràng buộc, và yêu cầu trích dẫn thời gian. Không đổi prompt chat hay nhãn.

**Kết quả đã đo:** năm HTTP200, bốn raw hợp lệ, một lỗi quote; không lỗi quota,
retry hoặc đổi key/model. Nắng nóng và tuổi hiện tại đúng đủ trường mới; phun/thu
tách mốc nhưng material vẫn unknown; gieo nhận SOWING/OUTLOOK15 nhưng quote sai
nên bị từ chối; ngo-10 vẫn sai status. Tập18 ghép kết quả: 13→15 khớp kỳ vọng
Codex tác giả, không phải đánh giá độc lập. Replay55/12: **67 lời đáp nguyên văn
so minimal01**, soV9 còn một câu phun gần thu kém. Hai sửa parser không phải hai
câu tư vấn tốt hơn: fallback cũ đã giữ nội dung. Năm phục hồi vòng trước còn nguyên.

**Nguyên nhân khó đã quan sát:** model có thể gõ sai quote dù nhận đúng việc và
thời gian; material chưa phân biệt thiếu loại chất với thiếu tên sản phẩm; status
ngoài phạm vi vẫn sai. Đây là các lỗi khác nhau, không do thiếu tài liệu hoặc K.
Đổi prompt lần này chưa đủ cải thiện đầu ra. Không gửi lại cùng prompt để chọn
phản hồi thuận lợi.

**Phần xây tiếp offline:** registry chứa ID và offset của nguyên văn câu hỏi,
gắn với request/clock; schema chỉ cho ID hữu hạn, decoder lấy nguyên văn rồi qua
validator cũ. Không sửa quote gần đúng, ngữ nghĩa hoặc dùng case ID làm đáp án.
16 diễn giải đã lưu qua codec giữ các trường chọn việc, chất và thời gian;
đây là kiểm phần mềm, không phải16 phản hồi model mới. Pointer nguyên câu có thể
quá rộng; chưa đo việc model chọn đúng đoạn. Test bắt lỗi dùng chung time-schema
khi rewrite hai lần; đã tách bản sao và kiểm schema cũ không đổi. Giữ log lỗi;
kiểm cuối867 đạt, một bỏ qua, không thay thế đánh giá tư vấn.

**Quyết định:** giữ parser/codec optional cho development; NO-GO serving, chưa
qua toànG4 hoặc sangG5/G6. Chưa có cải thiện tư vấn mới hay đánh giá nông học
độc lập. **Phụ thuộc tiếp:** nối codec ID vào payload/version được đóng băng,
đo giới hạn các ca lỗi và dùng lại ca đạt; giữ lỗi material/status trong gate
riêng vì ID không tự chữa chúng. Không thêm needs, nguồn, graph hoặc K.

**Bằng chứng:** [báo cáo, phương pháp, protocol, review và replay](../../reports/development/20261206_work_roles_focus01/RESULTS.md),
`role_checks_new5.json`, `role_checks18.json`, `comparison_previous/`,
`span_binding_protocol.json`, `span_binding_checks.json`, `tests_final.xml`,
`verification.json`, `experiment_manifest.json`.

## 06/12/2026 — Bước 4: contract tối thiểu và slot không áp dụng

**Subsystem:** hiểu yêu cầu dùng chung → source-bound retrieval → nháp offline.
Phun, tưới/phân, tưới nước, gieo/cấy cùng scope; che/tiêu/thu là hỗ trợ/dependency.

**Failure/input:** cai_xanh-07,xa_lach-07,rau_muong-07 hỏi che mưa/gió bị kéo sang
che nắng; cai_xanh-09,cai_cuc-09 hỏi triệu chứng/chọn biện pháp bị kéo sang giờ
phun. Giữ18ca repair/control chốt từ vòng trước,49raw reuse;55/12 có clock/source
giữ nguyên trong cặp. Expected roles doCodex-author lập trước API, không gold.

**Đã xác minh và lý do khó:** needs/decision_goal không dùng trong retrieval;
model vẫn phải điền nhiều slot phụ, và material chỉ có ý nghĩa khiSPRAY. V3 bỏ
needs/aggregate quote/unionnull; giữ work/hazard/material/relation/anchor/dependency.
Raw vẫn điền water ngoàiSPRAY ở5ca; projection hậu kỳ chỉ bỏ slot không áp dụng,
không đổi work/time/spraymaterial/quote/hazard. Ngày thu vẫn khó tách khỏi công
việc cần làm, câu dự báo hỗ trợ gieo có thể bị hiểu lầm thành yêu cầu model tự
dự báo. Đây là quan sát từ output, không phải chứng minh chỉ cần đổi prompt sẽ hết.

**Đo:**18HTTP mới,pilot4+14unattempted,không retry/model/keyrotation/quotaerror;
17HTTP200,1HTTP400. Strict10/18;5decode bỏ slot →15/18 qua kỹ thuật. Role khớp
kỳ vọng tác giả8/18raw,13/18derived,giữ invalid/fallback trong mẫu số. So vòng trước
5better/62tie theoCodex-author; cả5đổi thuộc55,12diagnostic nguyên văn. SoV9:
66tie/1phun-gần-thu còn kém. Bỏ factche-nắng không hợp ởxa_lach-07; giữ các nguồn
khác/điều kiện/sốWeather67/67. Không nói mọireference cũ giữ hoặc mọi việc tốt hơn.

**Hồi quy/thiếu:** không thấy hồi quy mới trên bộ này, nhưng vẫn5ca sai role:
spray_near_harvest(HARVEST trongworks),sowing_outlook(UNSUPPORTED),heat_work và
actual5-5(quoteclock rỗng),ngo-10(statusfact thayunsupport). Một câu trả lời còn
kémV9 không đồng nghĩa chỉ một lỗi parser: fallback che khuất nhiều lỗi. Không
có đánh giá nông học độc lập; không suy chất lượng từ856tests/1skip.

**Sai số evaluator đã sửa công khai:** lượt comparison đầu dùng status=null ở
rawinvalid thay vì status đãvalidate của projection nên chấm thiếu5case. Giữ bản
đầu, viết02 đọc decoderstatus và rawstatus riêng; không sửa nhãn/raw/answer.

**Quyết định:** GO giới hạn optionalcontract/cache/projection để development;
NO-GO toànparser/serving, không sangG5/G6. GiữWeather/E5/BGE/K/nguồn/held-out.
**Tiếp:** giải quyết role/dependency/status còn lại, ưu tiên phun-gần-thu và
gieo-outlook; cùnggate vẫn cóheat/input-age/out-of-scope. Không gọi lại ca tốt
hoặc mở bộ mới để né lỗi; chỉ cân nhắc version mới khi có giả thuyết/lý do/budget.

**Evidence:** [RESULTS,raw,method,review,replay](../../reports/development/20261206_work_intent_minimal01/RESULTS.md),
`comparison_previous02/`,`comparison_v902/`,`strict_role_checks.json`,
`decoded01/decoder_checks.jsonl`,`tests_final.xml`,`experiment_manifest.json`.

## 06/12/2026 — Bước 4: role/hazard/time repair, phục hồi một phần từ cache

**Subsystem/phạm vi:** schema/projection/cache, source-bound adapter, optional
farmer draft giữ bối cảnh và local quote/update guard. Phun, tưới/bón phân,
tưới nước, gieo/cấy; che/tiêu/thu là hỗ trợ/dependency. Không mở graph/kho/K.

**Input/baseline:** chốt trước edit 18 ca = 8 hồi quy + 2 invalid + 8 control
trong 55/12 cũ, giữ 49 raw khác. Model không nhận case ID/label/answer.
So động v1 và V9 tác giả, cùng input/clock/Weather/source của từng cohort.

**Khó và sửa VERIFIED:** “che” gộp các hazard; một time_target gộp ngày phun
với ngày thu; unknown material làm rơi ngày đã xác nhận. Tách per-work roles,
hazard và dependency; schema ràng buộc nullability. Adapter mưa/gió riêng che
nắng; không flatten nhiều anchor. Unknown spray vẫn nhắc ngày thu từ dữ liệu
ruộng và kiểm PHI có điều kiện, không suy ngày từ tuổi/không bịa PHI.

Pilot v2 có năm invalid, đã dừng đúng job, không có request dở. CIM bị denied;
psutil chỉ dừng process đúng cmdline. V2.1 đủ 18 outcome: năm strict accepted,
chín invalid HTTP200, bốn HTTP400 json_validate_failed. Đây là lỗi output, không
quota. Tổng 23 HTTP attempts ở hai version, không retry trong cùng version.
Mọi raw/lỗi giữ nguyên, code sinh và code decode được lưu theo phiên bản.

**Local sửa post-hoc:** bốn response có quote từng role/time nhưng aggregate
rỗng; chỉ gom chuỗi đã có rồi kiểm đầy đủ, không sửa semantic fields. Chín
decode qua kỹ thuật; guard chặn `spray_and_water` đổi pesticide thành unknown,
giữ v1. Tám decode mới được dùng (bảy work/một nonwork), tám fallback v1,
hai fallback không có interpretation. Không gọi đó là 18 ca hiểu đúng.

**Paired/review:** 55 có hai đổi, 12 có một đổi so v1; Codex tác giả rà:
3 tốt hơn/0 kém hơn/64 text tie. `cai_cuc-07` đúng hazard, bỏ che nắng;
`ngo-07` bị model coi là reference nên fallback legacy, trở lại V9, không
intent-correct; `spray_near_harvest` có lại mốc còn một ngày tới thu và PHI
có điều kiện, nhưng specificity/IPM của V9 vẫn thiếu. Giữ mọi ref/số Weather
v1; legacy replay 67 nguyên văn. Còn năm ca development kém V9 như cũ và một
ca gần thu mới phục hồi một phần. 845 tests/một skip, không phải nông học.

**Nút thắt còn lại:** model chọn dư METHOD/QUANTITY/TIMING, nhận SPRAY cho gieo,
mất alternatives khi hỏi tưới/che. Bộ kiểm chặn hoặc giữ cũ không có nghĩa đã
giải quyết chúng. Có tiến bộ giữ bối cảnh, chưa chứng minh toàn parser tốt hơn.

**Adoption/next:** GO capability optional/guard; **NO-GO parser cho serving**,
G4 chưa qua. Bỏ hướng phình schema; chốt contract tối thiểu field thật sự dùng
retrieval, kiểm năng lực parser/đối chứng trên các ca còn thiếu. Giữ sáu ca,
gieo/heat/material fail trong gate. Không case-ID/cây-specific; call sau cần
version/budget/lý do, không xoay key/model hoặc gọi lại để chọn điểm thuận lợi.
Weather giữ mô hình/số; không chạy Weather/E5/BGE để chữa lỗi hiểu ý.

**Evidence:** [báo cáo và phương pháp](../../reports/development/20261206_work_roles_repair01/RESULTS.md),
protocol/pre-edit/executed_sources, run01/pilot_v21/run_v21_final, local decoder,
decoded01/02, diagnostic_unguarded, diagnostic02/regression02, comparison_v1/v9,
review/verification, tests_adoption.xml, experiment_manifest. Báo cáo/nhãn trước
không sửa; agreement do reporter tạo ở hybrid version không dùng làm accuracy.

## 06/12/2026 — Bước 4: diễn giải động thật, phát hiện hồi quy và giữ serving

**Subsystem/phạm vi:** schema/prompt/cache `work_interpretation.py`, validator
adapter và evaluator; phun, tưới/bón phân, tưới nước, gieo/cấy cùng hỗ trợ tiêu,
che, harvest/cutoff. Không mở graph/cohort. Weather nguồn/số và model giữ.

**Lỗi/input/data:** cùng55 development và12 diagnostic, giữ clock/nguồn riêng
trong mỗi cặp, so V9 đã lưu. Model không nhận caseID/nhãn/đáp án. Nhóm năm cây
`*-07` hỏi che mưa/gió nhưng ontology/model ép SHADING; `cai_xanh-09`,
`cai_cuc-09` hỏi điều trị bị kéo sang phun/giờ mưa. `spray_near_harvest` giữ
HARVEST context nhưng material=unknown và lấy ngày thu làm horizon, khiến mất
nhắc còn1 ngày tới thu/PHI và fact-d4152e614c1a18b5d48c9804a2b0. Xà lách07
thêm fact-3de6b90a0919c74e15c7740cc583 đúng nguồn nhưng sai hazard.

**Khó, verified/hypothesis:** từ “che” cùng dùng cho mưa/gió/nắng; chọn thuốc
khác đã chọn thao tác phun; một câu nhiều mốc công việc/điều kiện. Hợp đồng bảy
field/one time_target và ontology hẹp chưa đủ; schema không chứng minh ngữ nghĩa.
Nguồn đúng cây chưa chứng minh đúng nhu cầu. Renderer dùng material để giữ nhắc
thu: parser uncertain có thể làm rơi thông tin đã có ở context. Đây là nguyên
nhân quan sát được, không quy mọi lỗi cho thiếu nguồn/model Weather. Proposed:
tách work/purpose/hazard/temporal role và giữ dependencies độc lập; chưa đo sửa.

**Thay đổi/đo:** cache marker độc quyền trước request, raw sau response, kiểm
input/hash/quote/field, không tự retry/đổi key.69 HTTPattempts gồm67 model200 cho
67 input,403 và429; hai phục hồi mạng có protocol riêng, không gọi lại response
model thành công.65 accepted (35 work,29 reference,1 unsupported),2 invalid gồm
gieo và Ngô Zea mays. Đã nhận model output cho gieo; không gọi ca này là còn
chờ quota nữa. Raw/outcomes/failed đều giữ. Runtime source receipt ghi đúng
mã parser đã import khi cache validation được harden giữa lượt.

**Agreement:**15/31 strict với diễn giải tác giả, không accuracy;12 mismatch
material ngoài SPRAY có bất nhất quy ước prompt null và nhãn unspecified. Giữ
nguyên dữ liệu, ghi bất nhất; thống nhất hợp đồng trước phép đo sau. Nhãn31
không chứa năm ca che mưa/gió, nên phải replay toàn55/12 mới phát hiện đủ lỗi.

**Paired/outcome:**55có7đổi/48 tie,12có1đổi/11 tie; Codex tác giả đọc8 cặp:
0 better/0 mixed/8 worse về trọng tâm/mất ý. Không gọi59 tie là59đúng. Weather
numeric giữ toàn bộ, nguồn cũ mất một fact ở gần thu; xà lách07 thêm một fact
che nắng không đáp ứng hazard.835 test đạt,1 symlinkskip, warning SQLAlchemy cũ;
không suy agronomic accuracy từ tests/citation/coverage/word count.

**Decision/next:** GO hạ tầng cache/evaluator optional, **NO-GO router động cho
serving**, chưa toànG4, không G5/G6. Giữ chat/prompt/provider hiện hành; chưa
cải thiện chất lượng lời đáp từ parser này. Tiếp: thống nhất material contract;
tách mục đích/nhu cầu thông tin và thời gian của từng work/dependency; giữ nhắc
thu/PHI có điều kiện khi chất chưa rõ. Sửa dùng chung, không caseID/cây-specific,
replay cùng55/12 với các lỗi trên, call mới phải version/budget/lý do. Không
thay thế bằng thêm K/nguồn/graph hoặc chạy lại Weather/E5/BGE.

**Evidence:** [kết quả](../../reports/development/20261206_dynamic_work_intent01/RESULTS.md),
METHODS/RUN_VI, protocol/transport-recovery/source-receipt, effective_outcomes,
interpretations, diagnostic01/regression01, comparison01/PAIR_EXAMPLES,
paired_metrics/intent_field_metrics, review.jsonl, verification.json,
tests03.xml và experiment_manifest. Báo cáo/các run trước giữ nguyên.

## 06/12/2026 — Bước 4: nhu cầu công việc nối vào retrieval/lời đáp offline

**Subsystem/phạm vi:** `retrieve_work_needs` + renderer V9 optional; phun,
tưới/bón phân, tưới nước và gieo/cấy. Node là công cụ tìm nguồn, không mở
graph mới. Caller nháp cũ V8 và chat phục vụ không đổi.

**Lỗi/input/source:** nhóm CARE rộng có cả ươm, tỉa, cấy; preparation trước
nhổ đã có nguồn nhưng bị budget hai lịch bỏ. `transplant_work` có source
list lá [4,5,6] chưa được comparator len2 xử lý. `heat_work` hỏi tưới hay
che nhưng branch chủ yếu tưới. Giữ nguyên 55/12 cũ, clock, knowledge và
Weather snapshot. Có 31 diễn giải Codex tác giả đã lưu (20/11), không phải
đánh giá độc lập bộ hiểu intent. Ca ngoài trọng tâm vẫn giữ hồi quy.

**Khó và chọn sửa:** cùng chủ đề không cùng thao tác; mốc tuổi không đủ
xác nhận lá; giờ trước nhổ không là khoảng hoãn sau mưa. Adapter nhận
schema/hash/quote, không suy work từ case ID; lookup theo work/subtype,
source/version pool và scope guards. Giữ chuẩn bị có quan hệ nguồn ngoài
budget lịch; danh sách lá là tập số nguồn, không nối lỗ thành khoảng hoặc
carry số lá sang ngày mai. Giữ cutoff/nhiều việc; IPM không thay nhãn phun.

**Đo:** 55 nguyên văn so V8; 12 diagnostic có 2 đổi/10 nguyên; mọi ref V8 và
numeric Weather giữ. Cấy thêm fact-e6a1516c9ddc819a9d0a04e4a199 và mốc 1–2
giờ trước nhổ; kèm điều kiện lá của fact-ccdfd3f30d17e4c05684dfd10923.
Codex tự rà: có ích hơn về chuẩn bị, chưa chọn giờ cấy. Tưới/che rõ câu hỏi
nhưng chưa có nguồn che mới hoặc chọn được phương án. Phun/phân/tưới/gieo
khác chưa chứng minh tốt hơn. 816 tests đạt, 1 skip; không API/provider,
model GPU hoặc nguồn mới.

**Hồi quy đã sửa:** lookup từng đưa lại nhắc history ở xa_lach-06 dù đã có
dependency; đã giữ quyết định bỏ trùng. Prompt lá từng lặp thêm trong sáu
câu bón; bỏ phần dư, giữ 55 nguyên văn. Focused check bắt lỗi fixture topics,
nối dòng chuỗi và vị trí test; đã sửa, giữ mốc trung gian, không cộng lượt.

**Quyết định/tiếp:** GO adapter offline, chưa toàn G4/serving. Diễn giải hiện
là file Codex-author, có thấy nhãn development; không report intent accuracy
hoặc gọi AI review là chuyên gia. Tiếp G4 diễn giải động có schema/cache/kiểm
cùng bộ; source gaps phun/gieo xác nhận trước khi bổ sung. Rồi G5 phương án,
G6 tích hợp. Không chỉnh nhãn để đổi số changed hoặc gọi cạnh/schema là
chất lượng. [Phương pháp và kết quả](../../reports/development/20261206_work_needs_retrieval01/RESULTS.md),
`diagnostic03/`, `regression03/`, `evidence_packets.jsonl`, `review.jsonl`,
`paired_audit.json`, `PAIR_EXAMPLES.md`, `tests01.xml`, manifest.

## 06/12/2026 — Bước 4: tập trung bốn công việc, node để mở rộng sau

**Người dùng làm rõ:** đề xuất node là để sau này thêm kiến thức/chủ đề dễ,
không yêu cầu tiếp tục phát triển đồ thị. Hiện ưu tiên phun, tưới/bón phân,
tưới nước và gieo trồng. Đây là phạm vi triển khai hiện tại, không đổi đích
Weather + RAG + farm context hoặc xóa các khả năng/dữ liệu ngoài trọng tâm.

**Điều chỉnh:** giữ index đã đo; dùng phần liên quan làm công cụ tìm nguồn.
Không bắt buộc rà hết 24 context hoặc thêm node mới trước khi nối truy xuất
vào lời đáp. Thu hoạch dùng để đối chiếu ngày thu, ngừng bón/cách ly khi có
nguồn; chưa mở nhánh thử nghiệm thu hoạch riêng. Thoát nước/nóng/che là
bối cảnh/phương án hỗ trợ tưới và gieo; không mất do gom phạm vi.

**Kết quả lượt này:** ghi lại phạm vi và thứ tự trong plan/README; chưa sửa
code hoặc phát sinh phép đo chất lượng. Kết quả 489 tests/index trước đây
giữ là lịch sử, không gọi là cải thiện lượt này. Tiếp G4 hiểu việc → nhu cầu
bằng chứng → nguồn/Weather/context → lời đáp, so với V8 trên các câu đã lưu,
giữ 55/12 riêng và báo cả hồi quy/unmeasured. Không ưu tiên theo một keyword
riêng trong bốn nhóm; chọn lỗi chung/tác động đã kiểm.

## 06/12/2026 — Bước 4: đã lập bản đồ bằng chứng năm nhóm

**Subsystem:** source/work evidence index và tra cứu scope, không đổi router
hoặc sinh lời đáp. Người dùng yêu cầu làm tiếp thiết kế nút/liên kết đã chốt.

**Dữ liệu/nguyên nhân:** cùng 2.681 record và 38 reference môi trường. 153 fact
có typed work/harvest vai trò;35 context đủ điều kiện nhưng không có practice
type. Trong 35, 11 cùng đúng crop/evidence/source/version/hash/locator/excerpt
với work fact;24 chưa nối (8 milestone, 12 care, 4 Weather-care). Một context khác
không qua `_eligible_record`, không được thành node tham chiếu. Không nhận
mọi bản không trong index là thiếu nguồn. Ví dụ ngò có 5 cửa sổ thu nhưng 0
typed hướng dẫn thu; xà lách có milestone cấy cùng span hướng dẫn. Raw kho
giữ nguyên, không ghép tuổi thành stage hoặc giai đoạn đủ thu.

**Vì sao khó/chọn sửa:** khẳng định cùng span không cùng loại; phép nối chỉ
giúp tìm nguồn, không chứng minh action phù hợp. Dùng index có provenance
và giữ nguyên record; lookup nhận family/role, tái dùng `_reference`, giữ
pending và lý do loại. Môi trường/che/gió vẫn ở dossier. Trường sau làm và
đường dùng chưa có cấu trúc không chứng minh văn bản gốc hoàn toàn thiếu;
event sau gieo/cắt giữ riêng. Không invent thuốc/liều/threshold hoặc graph DB.

**Đo:**198 nút/352 cạnh, 25 ô coverage;335 lookup scope trên 55/12 cũ riêng (không
nhận người dùng yêu cầu cả 5 việc). Kiểm 68 reference occurrences của 55 và 20
của 12 trùng nguyên nguồn/version/hash/locator/excerpt. 78 lượt trong work map,
10 lượt hỗ trợ ngoài map vẫn giữ dossier. Không sinh đáp án/thu nguồn/API/
inference/Weather/E5/BGE/K mới. 489 tests liên quan đạt ở tests03; tests02 từng
lỗi fixture fact_id truyền đôi, đã sửa và rerun, không cộng lượt focused.
Codex tác giả rà cấu trúc/phương pháp, không gold chuyên gia/giám khảo độc lập.

**Quyết định/tiếp:** GO index/lookup offline, chưa toàn G4 hoặc phục vụ; chưa
đo answer improvement, không gọi số cạnh là chất lượng tư vấn. Nối intent/
nhu cầu vào lookup, rà context có sẵn chưa nối rồi so hữu ích/đúng việc/điều
kiện với V8 trên 55/12 tách riêng. Chưa cải thiện thì giữ V8; sau G4 mới G5 phương
án, G6 tích hợp. [Kết quả và case/source IDs](../../reports/development/20261206_work_evidence_map01/RESULTS.md),
`COVERAGE.md`,`map02/`,`LOOKUP_EXAMPLES.jsonl`,`tests03.xml`,manifest.

## 06/12/2026 — Bước 4: năm nhóm công việc, nối dữ liệu trước khi thu thêm

**Yêu cầu:** người dùng đề nghị biểu diễn nút và tìm quan hệ/dữ liệu đã có,
liên kết hoặc thu bổ sung để dễ phát triển. Chốt nhóm nước, phân, thuốc,
thu hoạch và gieo trồng. Tiêu nước thuộc quản lý nước; nóng/che và Weather
xuyên nhóm, không mất phạm vi cũ hoặc yêu cầu nhiều việc trong một câu.

**Lý do từ bằng chứng đã có:** rau_muong-06 có fact nhưng mất do budget;
xa_lach-06 bị chặn scope generic; rau_muong-07 có role rãnh nhưng lọc từ
vựng. Ngược lại, 134 practice record của inventory đã kiểm chưa có typed
application method. Vì vậy “không có trong câu trả lời” không đồng nghĩa
“phải thu nguồn mới”. Đây là các phát hiện cũ được tái sử dụng, không là
phép đo mới. Cạnh liên quan không tự chứng minh đủ điều kiện thực hiện.

**Thiết kế đã chốt:** cây → mốc/giai đoạn → việc → điều kiện/thao tác/sau
làm; cạnh giữ provenance và phạm vi, forecast giữ clock/site/horizon. Kho
đã có trước → quan hệ còn thiếu → bổ sung nguồn có mục đích. Thiếu dữ liệu,
chưa kiểm, chưa extraction/nối, không áp dụng, không tương thích và xung
đột tách riêng. Không tự chuyển nhãn cùng chủ đề thành quan hệ đúng.

**Kết quả/quyết định:** chỉ cập nhật hợp đồng thiết kế trong kế hoạch và
README; chưa tạo graph hoặc thu nguồn, chưa đo cải thiện lời đáp. Không
chạy lại test/model/API cho thay đổi tài liệu. Baseline intent12 và hồi quy55
giữ nguyên; không gọi thiết kế này là đã đạt G4 hoặc đã thay chat.

**Tiếp:** lập bảng ánh xạ/độ sẵn có bằng chứng cho cả năm nhóm từ fact ID cũ;
kiểm nguồn/điều kiện của từng liên kết rồi nối nhu cầu intent vào bảng đó.
Đo mất ý/lạc việc/liên kết sai trên các câu đã khóa; sau đó G5 kiểm phương
án và G6 tổng hợp. [Chi tiết hợp đồng và gate](AGRO_WEATHER_DECISION_PLAN.md).

## Phạm vi bắt buộc phải giữ qua mọi lần bàn giao

**Yêu cầu người dùng xác nhận ngày 06/12/2026:** phát triển trả lời cho toàn bộ
công việc canh tác, không thu hẹp thành hỏi bón phân. Việc sửa lịch bón hiện tại
là một nhóm lỗi cụ thể của bộ máy dùng chung, không phải thay đổi đích dự án.
Các tình huống dưới đây là **yêu cầu đầu ra cần hỗ trợ/kiểm**, không phải ca đã
chạy hoặc khuyến nghị nông học đã được xác nhận.

| Nhóm công việc | Câu hỏi/tình huống cần hỗ trợ | Câu trả lời phải đối chiếu gì và đưa ra gì |
|---|---|---|
| Tưới và tiêu nước | Mai nóng, có cần tưới? Đang nhiều nước, cần thoát hay ngừng bổ sung? | Nhu cầu/điều kiện theo cây–giai đoạn, trạng thái đất/nước đã biết, mưa/nhiệt/RH/gió/bức xạ/ET0 phù hợp; phương án tưới/kiểm ẩm/thoát nước có điều kiện và thời điểm, không chỉ từ chối |
| Bón phân, tưới phân | Nguồn nêu đợt phù hợp 12–15 ngày; cây đang trước/trong/sau mốc, mai có mưa thì làm hay dời? | Đúng gốc tuổi, đúng quy trình/đợt, nhật ký đã có, mốc ngừng bón/thu hoạch, hướng dẫn trước/sau bón nếu có; kiểm các ngày/giờ khác và nói rõ lý do giữ/dời |
| Phun thuốc, quản lý sâu bệnh | Mai phun được không; gió/mưa/nắng có ảnh hưởng? | Mục đích và vật liệu phun, bằng chứng/nhãn phù hợp, điều kiện mưa–gió–nhiệt–ẩm thực có, khoảng tránh mưa/cách ly có nguồn; phương án giờ/ngày hoặc kiểm tra trước khi quyết định. Không tự biến vàng lá thành chẩn đoán hay tên thuốc/liều |
| Gieo, trồng, cấy | Trong 15 ngày tới có mưa lớn không, gieo lúc nào để giảm nguy cơ úng? | Forecast thực có và độ bất định theo hạn, khả năng thoát nước/trạng thái ruộng, điều kiện gieo/cấy của cây; cân nhắc giữ lịch/dời hoặc chuẩn bị thoát nước. Không kéo dài forecast ngắn thành đủ 15 ngày |
| Thu hoạch | Có mưa lớn, có nên thu sớm hay dời? Ruộng quá ướt thì xử lý lịch ra sao? | Cửa sổ thu/độ đạt thu theo nguồn, mục tiêu thu và dấu hiệu cây, cách ly vật tư nếu áp dụng, thời tiết và khả năng thao tác; so thu sớm/giữ/dời khi các điều kiện cho phép, không tự khuyên thu cây chưa đạt |
| Ứng phó nóng, mưa, gió và nhiều việc cùng lúc | Cây 13 ngày tuổi, mai 34°C; ưu tiên tưới, che, dời bón/phun hay công việc khác? | Đúng đại lượng nhiệt và điều kiện cây/giai đoạn từ nguồn, Weather đa biến và quan hệ giữa công việc; đề xuất ưu tiên có căn cứ, không trả một danh sách nhánh rời rạc |

**Giữ đúng ý nghĩa các ví dụ:** 34°C và mốc 12–15 ngày là ví dụ đầu vào người
dùng nêu, chưa phải ngưỡng cây hay lịch đã nhập kho. Nhiệt độ không khí dự báo
không phải “thân nhiệt cây”. Chỉ tính chênh lệch với khoảng nguồn khi cùng đại
lượng, thống kê, thời gian và phạm vi; chưa có thì vẫn mô tả forecast và hướng
dẫn chăm sóc phù hợp, không tự kết luận phải tăng một lượng nước cụ thể.

Tương tự, mưa dự báo không tự chứng minh đất đang úng hoặc phân sẽ mất bao
nhiêu. Cần đưa phương án thực hiện được từ thông tin có, kèm đúng điều kiện,
thay vì hai cực “chắc chắn làm được” hoặc “không đủ căn cứ” cho mọi câu.

### Hợp đồng dùng chung, không viết riêng mọi tình huống bằng if/else

Yêu cầu công việc → bối cảnh cây tính tự động ở thời điểm hỏi → truy xuất điều
kiện/thao tác/trước–sau theo nhu cầu → kiểm phương án giờ/ngày → tổng hợp câu
trả lời. Một câu có thể có nhiều việc; không để nhánh bón làm mất tưới hoặc ngược
lại. Lấy các biến Weather thực sự ảnh hưởng tới việc đó, không chèn bảng trống.

Khi đề nghị **làm / kiểm tra trước / dời / thực hiện sớm hơn**, phải ghi căn cứ
đã kiểm và thông tin nào còn có thể đổi lựa chọn. Với ngày mới, tính lại tuổi,
giai đoạn/mốc công việc và kiểm lại forecast/phạm vi nguồn; không chỉ chọn ngày
ít mưa. Giai đoạn từ nguồn khác được nối có điều kiện tương thích, không bắt
một bài phải có đủ tuổi, nhiệt, ẩm và mọi bước chăm sóc.

### Chống lệch phạm vi khi phát triển và báo cáo

- Trước sửa phần dùng chung, kiểm ảnh hưởng cả sáu nhóm trên; ghi cụ thể nhóm
  được sửa và nhóm chưa đo, không chỉ kể ví dụ bón phân.
- Giữ nguyên các câu/bản dự báo/nhãn hợp lệ đã có. Bộ 50+5 hiện hành là bộ
  regression đã khóa, **chưa chứng minh đủ mọi yêu cầu 15 ngày, phun, úng hoặc
  thu sớm**. Thiếu ca/nhãn nhóm nào phải ghi chưa đo, không coi là PASS.
- Bổ sung đánh giá khi tới giai đoạn cần nghiệm thu năng lực còn thiếu phải
  có mục đích và cohort phiên bản riêng; không thay lén bộ cũ hoặc mở thêm
  hàng loạt lượt chạy trong vòng sửa lời đáp này.
- Một vòng có thể tập trung sửa bón, nhưng không được viết “hoàn tất trợ lý
  canh tác” từ kết quả đó. Hướng kế tiếp vẫn là bộ chọn nguồn/lịch dùng chung,
  kiểm khác biệt theo từng công việc và không làm hồi quy nhánh đã có ích.

**Trạng thái lúc lập ma trận:** mới ghi yêu cầu, chưa chạy ca bổ sung. Đã được
cập nhật bởi [12 ca diagnostic đa việc](../../reports/development/20261206_multiwork_spray01/RESULTS.md)
ngày 06/12; không coi đó là các nhãn chuyên gia hoặc nghiệm thu đủ mọi yêu cầu.

## 06/12/2026 — Bước 4: chốt ưu tiên chung, không chạy theo keyword vừa nhắc

**Yêu cầu:** người dùng xác nhận ưu tiên dựa trên lỗi và tác động chung, không
đổi từ bón sang phun chỉ vì câu hỏi gần nhất. Đính chính thứ tự ở mục dưới
và report multiwork_spray01; giữ kết quả cũ, không sửa báo cáo đã khóa.

**Lỗi/dữ liệu:** trong 12 câu cũ, `water_work` hỏi chọn lúc; `heat_work` hỏi
“tưới hay che” nhưng work focus chỉ WATER; `spray_and_water` hỏi hai việc đồng
thời; `spray_near_harvest` có ngày thu làm bối cảnh. CARE rộng ở gieo/cấy.
Topic cùng xuất hiện không tự là yêu cầu thực hiện mọi việc. V8 đã sửa một
số lỗi vai trò bằng guard hẹp; chưa có contract hiểu mục tiêu chung. Đây là
quan sát code/input, không quy mọi topic rộng thành lỗi ngữ nghĩa lời đáp.

**Khó và chọn sửa:** một việc có thể là mục tiêu, điều kiện hoặc phương án
lựa chọn. Thêm nguồn riêng một việc không tự xử lý các quan hệ đó. Đóng
băng nhãn ý định bảy trường có quote/input hash; thêm `work-intent-audit`
vào evaluator hiện có, nhận candidate JSONL đã lưu, không chạy keyword mới
hoặc tự tạo dữ liệu cây/Weather. Missing/invalid giữ trong mẫu. Không dùng
nhãn làm bảng tra trong runtime hoặc sao nhãn ra candidate để tự đạt điểm.

**Đo/quyết định:** audit 12 câu đã lưu; 52 tests evaluator đạt. Không có ứng
viên nên agreement và cải thiện lời đáp null. Codex tác giả tự gán ý định,
không độc lập/gold chuyên gia/held-out. Sáu ca có phun không phải phân bố nhu
cầu thật; bón riêng chưa có nhãn ý định ở tập12. Ba module routing/dossier/
render trùng hash lượt V8; không cần phát sinh lời đáp/replay lại55 cho thay
đổi evaluator-only. Không gọi model/API/DB/Weather/E5/BGE. GO mốc đo, chưa GO
bộ hiểu yêu cầu, toàn G4 hoặc serving.

**Tiếp:** bản diễn giải mô hình có cấu trúc và validation trên packet đã lưu
→ chấm từng trường cùng12 (giữ55 riêng) → nối nhu cầu bằng chứng/so lời đáp
với V8 → bước5 phương án → bước6 tích hợp. Đánh giá hữu ích, đúng việc/điều
kiện và bỏ sót, không lấy độ dài làm gate. [Phương pháp, case IDs, gate và
đường dẫn kết quả](../../reports/development/20261206_shared_intent01/RESULTS.md).

## 06/12/2026 — Bước 4: ưu tiên phun, kiểm cả các công việc còn lại

**Yêu cầu và đổi thứ tự:** người dùng nhắc phun, tưới–tiêu, gieo/cấy, thu hoạch
và nóng quan trọng ngang bón. Không tiếp tục lấy first-phase bón làm việc kế
mặc định. Giữ công việc bón ở hồi quy, ghi cụ thể tình trạng từng nhóm.

**Lỗi/dữ liệu:** bộ 55 cũ có PEST nhưng không có câu hỏi riêng SPRAY. Lập 12
ca diagnostic mục đích rõ, cùng snapshot Weather/site/clock trước/sau, không
thay 55 cũ hay gọi là held-out/gold. V7 hỏi phun nước lại chọn bắt sâu/thối
gốc, phun phân lá chọn sâu bệnh; unknown phun mất Weather. Tiêu kéo thêm tưới,
chuẩn bị gieo kéo tỉa. Trong 134 practice record, application_method đều null:
IPM không chứa hợp đồng ứng dụng sản phẩm, thiếu dữ liệu không phải chỉ lỗi chữ.

**Vì sao khó:** cùng keyword “nước”, “thu”, “phun” có vai trò khác; ngày thu là
bối cảnh cho phun, không tự là yêu cầu hướng dẫn thu. Cách ly thuốc khác ngừng
bón. Forecast có số không chứng minh phù hợp với sản phẩm, và một khoảng ngày
không chứng minh đủ hạn 15 ngày. Cần chọn đúng vai trò mà vẫn cung cấp phần
Weather/quan sát người trồng dùng được, không cực đoan thành từ chối mọi câu.

**Sửa:** work_dossier phân chất phun bằng question_plan đã có, tách supporting
IPM với hướng dẫn ứng dụng, không chèn nhánh triệu chứng chưa hỏi/báo. Tính
lại ngày thu bằng resolver; giữ tưới trong câu nhiều việc. Work focus tách
tiêu/tưới và gieo/tỉa, ghi hạn hỏi. V8 hiển thị Weather ngay khi source phun
thiếu; không in nguồn rỗng hoặc lẫn ET0 vào phun. Raw Weather/corpus và route
chat phục vụ không đổi, không tự có ngưỡng/thuốc/liều/cách ly.

**Đo:** diagnostic V7→V8 10 đổi/2 nguyên văn, reference lệch vai trò theo policy
12→0; ca unknown có 5 Weather facts thay vì 0. Cùng 55 cũ: 53 nguyên văn,
hai câu bón chỉ bỏ bức xạ/ET0 không được hỏi; sources và số liệu chính nguyên.
786 tests đạt/1 skip; không cộng các lượt focused. Codex tác giả tự đọc 12
cặp: phun/tiêu/gieo đúng trọng tâm hơn về vai trò, chưa chứng minh phun an
toàn hoặc giờ tốt nhất; cấy/thu chưa tăng chất lượng quyết định, tưới/nóng
nguyên văn. Không có expert gold/điểm nông học, không inference/API/E5/BGE mới.

**Các điểm chưa đạt phải giữ:** sản phẩm phun chưa có rainfast/gió/PHI; dãy
4/5/6 lá trong ca cấy chưa được comparator xử lý đủ; thu sớm chưa so readiness
và phương thức; hạn gieo 15 ngày chưa bao quát, chữ nóng không làm forecast
29,6°C thành 34°C. Không lấy kết quả nhóm phun làm PASS các nhóm này.

**Quyết định/tiếp:** GO phần chọn bằng chứng offline, chưa toàn G4/serving.
Tiếp bằng chứng ứng dụng phun (bước 4), phụ thuộc context hình thái/readiness
cấy–thu của bước 3 rồi chọn nguồn bước 4. Sau đó bước 5 kiểm phương án theo
từng việc và hạn thực có, bước 6 tích hợp. First-phase bón không quay lại đầu
hàng chỉ vì dễ sửa hơn. [Báo cáo và ma trận từng việc](../../reports/development/20261206_multiwork_spray01/RESULTS.md),
`diagnostic_inputs/`, `before01/`, `after03/`, `regression03/`, `paired_metrics.csv`,
`paired_audit.json`, `review.jsonl`, `PAIR_EXAMPLES.md`, `tests01.xml`, manifest.

## 06/12/2026 — Bước 4: thông tin hữu ích trước, không lấy số từ làm gate

**Người dùng sửa tiêu chí:** vấn đề là lời đáp lan man/không giúp việc đang
hỏi, không phải tự thân câu dài. Ghi nhớ cho các lượt sau: đánh giá thông tin
dùng được, đúng việc/điều kiện, bỏ sót và ngoài trọng tâm; số từ chỉ mô tả.
Không coi thêm nội dung là tốt nếu chưa giúp câu hỏi chính.

**Lỗi và dữ liệu đã kiểm:** `rau_muong-06` có sẵn kiểm phân hữu cơ trong
inventory nhưng bị budget hai lịch bỏ mất; `xa_lach-06` bị loại nhầm ngữ cảnh
kiểm vật tư chung do nhãn mô tả hệ trồng; `rau_muong-07` có role
drainage_channels nhưng bị lọc vì câu không chứa từ mưa. Đính chính giả thuyết
trước “cả ba ngoài inventory”. Dữ liệu nguồn đã có; tăng K/crawl không sửa
trực tiếp các lỗi nối/chọn này. Scope generic không chứng minh crop-specific.

**Cách sửa, vì sao khó:** tách điều kiện vật tư khỏi lịch thực hiện, giữ vai
trò phòng ngừa khác phục hồi. Chỉ mở ngữ cảnh tập huấn generic có metadata
và role rõ, vẫn pending; sai hệ có kiểu/cách trồng vẫn loại. Bổ sung record
chỉ từ tài liệu đã truy xuất trong cùng kho; giữ original dossier/Weather.
Một ý nhắc hồ sơ trùng phụ thuộc lịch sử đã có được bỏ kèm lý do trong trace.
Không sửa bộ truy xuất canonical phục vụ; file đó cuối lượt khớp byte trước.

**Đo:** cùng 55 câu V6→V7, 3 đổi/52 nguyên văn; ba kiểm hiện diện thông tin
0→3, reference cũ còn đủ/đúng và Weather giữ 55/55. Codex tác giả tự rà ba
cặp thấy thông tin hỗ trợ liên quan được phục hồi, không coi là nông học đã
được chuyên gia kiểm. Giờ bón/hoãn 6 giờ và khả năng che gió chưa giải quyết
trọn do snapshot forecast còn thiếu. 774 tests đạt, một skip, không phải
accuracy. Không inference/API, không Weather/E5/BGE/K mới.

**Phạm vi và quyết định:** GO phần nối/chọn trong nháp offline; chưa toàn G4
hoặc serving. Hai câu bón và một câu chuẩn bị mưa đổi; các nhóm còn lại giữ
hồi quy, chưa đo chất lượng mới cho phun/gieo/nóng/thu sớm. Không chặn serving
chỉ vì dài; còn dependency lịch sử, phương án và tích hợp thực sự.

**Dẫn chứng:** [báo cáo và giới hạn](../../reports/development/20261206_useful_work_evidence01/RESULTS.md),
`evaluation03/`, `work_records.jsonl`, `paired_audit.json`, `paired_metrics.csv`,
`review.jsonl`, `PAIR_EXAMPLES.md`, `tests01.xml` và manifest cùng thư mục.
**Tiếp:** kiểm first-phase theo lịch sử để không thành bón lại (bước 4), rồi
bước 5 so phương án giờ/ngày với tuổi, Weather và điều kiện đã tính lại; bước
6 tổng hợp và kiểm chat. Giữ toàn bộ phạm vi công việc trong ma trận ở trên.

## 06/12/2026 — Bước 3: cầu nối ghi chú hội thoại vào lịch có nguồn gốc

**Lỗi/dữ liệu:** vòng trước cần caller nhập FieldObservations; raw dialogue
đã giữ đoạn người dùng nói nhưng không có clock của từng ghi chú. Đọc lại
“hôm qua” theo clock mới có thể đổi ngày bón. `actual5-1` tái dùng trong probe
riêng để kiểm nối đoạn ngày bón/kế hoạch thu vào phép tính mà không đổi nguồn
và Weather. Đây không là thiếu dữ liệu RAG hoặc bằng chứng đổi K.

**Đã làm ở subsystem context:** `care_dialogue(..., reference_time=...)` ghi
calendar_reports có ID/quote/clock/scope; service truyền clock vào đường lưu
trace đã có kiểm ownership. `dialogue_work_context` chỉ tạo view lịch cho
resolver ngày; không đưa cờ đất/lá/bệnh hoặc quyền thực hiện vào Engine.
V5 nhận dialogue_state tùy chọn, dùng ngày đã nói, hỏi đúng phần thiếu năm,
không hỏi lại unknown/chưa thúc đầu. Ghi chú legacy thiếu clock không được
gán lại vào ngày hôm nay. Nhiều việc cùng đoạn chưa tách được giữ mơ hồ,
không mặc định tưới + bón chỉ là bón.

**Vì sao khó:** cần phân biệt việc đã làm, chưa làm, dự định/giả định; ngày
lượt nói với ngày dự báo; raw report với expert/field truth; cây/ruộng cũ với
phạm vi đang hỏi. Câu “25/11” không đủ năm, hai ngày thu không được chọn một
ngày cho tiện. Chỉ giải quyết ngữ pháp lịch hẹp dùng chung, chưa có bộ hiểu
ngôn ngữ mở; không viết bảng khuyến nghị theo từng cây × thời tiết.

**Đo:** cùng 50+5 frozen case: 0 đổi văn bản so v4, 55 giữ nguồn/Weather và
điều kiện. Không chấm lại nội dung câu nguyên văn. Probe riêng có protocol,
10/10 expectation phần mềm qua; renderer cũ bỏ qua cùng packet hội thoại,
v5 đọc nó. Cờ thiếu sai cho trường đã cung cấp 10→0, đơn vị fact × trường
trong probe, không phải số câu hoặc điểm chuyên gia. Gồm ngày rõ, clock kế
thừa, thiếu năm, chưa làm, giả định, khác ruộng, unknown rút lại ngày cũ,
đúng thúc đầu thay lần gần nhất, hai ngày thu và ngày sai. 748 tests đạt,
1 bỏ qua; các lần focused có chồng tập, không cộng.

**Lượt lỗi giữ lại:** protocol probe đầu bị PowerShell đổi dấu Việt thành
dấu hỏi khi gửi inline Python; không sửa file đã chạy, tạo protocol02 UTF-8.
Lượt chấp nhận là dialogue_probes03 khớp code cuối. Chi tiết và raw failure
trong report. Không bịa nhãn để bù lỗi input hoặc tính vào kết quả đúng.

**Quyết định:** GO offline cho cầu nối lịch trong phạm vi hỗ trợ. Chưa đạt
toàn G3, hiểu mọi câu nông dân hoặc chất lượng nông học. Trace serving có
metadata mới, nhưng adapter/v5 chưa thay đáp án serving. Kiểm ngữ pháp ngày
ở tưới/phun/gieo/cấy/tiêu không chứng minh chọn được giờ phun, gieo 15 ngày,
thu sớm hay lượng tưới. Weather và toàn bộ kết quả E5/BGE/K giữ nguyên.

**Bước tiếp chính thức: bước 4 — chọn bằng chứng theo bối cảnh đã kiểm.**
Phân biệt lịch khớp/chưa tới/đã qua/cần dữ kiện, giữ giới hạn trước thu và
nhánh tưới + bón, không trộn quy trình hoặc biến khớp ngày thành đã đủ mọi
điều kiện. Phục hồi thông tin vật tư/phòng ngừa có nguồn nhưng chưa được
inventory sử dụng. So trước/sau cùng 55 câu và packet hội thoại riêng;
ghi rõ thông tin mất, lạc đề, từ chối sai và nhánh giữ/bỏ. Bước 5 kiểm phương
án ngày giờ và bước 6 tổng hợp/nghiệm thu vẫn là phụ thuộc sau đó. Không
quay lại mở rộng parser lịch hoặc đổi nhãn vô hạn để né chọn bằng chứng.

**Bằng chứng:** [report](../../reports/development/20261206_dialogue_work_context01/RESULTS.md),
[protocol](../../reports/development/20261206_dialogue_work_context01/dialogue_probes_protocol02.json),
[kết quả probe](../../reports/development/20261206_dialogue_work_context01/dialogue_probes03/summary.json),
[trước/sau](../../reports/development/20261206_dialogue_work_context01/DIALOGUE_EXAMPLES.md).

## 06/12/2026 — Bước 3: dùng được ngày công việc và kế hoạch thu đã báo

**Lỗi/dữ liệu:** helper v3 bỏ qua `FieldObservations.days_to_harvest` đã tồn tại,
luôn đánh dấu thiếu ngày thu. Cờ biết lịch sử không mang ngày để tính sau bón.
`xa_lach-06` dùng phase đợt hai và khoảng sau thúc đầu trong nguồn/canonical
timing, nhưng hỏi lần gần nhất. Đây là thiếu đường dùng dữ liệu/gốc thời gian,
không phải thiếu bài báo, embedding hoặc một K lớn hơn.

**Đã làm:** schema nhận sự kiện công việc có ID/ngày/loại/đợt và ngày thu dự
kiến tùy chọn; resolver ở `work_dossier.py` tính sau thúc đầu/sau lần trước,
neo `days_to_harvest` tại ngày báo, tính lại cho từng ứng viên. Phát hiện ngày
mâu thuẫn, báo cáo sau clock, sự kiện sau ngày báo; không tự lấy min/max cho
hai lần cùng ghi là thúc đầu. Renderer v4 dùng phép tính và không hỏi lại ngày
đã có. Đây là reported context, không là chuyên gia xác minh/cho phép thao tác.

**Đo:** cùng 50+5 case không có field context: một câu đổi hỏi đúng thúc đầu,
54 nguyên văn, nguồn/điều kiện/Weather của 55 cặp giữ nguyên. Không gán điểm
chất lượng mới cho câu nguyên văn. Probe riêng có protocol: cùng câu hỏi,
nguồn/Weather/clock, chỉ thêm context giống nhau cho renderer v3 và v4; 6/6
kiểm hành vi qua. Cờ thiếu sai cho trường đã cung cấp 11→0, đơn vị fact ×
trường trong sáu probe, không phải 11 câu. Có ngày thúc đầu 25/11 thì đầu
06/12 tính được 11 ngày; ngày thu dự kiến 08/12 thì còn 2 ngày. Đây là dữ kiện
probe, không bịa ngày thu thật cho case gốc. 699 tests đạt, 1 bỏ qua; sau thêm
CLI evaluator kiểm tập trung 120 đạt, có chồng tập, không cộng số kiểm.

**Vì sao khó:** cần phân biệt dữ liệu ngày có thể tính từ lời báo với tình
trạng ruộng chưa được xác minh; không bắt mọi thông tin người trồng nói phải
thành expert gold mới tính ngày, nhưng cũng không dùng phép tính này cấp quyền
bón/phun. Mốc thúc đầu khác lần bón gần nhất; ngày thu dự kiến không chứng minh
cây đã đủ thu. Ngày sự kiện giữ được qua các ứng viên, trạng thái lá/đất không
được tự giữ nguyên cho tương lai.

**GO phần đối chiếu ngày offline; chưa GO cả G3 hoặc serving.** Bộ 55 chưa có
context thực nên không chứng minh tư vấn chung tốt hơn. API nhận thêm sự kiện
các nhóm việc nhưng chỉ phép tính lịch bón/trước thu đã được nối; không nghiệm
thu phun, gieo 15 ngày, thu sớm hoặc tính lượng tưới. Weather/RAG nguồn giữ nguyên.

**Bước tiếp chính thức:** vẫn bước 3, nối báo cáo có chủ sở hữu trong
`chat/context.py::care_dialogue` (đã có đoạn fertilization_history/harvest_plan)
vào typed context có ngày/loại mốc/phạm vi/đoạn gốc. Hiện chúng cố ý là ghi chú
chưa xác minh, chưa được chuyển vào FieldObservations; vòng này chưa thay
ranh giới đó hoặc thêm DB/UI nhật ký. Gate: không hỏi lại thông tin đã biết,
không nhập nhầm cây/ruộng/clock, giữ mơ hồ/conflict, không nâng lời báo thành
expert truth. Sau đó bước 4 chọn bằng chứng từ context, bước 5 kiểm phương án,
bước 6 viết và nghiệm thu đáp án. Không quay lại thêm nhãn lời đáp.

**Bằng chứng và lệnh:** [report](../../reports/development/20261206_work_context01/RESULTS.md),
[protocol hồi quy](../../reports/development/20261206_work_context01/protocol.json),
[protocol probe](../../reports/development/20261206_work_context01/context_probes_protocol.json),
[kết quả probe](../../reports/development/20261206_work_context01/context_probes01/summary.json).
Lệnh mới `python -m pipelines.development_evaluation work-context-probes` với
protocol và output mới. Mỗi cập nhật tiếp phải nói rõ bước và phần việc theo
quy tắc mới trong `AGENTS.md`.

## 06/12/2026 — Tách căn cứ lịch, chưa đủ để chọn lịch cho ruộng

**Lỗi quan sát:** `actual5-1/2/4/5`, `ngo-06`, `cai_cuc-06`, `xa_lach-06`,
`rau_muong-06` còn đặt nhiều mốc cạnh nhau. Với ngò, 17–20 DAS, 10–15 ngày
sau thúc đầu, 1–2 lá thật và ngừng đạm trước thu có vai trò/gốc khác nhau.
Không thể chọn hoặc cộng các lịch chỉ từ tuổi. Một PDF chứa nhiều phần/cây,
nên cùng file/version không là bằng chứng cùng quy trình.

**Đã làm:** helper `_work_schedule_choices` giữ source/version/locator và phân
loại từng căn cứ: tuổi, sau sự kiện, đợt đầu, trước thu, hướng dẫn khác; ghi
đúng ngày đầu/đợt trước còn thiếu. Đối chiếu lá thật hiện nhập khi cùng ngày,
không mang nguyên quan sát sang ngày khác. Không suy protocol join, xác nhận
điều kiện ruộng hoặc quyền thực hiện từ các bản ghi này. Giữ nguyên tất cả
nguồn/điều kiện/Weather của bản nháp trước; không sửa serving.

**Đo:** cùng 50+5 case và input/clock/snapshot đã seal, so với focus01 và cùng
baseline phục vụ. 8 câu đổi, 47 nguyên văn; nguồn/điều kiện/Weather giữ nguyên
ở 55 cặp. 687 software tests đạt, 1 bỏ qua. 0/55 có trường quan sát lá thật:
đối chiếu lá mới chỉ có bằng chứng fixture, không là chất lượng farmer QA.
Codex tác giả rà delta tám câu: vai trò rõ hơn nhưng vẫn chưa chọn được một
lịch, dài thêm 38–49 từ/câu; ghi được/mất, không công bố tốt hơn. Lượt đầu
thêm 63–103 từ bị loại; giữ artifact và test lỗi fixture/lần sửa trong report.

**Vì sao khó và điều rút ra:** schema chưa có nhật ký các đợt bón/quy trình
đang theo. Không thể suy ngày đã bón từ tuổi hoặc ngày thu chỉ từ khoảng thu
của nguồn. Hợp đồng nguồn đã tốt hơn để code xử lý, nhưng thêm nhãn không
giải quyết quyết định thực và còn làm dài lời đáp. Đây là giới hạn hiện thực
đã quan sát, không là lý do tự mở thêm K/model/bài báo.

**Quyết định:** giữ hợp đồng đối chiếu offline; NO-GO thay chat hoặc nhận chất
lượng đầu ra tăng. Không mất phần tưới ở câu nhiều việc; các câu dịch hại/thu
hoạch/ứng phó mưa không đổi văn bản. Gieo/trồng không có task case trong bộ này;
chưa nghiệm thu outlook 15 ngày, chọn giờ phun hay thu sớm. Không dùng kết quả
bón để tuyên bố đủ các nhóm.

**Bước tiếp chính thức, thay các “next” cũ:** tiếp tục bước 3 của kế hoạch:
nối lịch sử công việc/ngày thu/quy trình với nguồn, phân biệt biết/thiếu/khác
gốc, không hỏi lại dữ liệu đã cung cấp. Sau đó bước 4 chọn bằng chứng và bước
5–6 kiểm phương án rồi tổng hợp. Gate và cách đo từng phần ở
[report hiện hành](../../reports/development/20261206_work_schedule_choices01/RESULTS.md#thứ-tự-tiếp-theo-và-dấu-hiệu-xong).
Chưa đánh dấu các gate toàn dự án xong. Weather giữ baseline; không gọi API,
train hoặc chạy lại E5/BGE. Không tiếp tục vòng thêm nhãn để né bộ chọn lịch.

**Bằng chứng:** [protocol](../../reports/development/20261206_work_schedule_choices01/protocol.json),
[audit](../../reports/development/20261206_work_schedule_choices01/paired_audit.json),
[cặp trước/sau](../../reports/development/20261206_work_schedule_choices01/PAIR_EXAMPLES.md),
[review](../../reports/development/20261206_work_schedule_choices01/review.jsonl).

## 06/12/2026 — Vì sao lời đáp canh tác vẫn khó tổng hợp

**Mục tiêu người dùng:** câu trả lời giúp biết nên cân nhắc làm gì, khi nào,
vì sao theo Weather và nguồn cây; có việc trước/sau liên quan. Không chỉ liệt kê
đoạn văn, không mặc định từ chối khi thiếu một trường dữ liệu.

### Dữ liệu → lỗi đầu ra → cách sửa đúng tầng

| Vấn đề đã thấy | Dữ liệu/bằng chứng cụ thể | Vì sao khó và ảnh hưởng tới câu trả lời | Hướng sửa, chưa phải kết quả đã đạt |
|---|---|---|---|
| Nhiều lịch bón đúng chủ đề nhưng không cùng quy trình | `ngo-06`, `actual5-1/2/4/5`: có mốc 17–20 ngày sau gieo, 10–15 ngày sau lần thúc đầu, dấu hiệu 1–2 lá thật và ngừng đạm trước thu | Các mốc có điểm bắt đầu khác nhau. Cùng cây và từ khóa “bón” không đủ chứng minh chúng thuộc một lịch; ghép hết làm dài và có thể gợi ý sai đợt | Nhóm theo nguồn/quy trình, đợt, mốc và prerequisite; chỉ chọn khi có căn cứ. Hỏi thông tin phân biệt lịch, không bịa ngày bón trước |
| Tuổi cây không xác nhận toàn bộ tình trạng ruộng | `actual5-1`: 15 DAS tại clock lưu, ngày 06/12 trong khoảng chọn là 16 DAS; lịch nguồn 17–20 DAS chưa tới | Số ngày tính được nhưng lá thật, lần bón trước, độ ẩm đất chưa được xác nhận. Không thể suy chúng từ tuổi để tự hoàn thiện lịch | Tính tuổi tự động, dùng giai đoạn/mốc nguồn đúng phạm vi; lấy quan sát hoặc nhật ký chỉ cho điều kiện thực sự quyết định phương án |
| Có dữ liệu trong kho nhưng code đọc thiếu | Vòng đầu chỉ đọc 57 bản ghi tuổi/giai đoạn; mở inventory cho thấy 134 fact chăm sóc có cấu trúc | Truy xuất nhiều đoạn không chữa đường đọc bỏ mất chỉ dẫn. Bản thân việc thêm nguồn cũng chưa giải quyết chọn nguồn nào áp dụng | Sửa loader/quan hệ dữ liệu trước; kiểm nguồn và điều kiện. Đã mở inventory, chưa hoàn tất mọi liên kết |
| Nguồn văn xuôi và metadata chưa tương đương | `xa_lach-05` còn nhánh mới cấy/bệnh; `actual5-3` từng kéo hướng dẫn hỗ trợ nảy mầm; `rau_muong-07` từng kéo xử lý sau ngập | Điều kiện có ở câu văn nhưng chưa đủ trường chuẩn để máy phân biệt chuẩn bị/đã xảy ra. Lọc quá ít gây lạc đề; lọc quá mạnh mất thông tin | Chuẩn hóa sự kiện/điều kiện cùng locator; chưa biết thì giữ tham khảo có điều kiện hoặc hỏi, không coi là sai hoàn toàn hay sự kiện đã xảy ra |
| Thông tin quan trọng chưa vào dạng chỉ dẫn được bộ nháp sử dụng | `xa_lach-06`, `rau_muong-06`: thông tin vật tư từ baseline chưa được phục hồi đầy đủ; `rau_muong-07`: còn thiếu phòng ngừa thông rãnh | “Kho không có” và “pipeline chưa sử dụng được” là hai lỗi khác nhau. Tăng K hay thêm cảnh báo có thể không sửa được | Đối chiếu fact/đoạn đã có với inventory trước khi thu thập thêm; giữ ràng buộc vật tư/phòng ngừa quan trọng |
| Nguồn chưa tách quan hệ chăm sóc sau việc | Audit inventory: 134 structured-care facts, 0 trường `aftercare` trực tiếp; một số có sự kiện tương đối | Không được biến tưới chung thành “sau bón cần tưới”, hoặc gom các bước từ hai quy trình khác nhau thành một quy trình mới | Trích quan hệ trước/sau từ đoạn nguồn phù hợp, giữ sự kiện/đối tượng/điều kiện; ghi thiếu khi chưa có, vẫn trả lời phần có căn cứ |
| Có con số môi trường nhưng chưa đủ nghĩa để so forecast | Audit 38 projection môi trường: tất cả chưa cho phép so forecast/chưa qua review và thiếu hợp đồng đo đầy đủ; 30 không có khoảng số | Khoảng nhiệt chung không tự là ngưỡng stress ở cây 13 ngày. Cần đúng đại lượng khí/đất, thống kê, khoảng thời gian, giai đoạn và phạm vi | Giữ thông tin tham khảo, bổ sung định nghĩa đo/phạm vi từ nguồn; không tự bật cờ hoặc đổi RH thành độ ẩm đất. Không vì thế từ chối toàn bộ tư vấn |
| Dời lịch có thể khớp tuổi nhưng thiếu Weather | `actual5-1/4`: ngày 07–08/12 khớp riêng tuổi 17/18 nhưng không đủ tổng mưa; ngày 06/12 có 4 mm trong cả ngày, mưa 10–15 giờ | Ngày ít dữ liệu không phải ngày ít mưa. Tổng ngày không cho biết mọi giờ đều mưa, và không cho biết đất đã nhận đủ nước | Kiểm lại tuổi và coverage từng phương án; chỉ đề nghị lịch có căn cứ thích hợp, tách điều biết/thiếu; không tự hoãn cả ngày |
| Rút gọn mất ý; giữ mọi ý lại quá dài | Vòng nháp đầu giới hạn hai chỉ dẫn làm mất phase/mốc; phục hồi mốc ở vòng sau làm phần thân dài hơn | Đây là bài toán chọn và tổng hợp bằng chứng, không chỉ đổi nhãn chữ. Ngắn hơn không đảm bảo hữu ích hơn | Kết luận công việc trước; giữ số/điều kiện quan trọng, gom phần trùng có citation, các lịch khác là đối chiếu; không cắt cơ học |

**Phân biệt mức chắc chắn:** dữ liệu và case ở bảng là quan sát từ artifact đã
lưu. Nhận định “cần nhóm theo quy trình/điều kiện để tổng hợp tốt hơn” là chẩn
đoán thiết kế có căn cứ, còn phải đo bằng lời đáp. Chưa chứng minh một model
LLM mạnh hơn, KAG, thêm Top-K hay thêm dữ liệu bất kỳ sẽ tự giải quyết các lỗi.

Đối chiếu dữ liệu bảng tại [audit inventory](../../reports/development/20261205_work_conditions01/inventory_audit.json),
[hồ sơ nguồn/tuổi/Weather](../../reports/development/20261205_work_conditions01/evaluation03/dossiers.jsonl)
và [trace đáp án mới](../../reports/development/20261205_work_answer_focus01/evaluation04/answers.completed.jsonl).
Các con số là trạng thái của snapshot này; nếu kho thay đổi, audit lại rồi ghi
mốc mới, không mặc định các khoảng trống vẫn còn hoặc đã được giải quyết.

### Những lần sửa vừa qua cho thấy gì

Đọc [vòng dựng nháp](../../reports/development/20261205_work_answer_draft01/RESULTS.md)
và [vòng sửa lựa chọn](../../reports/development/20261205_work_answer_focus01/RESULTS.md)
để lấy số liệu và mẫu số chính thức. Lần sau so cả baseline phục vụ đã lưu và
bản nháp trước, cùng input/clock/knowledge/Weather, không thay đối chứng giữa chừng.

- Vòng mở inventory tăng độ phủ tham chiếu; chưa phải chất lượng đáp án tăng.
- Vòng nháp đầu có cả câu tốt lên và câu kém đi; đã giữ các lỗi đó trong báo cáo.
- Vòng tập trung sửa được bảy biểu hiện lỗi đã chỉ ra; 0 quay lại nguyên baseline
  để tính cải thiện. Tuy vậy các câu nhiều lịch bón vẫn có điểm được/mất.
- Nhãn nội dung là **Codex tác giả tự rà development**, không blind, không độc
  lập, không expert gold. Ba mươi câu không đổi văn bản không được tính là ba
  mươi lần chấm nội dung mới. Test phần mềm không thay điểm nông học.

**Quyết định hiện hành:** giữ sửa lỗi trong nhánh nháp; chưa tích hợp phục vụ.
Không tuyên bố “câu trả lời tốt nhất” hay tăng năng suất/tiết kiệm phân từ bằng
chứng này. Không sửa báo cáo thí nghiệm đã seal để làm kết quả đẹp hơn.

### Dữ liệu cần tổ chức để hướng tới câu trả lời tốt hơn

Không bắt một tài liệu có đủ tất cả các trường. Có thể nối nguồn định nghĩa
giai đoạn với nguồn điều kiện/chăm sóc khi cùng đối tượng và phạm vi tương
thích; mối nối phải có căn cứ, không chỉ cùng nhãn “cây con”.

Hồ sơ tối thiểu cho mỗi phát biểu/công việc cần chỉ ra: cây/mục tiêu/hệ trồng,
nguồn và locator, gốc thời gian/đợt/quy trình, điều kiện áp dụng, thao tác, ràng
buộc trước/sau nếu nguồn có, đại lượng Weather cần dùng và trạng thái kiểm được/
còn thiếu/không phù hợp. Trường không có giữ thiếu; không điền bằng suy đoán.

Kết quả mong đợi: tự lấy bối cảnh đã có → chọn nguồn/lịch có thể áp dụng → kiểm
tuổi/Weather ở khoảng hỏi → đề xuất hoặc thông tin hữu ích ngắn → căn cứ và
điều kiện liên quan → chỉ hỏi thông tin còn thiếu có thể đổi lựa chọn. Nguồn
chưa đủ cho lượng tưới không ngăn trả lời giờ mưa hoặc hướng dẫn quan sát có nguồn.

### Đoạn có thể dùng khi viết báo cáo

“Khó khăn của hệ thống nằm ở việc chuyển bằng chứng không đồng nhất thành
khuyến nghị đúng điều kiện. Các tài liệu có thể sử dụng mốc sau gieo, sau cấy,
sau lần bón trước hoặc trước thu hoạch; thông tin giai đoạn, thao tác và điều
kiện môi trường thường nằm ở các đoạn hoặc nguồn khác nhau. Vì vậy, truy xuất
đúng chủ đề chưa đủ để xác định một lịch canh tác phù hợp. Hệ thống cần giữ
nguồn và điều kiện của từng phát biểu, kiểm tính tương thích khi nối bằng
chứng, đồng thời đối chiếu tuổi cây và dữ liệu dự báo đúng khoảng thời gian.
Các kết quả hiện có cho thấy một số lỗi được xử lý trên bộ development; chưa
đủ để khẳng định độ đúng nông học độc lập hoặc một phương án tối ưu tổng quát.”

Đoạn trên mô tả phương pháp/giới hạn; khi đưa vào báo cáo phải kèm đúng phiên
bản kết quả, case và phạm vi đánh giá, không nhận đã hoàn tất các bước còn thiếu.

## Quy tắc ghi cho mọi vòng sau

Trước sửa, đọc trạng thái hiện hành và báo cáo liên kết; kiểm artifact còn hợp
lệ, không chạy lại phần đã làm chỉ vì không nhớ. Sau sửa thêm một mục ngày/
vòng mới ở đây; không xóa các nhận định cũ. Nếu kết luận cũ bị bác bỏ, ghi rõ
đã thay bởi mục nào, bằng chứng mới là gì.

Mỗi mục sau dùng cùng cấu trúc:

1. Người dùng cần gì; lỗi nhìn thấy trong câu trả lời nào, case ID nào.
2. Dữ liệu thực tế: có gì, thiếu gì, mâu thuẫn gì, field/span/hash/đường dẫn.
3. Vì sao khó: lỗi dữ liệu, nối nguồn, truy xuất, kiểm phương án hay diễn đạt;
   tách quan sát đã kiểm khỏi giả thuyết nguyên nhân.
4. Chọn sửa gì, vì sao đúng tầng; điều kiện hoặc phương án đơn giản đã xét.
5. Evaluator, bộ câu hỏi/clock/snapshot, baseline, định nghĩa chỉ số và mẫu số;
   nguồn nhãn/người hoặc model chấm thực dùng, các case chưa chấm.
6. Kết quả và hồi quy, ví dụ nguyên văn trước/sau, đường dẫn bằng chứng;
   giữ phần chưa tốt, không lấy tests/độ phủ/độ dài thay chất lượng đáp án.
7. Giữ/bỏ/chưa áp dụng, có đổi serving không, và việc kế tiếp cùng điều kiện xong.

Trong trả lời tiến độ cho người dùng chỉ cần: **đã làm → lý do quan trọng → tác
động thực tế đã đo → còn mắc → làm gì tiếp**, dẫn link nhật ký/báo cáo. Không
chép toàn bộ giới hạn vào mỗi lượt, không để người dùng phải nhắc lại lý do cũ.


## 06/12/2026 — Bước 4: hướng dẫn lệch mốc chỉ còn vai trò đối chiếu

- **Lỗi nhìn thấy:** `ngo-06`, `actual5-1/2/4/5` đã biết tuổi chưa tới 17–20
  DAS nhưng vẫn bày nguyên hướng dẫn đó cạnh các lịch khác. Probe
  `relative_clock_inherited` mới bốn ngày sau thúc đầu cũng còn nguyên hướng
  dẫn 10–15 ngày. Vì thế tính đúng context chưa đủ để lời đáp đúng trọng tâm.
- **Dữ liệu đã kiểm:** tuổi và thời điểm trong dossier đóng băng; reference
  HCM có khoảng DAS, reference Hưng Yên có clock sau thúc đầu và mốc lá riêng;
  không thể dùng cùng PDF làm khóa nối quy trình. Chưa rõ nhật ký không chứng
  minh chưa bón; thiếu nguồn aftercare/vật tư có cấu trúc vẫn là thiếu thật.
- **Khó khăn:** bộ chọn phải dùng bằng chứng để loại một phương án cụ thể,
  đồng thời giữ thông tin có ích khi chưa biết lịch, giữ cutoff và công việc
  song song. Lọc mọi unknown sẽ lại tạo câu từ chối; giữ mọi instruction sẽ
  làm người đọc hiểu các lịch thành nhiều lần phải làm.
- **Sửa chọn lọc:** `farmer_answer.py::_select_work_evidence` phân vai full
  instruction + conditions hoặc comparison-only, chỉ suppress khi có mismatch
  tuổi/sau sự kiện/lá cùng ngày đã xác định. Unknown/cắt ranh vẫn conditional;
  cutoff tách riêng và không được tính thành một lịch bón khác. Nguồn/điều
  kiện nguyên bản vẫn trong trace, lý do và citation của mismatch vẫn trong
  câu trả lời. Không đổi K, kho hay phục vụ.
- **Đo:** cùng 55 câu/clock/snapshot so V5, 7 đổi/48 nguyên văn; năm khối nguyên
  hướng dẫn chưa tới tuổi giảm 5→0, source set và Weather giữ 55/55. Mười probe
  hội thoại dùng cùng packet cho cả hai renderer: 11 khối lệch mốc→0, cờ thiếu
  sai với dữ kiện đã có vẫn 0. Probe là kiểm phần mềm, không tăng bộ câu gold.
- **Rà câu:** Codex tác giả tự rà năm câu rõ hơn về lịch áp dụng nhưng vẫn dài;
  hai câu `xa_lach-06`, `rau_muong-06` chỉ đổi nhóm trước thu, thêm 11 từ, chưa
  chứng minh tốt hơn. Không thấy mất thêm source/Weather, chưa phải bảo đảm
  ngữ nghĩa/nông học. Còn mất ý vật tư/phòng ngừa đã ghi trước, chưa sửa vòng này.
- **Phạm vi:** actual5-4 giữ tưới + bón. Hồi quy có 8 WATER, 9 FERT, 5 RAIN,
  5 WIND, 5 HARVEST, 5 PEST (tag chồng); HARVEST giữ baseline. Không có phép đo
  chất lượng mới cho gieo/phun/nóng; fixture phần mềm đa việc không thay nhãn.
- **Quyết định:** GO bộ chọn vai trò trong nháp offline, NO-GO serving/toàn G4.
  Giữ Weather riêng, không inference/API hay quota. Không gọi là best answer.
- **Bằng chứng:** [báo cáo](../../reports/development/20261206_context_evidence_selection01/RESULTS.md),
  `evaluation03/`, `dialogue_probes02/`, `paired_metrics.csv`, `review.jsonl`,
  `PAIR_EXAMPLES.md`, JUnit và manifest trong cùng thư mục.
- **Tiếp:** vẫn bước 4, nối các claim đã truy xuất nhưng ngoài inventory, giữ
  phạm vi/điều kiện và kiểm first-phase không biến thành bón lại; so cùng 55 câu
  về mất/khôi phục thông tin. Sau đó bước 5 kiểm phương án, bước 6 tổng hợp và
  đánh giá tích hợp. Không quay lại mở thêm ngày/parser hoặc Top-K.

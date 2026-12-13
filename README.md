# Agro-weather Decision Engine

## Phạm vi bản mã nguồn trên GitHub

Git theo dõi mã backend/frontend, pipeline Weather và RAG, mã huấn luyện/đánh giá, cấu hình đã rà soát, kiểm thử, tài liệu và địa lý tĩnh. `.env.example` chỉ là mẫu; tạo `.env` riêng trước khi chạy theo hướng dẫn bên dưới. Bản nguồn không kèm khóa API, mật khẩu thực, dữ liệu GRIB/NetCDF, tài liệu RAG tải về, chỉ mục, tensor/trọng số, cache, thư mục runtime hoặc bản sao lưu. Cấu hình biên tập/duyệt nguồn trong `configs/rag_sources/` là đầu vào có phiên bản, khác corpus và index được sinh cục bộ.

Các đường `reports/`, `outputs/` và gói chuyển giao trong phần lịch sử là hồ sơ thực nghiệm trên máy nghiên cứu, không nằm trong bản clone GitHub. Mã tạo/đo nằm trong `pipelines/`, `training/`, `kaggle/`; cần chuẩn bị dữ liệu và artifact theo hợp đồng để tái chạy. Clone mã nguồn không tự khôi phục cơ sở dữ liệu, chỉ mục RAG hoặc model đang phục vụ. Kết quả nghiên cứu được tổng hợp có chọn lọc trong `docs/`; không đẩy toàn bộ đầu ra thí nghiệm lên Git.


## 13/12 — Bước 6: giám sát máy, container, worker, Weather và RAG/AI

Phạm vi hiện hành của `/admin/monitoring`: API/người dùng; CPU/RAM/ổ đĩa/mạng/I/O **máy Windows**; trạng thái/health/restart/CPU/RAM từng container trong project; heartbeat worker và hai hàng đợi quản trị/huấn luyện; IFS/ERA5 và độ mới bản AI; RAG ứng viên/chọn/rỗng và Gemini từng lần gọi/thử lại/lỗi/hủy/p95. Các nhóm có tab riêng; biểu đồ chọn dịch vụ/giao diện mạng, container có lọc và thẻ mobile. Dữ liệu thiếu, NaN, agent cũ và worker dừng được phân biệt với0 hoặc heartbeat còn mới.

Luồng đo: host agent read-only → Prometheus (backend, host-agent, self) → snapshot quản trị → UI/Grafana; log vẫn vào Loki. Windows được đo trên host bằng psutil, container bằng Docker CLI whitelist (`ps`, `inspect`, `stats`), API không có Docker socket. Agent bind **127.0.0.1:9810**, Docker Desktop đọc qua `host.docker.internal:9810`; GET `/metrics`, `/snapshot`, `/health`. Mẫu khoảng15 giây; CPU/RAM Windows khác RSS API và RAM CLI Docker Linux đã trừ cache. Counter mới có gốc0 từ khởi động; missing scrape không được thay bằng0. Graph host bị ngắt khi scrape mất hoặc mẫu quá90 giây. Truy vấn lỗi từng nhóm được báo riêng, giữ số liệu các nhóm đọc được.

| Nguồn trong cây thư mục | Trách nhiệm |
| --- | --- |
| `pipelines/monitoring.py` | Agent host/Docker, exporter Prometheus và context heartbeat worker; không có đường chạy farm job/train. |
| `infra/monitoring/requirements-host.txt` | Khóa hai dependency host agent. |
| `pipelines/admin_worker.py`, `pipelines/weather/operational.py`, `pipelines/weather/mlops.py` | Thêm pulse nền/phase cho lần chạy worker; giữ cách claim/chạy/sleep và lỗi hiện hành. |
| `backend/app/services/metrics.py`, `backend/app/services/llm/gemini.py` | Count/duration từng attempt, cả cancel; queue gauge kèm trạng thái đọc DB. Không thay protocol, prompt, retry hoặc đầu ra. |
| `backend/app/core/config.py`, `backend/app/api/routes/admin.py` | URL agent, whitelist snapshot/freshness, PromQL, queue read-only, phân biệt heartbeat với container/job. |
| `frontend/src/components/admin-observability.tsx` | Máy/container, worker/queue và các breakdown RAG/AI. |
| `frontend/src/components/admin-dashboard.tsx`, `frontend/src/types/index.ts`, `frontend/src/styles/admin-workspace.css` | Tích hợp tab/summary/chart chọn nhóm, hợp đồng và bố cục theo thiết kế quản trị. |
| `infra/monitoring/prometheus.yml`, `alerts.yml`, `alerts.test.yml`, `grafana/dashboards/operations.json` |3 target,27 rule tổng cộng (11 mới), ca cảnh báo cố định và dashboard chuyên sâu. |
| `tests/test_monitoring.py`, `tests/test_admin_dashboard.py` | Unit/parser/privacy/stale/cancel/queue/missing/partial-query và hợp đồng dashboard. |
| `compose.monitoring.yaml` | Image `observability-full-20261213`; mount heartbeat cho worker cũ khi được chạy riêng. |

Input/output: `.runtime/monitoring/agent.json` là biên nhận agent; `.runtime/monitoring/workers/*.json` là pulse worker mới; agent còn đọc heartbeat có sẵn trong `.runtime/weather_ai_operations/era5_watcher.json` và `.runtime/weather_surface_training/worker.json`, tối đa100 biên nhận training gần nhất. Snapshot không chứa env/command/mount Docker, prompt hay URL provider. Cổng9810 không phục vụ tệp hoặc nhận lệnh. Worker đang dừng không bị bật lại để tạo dữ liệu.

Cài môi trường agent: `python -m pip install -r infra/monitoring/requirements-host.txt`; chạy thủ công `python -m pipelines.monitoring serve`. Máy hiện tại đã cài tác vụ **AgroWeather-Monitoring-Agent**, chạy bằng tài khoản đăng nhập/quyền Limited, tự khởi động lúc logon và thử lại nếu thoát lỗi. Có thể kiểm `Get-ScheduledTask -TaskName AgroWeather-Monitoring-Agent`; khởi động lại riêng agent bằng `Stop-ScheduledTask` rồi `Start-ScheduledTask` cùng tên. Tạo lại trên máy Windows khác bằng PowerShell từ root repo:

```powershell
$monitorPython = Join-Path (Split-Path (Get-Command python).Source) 'pythonw.exe'
$monitorUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$monitorAction = New-ScheduledTaskAction -Execute $monitorPython -Argument '-X utf8 -m pipelines.monitoring serve' -WorkingDirectory (Get-Location).Path
$monitorTrigger = New-ScheduledTaskTrigger -AtLogOn -User $monitorUser
$monitorSettings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$monitorSettings.Hidden = $true
$monitorPrincipal = New-ScheduledTaskPrincipal -UserId $monitorUser -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName AgroWeather-Monitoring-Agent -Action $monitorAction -Trigger $monitorTrigger -Settings $monitorSettings -Principal $monitorPrincipal
Start-ScheduledTask -TaskName AgroWeather-Monitoring-Agent
```

Chạy web bằng5 compose như bên dưới, image backend/frontend `observability-full-20261213`. Sau sửa cấu hình, kiểm `promtool check config`, `promtool test rules`, rồi POST `http://127.0.0.1:9090/-/reload`; Grafana tự đọc dashboard được provision. Các mức90% tài nguyên/10 phút, heartbeat90 giây và số retry là **mặc định vận hành có thể chỉnh** trong nguồn cấu hình; không là tham số khoa học hoặc ngưỡng canh tác. Hồ sơ đầu vào, ca lỗi, QA, manifest/image và quyết định nghiệm thu nằm ở [RESULTS](reports/development/20261213_observability_full01/RESULTS.md). Vòng này mở rộng quan sát vận hành của Bước6; không đổi Weather model, RAG bằng chứng, nhãn nông học hoặc áp dụng model.


## 13/12 — Bước 6: quản trị sự cố theo tài khoản và lượt hỏi đáp

Trang `/admin/customer-experience` đưa chọn/đổi tài khoản và phạm vi24 giờ lên đầu. Có tìm tài khoản bằng tên/email tại chỗ, lọc lượt lỗi/hoàn tất, tìm trong20 lượt đã tải và mở log theo trace. Lỗi dịch vụ1 giờ tách cột riêng, luôn ghi rõ toàn hệ thống. Lỗi dài có bản gọn và chi tiết; công cụ/liên kết phụ mở thêm. Desktop hai cột, mobile bản ghi dọc. Không đổi backend, API, quyền hoặc model.

Nguồn: `frontend/src/components/customer-experience.tsx` điều phối chọn tài khoản, lọc danh sách và công cụ; `frontend/src/styles/admin-workspace.css` dùng lại token admin cho phạm vi/bản ghi/cột phụ/responsive; `compose.monitoring.yaml` giữ backend `monitoring-workbench-20261213`, chọn frontend `incident-workbench-20261213`. Cây thư mục không có module mới. Luồng: API người dùng/trace hiện có → chọn phạm vi → lọc các lượt đã tải → liên kết nhật ký có traceID. Chạy compose5 lớp như mục giám sát, `up -d --no-build --no-deps frontend` sau khi build image mới.

Hồ sơ kiểm và trạng thái chốt: [RESULTS](reports/development/20261213_incident_workbench01/RESULTS.md). Vòng này là UI quản trị của Bước6, không phải phép đo lại forecast skill hoặc độ đúng nông học.


**Chốt UI sự cố:** GO_UI đã triển khai local;34/34 kiểm browser,3/3 backend customer-experience,33/33 hồi quy frontend và typecheck/production build đạt.5 nguồn hợp đồng/Model/giám sát giữ checksum; không có mutation, train hay lời đáp mới. Desktop live rỗng cao hơn25px, mobile390 thấp hơn68px; chỉ dùng để mô tả bố cục. Không còn phụ thuộc UI bắt buộc trong yêu cầu trang này.

## 13/12 — Bước 6: giám sát lưu lượng, tài nguyên và luồng Weather

Trang `/admin/monitoring` mở trực tiếp biểu đồ tốc độ yêu cầu, p50/p95, CPU và RAM API. Lưu lượng người dùng (`/api/*` trừ `/api/admin/*`) tách khỏi quản trị/kiểm tra/thu metric; có số yêu cầu đang xử lý, lỗi 5xx và bảng từng endpoint. CPU/RAM là tiến trình API Linux (CPU theo lõi, RAM RSS MiB), không gán thành toàn máy Windows/Docker hay các worker. Không có mẫu đo thì hiển thị thiếu dữ liệu, không vẽ số 0 thay thế.

Tab Weather/hỏi đáp đọc trạng thái IFS, ERA5/ERA5 chính thức, bản dự báo AI và dấu hoạt động bộ theo dõi. Chờ nguồn khác hoàn tất lượt nhập; hoàn tất nhập khác bản dự báo dùng được. Có lượt gửi hỏi đáp, yêu cầu đọc Weather, truy xuất RAG và thời gian các bước khi đã được ghi nhận. Nhật ký chỉ tải khi mở tab; cảnh báo được giải thích bằng tiếng Việt, vẫn giữ mã để đối chiếu. Loki/Promtail/Grafana được khởi động lại, đặt restart policy; không khởi động pipeline cũ hoặc tự train/promote.

Nguồn thay đổi: `backend/app/services/metrics.py` (in-flight theo ba scope và histogram đến 300 giây), `backend/app/main.py` (tăng/giảm in-flight cả khi lỗi), `backend/app/api/routes/admin.py` (query Prometheus có phạm vi, resource, endpoint, đọc snapshot Weather đã lược trường; probe HTTP song song), `frontend/src/types/index.ts` (hợp đồng dashboard bổ sung), `frontend/src/components/admin-dashboard.tsx` (biểu đồ, bảng endpoint, luồng Weather/cảnh báo), `frontend/src/styles/admin-workspace.css` (bố cục giám sát), `tests/test_admin_dashboard.py` (thiếu dữ liệu/phạm vi/lỗi/in-flight/không lộ payload), `compose.monitoring.yaml` (image và restart của dịch vụ giám sát). Cây thư mục bên dưới thêm overlay này, không có module mô hình/tri thức mới. Luồng: middleware → Prometheus → snapshot quản trị → biểu đồ; snapshot trạng thái Weather đọc riêng, không chạy dự báo khi polling.

Chạy `docker compose -p agro-weather -f compose.yaml -f compose.work-advice.yaml -f compose.mlops.yaml -f compose.admin-ui.yaml -f compose.monitoring.yaml up -d --build --no-deps backend frontend loki promtail grafana`. Image hiện hành: backend/frontend `monitoring-workbench-20261213`. Hồ sơ và nghiệm thu tại [RESULTS](reports/development/20261213_monitoring_workbench01/RESULTS.md). Vòng này nâng telemetry/UI của Bước 6, không đổi trọng số, nguồn tri thức, tập train/test hoặc kết luận forecast skill.


**Chốt giám sát:** GO_TELEMETRY_UI đã triển khai local; 15/15 backend,33/33 hồi quy frontend và production build đạt. Sau kiểm hồi quy121/122 phát hiện tràn log tablet, sửa vùng nhãn hỗ trợ đọc màn hình trong bảng; bản cuối đạt32/32 kiểm giám sát trên desktop/tablet/mobile, mất metric và trace. CPU/RAM chỉ là tiến trình API. Chưa có mẫu request thực thì không tạo độ trễ giả. Chi tiết attempt, ảnh và image ở [RESULTS](reports/development/20261213_monitoring_workbench01/RESULTS.md). Vòng UI/telemetry này hoàn tất; trạng thái Weather cũ/chờ nguồn vẫn hiển thị đúng và là vấn đề vận hành riêng.

## 12/12 — Bước 6: hoàn thiện các trang trong Vận hành

Tác vụ có tìm tên/mã/lỗi, lọc trạng thái, bảng desktop và thẻ điện thoại. Dữ liệu thời tiết tách kiểm kê, lượt dự báo gần nhất, lịch sử nhập và thao tác nhập; mã dài/lỗi mở thêm. Kho RAG có ô đếm trạng thái bằng tiếng Việt, chỉ mục và đối chiếu kho. Tri thức cây tách hồ sơ, chốt tuyển chọn, duyệt bản ghi và biên tập; bộ lọc nội dung/cây/trạng thái chỉ chạy trên dữ liệu đã tải, giữ form tuyển chọn mounted khi lọc. Kiểm thử đặt phần nhập và kết quả cạnh nhau trên desktop, xếp dọc trên điện thoại; giữ nhãn nghiên cứu và điều kiện chạy. Trang Model/MLOps đã được duyệt giữ nguyên chức năng/bố cục.

Nguồn cập nhật: `frontend/src/pages/admin-page.tsx` điều phối các trang và bộ lọc Tác vụ; `frontend/src/components/admin-ui.tsx` nhãn trạng thái, thông báo và ô đếm dùng chung; `admin-curated-review.tsx` bộ lọc tuyển chọn/nguồn; `admin-agronomy-review.tsx` tách danh sách và form quyết định; `admin-agronomy-test.tsx` chia cột nhập/kết quả; `admin-agronomy-editor.tsx` nhóm form biên tập; `frontend/src/styles/admin-workspace.css` bố cục/màu/responsive; `compose.admin-ui.yaml` chọn image `agro-weather-frontend:operations-workbench-20261212`. Các nguồn component nằm trong `frontend/src/components/`. Không đổi backend, endpoint/payload, quyền, tập đo, thuật toán hoặc trọng số. Cây thư mục và luồng Weather + RAG + ngữ cảnh canh tác bên dưới giữ nguyên.

Chạy với bốn compose như mục kế tiếp; `up -d --build --no-deps frontend` chỉ cập nhật frontend. Đã triển khai local: 106 kiểm thao tác/hồi quy browser, thêm 29 kiểm bố cục đã tải dữ liệu/tương phản sau đúng một chỉnh CSS; 33 hồi quy frontend và build đạt. [RESULTS](reports/development/20261212_operations_workbench01/RESULTS.md) giữ nguồn/ảnh/hash và giới hạn; recipe đọc dữ liệu đã có, dùng fixture cục bộ cho thao tác ghi, không chạy train hoặc duyệt thật. Vòng UI năm trang Vận hành đã hoàn tất, không còn phụ thuộc UI bắt buộc; đây là một phần của Bước 6, không chấm lại forecast skill hay độ đúng lời khuyên.

## 12/12 — Bước 6: màu trạng thái trong giao diện quản trị

UI/UX quản trị dùng xanh lam cho thông tin dữ liệu/thiết lập, xanh lá cho trạng thái kết nối và lựa chọn đang hoạt động, vàng cho việc cần chú ý, đỏ cho lỗi thực tế. Ô mẫu đủ nhãn bằng 0 và cảnh báo chưa thể huấn luyện được tô vàng; cảnh báo nằm trước biểu mẫu. Trạng thái luôn giữ chữ/biểu tượng, không chỉ phân biệt bằng màu. Header từng khối và nền form có sắc xanh nhẹ để giảm các mảng trắng ngang cấp. Không thay API, quyền, dữ liệu, điều kiện train hoặc áp dụng model.

Các nguồn thay đổi là `frontend/src/styles/admin-workspace.css` (palette/phân cấp chung), `frontend/src/components/admin-ui.tsx` (tone metric/lỗi), `frontend/src/components/admin-weather-learning.tsx` (tone từ trạng thái và vị trí cảnh báo), `compose.admin-ui.yaml` (image frontend). Luồng hệ thống và cây thư mục bên dưới giữ nguyên. Chạy bằng lệnh bốn compose trong mục kế tiếp; image hiện tại là `agro-weather-frontend:admin-status-color-20261212`. Đã triển khai local, đạt 70 kiểm trình duyệt/10 route, 33 hồi quy frontend và build; kiểm 18 cặp màu chữ/nền thấp nhất 5,51:1. [Bằng chứng và giới hạn](reports/development/20261212_admin_status_color01/RESULTS.md). Vòng màu sắc UI đã hoàn tất; đây là một phần của Bước 6, không là phép đo Weather/RAG hoặc huấn luyện mới.

## 12/12 — Bước 6: chia lại bố cục các trang vận hành

Giao diện quản trị dùng ô số liệu ngắn, thanh chọn nội dung và các khối biểu mẫu tách biệt. Model có **Huấn luyện / Kết quả / Áp dụng model**; Thời tiết có **Dự báo đã lưu / Nhập dữ liệu / Dữ liệu học model**; kho tài liệu tách thống kê khỏi thao tác; tri thức cây tách hồ sơ, duyệt và cấu hình; giám sát tách dịch vụ, nhật ký, biểu đồ và dữ liệu. Tác vụ có bộ lọc trạng thái trong trình duyệt. Người dùng trên điện thoại có thẻ thu gọn; biểu mẫu kiểm thử tách tình huống, bối cảnh cây và câu hỏi. Các giới hạn, nguồn và điều kiện thực hiện vẫn mở xem được.

Đây là sửa UI/UX, không đổi endpoint/payload, quyền quản trị, quy trình duyệt, Weather/RAG/Decision, tập kiểm tra hoặc trọng số. Các panel giữ mounted khi chuyển tab để bảo toàn đầu vào. Chuyển tab hỗ trợ phím trái/phải/Home/End, aria-selected/controls và focus; giảm chuyển động giữ nội dung hiện ngay. Shared style chỉ áp vào lớp quản trị, không thêm dependency hoặc nền chuyển động.

Trách nhiệm nguồn mới/cập nhật:

| Tệp | Vai trò |
| --- | --- |
| `frontend/src/styles/admin-workspace.css` | Màu/viền/tiêu đề, ô số liệu, tab, khối form, bố cục MLOps và responsive của khu quản trị. |
| `frontend/src/components/admin-ui.tsx` | PageHeader/SectionHeading đồng nhất; `AdminTabs` và `AdminTabPanel` với điều khiển bàn phím. |
| `frontend/src/components/ui/card.tsx` | Thêm lớp nhận diện card để style được giới hạn theo khu quản trị. |
| `frontend/src/components/layout.tsx` | Nạp stylesheet; giữ điều hướng và quyền cũ. |
| `frontend/src/components/admin-weather-learning.tsx` | Chia kiểm kê, chọn ngày/cách học, thiết lập, kết quả và điều kiện áp dụng thành các vùng riêng; giữ hợp đồng MLOps. |
| `frontend/src/pages/admin-page.tsx` | Các panel Weather/RAG/tri thức; lọc trạng thái tác vụ trong danh sách đã tải. |
| `frontend/src/components/admin-dashboard.tsx` | Tách dịch vụ/nhật ký/biểu đồ/dữ liệu; deep link trace mở đúng tab nhật ký. |
| `frontend/src/components/admin-home.tsx` | Dùng tiêu đề quản trị chung cho tổng quan. |
| `frontend/src/components/admin-users.tsx` | Thu gọn thẻ điện thoại, giữ tìm kiếm/phân trang và thao tác tài khoản. |
| `frontend/src/components/admin-agronomy-test.tsx` | Nhóm đầu vào theo tình huống, bối cảnh và câu hỏi; giữ chế độ/dấu cảnh báo và request cũ. |
| `frontend/src/components/customer-experience.tsx` | Rút gọn mô tả, đưa hướng dẫn dài vào phần mở thêm; giữ metric thiếu và trace. |
| `compose.admin-ui.yaml` | Chỉ chọn image frontend mới; dùng sau ba compose hiện hành. |

Chạy bản này bằng `docker compose -p agro-weather -f compose.yaml -f compose.work-advice.yaml -f compose.mlops.yaml -f compose.admin-ui.yaml up -d --build --no-deps frontend`. Kiểm kiểu/build và33 hồi quy frontend dùng các lệnh npm hiện có. Không có script lint trong package hiện hành. [Hồ sơ UI](reports/development/20261212_admin_workspace_layout01/RESULTS.md) giữ source baseline, ảnh trước/sau, số đo bố cục và một recipe `verify_layout.mjs` đọc API localhost; fixture chỉ kiểm luồng MLOps, không chạy model hoặc tác động tài khoản thật. Trạng thái/kiểm cuối xem RESULTS. Phụ thuộc tiếp theo là nghiệm thu thao tác sử dụng; các cổng dữ liệu/áp dụng model của MLOps vẫn giữ như mục bên dưới, không dùng sửa giao diện để nhận đã đạt forecast skill.

## 12/12 — Bước 6: giao diện MLOps chọn dữ liệu và huấn luyện ứng viên

Trong **Quản trị → Model và huấn luyện** (`/admin/model`), người vận hành xem tổng số mốc duy nhất, hai kho lịch sử/mới, chọn khoảng ngày UTC trong kho mới và xem số ngày, mốc, giá trị, mẫu đủ nhãn cùng ba tập học/chọn model/kiểm tra. Màn hình Dữ liệu thời tiết vẫn dùng chung thành phần. Giám sát có liên kết **Mở trang huấn luyện**; metadata MLflow và registry được thu gọn riêng.

Luồng hiện hành: tác vụ ERA5/ERA5T thu tự động → biên nhận hoàn tất (ưu tiên bản chính thức cùng ngày) → `GET /api/admin/weather/training/preview` khóa ngày, ID mẫu, biên nhận, trọng số đối chứng và cấu hình → người quản trị xác nhận → `POST /api/admin/weather/training` đối chiếu `selection_id` và xếp hàng → worker host kiểm tensor/checksum, chụp đầu vào → fine-tune hoặc khởi tạo lại một ứng viên TCN → validation chọn epoch → so baseline/candidate trên cùng test → lưu metric và hiển thị các cổng đạt/chưa đạt/chưa đo. API quản trị vẫn yêu cầu phiên/cổng khóa hiện có. Lượt gọi cũ không truyền ngày cũng chụp một lựa chọn cố định của toàn kho mới, không chạy trên đầu vào trôi nổi.

**Điều kiện chạy:** đủ cả ba tập theo quy trình thời gian 60/20/20 sau purge nhãn 360 giờ, worker có heartbeat mới và không có tác vụ đang chạy/chờ. Một mẫu L8/H60 cần 17 ngày liên tục; với quy tắc chia hiện tại cần ít nhất **92 ngày liên tục** để cả ba tập có mẫu. Đây là điều kiện kỹ thuật, không là bảo đảm đủ mẫu nghiên cứu hoặc lịch hẹn hoàn tất. Kiểm lúc sửa: 18.379 mốc lịch sử + 52 mốc mới không trùng = **18.431 mốc**; kho mới 22/11–04/12/2026 có 13 ngày, 0 mẫu đủ nhãn, nên nút chạy bị khóa đúng lý do. Kho lịch sử chỉ được lấy tối đa 256 mẫu train replay; không lấy lại validation/test lịch sử để học.

**Đánh giá và áp dụng:** cohort được cố định cho mỗi lựa chọn/lượt; đổi ngày tạo cohort khác, không so chênh điểm như cùng bộ test. Chạy lặp trên test đã xem là development, không held-out độc lập. So sánh phần mềm yêu cầu MAE chuẩn hóa thấp hơn và MAE/RMSE cả bảy biến không tăng; Bias và đơn vị thực vẫn được trình bày. Đây mới là đối chứng **một trọng số gốc**, chưa phải cả tổ hợp ba trọng số phục vụ. Nút áp dụng ứng viên hiện khóa: còn cần so tổ hợp, đánh giá IFS mới/sự kiện mưa/hiệu chuẩn và gói phát hành/chạy thử/rollback/phê duyệt. Các cổng chưa đo hiển thị `Chưa đo`; không dựng điểm hoặc tự đổi serving. Huấn luyện không tự kích hoạt theo lịch. Cấu hình epoch/CPU/timeout hiển thị từ policy thực, không hứa giờ hoàn tất chưa đo.

Trách nhiệm và đường dẫn hiện hành:

| Tệp | Trách nhiệm / đầu vào và đầu ra |
| --- | --- |
| `pipelines/weather/surface_training.py` | Kiểm kê, preview theo ngày, khóa lựa chọn, hàng đợi/worker, snapshot, huấn luyện và đánh giá ứng viên. Đọc `data/weather/learning/era5_surface18`, lịch sử `data/weather/research/era5_state/era5_surface_6h_v1_20261121`, baseline `reports/weather_ai/surface_runs/phase4b_surface18_v3_20261124`; ghi `.runtime/weather_surface_training/{jobs,runs}`. |
| `configs/weather_surface_training.json` | Chính sách CPU, seed, epoch, replay, timeout; cấm tự promote. |
| `backend/app/api/routes/admin.py` | API learning/preview/submit có xác thực, kiểm trường và trả lỗi lựa chọn cũ/chưa đủ dữ liệu. |
| `frontend/src/components/admin-weather-learning.tsx` | Kiểm kê, chọn ngày, xem trước, xác nhận, tiến độ, bảng MAE/RMSE/Bias và các cổng áp dụng. |
| `frontend/src/services/api.ts`, `frontend/src/types/index.ts` | Hợp đồng preview, lựa chọn cố định và kết quả so sánh. |
| `frontend/src/pages/admin-page.tsx`, `frontend/src/components/layout.tsx`, `frontend/src/components/admin-dashboard.tsx` | Đặt luồng trong trang Model, điều hướng và liên kết từ giám sát; thu gọn phần kỹ thuật. |
| `infra/weather-training-task.ps1` | Tác vụ Windows host chờ yêu cầu quản trị, không tự huấn luyện; chạy `python -X utf8 -m pipelines.weather.surface_training worker`. |
| `tests/test_surface_training.py` | Kiểm ranh thời gian, chống rò nhãn, byte drift, API, lỗi worker và tối ưu thực trên tensor tổng hợp; không dùng số fixture làm forecast skill. |
| `compose.mlops.yaml` | Override image MLOps, dùng sau `compose.yaml` và `compose.work-advice.yaml` để giữ cấu hình chat đã chốt. |

Chạy/kiểm hiện tại:

```powershell
python -X utf8 -m pipelines.weather.surface_training status
python -X utf8 -m pytest tests/test_surface_training.py tests/test_admin_storage_mlops.py tests/test_admin_api_auth.py -q
docker compose -p agro-weather -f compose.yaml -f compose.work-advice.yaml -f compose.mlops.yaml up -d --build --no-deps backend frontend
```

Đầu ra mỗi lượt trong `runs/<job-id>` có snapshot (roles/hash/code/config/seed), trọng số ứng viên, lịch sử tối ưu, dự báo cặp, CSV MAE/RMSE/Bias, hình và manifest. Không commit kho dữ liệu/index/tensor hoặc báo cáo tạm. [Hồ sơ nghiệm thu](reports/development/20261212_mlops_operator_flow01/RESULTS.md) chứa baseline, checks và ảnh trình duyệt; `verify_ui.mjs` là một recipe QA dùng key nội bộ chỉ với API localhost, giả lập trạng thái đủ dữ liệu/kết quả trong trình duyệt và không enqueue training thật. Trạng thái: hoàn thiện luồng chọn/chạy/đọc đánh giá ứng viên; chưa triển khai promote ứng viên sang tổ hợp serving. Bước phụ thuộc kế tiếp là dữ liệu mới đủ điều kiện và kiểm chứng/gói phát hành thực trước khi mở áp dụng, không cần thêm nguồn RAG cho vòng UI này.

## 12/12 — Bước 6: hoàn thiện sơ đồ kiến trúc trong bản IUH

[Báo cáo IUH đã sửa Hình 4.1](reports/development/20261212_report_architecture_finish01/Bao_cao_KLTN_IUH_so_do_chi_tiet.docx) dựa đúng bản mới trong Downloads có hình người dùng chỉ ra; giữ bìa/mẫu và nội dung người dùng đã sửa. Hình mới chia Weather, chuẩn bị/truy xuất tri thức và tư vấn theo ngữ cảnh; phân biệt TCN với dự báo giờ, bảng tham chiếu với RAG, Gemini sắp mã với máy chủ kiểm/dựng. Ba tầng suy luận hiện rõ trong hình. Không đổi luồng phục vụ hoặc số đo.

Nhánh `reports/development/20261212_report_architecture_finish01/` chứa một module `revise_architecture.py`: `--figure` vẽ SVG/PDF/PNG400DPI bằng môi trường matplotlib; chạy không cờ bằng Python tài liệu để vá ba đoạn Mục 4.1 và ảnh; `--finalize` kiểm bảng, văn bản khác, media và chốt Word đã cập nhật trường. Đầu vào `Bao_cao_KLTN_IUH_dung_mau_goc.docx` giữ SHA; đầu ra Word 151 trang so baseline150, 63 bảng giữ nguyên, 34 media asset khác giữ SHA. [RESULTS](reports/development/20261212_report_architecture_finish01/RESULTS.md) ghi kiểm và đường dẫn QA. Trạng thái: hoàn tất chỉnh hình báo cáo; bước tiếp theo là dùng bản bàn giao. Các phiên bản tài liệu trước vẫn giữ làm lịch sử.

## 12/12 — Bước 6: hình kiến trúc đã đối chiếu luồng thực

[Ảnh kiến trúc sửa cho slide](reports/development/20261212_architecture_slide_correction01/Kien_truc_tong_the_da_sua.png) giữ nhánh Weather TCN và RAG, tách dự báo giờ của tư vấn, cho bản ghi và bằng chứng hội tụ ở Context Builder, thể hiện suy luận ba tầng, Gemini sắp mã và máy chủ kiểm/dựng lời đáp. Đây là PNG thay ảnh slide, không thay PPTX/Word hoặc runtime. Nhánh hồ sơ chỉ chứa ảnh, `PROMPT.txt` của built-in image_gen và [RESULTS](reports/development/20261212_architecture_slide_correction01/RESULTS.md); không có module chạy mới. Đầu vào là ảnh người dùng và bằng chứng của bản khoa học đã chốt; đầu ra đã đọc trực tiếp và sửa hai connector sai trước bàn giao. Trạng thái: hoàn tất hình; bước tiếp theo là dùng ảnh trong slide.

## 12/12 — Bước 6: chốt báo cáo khoa học về dữ liệu, RAG và suy luận

Bản hiện tại là [báo cáo Word 143 trang](reports/development/20261212_thesis_scientific_balance01/Bao_cao_KLTN_hoan_chinh_khoa_hoc_du_lieu.docx), kèm [tóm tắt rà soát 2 trang](reports/development/20261212_thesis_scientific_balance01/Tom_tat_ra_soat_bao_cao.docx). Giữ 8 chương; cân bằng Weather, Agricultural RAG và liên kết quyết định. Kiểm kê phân biệt kho chuẩn hóa, bảng truy xuất và PostgreSQL; trình bày độ phủ 5 cây, E5/BM25/Qdrant/RRF/BGE thực tế, phép tính tuổi–giai đoạn–môi trường, điều kiện công việc và vai trò Gemini chỉ sắp mã câu. Hai ví dụ lấy từ HTTP đã lưu, payload khớp cache 2/2. Mô tả luồng hiện hành không thay đổi: Weather + Farm Context + Agricultural RAG → đối chiếu bằng chứng → điều kiện/phương án công việc → câu có nguồn → sắp xếp/kiểm đầu ra → chat và lưu vết.

Nhánh hồ sơ mới `reports/development/20261212_thesis_scientific_balance01/` có một module `revise_thesis.py`: `--audit` kiểm kê nguồn có sẵn bằng Python có PyArrow; chạy không cờ bằng Python tài liệu có python-docx để sửa bản 133 trang; `--summary` tạo tóm tắt; `--render` dựng ảnh QA từ PDF; `--finalize` kiểm và chốt Word đã cập nhật trường. Đầu vào là bản contribution01 giữ bất biến; đầu ra gồm hai DOCX, CSV độ phủ/phân tích 76 bản ghi, JSON kiểm kê, QA và manifest. Helper xuất Word dùng bản sao riêng, không sửa bản gốc Downloads. [RESULTS](reports/development/20261212_thesis_scientific_balance01/RESULTS.md) ghi bằng chứng và quy trình; không đưa lệnh hoặc đường dẫn repo vào luận văn.

Đã đối chiếu 630 ô số Weather: giữ 522 ô, bỏ 108 ô lặp sau khi kiểm khớp phụ lục; giữ số đo khác và kết quả bất lợi. Không train, gọi provider, tạo nhãn, đổi cohort hoặc serving. Vòng tài liệu hoàn tất, không còn phụ thuộc trước bàn giao. Các hạn chế về ngưỡng riêng theo giai đoạn, đóng góp hành động của RAG, lợi ích Gemini và kiểm chứng độc lập được công bố thay vì coi là đã đạt. Bước tiếp theo là sử dụng bản chốt để báo cáo và giải trình; các trạng thái dưới đây là lịch sử.

## 12/12 — Bước 6: giải thích liên kết dự báo và tri thức trong báo cáo

Bản học thuật hiện tại là [Word 133 trang](reports/development/20261212_weather_knowledge_contribution01/Bao_cao_KLTN_lien_ket_thoi_tiet_tri_thuc.docx). Tóm tắt, thiết kế và phương pháp làm rõ dự báo + tuổi/giai đoạn + khoảng môi trường + bằng chứng RAG → điều kiện công việc → câu có nguồn → Gemini sắp xếp → kiểm mã câu → lời đáp/lưu vết. Mục system prompt mô tả đúng yêu cầu ghép chỉ dẫn với ngữ cảnh và đầu ra thứ tự mã; không đổi thành cơ chế sinh tri thức tự do.

Nhánh tài liệu mới `reports/development/20261212_weather_knowledge_contribution01/` có một module `revise_contribution.py`: `--figure` tạo sơ đồ bằng matplotlib; chạy không có cờ bằng Python tài liệu có python-docx để sửa bản học thuật trước; `--render` dựng ảnh QA từ PDF xuất bằng helper Word đã có. Đầu vào là bản 130 trang của vòng cleanup, đầu ra gồm Word, sơ đồ, kiểm nội dung và manifest. Hai bảng giải thích được thêm, 60 bảng kết quả/nội dung ngoài phạm vi sửa giữ nguyên; hai bảng mô tả chỉ sửa tên/vai trò. [RESULTS](reports/development/20261212_weather_knowledge_contribution01/RESULTS.md) ghi nguồn, kiểm và giới hạn.

Không thay model, RAG, chat, cohort hoặc số đo; không đưa đường dẫn kỹ thuật trong repository vào báo cáo học thuật. Vòng sửa tài liệu này đã hoàn tất và QA 133 trang; bước tiếp theo là sử dụng bản giao cho báo cáo/giải trình. Các giới hạn nghiên cứu được công bố riêng, không trì hoãn bản giao. Những mục trạng thái trước dưới đây là lịch sử của các vòng đã lưu.

## 12/12 — Bước 6: sửa cách trình bày học thuật của báo cáo

Bản Word được chỉnh tiếp theo phản hồi: bỏ đường dẫn nội bộ, tên script, lệnh chạy và hướng dẫn Git khỏi nội dung báo cáo. Thay hai bảng hướng dẫn repo bằng bảng thiết kế thực nghiệm Weather và phạm vi kết luận Weather/RAG/lời đáp/hệ thống; giữ nguyên 60 bảng còn lại và các phép đo. Đường dẫn, mã kiểm và lệnh kỹ thuật chỉ thuộc hồ sơ phát triển, không thuộc bản học thuật.

Hệ con thay đổi là tài liệu; Weather model, RAG và chat giữ nguyên. Recipe duy nhất của vòng sửa này là `reports/development/20261212_academic_report_cleanup01/revise_academic_report.py`: đọc bản đã bàn giao trước, sửa phần diễn giải/phụ lục, so sánh toàn bộ bảng không thuộc phạm vi sửa, kiểm không còn hướng dẫn repo và dựng ảnh QA bằng PDFium với cờ `--render`. Chạy bằng Python tài liệu có python-docx; việc xuất PDF/cập nhật trường sử dụng helper Word đã có ở vòng trước. Đầu vào cũ giữ bất biến; bản mới, kiểm chứng và trạng thái bàn giao tại [RESULTS](reports/development/20261212_academic_report_cleanup01/RESULTS.md). Đây là bản thay thế về cách trình bày; không mở phép đo model hoặc thay tập đánh giá mới.

## 12/12 — Bước 6: hoàn thiện báo cáo Word và hồ sơ thực nghiệm

Hệ con: tài liệu và đánh giá thực nghiệm; không đổi Weather model, RAG, Decision hoặc chat đang phục vụ. Bản sao báo cáo được viết lại theo hai gói đã khóa: đo Weather đối chiếu ERA5 và đánh giá thành phần RAG/lời đáp. Luồng hiện tại được mô tả là Weather + Farm Context → BM25/E5/Qdrant → RRF → BGE → bằng chứng tương thích → đối chiếu ba tầng → phương án → diễn đạt có kiểm nguồn → API/SQL. Phân biệt rõ TCN lịch sử và nguồn dự báo giờ của tư vấn.

Đường dẫn mới: `reports/development/20261212_thesis_revision01/`. `revise_report.py` chịu trách nhiệm kiểm SHA, tính chẩn đoán xác suất bổ sung, tạo hình 300 DPI và chỉnh Word; `inspect_document.py` đọc tài liệu nền; `render_word.ps1` cập nhật mục lục và xuất bản sao kiểm trang; `inspect_render.py` tạo ảnh từng trang. `tables/` chứa CSV, `figures/` chứa hình, `DIAGNOSTIC_PROTOCOL.json` khóa quy trình, `revision_manifest.json` liên kết bản giao với bằng chứng. [Hướng dẫn tái lập và phạm vi gói bàn giao](reports/development/20261212_thesis_revision01/README.md).

Chạy `python reports/development/20261212_thesis_revision01/revise_report.py --figures-only` trong môi trường phân tích có numpy/matplotlib; chạy không có cờ bằng Python tài liệu có python-docx để tạo Word từ bản gốc có mã kiểm. Các tensor/weights lớn vẫn giữ ở đường dẫn nguồn; không đưa GRIB, tài liệu tải về, cache hoặc báo cáo tạm vào Git. Đợt này không train, crawl hay gọi Gemini. Bảng chính dùng ERA5 làm tham chiếu và sáu phương pháp theo vai trò; không đổi tên sai nguồn dữ liệu. Các bộ câu hỏi và nhãn AI vẫn là phát triển, không được đổi thành nhãn chuyên gia. Trạng thái, kiểm tra và các hạn chế cụ thể nằm trong [RESULTS](reports/development/20261212_thesis_revision01/RESULTS.md). Bước tiếp theo của tài liệu là dùng bản Word và gói số liệu đã giao để viết slide/giải trình; không mở một vòng tìm dữ liệu vô hạn.

## 11/12 — Bước 6: đo lại Weather đối chiếu ERA5, bỏ RAW/MOS khỏi bảng chính

Hệ con: evaluator và báo cáo Weather; không thay model, RAG, Decision hoặc chat v38. Theo yêu cầu, không crawl/download/train/inference; tính mới từ dự báo đã lưu của17 nhánh sau khi loại RAW_deaccumulated, RAW_processed, MOS_V14. ERA5 là reference, không là đối thủ có sai số0. Protocol khóa trước score;6 nhánh chính theo vai trò là persistence/daily persistence/climatology/LightGBM/TCN frozen/Surface TCN L8,11 biến thể còn lại vẫn có trong CSV. Không chọn mô hình theo cohort này.

Đầu vào frozen:531 mốc00UTC/ngày16/01/2025–30/06/2026,60 hạn6–360h,18grid,7target. Mask17 có4.014.360 ô, hơn mask20 cũ55.524; SHAcohort `ed190ee19a5e9b3a7b47dc23ac679ee71ff6507d8852484db0a2a7aea004eaa6`. Đây là population lịch sử đã phơi lộ trong phát triển, không test mới và không4triệu mẫu độc lập. Giữ mask cũ làm đối chứng tái lập, không dùng chênh điểm khác mask để tuyên bố tiến bộ.595 dòng point và96 dòng Q/P tái tính trên mask cũ khớp bảng gốc trong precision CSV; hash54 input chính, nguồn receipts/model-version và nguồn tham chiếu lưu trong gói.

Kết quả mới: mỗi biến hạn6–24h cóN38.232. RMSE2t LightGBM1,11944;TCN frozen1,08986;Surface TCN L8 1,04803K; MAE L8 0,79857 vẫn kém daily persistence0,76587. L8 giảm RMSE so LightGBM22/28 biến×nhóm hạn,6/28 không giảm; chỉ6/28 có CI danh nghĩa thuận ở cả block30/60ngày, chưa hiệu chỉnh nhiều phép so. Mưa≥0,1mm/6h/all60 L8 POD0,99684 nhưng FAR0,49027/CSI0,50891;≥10mm/6h bỏ sót15.385 ôsựkiện, POD/CSI0,FAR N/A. Giữ cả non-improvements.

Độ đo/chiều: MAE/RMSE thấp, Bias gần0; POD/CSI cao,FAR thấp; Pinball thấp,CoverageP10–P90 gần80% cùng width; Brier thấp,BSS>0 so empirical cùng mẫu. Chỉ chấm Q/P khi có đầu ra thực, không dựng xác suất cho point-only models. Q_selected2t pinball0,264784/coverage90,56%; mưa≥0,1 Brier0,187295 so empirical0,250342/BSS0,251844;≥5 BSS−0,003659;≥10 đầu hạn thiếu hỗ trợ giữN/A. Không suy CRPS từ3quantiles. Có714 dòng point,7140 bylead,6048 bymonth/grid,408 event,84 quantile,60 probability,30BSS,630 pairedCI; các dòng không phải số mẫu độc lập.135 dòng RAG Top-K được tái dùng và kiểm hash riêng, không đối chiếu nhãn RAG bằng ERA5.

Scorecard chung đã chạy lại100RAG/450Decision trong workspace /tmp tách biệt của backend, PostgreSQL READ ONLY:16 lỗi hợp đồngV3 cũ vẫn còn. Compare cùng v38:47 chỉ số giữ,5latency thấp hơn,28N/A; không nhận5latency thành cải tiến vì môi trường/cache/tải chưa khống chế. Các lỗi hostdriver/image thiếu3tệp audit đã xử lý bằng môi trường backend và bản sao nguồn khôngbí mật vào /tmp; không sửa /app/serving. Bằng chứng và failed attempts được lưu, không che thành pass.

Gói/đầu ra: `reports/development/20261211_era5_model_remeasurement01/`. `BUILD.py` là một recipe offline cho toàn trách nhiệm tái đo, tạo CSV, CI, figures300DPI, methods/results/summary và manifest; `PROTOCOL.json`/`inputs.csv`/`cohort.json` khóa input; raw tensor lớn giữ tại nguồn cóhash. Chạy tái lập bằng `python reports/development/20261211_era5_model_remeasurement01/BUILD.py --output reports/development/<NEW-ID>`, không ghi đè lượt trước. Phần shared dùng `python -m pipelines.system_evaluation run --output <NEW-ID>` trong môi trường backend cósource/dataset phù hợp; cách chạy thực và compare được lưu trong METHODS. Hai hình đã xem trực tiếp; reviewer vẫn là Codex tác giả.

**Quyết định:** hoàn tất đợt đo lại Weather, GO để dùng bảng kết quả trong phạm vi này; NO-GO cho tuyên bố model tốt nhất/held-out/vận hành hoặc promote. Gate shared còn16 lỗi không bị sửa trong đợt đo. Kế tiếp của tài liệu là đưa bảng/hình này vào báo cáo, không mở vòng tìm data; đánh giá trạm/prospective độc lập là nghiên cứu khác. Bổ sung này thay bảng Weather chính của lượt slide trước theo phạm vi yêu cầu, giữ toàn bộ báo cáo lịch sử bất biến. [Bảng ngắn để viết báo cáo](reports/development/20261211_era5_model_remeasurement01/COMPARISON_SUMMARY.md).

## 11/12 — Bước 6: bảng đối chiếu các độ đo trên slide

Hệ con được bổ sung là trình bày bằng chứng đánh giá; không đổi code, model, dữ liệu truy xuất hoặc chat v38. Người dùng hỏi vì sao slide có MAE/RMSE/Bias, POD/CSI/FAR, Pinball/Coverage, Brier/BSS và Top-K nhưng thiếu bảng số so sánh. Đã kiểm hash các bảng lịch sử khóa của Phase7 point/probability và bảng RAG60/pool578 v38, gom sang `reports/development/20261211_slide_metric_tables01/` bằng recipe `BUILD.py.txt`. Có112dòng point (4model×7biến×4nhóm hạn),80dòng sự kiện mưa (gồm nhóm all60),56dòng phân vị,40dòng xác suất,17dòng BSS hợp lệ và135dòng tổng hợp retrieval K1/3/6; không cộng các dòng thành mẫu độc lập. Kiểm lại công thức POD/FAR/CSI/BSS và giữ denominator0 là N/A. Không chạy training/inference/provider hoặc ghi đè báo cáo v38 đã seal.

Bảng đọc nhanh dùng cùng531mốc00UTC/historical2025–2026, hạn6–24h,37191cell hợp lệ. Ví dụ2t: RMSE RAW1,6591/MOS0,8241/L8 1,0473K. Mưa≥0,1mm/6h: L8 POD0,9992 nhưng FAR0,4834 và CSI0,5164, không trình bày POD cao thành kết quả tốt toàn diện. Q_selected pinball2t0,2647 so empirical0,9137; coverage90,56% vẫn lệch nominal80%. Brier mưa≥0,1:0,186502 so0,250648, BSS25,59% so đúng empiricalbaseline; không gọi là accuracy. Xác suất≥10mm/6h ở hạn6–24h cóN0, không chấm. Pinball/Coverage thuộc nhánh phân vị nghiên cứu; Brier/BSS thuộc xác suất mưa, không tự có cho mọi7biến hoặc model dự báo điểm. RAG vẫn pooled AI metric, không là expertgold. Cấu hình/seed gốc và predictions lineage giữ trong source manifests; đây là tổng hợp tài liệu, không phải lượt đo model mới.

Đã hoàn tất phần bảng đối chiếu; bước phụ thuộc tiếp theo của tài liệu là đặt bảng kết quả sau slide công thức và ghi rõ cohort/ngưỡng/baseline. Chưa sửa trực tiếp deck vì chỉ có ảnh slide, không có tệp deck được chọn. [Bảng so sánh đầy đủ](reports/development/20261211_slide_metric_tables01/METRIC_COMPARISONS.md).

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

[Kết quả đầy đủ và các giới hạn](reports/development/20261211_final_component_evaluation01/RESULTS.md).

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

**Trạng thái:** đã áp dụng main v36, image `sha256:61afed4d5101f398…`; candidate8022 và main đều66/66packet/lời/schema/source publication khớp host và7hash đúng, readiness8000/8080đều200. Đã dọn container kiểm và đúng/tmp sau soSHA; exact rollback v35 giữ. [Biên bản](reports/development/20261211_farmer_source_reading01/RESULTS.md) ghi phạm vi, lỗi chạy và kết quả. Đã đóng phần sửa này; không còn chờ bật hoặc chờ chuyên gia. Câu ngoài cohort/held-out mới cần phép đánh giá riêng theo lỗi thực tế, không tìm thêm data vô hạn. Phép đo này không chạy Weather/RAG/provider mới; shared100RAG/450Decision và16failureV3 cũ giữ phạm vi lịch sử, không được thay bằng điểm tự rà lời. Không nhận toàn hệ thống hoặc mọi cây×việc ngoài cohort đã nghiệm thu.

## 11/12 — Hiện hành v35: Bước 5–6 nối lý do cấy, tiêu và tưới phân

Sau bảng chấm AI, sửa đúng hệ con **giải thích quyết định công việc**, dùng nguồn đã có: tiêu nước phân biệt chuẩn bị rãnh với nước đọng thực tế; cấy nối tuổi đủ/nhiệt vượt khoảng chung với hướng dẫn che khi gặp nóng; phân nói rõ lần bón đang xét, không áp mốc lần hai cho mọi bón. Gộp đúng một câu gieo trùng tiền đề chịu úng kém. Không thay prompt Gemini, ngưỡng, Weather, kho/index, retrieval hoặc lựa chọn quy trình.

Luồng vẫn Weather + Farm Context → primary RAG → đối chiếu cây/nguồn → phương án → câu đã kiểm → Gemini sắp câu. `backend/app/services/agronomy/work_answer.py::_connect_work_decisions` nối các dữ kiện đã kiểm theo trigger của nguồn và quan hệ chăm sóc có điều kiện; lưu `work_decision_links` và `presentation_edits` để thấy căn cứ và lời gốc. Không cấp phép hành động tự động hoặc suy ruộng đã ngập/cây bị hại. `tests/test_operational_work_answer.py` thêm kiểm phạm vi mưa/nguồn, loại giai đoạn không khớp, điều kiện che sau cấy và lịch phân; sửa test mtime để không phụ thuộc tick filesystem. Cây source giữ nguyên, không thêm module nghiệp vụ.

528 test liên quan cuối qua. Cùng56ca cũ:12lời đổi/44nguyên; cùng10HTTP cuối đã chấm:4lời đổi/6nguyên. Toàn nguồn/quote/điều kiện, số/tuổi/stage, selections và phương án giữ. Codex cùng agent tự rà32mục của4lời đổi,48mục kế thừa6lời/input nguyên:70PASS/10PARTIAL so65/15, tăng5nhậnxét trọng tâm/suy luận, không accuracy. Câu gieo bớt31từ; cấy/phân/tiêu dài hơn vì thêm lý do, phần nguồn cuối lời vẫn dài. Không nhận đã gọn hoàn toàn. [Lời cùng10ca](reports/development/20261211_work_reasoning_repair01/candidate02/PREVIEW.md), [chấm cặp](reports/development/20261211_work_reasoning_repair01/REVIEW.md).

Đầu vào `live_application_acceptance01/original_inputs.jsonl`, `http03/`, catalog `.runtime/work_advice_v27/catalog.json`, rubric V3; đầu ra `reports/development/20261211_work_reasoning_repair01/`. Phép đo bằng METHOD_PAIRED/METHOD_REVIEW lưu trong report; không chạy lại output đã khóa. Test: `PYTHONPATH=backend;.` rồi `python -m pytest tests/test_operational_work_answer.py tests/test_work_answer_review.py tests/test_answer_benchmark.py tests/test_llm_evaluation.py tests/test_work_feasibility.py tests/test_weather_reference.py -q`. Shared scorecard mới chưa có kết quả chấp nhận: host SQLite bị guard, image thiếu README/AGENTS trước đo. Tái sử dụng đúng40file/sources của scorecard100RAG/450Decision đã kiểm hash,16lỗiV3 cũ giữ; route work mới được đo trực tiếp bằng66ca, không dùng shared thay thế.

**Đã áp dụng main v35**, image`61587630…`, work-answer`e79b2bf0…`: candidate8021 và main đều66/66compile/render/schema/publication khớp host, mỗi ca hai thứ tự hợp lệ; readiness8000/8080đều200. [Biên bản](reports/development/20261211_work_reasoning_repair01/RESULTS.md), [triển khai](reports/development/20261211_work_reasoning_repair01/deployment_final.json). Không HTTPchat/provider/Weather/SQL mới, không gọi replay là RAG/Gemini mới hoặc132mẫu độc lập. Rollback v34/override chính xác giữ, container8021 và đúng thư mục/tmp đã dọn sau kiểm hash. Chạy app bằng compose root + `compose.work-advice.yaml` như bên dưới, nay chọnv35. Packet hash đổi do trace và câu sửa; không nhận cải thiện latency/cache. Baseline tiếp làv35. Đã đóng phần sửa liên kết và kiểm áp dụng của vòng này; phần tiếp ở Bước6 là giảm footer/lời nhắc trùng mà giữ nguồn/điều kiện, không lặp bật chat hoặc tìm data cho đủ. Những mục v34 bên dưới là lịch sử.

## 11/12 — Hiện hành Bước 6: bộ chấm AI theo nguồn, không chờ phiếu chuyên gia

Người dùng xác nhận cần AI chấm theo tiêu chí phản biện chuyên môn, không yêu cầu tuyển người chấm. Trạng thái này thay điều kiện chờ phiếu con người của mục lịch sử dưới; nhãn vẫn ghi đúng là **AI đánh giá theo nguồn**, không phải chuyên gia thật. [Phương pháp và tiêu chí](docs/development/AI_ANSWER_EVALUATION.md), [kết quả](reports/development/20261211_ai_rubric_judge01/RESULTS.md), [chấm từng câu](reports/development/20261211_ai_rubric_judge01/AI_REVIEW.md).

Luồng ứng dụng giữ nguyên: Weather + Farm Context → primary BM25/E5/Qdrant/RRF/BGE → đối chiếu nguồn/điều kiện/phương án → Gemini sắp câu đã kiểm → lời đáp và lưu hội thoại. Luồng nghiên cứu mới chạy riêng: lời HTTP + input/nguồn đóng băng → rubric V3 → AI chấm mã B/E và liên kết quyết định → validator → scorecard/CSV/lỗi/hướng sửa. Không tự dùng điểm để đổi phục vụ.

Cây và trách nhiệm phần thay đổi:

```text
configs/work_answer_judge_v3.json             # 8 tiêu chí, mốc 0/1/2, phạm vi nguồn, lỗi quan trọng
pipelines/knowledge/work_answer_review.py     # prepare-scored/run-scored, schema, kiểm B/E/liên kết, cap API, tổng hợp
tests/test_work_answer_review.py              # kiểm công cụ, thiếu/điểm nghiêm trọng, no-JSON-retry
docs/development/AI_ANSWER_EVALUATION.md       # phương pháp chấm AI và cách viết báo cáo đúng phạm vi
reports/development/20261211_ai_rubric_judge01/ # inputs khóa, raw model/Codex riêng, scorecard/CSV/manifest
```

Tám mục: trả lời đúng việc; dữ kiện Weather; ý nghĩa Weather; cây/tuổi/giai đoạn/độ lệch; suy luận công việc; nguồn; điều kiện quan trọng; dễ hiểu/không lặp. Mỗi mục 0/1/2, tối đa16, không quy thành accuracy. Suy luận PASS cần đoạn thực sự nối Weather → tác động có nguồn → lựa chọn; chỉ liệt kê thì tối đa1. Mục chưa chấm giữ thiếu; FAIL ở dữ kiện/cây/nguồn/điều kiện quan trọng không bị tổng điểm cao che mất.

Đã khóa10 lời thực v34/năm cây/toàn nhóm việc, giữ nguyên Weather/clock/nguồn, thêm8 đối chứng (6 thay có chủ đích,2 giữ nguyên). Gemini gửi36 attempts:3 VALID/2 INVALID/31 lỗi truyền tải gồm9 HTTP503,21 ConnectError,1 RemoteProtocolError; không đồng nhất lỗi API với lỗi lời đáp. Chưa đủ hiệu chuẩn giám khảo từ1/8 kỳ vọng có kết quả hợp lệ. Codex cùng agent phát triển tự rà toàn10 lời, không mù, xuất đủ80 ý kiến theo cùng rubric:65 PASS/15 PARTIAL, điểm13–15/16, cả10 có mục cần sửa; không lấy điểm đẹp nhất giữa model. Lỗi chính: nối Weather → cấy/tiêu còn thiếu, tưới phân còn cần làm rõ phạm vi lần2, lời/nguồn lặp. Không nhận đây là nhãn chuyên gia hay lời đã tốt hết. 77 test cuối qua; bộ chấm hoàn tất phạm vi AI development, không chờ người thật.

Input chuẩn bị: `reports/development/20261211_blinded_work_review01/` (các packet10 lời đã seal) và rubric; output mới dưới report hiện hành. Chuẩn bị offline: `python -m pipelines.knowledge.work_answer_review prepare-scored --parent reports/development/20261211_blinded_work_review01 --rubric configs/work_answer_judge_v3.json --output <new-plan>`. Trong môi trường backend có SDK: `run-scored --plan <new-plan> --output <new-run> --max-calls 36 --allow-remote`. Khóa API chỉ dùng xác thực; SDK một attempt, tối đa một fallback lỗi truyền tải; không retry JSON sai hoặc điểm xấu. Test bằng `PYTHONPATH=backend;.` rồi `python -m pytest tests/test_work_answer_review.py tests/test_answer_benchmark.py tests/test_llm_evaluation.py -q`. Không chạy lại report đã khóa.

Main vẫn v34, không thay Weather/RAG/Decision/chat/config/index. Bước ứng dụng kế tiếp là sửa các lỗi cụ thể trong bảng chấm rồi so cùng inputs/rubric; không tìm data cho đủ hoặc lặp bật chat. Báo cáo có thể dùng phương pháp và kết quả AI này với đúng tên người/model chấm, cohort development và các lỗi/mục thiếu được giữ; chưa có thay Word trong vòng này.

## 11/12 — Bước 6: đánh giá AI riêng, giấu phiên bản và nhận xét tác giả

`pipelines/knowledge/work_answer_review.py` bổ sung `prepare-live` và `run-indexed` cho lời HTTP đã lưu. Mã B trỏ nguyên đoạn lời đáp, mã E trỏ input/nguồn; không yêu cầu model tự gõ quote hoặc JSON path, kiểm ID không thay xác nhận ngữ nghĩa. Rubric bảy tiêu chí hiện có của `answer_benchmark.py`, shuffle seed 20261211, giấu image/telemetry/điểm cũ; giữ nguyên 10 lời v34/năm cây/toàn nhóm việc. `tests/test_work_answer_review.py` kiểm ID, scope nguồn, quote nguyên, thiếu/trùng tiêu chí và cổng execution; 64 kiểm công cụ/rubric qua. Không thêm module nguồn hoặc thay code serving/Weather/catalog/index/model chat.

[Kết quả vòng chấm](reports/development/20261211_blinded_work_review01/RESULTS.md): tối đa 10 gói, đã gửi 8 request không lặp; 3 phản hồi qua kiểm/21 ý kiến raw PASS, 5 Google HTTP503, 2 chưa gửi do điều kiện dừng, 49/70 ý kiến còn thiếu. Hai lượt có cùng model/rubric/payload; continuation chỉ gửi gói chưa gửi, không retry/fallback hoặc gửi lại lỗi. Không gọi 21 PASS là accuracy hoặc nghiệm thu độc lập. Đối chiếu tác giả thấy nhận xét Weather → công việc ở cấy/tiêu còn lỏng; [adjudication](reports/development/20261211_blinded_work_review01/ADJUDICATION.md) giữ riêng, không đổi raw nhãn. Model cùng họ và từng sắp 4 lời của cohort; không là chuyên gia. GO xuất dữ liệu chấm, NO-GO dùng reviewer làm cổng khoa học.

[Gói người chấm mù](reports/development/20261211_blinded_work_review01/HUMAN_BLIND_REVIEW.zip) có 10 phiếu, 10 packet B/E, rubric và 70 ô trống; không kèm nhận xét AI/mapping riêng. Đã kiểm 23 file ZIP/hash; hiện 0 phiếu con người hoàn tất. Phụ thuộc để có nhãn độc lập là người đánh giá thực trả phiếu, không tự điền AI thành gold. Main v34/6hash/8000–8080ready200 giữ nguyên, không build/chat/Weather/SQL mới; thư mục tạm đã dọn.

Input `reports/development/20261211_live_application_acceptance01/http03/` và `.runtime/work_advice_v27/catalog.json`; output `reports/development/20261211_blinded_work_review01/`. Chuẩn bị bằng `python -m pipelines.knowledge.work_answer_review prepare-live --parent reports/development/20261211_live_application_acceptance01 --catalog .runtime/work_advice_v27/catalog.json --output <new-plan>` với `PYTHONPATH=backend;.`. `run-indexed --plan <new-plan> --output <new-run> --max-calls <exact-plan-cap> --allow-remote` gửi Google, không chạy lại gói đã khóa; key chỉ dùng SDK auth. Không gọi cohort development thành held-out. Cách chạy app vẫn compose root + `compose.work-advice.yaml` bên dưới; phần vận hành v34 đã đóng, nghiên cứu này không đổi trạng thái bật chat.

## 11/12 — Hiện hành v34: chat qua cổng ứng dụng đã kiểm, có deadline Gemini

**Bước 6 — tuyến chat công việc local đã kiểm và áp dụng v34.** [Biên bản](reports/development/20261211_live_application_acceptance01/RESULTS.md), [10 lời HTTP với Weather hiện tại](reports/development/20261211_live_application_acceptance01/http03/ACTUAL_ANSWERS.md), [tự rà](reports/development/20261211_live_application_acceptance01/AUTHOR_REVIEW.md), [nghiệm thu cuối](reports/development/20261211_live_application_acceptance01/live_acceptance.json). Không còn bước chờ bật v34; mục này thay trạng thái v33 bên dưới, không thay nghiệm thu sáu cổng nghiên cứu.

Luồng hiện hành: Weather + Farm Context → primary BM25/E5/Qdrant/RRF/BGE → so sánh/điều kiện/phương án có nguồn → Gemini sắp câu đã kiểm hoặc lời từ cùng packet khi quá hạn → xuất nguồn và lưu hội thoại. Kiểm mới qua frontend nginx và backend chính, đồng hồ thật: v33 có ca phân lá 504 ở 40 giây trong khi backend xong sau 62,6 giây. `backend/app/services/agronomy/work_answer.py::arrange_work_answer` nay áp deadline tổng theo cấu hình Gemini 25 + 2 giây; hủy khi quá hạn, giữ telemetry/cache và không retry. `tests/test_operational_work_answer.py` thêm đối chứng hủy/giữ nguồn/cache. Không tăng timeout proxy, đổi prompt/nguồn/ngưỡng hoặc thêm module; cây thư mục và trách nhiệm các file khác giữ nguyên.

586 kiểm cuối qua; cùng frozen56, lời và trace khi provider kịp trả giữ 56/56. Candidate/main v34 đều qua 6 hash/56 schema-publication/counter nhãn/10 thứ tự model đã lưu/deadline control. Sau áp dụng, **10/10 POST qua frontend trả 200**, đúng ngày mai, còn hạn lúc đánh giá, đủ nguồn/quote/điều kiện và SQL readback; 10 E5 encode/Qdrant/RRF/BGE thật, 0 query cache hit. 8 Gemini order hợp lệ, 2 deadline source fallback vẫn 200; 14 attempts gồm 4 timeout và 2 in-flight bị hủy. Không gọi 2 fallback là sinh thành công. Hai pha live khác Weather/clock, không là paired accuracy/latency gain. Bổ sung sau protocol ghi 1/10 TTL cache qua hạn 3,562 giây lúc trả, dù còn hạn lúc đánh giá và dữ kiện giống bản refresh kế tiếp; không nhận delivery-freshness SLA.

Image `agro-weather-backend:work-advice-v34`/`db981c4a…` đang phục vụ, backend8000/frontend8080 ready200, candidate8020 đã dọn. Input vẫn `.runtime/work_advice_v27`, `.runtime/work_reference_delta/v1`, cache `.runtime/work_release_final_generation`; output ở `reports/development/20261211_live_application_acceptance01/`. Chạy: `docker compose -f compose.yaml -f compose.work-advice.yaml up -d --no-build --no-deps backend`. Exact v33 rollback ở `reports/development/20261211_live_application_acceptance01/rollback/compose.work-advice.yaml`, dùng cùng compose root và `--project-directory .`, giữ volume; không migration. Không chạy METHOD ghi đè hồ sơ đã seal.

Vòng vận hành này đã đóng: forecast hiện tại → chat thực → sửa 504 → kiểm khóa → áp dụng → 10 kiểm live cuối. Baseline tiếp là v34; vòng ứng dụng mới cần lỗi thực cụ thể. Nguồn riêng giai đoạn/nhãn độc lập thuộc nghiệm thu nghiên cứu, không được thay bằng test hoặc dùng để treo các công việc có căn cứ đang phục vụ. Đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp trong cohort; không nhận mọi tổ hợp ngoài ruộng hoặc “lời tốt nhất”.

## 11/12 — Hiện hành v33: API/RAG đã kiểm thật, nhãn công việc giữ đúng khi model đổi thứ tự

**Bước 6 — kiểm tích hợp và diễn đạt: main local đã áp dụng `agro-weather-backend:work-advice-v33`.** [Kết quả](reports/development/20261211_v32_http_work_check01/RESULTS.md), [10 lời HTTP thực nhận](reports/development/20261211_v32_http_work_check01/http01/ACTUAL_ANSWERS.md), [tự rà từng câu](reports/development/20261211_v32_http_work_check01/AUTHOR_REVIEW.md), [biên bản main](reports/development/20261211_v32_http_work_check01/deployment_final.json). Mục này thay trạng thái phục vụ v32 ở các mục lịch sử; không nhận toàn bộ sáu cổng nghiên cứu đạt.

Luồng vẫn là Weather + Farm Context → primary BM25/E5/Qdrant/RRF/BGE → phép so/điều kiện/phương án → Gemini sắp câu đã kiểm → xuất lời và lưu hội thoại. 10/10 câu đã chạy HTTP/auth/RAG/Gemini/SQL thật trên imagev32 trong container riêng với đúng Weather và đồng hồ cũ; E5 encode10, Qdrant/RRF/BGE10, trích nguồn/điều kiện/lời lưu10. Có14 provider attempts,4 timeout dùng dự phòng,6 câu model chính/4 dự phòng. Không acquisition Weather mới hoặc nhãn chuyên gia; không gọi fixture là dự báo mới tại ngày chạy. Lời và nguồn nguyên10/10;9 lời giống byte,1 chỉ đổi vị trí các câu Weather. Dữ liệu test được ghi vào tài khoản test cục bộ và đăng xuất, không sửa hội thoại người dùng thật.

`backend/app/services/agronomy/work_answer.py` sửa lỗi có thể gắn nhãn tưới/phun chéo nhau khi provider đảo thứ tự hai RECOMMENDATION. Nhãn nay theo atom ID và thứ tự biên dịch, không theo vị trí provider trả. `tests/test_operational_work_answer.py` thêm hai đối chứng thứ tự gốc/đảo. 585 test qua;57 biến thể nhãn từ56/57 đúng thành57/57,56 lời chuẩn và10 thứ tự provider thực giữ nguyên. Trong10 HTTP thực không quan sát nhãn sai; counterexample được tái hiện riêng trên packet đã nhận, không giả là10 lỗi runtime. Không thay prompt, nguồn, ngưỡng, lựa chọn hay model. Cây thư mục nguồn không thêm module; harness chỉ ở report, không có public fixture flag trong main.

Imagev33 đã kiểm6hash,56schema/publication/counterexample/10providerorders cả trước và sau áp dụng; backend8000/frontend8080ready200. Không gọi các replay v33 là10 POST/RAG/provider mới trênv33. Hai container thử8018/8019 đã dọn. Catalog `.runtime/work_advice_v27`, index `.runtime/work_reference_delta/v1`, cache `.runtime/work_release_final_generation`, Weather/E5/BGE/Gemini và schema giữ. Đầu ra vòng này ở `reports/development/20261211_v32_http_work_check01/`.

Chạy backend đã có image: `docker compose -f compose.yaml -f compose.work-advice.yaml up -d --no-build --no-deps backend`. Exact overridev32 để khôi phục ở `reports/development/20261211_v32_http_work_check01/rollback/compose.work-advice.yaml`, dùng cùng compose root và `--project-directory .`, giữ volume/image. Phần kiểm API, counterexample và áp dụng có phạm vi đã xong. Baseline tiếp làv33 và lỗi đầu ra cụ thể; các đánh giá độc lập/forecast skill không được thay bằng số test, và các regression đo trước vẫn giữ trong hồ sơ.

## 11/12 — Hiện hành v32: đã kiểm container và áp dụng bản nhận xét nhiệt độ

**Bước 6 đã hoàn tất kiểm/áp dụng bản sửa này; main local dùng `agro-weather-backend:work-advice-v32`.** [Biên bản](reports/development/20261211_weather_meaning_apply01/RESULTS.md), [lời xem nhanh](reports/development/20261211_weather_meaning_apply01/QUICK_PREVIEW.md), [receipt sau đổi](reports/development/20261211_weather_meaning_apply01/deployment_final.json). Mục này thay trạng thái chờ quota/v31 của các mục lịch sử. Approval review đã hoạt động lại; đã build đúng mã cuối, kiểm riêng rồi áp dụng, không bỏ bước kiểm.

Cùng 56 câu đã lưu: image cô lập56/56 và main56/56 compile/render/ChatResponse schema/publication khớp lời và packet; cả6 hash mã đúng bản583 test đã kiểm, backend8000/frontend8080ready200. Không gọi đó là112 mẫu độc lập hoặc HTTP/provider/persistence mới. Không tìm nguồn, gọi Weather/Gemini, ghi DB hay tạo nhãn chuyên gia trong vòng này. Các số đo trước giữ:5p95 cao hơn,16 lệch V3 cũ/0 lỗi nội dung mới,V4 48/48 và176 đối chứng,WeatherCSV nguyên byte; không nhận accuracy hoặc SLA.

Luồng phục vụ giữ Weather + Farm Context → primary RAG (BM25/E5/Qdrant/RRF/BGE) → đối chiếu có nguồn/phương án → Gemini sắp câu đã kiểm → xuất lời và trích nguồn. `work_answer.py` trong image cuối giữ nhận xét nhiệt khí tượng cạnh số dự báo đồng thời giữ so với cây/độ lệch; đặt cơ chế bốc hơi/rửa trôi đúng mục. Không thêm module nguồn hoặc đổi cây thư mục; vòng này chỉ `compose.work-advice.yaml` chọn image và tài liệu ghi trạng thái thực. Catalog `.runtime/work_advice_v27`, index `.runtime/work_reference_delta/v1`, cache `.runtime/work_release_final_generation`, models và schema giữ nguyên.

Chạy backend đã có image: `docker compose -f compose.yaml -f compose.work-advice.yaml up -d --no-build --no-deps backend`. Exact overridev31 ở `reports/development/20261211_weather_meaning_apply01/rollback/compose.work-advice.yaml` dùng cùng compose root và `--project-directory .` khi cần khôi phục; giữ volume/image. Container thử8017 đã dọn. Đầu ra kiểm ở `reports/development/20261211_weather_meaning_apply01/`; METHODS chỉ là bản chụp tái lập, không chạy lại ghi đè hồ sơ đã seal.

Bản sửa và bước áp dụng bị chặn trước đó đã xong. Baseline phát triển tiếp làv32; ưu tiên lỗi câu trả lời cụ thể và đo cùng dữ liệu đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp. Tự rà vẫn là ý kiến tác giả trong phạm vi sửa; nguồn riêng giai đoạn/nhãn độc lập không bị giả thành PASS hoặc dùng để báo bảnv32 còn chờ bật.

## 11/12 — Bước 5–6: đã kiểm bản sửa nhận xét nhiệt độ; main vẫn v31

Vòng mới nhất là [weather_meaning_restore01](reports/development/20261211_weather_meaning_restore01/RESULTS.md). Đã sửa lỗi code bỏ nhận xét nhiệt khí tượng khi có so sánh với cây, đồng thời chuyển 14 đoạn giải thích bốc hơi/rửa trôi ra khỏi mục giờ làm. Cùng 56 câu DEV/Weather/clock/catalog v27: nhận xét nhiệt có nguồn từ 0/56 thành 56/56; mọi câu cũ, số liệu, source cards, điều kiện và ứng viên giữ nguyên. **583 test và 56 host schema/publication qua.** [Lời mới](reports/development/20261211_weather_meaning_restore01/QUICK_PREVIEW.md), [tự rà từng ca](reports/development/20261211_weather_meaning_restore01/REVIEW.md). Đây là tác giả tự rà hai yêu cầu cụ thể, không nhãn chuyên gia hoặc accuracy. Không tìm data, đổi model hay prompt.

`backend/app/services/agronomy/work_answer.py` giữ câu nhiệt khí tượng trong phần Weather và thêm nhóm giải thích ảnh hưởng công việc. Cơ chế rửa trôi được nhận từ metadata nguồn đã có; không chuyển hướng dẫn thời điểm thực sự sang cơ chế. `tests/test_operational_work_answer.py` kiểm thiếu nhiệt và 25/35/37/39°C với/không có crop reference, phân biệt cơ chế/thời điểm và kiểm không gán nắng gắt hoặc daily heat class. Không thêm module nguồn. Cây thư mục, luồng Weather + primary RAG + Farm Context → phép so/phương án → Gemini sắp câu → xuất nguồn giữ như mô tả v31 bên dưới.

Image v32 sơ bộ đã build trước guard metadata cuối nên phải build lại và kiểm hash trước dùng. Lệnh tạo container kiểm bị automatic approval review không hoàn tất vì usage limit; đây không phải kết luận không an toàn hay thiếu quyền gửi Gemini. **Chưa áp dụng v32; compose/main vẫn v31**, backend 8000/frontend 8080 ready200. Không bypass. [RESUME](reports/development/20261211_weather_meaning_restore01/RESUME.md) ghi các bước hữu hạn: build mã cuối → kiểm image56 → GO → áp dụng → kiểm main56 → giữ rollback v31 khi review hoạt động. Shared 100 RAG/450 Decision giữ 16 lệch V3 cũ/0 mới; V4 48/48 và 176 đối chứng; 5 p95 cao hơn được ghi đầy đủ, Weather CSV nguyên byte. Shared đo trước guard cuối, không thay cho kiểm image cuối; replay56 và test583 chạy trên mã cuối.

Đầu vào vẫn `.runtime/work_advice_v27`, `.runtime/work_reference_delta/v1`, cache `.runtime/work_release_final_generation`; đầu ra ở `reports/development/20261211_weather_meaning_restore01/`. Chạy main v31 vẫn dùng compose root + `compose.work-advice.yaml` như dưới. Kiểm offline: đặt `PYTHONPATH=backend;.` và `DATABASE_URL=sqlite://`, rồi pytest sáu module trong RESULTS. Không chạy METHOD ghi đè hồ sơ đã seal; đo tiếp ở thư mục mới. Mã và kiểm tại máy đã xong; phụ thuộc tiếp theo là review/container verification trước đổi image, không mở vòng tìm nguồn.

## 11/12 — Hiện hành v31: sửa và chấm lời đáp bằng dữ liệu đã có

**Bước 5–6 — giải thích phương án và diễn đạt đã áp dụng lên main local v31.** [Kết quả](reports/development/20261211_existing_data_answer_review01/RESULTS.md), [chấm từng câu](reports/development/20261211_existing_data_answer_review01/REVIEW.md), [lời xem nhanh](reports/development/20261211_existing_data_answer_review01/QUICK_PREVIEW.md). Mục này thay trạng thái v30 ở các mục lịch sử. Không tìm thêm nguồn trong vòng này: cùng 56 câu development, clock, Weather và catalog v27, 50 lời đổi cách trình bày/6 giữ nguyên. Codex tự chấm theo 7 tiêu chí, không phải chuyên gia độc lập hay accuracy; câu hỏi 15 ngày vẫn không chấm được hữu ích cho toàn khoảng thiếu dự báo.

Luồng hiện hành: Weather + Farm Context → primary RAG (BM25/E5/Qdrant/RRF/BGE) → đối chiếu có nguồn và phương án công việc → Gemini sắp các câu đã kiểm → xuất lời/trích nguồn. Ba tầng số liệu–ý nghĩa, tuổi/giai đoạn–tham chiếu, điều kiện–hành động được giữ. Vòng này sửa `backend/app/services/agronomy/work_answer.py`: bỏ phép so phun lặp, viết lựa chọn có điều kiện bằng từ dễ hiểu; gộp mốc tuổi thu cùng kết luận khi cùng nguồn và đúng DAS; đưa danh sách giờ ráo dưới tiêu đề dữ kiện riêng. `tests/test_operational_work_answer.py` kiểm gộp đúng tuổi/nguồn và không đổi giờ ráo thành quyền làm. `compose.work-advice.yaml` chọn image v31. Cây thư mục nguồn không thêm module; các METHOD trong báo cáo chỉ để tái lập thí nghiệm.

569 kiểm phần mềm qua. Cùng 56 phản hồi lưu được kiểm tạo lời/schema/xuất nguồn trong image cô lập rồi container chính: 56/56 mỗi lượt, không chat/Gemini/Weather mới và không ghi DB. Main đã xác minh 6 hash mã, backend8000/frontend8080 ready200. Đây không phải trace retrieval/provider mới hoặc kiểm HTTP lưu tin nhắn mới; bằng chứng đó của v30 giữ riêng. Shared scorecard 100 RAG/450 Decision không thêm lỗi nội dung: 16 lệch V3 cũ, V4 48/48 và 176 đối chứng mất nguồn bị chặn; 4 p95 cao/1 thấp hơn, không nhận cải thiện tốc độ; Weather CSV nguyên byte.

Đầu vào vẫn `.runtime/work_advice_v27`, `.runtime/work_reference_delta/v1`; cache `.runtime/work_release_final_generation`; đầu ra vòng này `reports/development/20261211_existing_data_answer_review01/`. Chạy image đã kiểm: `docker compose -f compose.yaml -f compose.work-advice.yaml up -d --no-build --no-deps backend`. Khôi phục v30 bằng override chính xác ở `reports/development/20261211_existing_data_answer_review01/rollback/compose.work-advice.yaml` cùng compose gốc và `--project-directory .`, giữ volume. Không migration/model/index mới.

Vòng sửa lời, chấm dữ liệu cũ và áp dụng đã kết thúc. Phát triển tiếp theo lỗi câu trả lời cụ thể trên phiên bản đang phục vụ, giữ cohort đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp. Nhãn độc lập và chuẩn riêng giai đoạn còn là giới hạn nghiên cứu, không là một vòng tìm data cho đủ trước khi cho dùng tư vấn có nguồn hiện có.

## 11/12 — Ưu tiên hiện hành: hoàn thiện lời tư vấn, không treo sản phẩm vì phần nghiên cứu còn thiếu

Main **v30 đã áp dụng**, backend/frontend readiness200. [Quyết định công việc](reports/development/20261211_application_scope_closure01/RESULTS.md) sửa cách báo tiến độ gây hiểu nhầm: thiếu nguồn riêng giai đoạn hoặc reviewer NO-GO không tự chặn mọi tư vấn. Kiểm lại9 đề xuất đã lưu đủ năm cây/9 nhóm việc có source IDs; đây là kiểm binding và nội dung đề xuất, không accuracy. Không sửa mã/nguồn/cấu hình hoặc gọi model mới trong vòng chốt này.

Luồng, cây thư mục, lệnh chạy và vai trò tệp giữ như dưới; không có module mới. Nguồn riêng được bổ sung theo nhận định cần hỗ trợ, không tìm ngưỡng cho từng ngày tuổi hoặc gọi lặp reviewer để có điểm đẹp. Phát triển tiếp phải nêu lỗi câu trả lời cụ thể, sửa đúng hệ con, so trên cùng dữ liệu đủ nhóm việc rồi quyết định áp dụng. Giữ ba tầng và toàn scope tưới/tiêu/phân/phun/gieo/cấy/thu/che/phối hợp. Sáu cổng nghiên cứu/nhãn độc lập vẫn báo đúng chưa có, không nhận toàn đề tài đã nghiệm thu.

## 11/12 — Bước 3/6: công cụ review đã sửa dữ liệu, reviewer tự động chưa đạt

Main vẫn **v30**, Weather + primary RAG + Farm Context → đối chiếu nguồn → phương án → Gemini sắp câu đã kiểm; không đổi lời phục vụ/model/catalog/index. Thêm `pipelines/knowledge/work_answer_review.py`: chuẩn bị gói chấm từ9 lời đã lưu, lấy tên khoa học từ registry, chuyển thời điểm sang UTC+7 giữ nguyên instant/số, đưa nguồn ngưỡng Weather, kiểm quote theo đường dẫn và chạy provider có cap/không retry. `tests/test_work_answer_review.py` kiểm các lỗi giờ, crop alias, trích nguồn/quote sai, quyền chạy và log lỗi không lộ dữ liệu nhạy cảm. Cây thư mục nguồn thêm đúng module và tệp kiểm này; đây là công cụ nghiên cứu, không đi vào route chat.

Đầu vào: `reports/development/20261211_source_limits_review01` + `.runtime/work_advice_v27/catalog.json`; đầu ra mới [review_context_finish01](reports/development/20261211_review_context_finish01/RESULTS.md). Chạy offline `PYTHONPATH=backend;.` rồi `python -m pytest tests/test_work_answer_review.py tests/test_llm_evaluation.py -q`; chuẩn bị bằng `python -m pipelines.knowledge.work_answer_review prepare --parent reports/development/20261211_source_limits_review01 --catalog .runtime/work_advice_v27/catalog.json --output <thư-mục-mới>`. `run` gửi ra Google và cần cap tường minh; không tự chạy lại kế hoạch cũ khi mã/SHA đã đổi.

49 kiểm qua;9 câu hỏi/lời đáp/nguồn/giá trị và instant Weather giữ.9 lượt Gemini mới cho protocol đã sửa:6 JSON nhưng0 ca qua contract,3 provider errors; không dùng raw PASS làm điểm đúng nông học. Runner thực tế được lưu theo hash, lỗi và missing không bị bỏ. Có template9 ca cho người đánh giá thật, tất cả nhãn để trống; là DEV đã dùng sửa code, không biến thành held-out. Bước tiếp theo vẫn cần nguồn đúng giai đoạn/hệ trồng và nhãn độc lập thực; không lặp gọi AI lấy điểm đẹp hoặc nhận đủ8 bối cảnh từ nguồn sai mục đích. Nguồn nảy mầm ISHS/cải dầu ACIAR và đầu mối Kon Tum chưa thêm chuẩn riêng tuổi; [lý do](reports/development/20261211_review_context_finish01/source_screening.json).

## 11/12 — Main v30: phân biệt giờ ráo với giờ được khuyến nghị phun

Main local đã phục vụ **`agro-weather-backend:work-advice-v30`**; đây là trạng thái hiện hành thay v29 ở các mục lịch sử. Luồng Weather + RAG + bối cảnh cây → phép so có nguồn → phương án công việc → Gemini sắp ID câu đã kiểm → trả lời/lưu DB giữ nguyên. Catalog `.runtime/work_advice_v27`, index `.runtime/work_reference_delta/v1`, cache `.runtime/work_release_final_generation` và model Weather/E5/BGE không đổi; không migration.

`backend/app/services/agronomy/work_answer.py` tách danh sách khung ráo khỏi quyền phun: chỉ ưu tiên đối chiếu một trong hai khung khi nhiệt/gió/giật/bức xạ cùng không cao hơn, còn giờ ráo và giữ điều kiện nhãn; biến trái chiều không tự tạo điểm phù hợp. `tests/test_operational_work_answer.py` kiểm không đổi thời gian tránh mưa thành ngưỡng chung, không đánh đổi gió mạnh lấy nhiệt thấp, không dùng khung mưa ngay sau làm. `compose.work-advice.yaml` chọn image đã kiểm. Không thêm module nguồn hoặc thay cây thư mục; hai METHOD trong hồ sơ là tái lập thí nghiệm, không đường phục vụ mới.

563 kiểm liên quan qua; cùng56 DEV:17 câu phun đổi/39 nguyên, giữ toàn bộ số/nguồn/điều kiện/tuổi/phương án; tưới/phân/gieo/cấy/tiêu/thu/che và phối hợp có trong cohort. Tái biên dịch cùng9 HTTP và cùng thứ tự provider:2 câu phun đổi/7 nguyên. API mới1 cô lập và1 sau đổi đều có E5/Qdrant/BGE/Gemini thật và giữ nguồn/message;2 provider attempts/2 responses, không fallback. Shared100 RAG/450 Decision giữ16 lệch V3 cũ/0 mới;V4 48/48,176/176 đối chứng bị chặn;47 metric nguyên/28 NA/5 latency thấp hơn, không nhận tăng tốc vì tải khác. Chín review Gemini riêng có lỗi UTC/mã cây và thiếu bảng nguồn trong packet; không dùng làm nhãn nghiệm thu.

Chạy bản đã có image: `docker compose -f compose.yaml -f compose.work-advice.yaml up -d --no-build postgres redis qdrant minio backend frontend`. Rollback v29: dùng override `reports/development/20261211_source_limits_review01/rollback/compose.work-advice.yaml` cùng compose gốc (đường gốc bằng `--project-directory .`), giữ volume. Đầu ra mới: [RESULTS](reports/development/20261211_source_limits_review01/RESULTS.md), [preview cùng dữ liệu](reports/development/20261211_source_limits_review01/QUICK_PREVIEW.md), [lời API sau đổi](reports/development/20261211_source_limits_review01/http_main01/ACTUAL_ANSWERS.md), [biên bản](reports/development/20261211_source_limits_review01/deployment_final.json).

Bước kế tiếp của phạm vi khoa học là nguồn giai đoạn tương thích và nhãn độc lập thực sự, không bật lại bản đã áp dụng. [Nguồn và lý do chưa áp được](reports/development/20261211_source_limits_review01/SOURCE_REVIEW.md) ghi cụ thể8 bối cảnh/33 case; không thêm chuẩn riêng theo tuổi từ điều kiện thí nghiệm hoặc nguồn sai hệ trồng. Sáu cổng đầy đủ chưa được nhận hoàn tất; đất chỉ nhắc quan sát.

## 11/12 — Đang phục vụ v29: kiểm dữ liệu giờ và khôi phục dịch vụ

**Main local hiện dùng `agro-weather-backend:work-advice-v29`; 8000/8080 đã kiểm sẵn sàng sau đổi.** Trạng thái này thay v28 ở các mục lịch sử bên dưới. Luồng vẫn là Weather + RAG + bối cảnh cây → đối chiếu nguồn → phương án công việc → lời đáp có trích dẫn. Catalog `.runtime/work_advice_v27`, index `.runtime/work_reference_delta/v1` và cache phục vụ `.runtime/work_release_final_generation` giữ nguyên. [Báo cáo](reports/development/20261211_completion_audit01/RESULTS.md), [lời HTTP thực](reports/development/20261211_completion_audit01/http_provider01/ACTUAL_ANSWERS.md), [biên bản áp dụng](reports/development/20261211_completion_audit01/deployment_final.json).

Trách nhiệm các tệp vừa sửa, không thêm module nguồn: `backend/app/schemas/hourly_weather.py` loại giá trị không hữu hạn hoặc sai miền định nghĩa (ví dụ RH 150%, mưa/gió âm), cả khi phục hồi point từ cache/snapshot; `backend/app/services/hourly_weather/normalizer.py` đánh dấu biến thiếu nếu có giờ thiếu/lỗi, không điền mưa bằng 0; `tests/test_hourly_weather.py` kiểm dữ liệu lỗi, trạng thái partial và phục hồi point. `configs/rag_sources/work_relations_v1.json` sửa đúng hash cha sau khi xác minh nguyên vẹn sáu bản ghi được tham chiếu; không thêm cạnh/ngưỡng và không bật graph. `compose.yaml` thêm `unless-stopped` cho PostgreSQL/Qdrant/MinIO; `compose.work-advice.yaml` chọn image đã kiểm. Cây thư mục và vai trò các module khác giữ như phần mô tả hiện có.

Khởi động đủ dịch vụ phục vụ đã có image: `docker compose -f compose.yaml -f compose.work-advice.yaml up -d --no-build postgres redis qdrant minio backend frontend`. Khi chỉ đổi backend đã kiểm: thêm `--no-deps backend` thay danh sách dịch vụ. Override v28 để quay lại nằm tại `reports/development/20261211_completion_audit01/rollback/compose.work-advice.yaml`; giữ image v28 và volume, không chạy migration trong lần đổi này.

Đo cùng 56 câu DEV/clock/Weather/tri thức: 56 packet và lời đáp nguyên; 558 kiểm liên quan đạt. 16 đối chứng QC cùng bộ từ 0/16 qua trước sửa thành 16/16 qua sau sửa, không là forecast accuracy. 9 HTTP đầu giữ nguồn/Gemini, nhưng chỉ 8 có primary RAG thành công; một câu tưới phân gặp lỗi client Qdrant rồi kiểm lại đúng câu đã qua (E5 query cache hit, Qdrant/BGE thật). Thêm một smoke main đã qua. Tổng 11 POST gồm hai lượt lặp, 11 phản hồi Gemini hợp lệ/12 attempts/1 attempt lỗi dùng fallback; không coi là 11 mẫu chất lượng độc lập. Shared scorecard giữ 16 lệch V3 cũ/0 mới; V4 48/48 và 176/176 đối chứng mất nguồn bị chặn; 5 p95 cao hơn lần trước được báo, không nhận tăng tốc hoặc SLA.

**Hoàn thành bản sửa vận hành/QC có phạm vi; chưa nghiệm thu đủ sáu cổng khoa học.** Khảo sát thêm 6 hồ sơ nguồn chưa nhận được chuẩn môi trường riêng cho 8 bối cảnh tuổi (33 ca); không biến môi trường thí nghiệm thành tối ưu ngoài ruộng. Đánh giá độc lập/held-out, kiểm đầy đủ Weather/Decision theo phạm vi đã khóa và SLA vẫn chưa được xác nhận. Bản hiện hành tiếp tục tư vấn đủ nhóm công việc từ nguồn phù hợp, đất chỉ là lưu ý quan sát. Các giới hạn và điều kiện kết thúc được chốt trong [phạm vi hoàn thành](reports/development/20261211_completion_audit01/COMPLETION.md); không cần bật lại v28 hoặc chạy lại training để thay các bằng chứng thiếu.

## 11/12 — Đang phục vụ v28: bản sửa Bước 6 đã kiểm với Gemini thực

**Main local đã đổi sang `agro-weather-backend:work-advice-v28`, catalog `.runtime/work_advice_v27` và index `.runtime/work_reference_delta/v1`.** Backend 8000/frontend 8080 đều sẵn sàng. [Kết quả và tái lập](reports/development/20261211_work_release_finish01/RESULTS.md), [lời thực đủ nhóm việc](reports/development/20261211_work_release_finish01/QUICK_PREVIEW.md), [biên bản sau đổi](reports/development/20261211_work_release_finish01/deployment_final.json). Trạng thái này thay các dòng lịch sử “chưa bật” bên dưới; không sửa báo cáo cũ.

Luồng hiện tại: Weather giờ đã kiểm + bối cảnh cây/công việc → primary RAG theo phạm vi (BM25/E5/Qdrant/RRF/BGE, nguồn canonical và projection work đã rà khi nhánh canonical trống) → phép so/điều kiện/phương án → Gemini sắp thứ tự các câu đã kiểm → máy chủ giữ đủ dữ kiện, nguồn và điều kiện khi xuất lời. Gemini không tự bổ sung ngưỡng, liều hay giai đoạn. Cờ legacy gap-only/free-form vẫn tắt, không có nghĩa primary RAG của work route không chạy. Weather AI/research và các mode nguồn thời tiết khác giữ riêng; vòng này không đổi model hoặc kết quả forecast.

Trách nhiệm thay đổi: `work_answer.py` gom đúng khung phun liền nhau trong kết luận, giữ chi tiết từng giờ; ghi rõ tham chiếu môi trường chung; đặt điều kiện tưới trước lý do nhiệt; chỉ làm rõ đề xuất gieo khi có phương pháp đúng phạm vi đã rà. `test_operational_work_answer.py` kiểm không lấp giờ thiếu và không dùng nguồn chưa rà/khác hệ trồng để mở đề xuất. `compose.work-advice.yaml` chọn image/catalog/index/cache đã kiểm, không chạy migrations. Cây thư mục nguồn không đổi; đầu vào là hai thư mục runtime nêu trên, cache là `.runtime/work_release_final_generation`, đầu ra đo ở `reports/development/20261211_work_release_finish01/`.

253 kiểm phần mềm đạt. Cùng 56 câu development/clock/Weather/catalog: 50 lời đổi, 6 nguyên; 56 giữ số/nguồn/điều kiện/phương án. Tự rà tác giả: 28 rõ/hữu ích hơn trong phạm vi đã rà, 22 chỉ rõ nhãn phạm vi chung, 6 nguyên; không là nhãn độc lập/accuracy. Trước đổi 35/35 API đủ nhóm có E5/Qdrant/BGE/Gemini thực; sau đổi 2/2 smoke tưới/phân lá cũng đạt. Tổng 40 attempts Gemini, 37 phản hồi hợp lệ và 3 attempts lỗi đã dùng fallback; không giấu lỗi hoặc nhận model chính thành công khi thực tế dùng dự phòng.

Chạy stack đã có image/catalog/index: `docker compose -f compose.yaml -f compose.work-advice.yaml up -d --no-build --no-deps backend`. Bản override v27 chính xác để quay lại được lưu trong `reports/development/20261211_work_release_finish01/rollback/compose.work-advice.yaml`; kiểm file hiện tại còn thuộc vòng này trước khi phục hồi rồi chạy cùng lệnh. Container thử 8014 đã dọn, không xóa volume/image v27.

Vòng sửa và áp dụng local này đã hoàn tất trong phạm vi nêu trên. Sáu cổng khoa học đầy đủ vẫn chưa đóng: 33 ca thiếu nguồn riêng theo giai đoạn, nhãn độc lập còn thiếu; 16 lệch V3 giữ nguyên, V4 48/48 và đối chứng 176/176. Shared 100 RAG/450 Decision không có lỗi mới, Weather CSV nguyên byte; không nhận toàn hệ thống tốt nhất/forecast skill/SLA từ các kiểm này. Việc nghiên cứu kế tiếp là nguồn giai đoạn tương thích và đánh giá độc lập theo kế hoạch, không quay lại tìm nguồn chung chung để chặn mọi sửa chữa công việc đã có căn cứ.

## 11/12 — Bước 6: đã phân loại đủ 16 lệch kiểm nguồn

[Chẩn đoán từng ca và phương pháp](reports/development/20261211_source_contract_resolution01/RESULTS.md): 7 ca đổi cách viết đã khai báo, 4 ca viết rõ mốc tuổi DAS, 5 ca gom phạm vi lặp có đủ chủ sở hữu trích dẫn. Kiểm lại cùng output đóng băng: V3 vẫn 32/48, V4 bảo toàn công khai 48/48, 176/176 đối chứng mất/sai nguồn bị chặn; 2 ca làm rõ không có packet ghi riêng. Không nhận đây là tăng độ chính xác hoặc sửa 16 lỗi nông học; không ghi đè gate cũ. Không sửa mã trả lời, validator, nguồn, image hoặc chat chính.

Lệnh tái lập: `python -m pipelines.system_evaluation contract-audit --run <system02-đã-lưu> --output <thư-mục-mới>`; chẩn đoán và đoạn yêu cầu/hiển thị ở `METHOD_DIAGNOSE.py.txt`, `CASES.md`, `case_diagnoses.jsonl` trong hồ sơ. Luồng, cây thư mục và trách nhiệm mã nguồn không đổi. Đã đóng phần phân loại 16 ca của mục 2 trong FINISH_PLAN; tiếp rà lời 56 câu và nhánh Gemini/fallback định phục vụ, rồi áp dụng và xác minh đúng bản.

## 11/12 — Bước 6: chốt bản kiểm cuối và điều kiện đưa vào dùng

Đường kết thúc hiện hành nằm trong [FINISH_PLAN](reports/development/20261211_release_readiness01/FINISH_PLAN.md), thay chỉ dẫn chung “tiếp tục tìm nguồn rồi mới bật” ở các mục lịch sử. Giữ yêu cầu ba tầng và sáu cổng đầy đủ; phân biệt thiếu ngưỡng riêng theo tuổi với lỗi khiến tư vấn công việc không dùng được. Kiểm lại 56 packet đã lưu: 33 thiếu liên kết giai đoạn riêng nhưng cả 56 vẫn có khuyến nghị có điều kiện; sự hiện diện đó không phải điểm đúng nông học.

Đã đóng gói đúng bốn tệp backend cuối thành `agro-weather-backend:work-advice-v28-rc1`, dùng catalog `.runtime/work_advice_v27` và index `.runtime/work_reference_delta/v1`. Image ứng viên có mã bên trong, không gắn đè tệp Python từ máy chủ. [Kết quả](reports/development/20261211_release_readiness01/RESULTS.md): 35/35 ca API đủ nhóm việc giữ số, nguồn, điều kiện và lời lưu DB; 35/35 trace xác minh E5/Qdrant/BGE, 0 cache query. Không thêm nhãn đúng nông học, không sửa mã trả lời hoặc đo cải thiện lời đáp trong vòng đóng gói. Phương pháp tái lập ở `METHOD_DOCKER.py.txt`, `METHOD_HTTP.py.txt`, `METHOD_RUNTIME_AUDIT.py.txt` trong hồ sơ đó; không nhúng lại index, sửa Weather Model hoặc đổi schema.

Điểm cần phân biệt khi áp dụng: chat chính có khóa Gemini; container kiểm tích hợp dùng khóa rỗng, 0 gửi ngoài. Không coi nhánh diễn đạt dự phòng đã kiểm là Gemini thật đã kiểm. Main vẫn image v27/catalog v25; chỉ báo “đã bật” sau thay phiên bản và kiểm lại thực tế. Các trách nhiệm mã nguồn, cây thư mục và lệnh chạy hệ thống bên dưới giữ nguyên.

## 11/12 — Bước 3–4 và 6: nguồn phân lá đã nối vào primary RAG, chưa đổi chat chính

[Kết quả và phương pháp](reports/development/20261211_foliar_retrieval_finish01/RESULTS.md) thay tiến độ trung gian ngay dưới. Cùng 56 câu development: 8 câu phân lá lấy đủ hai evidence mục tiêu (trước 0/8); 48 danh sách xếp hạng vốn có nguồn giữ nguyên. Đây là can thiệp projection dữ liệu với nhãn nhu cầu của tác giả, không phải accuracy chuyên gia. 17 lời có phun được sửa và tự rà rõ hơn, 39 lời nguyên; giữ số, nguồn, điều kiện và ứng viên. Lời thực ở [QUICK_PREVIEW](reports/development/20261211_foliar_retrieval_finish01/QUICK_PREVIEW.md).

Luồng: Weather + bối cảnh cây → primary BM25/E5/Qdrant/RRF/BGE → nguồn và phương án có điều kiện → diễn đạt có dẫn nguồn. Khi canonical reference có nguồn thì giữ tập ứng viên; khi trống thì tra projection work reference đã kiểm cây/vật tư. Index delta có 20 row tham khảo, fact_ids rỗng, không nâng thành fact canonical hoặc quyền phun. SQL, corpus/chunking, collection cũ và Weather Model giữ nguyên.

Các trách nhiệm mới nằm trong tệp hiện có: reference_rag.py dựng/kiểm projection, filter trước query và trace collection thực dùng; canonical_reference.py ghi đúng nhãn source reference; core/config.py thêm rag_work_reference_index_path mặc định None; pipelines/development_evaluation.py thêm CLI work-reference-index; work_answer.py trình bày giờ cân nhắc, so sáng/chiều và giải thích chênh nhiệt/gió/bức xạ; tests/test_reference_rag.py và test_operational_work_answer.py kiểm scope, binding, điểm bằng nhau và lời đáp. Không thêm module nhỏ cho từng câu.

Đầu vào là .runtime/work_advice_v27/catalog.json (2075 hàng, không đổi); index mới .runtime/work_reference_delta/v1 (20 vector). Dựng bằng python -m pipelines.development_evaluation work-reference-index --output <thư-mục-mới> --allow-index-write trong môi trường model/Qdrant đã xác minh, với RAG_WORK_ANSWER_CATALOG_PATH trỏ catalog đã rà. Bật thử bằng RAG_WORK_REFERENCE_INDEX_PATH trỏ index mới; để trống giữ tuyến hiện hành. Không ghi đè index/report cũ.

1101 test rộng đạt ở bản trước chỉnh trình bày cuối; 249 test nguồn/lời đáp ở bản cuối đạt, các tập chồng nhau. 35 + 8 + 3 lượt API đã kiểm; SQL READ ONLY xác minh 46/46 E5/Qdrant/BGE. Gemini tắt trong máy thử nên không nhận generation success. Shared scorecard vẫn 16 bất đồng V3 cũ, 0 mới; Weather CSV không đổi, không training.

Bước 3 đã khảo sát thêm 8 nguồn nhưng chưa nhận chuẩn stage riêng: 33 ca thuộc 8 bối cảnh vẫn thiếu, 14 ước tính có nguồn, 9 không có context. [Hồ sơ nguồn](reports/development/20261211_foliar_retrieval_finish01/SOURCE_REVIEW.md) giải thích khác hệ trồng, gốc tuổi và đại lượng; không lấy NFT, nhiệt vùng rễ hoặc lịch bón/thu thay chuẩn ngoài ruộng. Chưa nghiệm thu toàn hệ thống. Main local image v27/catalog v25 giữ nguyên, container8012 đã dọn,8000/8080 đều200. Tiếp theo vẫn là nguồn giai đoạn tương thích và kiểm độc lập/phạm vi vận hành đã nêu trong kế hoạch; đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che, đất chỉ là lưu ý.

## 11/12 — Bước 3–4 và 6: đang nối nguồn phân lá vào Hybrid, sửa lời phun

Hồ sơ mới: reports/development/20261211_foliar_retrieval_finish01/. Giữ nguyên 56 câu/clock/Weather và catalog v27 từ vòng gate_acceptance01; main vẫn image v27/catalog v25. Không sửa hoặc ghi đè báo cáo cũ. Phạm vi đủ năm cây và toàn bộ nhóm công việc; phân lá là lỗi truy xuất đang sửa.

reference_rag.py bổ sung projection riêng cho nguồn GENERAL_MATERIAL_GUIDANCE đã rà, kiểm manifest/catalog/parent và scope cây–vật tư trước BM25/E5/Qdrant/RRF/BGE; không nhập thành fact canonical hoặc quy tắc cho phép làm. Index delta chỉ chứa nguồn được kiểm, không nhúng lại corpus/chỉ mục cũ. canonical_reference.py giữ nhãn EXACT_SPAN_REVIEWED_WORK_REFERENCE cho các nguồn này. core/config.py có rag_work_reference_index_path mặc định None, chưa bật serving. pipelines/development_evaluation.py thêm lệnh work-reference-index --output <thư-mục-mới> --allow-index-write; cần cấu hình catalog v27 và môi trường có model/index đã xác minh như tuyến chính. Các delta vector được ghi collection mới có địa chỉ theo nội dung, không ghi SQL hoặc xóa collection cũ.

Kết quả chưa đo xong, không nhận đã đạt. Phần kế tiếp là kiểm nguồn/eligibility, chạy truy xuất thực trên câu cố định rồi rà lời phun. Nguồn tuổi tìm mới chỉ nhập khi đúng hệ trồng và gốc tuổi, không lấy lịch bón/thu hoặc thí nghiệm thủy canh làm chuẩn ngoài ruộng.


## 11/12 — Bước 1–6: kết quả đã đo tới API, toàn hệ thống chưa đạt

Trạng thái này thay phần tiến độ trung gian ngay dưới. [Biên bản và số đo](reports/development/20261211_gate_acceptance01/RESULTS.md) khóa 56 ca development của baseline v27/catalog v25: 25 lời đổi, 31 nguyên; giữ Weather, tuổi, ứng viên và các trích đoạn/điều kiện cũ. Tự rà Codex tác giả: 9 tốt hơn trong phạm vi đã rà, 16 có điểm được/mất, 31 nguyên; không phải nhãn chuyên gia hoặc độ chính xác. 908 kiểm phần mềm đạt; 33 ca API lõi cuối + 2 probe riêng đã kiểm. Main8000/frontend8080 vẫn200, image v27/catalog v25; container thử8011 đã dọn, chưa áp ứng viên.

Luồng không đổi: Weather + RAG + bối cảnh cây → điều kiện, phương án → diễn đạt có nguồn. Catalog ứng viên là .runtime/work_advice_v27 (2075 hàng): sửa59 metadata chương PDF, thêm1 thao tác gieo ngò từ CTU; không ghi SQL canonical/vector index. Các tệp chịu trách nhiệm thay đổi:

- configs/rag_sources/work_runtime_source_reviews_v1.json: review nguồn/heading/ranh giới và thao tác gieo có provenance.
- pipelines/development_evaluation.py, reviewed_section_titles: builder kiểm đoạn trích đúng phía heading trên trang ranh giới; không fuzzy-match hoặc đổi tên chỉ theo cây.
- backend/app/services/agronomy/work_answer.py: scope lần bón, ý định “để gieo” khác tuổi sau gieo, chủ thể tưới/phun của danh sách giờ, kết luận phần cửa sổ mưa đã có; giữ attempt log riêng của lần diễn đạt kể cả lỗi/hủy.
- tests/test_operational_work_answer.py: hồi quy biên nguồn, ý định, bảo toàn atom/care, giờ tưới/phun, mưa thiếu phần và telemetry. Chi tiết phương pháp/harness ở METHODS.md trong hồ sơ nghiệm thu; không thêm module nguồn nhỏ mới.

Trace68 lần lặp:58 có E5/Qdrant/BGE,10 ca phân lá của cả5 cây không có primary reference đủscope; vẫn có nguồn công việc được rà. Không nói Hybrid đã chạy đủ mọi câu. Gemini tắt trong API thử; lời fallback không được tính thành generation success. Review Gemini riêng bị auto-review chặn trước process,0 payload gửi; dùng Codex tự rà không mù tại máy.

**Cổng còn mở:**33 ca tuổi–stage quy về8 bối cảnh thiếu nguồn tương thích;14 có ước tính stage,9 khôngcontext; không coi nhiệt chung là tối ưu riêng tuổi. Chưa có nhãn retrieval theo nhu cầu để đo Recall/nDCG mới;16 lời phun còn nặng số. Scorecard chung vẫn16 bất đồng V3,28 metric NA; không đổi chuẩn để lấy PASS. Đó là các phụ thuộc tiếp theo trong [bảng cổng](reports/development/20261211_gate_acceptance01/GATES.md), [dữ liệu cần](reports/development/20261211_gate_acceptance01/DATA_REQUIREMENTS.md). Đủ tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che; đất chỉ là lưu ý, không yêu cầu đo.

Cách dựng lại catalog: python -m pipelines.development_evaluation prepare-work-runtime --output <thư-mục-mới> --payloads reports/development/20261208_work_recommendations01/payloads/requests.jsonl --baseline reports/development/20261209_hourly_primary01/replay_final02/answers.jsonl. Dùng môi trường/backend PYTHONPATH đã nêu ở hướng dẫn chạy hiện hành; không ghi đè catalog/report đã có. Scorecard chuẩn vẫn python -m pipelines.system_evaluation run --output <thư-mục-mới> và compare. Lời thực, không phải bản viết tay, ở [ACTUAL_ANSWERS.md](reports/development/20261211_gate_acceptance01/ACTUAL_ANSWERS.md).

## 11/12 — nghiệm thu Bước 1–6 đang thực hiện

Đã khóa lại 56 ca development bằng `(cohort, case_id)` và xác minh 294 tệp của
baseline v27/catalog v25. Hồ sơ mới ở
`reports/development/20261211_gate_acceptance01/`. Replay đầu giữ nguyên 56 packet
và lời đáp, kiểm khoảng mưa/giờ không mưa, chênh nhiệt–ẩm và trích nguồn.

Bước 3–4 đang sửa metadata theo chương PDF: thêm bốn review rau muống/cải canh/
cải bẹ/ngò và kiểm đoạn trích ở hai phía tiêu đề trên cùng trang; sửa phần cuối
chương xà lách. `reviewed_section_titles` trong `pipelines/development_evaluation.py`
thực hiện phép nối đó. Catalog ứng viên `.runtime/work_advice_v26` sửa 59 hàng
metadata; chưa thay SQL, vector index, ngưỡng hoặc serving. Chạy lại bằng lệnh
`prepare-work-runtime` hiện có với hai input đã khóa trong manifest catalog v25.

Bước 6: `work_answer.py` lưu attempt log của riêng lượt sắp xếp, kể cả lỗi/hủy;
giữ cache và không tạo retry ẩn. Bốn tình huống phần mềm trước 0/4, sau 4/4.
Lời lệch cửa sổ bón được gắn rõ lần bón đang xét, tránh hiểu mốc lần hai thành
lệnh cấm mọi lần bón. Chưa nhận toàn hệ thống đạt; số test là kiểm phần mềm.
Lượt chấm 56 gói qua Gemini bị automatic approval review chặn trước khi chạy,
0 payload gửi; phần rà nội dung tiếp tục tại máy, không vượt chặn bằng tuyến khác.

## Nghiệm thu hiện hành — Bước 1–6, cập nhật 10/12

[Kế hoạch sáu cổng](docs/development/AGRO_WEATHER_DECISION_PLAN.md#1012--kế-hoạch-nghiệm-thu-hiện-hành-qua-từng-cổng-không-chốt-từ-bản-sửa-riêng)
điều hành phần việc còn lại. Giữ baseline local v27/catalog v25 và 56 câu development
đã lưu; nghiệm thu lời đáp dự kiến 56 × 7 = 392 mục mỗi bản, chưa phải nhãn đã chấm.
Phạm vi vẫn đủ năm cây và tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che, ba tầng
Weather → cây và giai đoạn → điều kiện, tác động và lựa chọn công việc có nguồn.

Ưu tiên hiện tại: kiểm lại manifest và hợp đồng Weather, hoàn tất hồ sơ 33 ca
thiếu liên kết tuổi–giai đoạn, rồi nghiệm thu RAG, Decision và toàn lời đáp trên
cùng bộ. Nguồn thiếu phải bổ sung/kiểm phạm vi; phân loại được khoảng trống chưa
có nghĩa đã đáp ứng đầy đủ theo tuổi. 854 test đạt và triển khai một bản sửa local
không thay cổng nội dung. Còn 16 bất đồng V3 và telemetry nhánh lỗi provider phải
được xử lý trong nghiệm thu tích hợp. Chi tiết lý do và số đo cũ nằm trong
[nhật ký](docs/development/DEVELOPMENT_EVIDENCE_LOG.md).

Đây là thay đổi kế hoạch nghiệm thu và trách nhiệm báo cáo; không thay mã, kho,
cấu hình phục vụ, cây thư mục hoặc lệnh chạy. Kết quả model Weather và các thí
nghiệm RAG tương thích được dùng lại, không chạy lại để làm đủ báo cáo.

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

Xem [kết quả](reports/development/20261210_work_gap_completion01/RESULTS.md), [nguồn giữ/bỏ](reports/development/20261210_work_gap_completion01/SOURCE_REVIEW.md), [ca còn thiếu](reports/development/20261210_work_gap_completion01/DATA_REQUIREMENTS.md).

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
Xem [kết quả](reports/development/20261210_stage_source_completion01/RESULTS.md), [lời API thật](reports/development/20261210_stage_source_completion01/ACTUAL_ANSWERS.md), [nguồn giữ/bỏ](reports/development/20261210_stage_source_completion01/SOURCE_REVIEW.md),
[và ca còn thiếu](reports/development/20261210_stage_source_completion01/COVERAGE.md). Các báo cáo trước giữ nguyên.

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
nguồn tương thích. Xem [kết quả cuối](reports/development/20261210_quality_contract01/RESULTS.md),
[nhận xét từng câu](reports/development/20261210_quality_contract01/review02/REVIEW.md) và [đối chiếu nhận xét sai](reports/development/20261210_quality_contract01/ADJUDICATION.md).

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

Xem [kết quả](reports/development/20261210_answer_finish02/RESULTS.md), [lời HTTP cuối](reports/development/20261210_answer_finish02/ACTUAL_ANSWERS.md) và [lý do chọn nguồn](reports/development/20261210_answer_finish02/SOURCE_REVIEW.md).

## G6.5D — toàn lời đáp và lựa chọn giờ phun có điều kiện, 10/12/2026

Vòng `reports/development/20261210_work_answer_review01/` chấm cùng56câu
của solar_meaning01 bằng7tiêu chí có nhận xét/quote từngca. Đây là Codex
phát triển tựrà theo nguồn, không phải chuyên gia hoặc held-out. Kết quả
so cặp20tốt hơn,2được/mất,34nội dung cơ bản nguyên; không lấy đổi vị trí
của56lời thành56quyết định nông học tốt hơn. review_final02/REVIEW.md v? review_final02/review_ledger.jsonl
lưu các lỗi còn lại và source_support không thay hiệu quả thực địa.

`work_feasibility.py::summarize_hourly_spray_choices` đọc toàn candidates
đã tính, hiện tối đa6khung có buffer ráo dương và giải thích nhiệt/ẩm/gió/
giật/bứcxạ/thời gian trước mưa. Không tự chọn một winner từ giờ ráo dài
nhất; không đặt rainfast/số giờ làm/liều/ngưỡng. Candidates/loại trừ cũ còn
nguyên, danh sách chỉ là lựa chọn có điều kiện để đối chiếu nhãn sản phẩm.

`work_answer.py` đặt đề xuất ngay sau Weather, giữ tuổi/reference sau đó;
chỉ lấy pre_harvest/days_to_harvest làm cutoff khi bón, không lôi thao tác
thu hái từ cùng tài liệu. Mốc thu và PHI cho phun vẫn giữ. Nguồn chỉ cách
gieo không được dùng cho suy luận thoát nước; quan hệ ngò đãreview giữ.
Che nói đúng bứcxạ, không đổi GHI thành sunshine_duration hay nắnggắt.

Catalog v18 giữ nguyên; image work-advice-v20 đã áp local với cùng catalog.
Chạy METHOD_REPLAY_FINAL05.py.txt với PYTHONPATH=backend;. DATABASE_URL=
sqlite://; không ghi đè output đã có. replay_final05 khóa hash đầu/cuối,
giữ56câu/clock/Weather/nguồn liên quan và toàn ứng viên; chỉ bỏ một nguồn
thu hái lạc việc. Các lượt trước/lỗi được giữ để audit. Tests/shared/HTTP,
receipt/adoption và giới hạn cuối nằm trong RESULTS.md; không đổi chỉ mục
E5/BGE, prompt hoặc Weather model.

Phụ thuộc chưa xong: ghi chú nguồn còn tiếng Anh/một số ý tưới gần trùng,
nguồn xác định khi nào thực sự cần che, stage–môi trường–tác động và nhãn
sản phẩm phù hợp,16lỗi legacy và review độc lập. Giữ đủ tưới/phân/phun/gieo,
cùng cấy/tiêu/thu/che; không nhận toànG6.5D xong từ software checks.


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
Xem [lời HTTP thực](reports/development/20261210_work_answer_review01/ACTUAL_ANSWERS.md) và [kết quả cuối](reports/development/20261210_work_answer_review01/RESULTS.md).

## G6.5D — ý nghĩa bức xạ và giới hạn phân mức nắng, 10/12/2026

Vòng `reports/development/20261210_solar_meaning01/` sửa thiếu giải thích
trong lời ngò và các công việc khác. Dữ liệu mới ở
`configs/rag_sources/weather_sky_reference_v1.json::radiation_effect`:
quan hệ năng lượng Mặt Trời → nhiệt độ lá, nguồn FAO có URL/đoạn trích,
span và checksum HTML. Builder `pipelines/development_evaluation.py`
kiểm tài liệu/đoạn trước khi đóng catalog; `weather_reference.py` giữ
phạm vi GHI trung bình giờ và không suy mức nắng/nhiệt lá/quyền làm việc;
`work_answer.py` hiển thị một ý giải thích có citation riêng.

Đây chưa phải thang nắng nhẹ/vừa/gắt. Nguồn BOM/WMO 120 W/m² dành cho
bức xạ trực tiếp để tính thời gian có nắng, không áp lên GHI; không tự đặt
ngưỡng nắng gắt hay lượng tưới. Số Weather, tuổi/stage, nguồn/quy trình và
ứng viên không đổi. Báo cáo giữ lý do nguồn dùng/bỏ và giới hạn này.

Dựng `.runtime/work_advice_v18/` bằng lệnh prepare-work-runtime như v17;
chạy `python reports/development/20261210_solar_meaning01/METHOD_REPLAY.py.txt`
với `PYTHONPATH=backend;.` và `DATABASE_URL=sqlite://` để so cùng 27 ca cũ
và 29 HTTP đã lưu. Đây là development, không phải held-out/gold. 54/56
lời thêm ý giải thích, 2 outlook giữ nguyên; cả 56 giữ dữ kiện và phương án.
828 tests và 9 HTTP mới qua, trace0Gemini; đã áp local image/catalogv18,
ready8000/8080 khớp. Shared giữ16V3cũ/0mới, WeatherCSVnguyên. Receipt và
rollback pre-solar-meaning-20261210 ghi trong RESULTS.md.
Phụ thuộc tiếp: nguồn phân mức tương thích và review độc lập; không nhận
bổ sung quan hệ vật lý là đã đóng toàn ba tầng hoặc làm dự báo tốt hơn.

## G6.5D — đủ nhóm tưới, phân, phun và gieo, 10/12/2026

Vòng hiện hành: `reports/development/20261210_core_work_evidence01/`.
Bổ sung 14 hồ sơ nguồn có trang/trích đoạn/checksum vào
`configs/rag_sources/work_runtime_source_reviews_v1.json`, tạo 22 bản ghi
đúng cây và công việc. Có hướng dẫn gieo cho cải xanh, cải cúc, xà lách,
rau muống hạt; giữ hướng dẫn ngò đã có. Thêm cách tưới, tưới phân và chăm
sóc sau bón; hướng dẫn kiểm tra nhu cầu phun thuốc từ Viet-SHEP 2026 và
vai trò phân bón lá từ nguồn Gia Lai. Tài liệu tải về chỉ là bằng chứng
local, không commit PDF/HTML hay catalog tạo ra.

`pipelines/development_evaluation.py::prepare_work_runtime_catalog` kiểm
nguồn gốc, span, role, hệ trồng và mục tiêu trước khi đóng catalog.
`work_answer.py` chọn một bổ sung đúng việc/vật tư, giữ điều kiện của nguồn;
không ghép lịch bón hoặc đặt liều mới. Hướng dẫn trồng cạn lấy lá không
được áp sang rau muống nước hoặc sản xuất hạt. Bộ nhận diện phân bón lá
được sửa ranh từ để “tưới phân cho xà lách” không bị mất tuyến trả lời.

Catalog ứng viên `.runtime/work_advice_v17/` có 2070 rows; sáu khoảng môi
trường, stage, Weather và E5/BGE giữ nguyên. V15 là baseline; v16 là bản
chuẩn bị chưa phục vụ, v17 thêm ràng buộc lấy lá rõ ràng. Nguồn mới là lớp
tri thức có cấu trúc phục vụ lời đáp; không tuyên bố đã tạo vector mới.

Đánh giá cùng 27 câu cũ và ma trận development 25 câu (năm cây × tưới,
tưới phân, thuốc, phân lá, gieo). Clock và forecast được đóng băng; giữ các
ca chưa có tuyến work ở baseline, không tạo lời cũ giả. Chạy `python
reports/development/20261210_core_work_evidence01/METHOD_EVALUATE.py.txt`
với `PYTHONPATH=backend;.` và `DATABASE_URL=sqlite://`. Kết quả, hồi quy,
nguồn giữ/bỏ, kiểm HTTP và adoption được ghi trong report. Việc có nguồn
không thay nhãn chuyên gia, chỉ số dự báo hoặc đầy đủ giai đoạn cho mọi tuổi.

Đã áp backend local image `work-advice-v17`/catalogv17 sau 815 tests và
29 ca HTTP cuối; trace xác nhận 0 Gemini. Ban đầu 16 HTTP429, sau hết cửa
sổ giới hạn kiểm lại chậm hơn; không đổi limit/khóa. Source coverage ma trận
20→25/25, tuyến work24→25/25; 27 cũ giữ nguồn/điều kiện/ứng viên. Shared
16 V3 cũ/0 mới, WeatherCSV nguyên; không nhận quality/Recall/forecast gain.
Rollback `pre-core-work-20261210` và before.compose.yaml trong report.
Phụ thuộc tiếp: review độc lập trên bộ giữ lại và nguồn đúng phạm vi cho
các ca thực còn yếu; không đặt nhãn/liều cho sản phẩm chưa xác định.

## G6.5D — nối trạng thái trời và quy trình cây con, 10/12/2026

Vòng hiện hành: `reports/development/20261210_sky_stage_completion01/`.
`work_decision.py::checked_hourly_work_windows` giữ mã trời/mây ở đúng mốc
thay vì làm mất khi chuẩn hóa cho lời đáp. `weather_reference.py::hourly_sky_descriptions`
đọc codebook có nguồn trong `configs/rag_sources/weather_sky_reference_v1.json`;
trời quang ban đêm không thành có nắng. Bức xạ chỉ so mạnh nhất trong các
giờ của khoảng hỏi, giữ trung bình giờ GHI, không gán ngưỡng nắng gắt từ
nhiệt độ hay ngưỡng bức xạ trực tiếp của WMO.

`work_answer.py` dùng ý định cấy để chọn tham chiếu quy trình cây con khi
tuổi DAS và phương pháp chưa nhập; không đổi sang DAT, không xác nhận lá/rễ
hoặc tự tạo thời lượng stage. Giữ phương pháp đã nhập. Khi giai đoạn và
công việc trích cùng nguồn, gộp citation phải giữ điều kiện và giới hạn từ
cả hai lượt. Đã dựng catalog `.runtime/work_advice_v15/`, chỉ thêm codebook;
2048 rows,6 ranges,3 aftercare,stage/index nguyên. Không sửa prompt hay train.

Đo cặp 17saved+10HTTPsaved với câu/clock/forecast gốc. Dựng lại projection
mới từ chính `response.hourly_weather`, buộc normalized hash khớp nguồn đã
lưu và mọi trường Weather cũ nguyên. Lệnh `python
reports/development/20261210_sky_stage_completion01/METHOD_REPLAY.py.txt`
trong môi trường `PYTHONPATH=backend;.` và `DATABASE_URL=sqlite://`.
Report ghi source/candidate retention, stage thay đổi, các mức không có
nguồn, kết quả kiểm thử, shared scorecard và serving receipt. Ba tầng là
liên kết có kiểm phạm vi, không đồng nghĩa mọi tuổi cây đều có dải chuẩn
hoặc đã có nhãn chuyên gia. Không lấy số test làm chất lượng nông học.

Đã áp local image `work-advice-v15`/catalogv15 sau801tests và9/9HTTP,
trace0Gemini;checksumcode/catalogvàready8000/8080khớp. Rollback image tag
`pre-sky-stage-20261210`, profile `before.compose.yaml` trong report. Shared
100RAG/450Decision giữ16lỗiV3cũ/0mới;WeatherCSVnguyên,47metricnguyên28NA5p95
xấu,khôngnhậnskill/speedup. Phụ thuộc tiếp là nguồn vàreviewđộc lập đúng
phạmvi,khônglàthêm câu nhắc hayngưỡngprompt.

## G6.5D — nhận xét bằng lời và đối chiếu ba tầng, 09/12/2026

Hiện hành: `reports/development/20261209_explicit_weather_judgment01/`.
User chỉ ra có số nhiệt/độ chênh không đồng nghĩa có nhận xét. Hàm
`weather_reference.py::crop_environment_meaning` diễn giải nóng hơn/lạnh hơn,
ẩm hơn/khô hơn hoặc nằm trong khoảng của đúng nguồn. Không đặt thêm dải
mát/nóng/gây hại phổ quát. `work_answer.py` nối nhận xét với delta và nguồn,
giữ điều kiện stage, phân biệt nguồn chung và riêng giai đoạn. So hai giờ
phun có cả chênh nhiệt và gió, không chỉ khoảng mưa.

Packet thêm `crop_environment_meanings` và `three_layer_reading`: trỏ về
Weather, nguồn cây/giai đoạn và các đề xuất/điều kiện thực có; không thay
planner bằng đếm node. Nhãn mức nắng/bức xạ gắt vẫn NOT_AVAILABLE khi chưa
có ngưỡng phù hợp. Bảng35/37/39 là mức nắng nóng khí tượng theo Tmax ngày,
không cho phép gọi30,6°C là nắng nóng gay gắt hoặc ngược lại coi cây ổn vì
dưới35. Bỏ aside dưới35 khỏi lời khi đã có nhận xét nhiệt theo cây; dữ liệu
và giới hạn bảng vẫn giữ trong packet. Không thêm nguồn/ngưỡng vào prompt.

Đo lại cùng17saved+10HTTPsaved, câu/clock/Weather/catalogv13 nguyên; source,
age/stage/delta/work selections và toàn giờ ứng viên phải giữ. Chạy `python
reports/development/20261209_explicit_weather_judgment01/METHOD_REPLAY.py.txt`
với `PYTHONPATH=backend;.` và `DATABASE_URL=sqlite://`. Report ghi nguồn,
review tác giả, thiếu nhãn bức xạ, JUnit/shared/HTTP và trạng thái serving.
Đây là sửa diễn giải ba tầng; chưa nhận cảG6 hoặc mọi mức thời tiết đã đủ.
Đã áp local imagev14/catalogv13 sau699tests và9HTTP nguồn/atoms/persistence,
trace0Gemini; receipt kiểm codehash/catalog/ready8000/8080. Rollback tag
`pre-explicit-weather-20261209` cùng `before.compose.yaml` trong report.
Shared100RAG450Decision giữ16V3cũ/0mới,47metricnguyên28NA5p95xấu; không
nhận hiệu năng/Weather skill tốt hơn. Ghi rõ thiếu nắnggắt vàstage trong
`three_layer_reading`/report để không gọi cảba tầng đã xong ở vòng sau.

## G6.5D — nhận xét nhiệt/gió và hướng dẫn giữ nước trong lời chính, 09/12/2026

Vòng `reports/development/20261209_joint_weather_advice01/` sửa lỗi còn lại
của bản synthesis: mưa được giải thích trước, còn gió/nhiệt và lời chăm cây
bị tách ra. `work_answer.py` đưa nghĩa gió vào Weather, chênh lệch so cây
trước khuyến cáo, bỏ câu phủ định chung sau mọi phép so sánh. Các giới hạn
ngữ nghĩa vẫn ở packet và điều kiện nguồn. Khi có nhiệt vượt khoảng nguồn
và người dùng hỏi tưới, nối hướng dẫn giữ nước có điều kiện; không suy cây
đang hạn, liều tưới hoặc tưới phân chỉ từ số độ chênh.

Dữ liệu mới nằm trong `configs/rag_sources/work_advice_reference_enrichment_v2.json`:
`environment_relations.conditional_water_care` và nguồn UMN Extension đã đọc
kiểm, trích đoạn/receipt ở report mới. Tải HTML bị403 nên chỉ nhận snapshot
trích đoạn từ trang đã đọc bằng web; không bịa raw document hash. Không nhập
liều theo tuần của nguồn Mỹ làm liều cho năm cây Việt Nam. Catalog mới
`.runtime/work_advice_v13/` dựng bằng `prepare-work-runtime`; v12 giữ nguyên,
chỉ environment_relations khác,2048rows/stage/protocol/index không đổi.

Đo17saved+10HTTPsaved riêng; code cũ/mới dùng cùng catalogv13 và cùng Weather,
giữ lời v12 như đối chứng lịch sử riêng. Chạy `python
reports/development/20261209_joint_weather_advice01/METHOD_REPLAY.py.txt`
với `PYTHONPATH=backend;.` và `DATABASE_URL=sqlite://`. `RESULTS.md` ghi kết
quả, source/candidate retention, tự rà và trạng thái serving; không gọi API
LLM để sửa phần dữ liệu/logic này. Phụ thuộc kế tiếp là review độc lập và
nguồn đúng sản phẩm/quy trình, không coi thiếu nhãn là lý do bỏ thông tin
thời tiết/chăm sóc đã có căn cứ.
Đã kiểm686tests,9HTTP nguồn/atoms/persistence và trace0Gemini; chuyển local
sang image `work-advice-v13`/catalogv13. Deployment receipt kiểm hash code,
catalog và ready8000/8080; rollback `pre-joint-weather-20261209` cùng profile
`before.compose.yaml` trong report. Shared16V3 cũ/0mới; chưa nhận toànG6.

## G6.5D — tự rà toàn lời và giải thích lựa chọn công việc, 09/12/2026

Vòng hiện hành: `reports/development/20261209_farmer_synthesis_review01/`.
Phản hồi người dùng chỉ ra bản trước có số/nguồn đúng nhưng chưa phải lời
khuyên dễ dùng. `work_answer.py` giữ Weather tóm tắt trước, đưa đề xuất và
đối chiếu tuổi cây lên trước phần giải nghĩa nhiệt/gió. Nhánh phun chọn hai
phương án đại diện để giải thích khoảng tránh mưa và đánh đổi nhiệt/gió;
mọi ứng viên, điều kiện, loại trừ và giới hạn nhãn vẫn lưu trong packet.
Đây là cách trình bày phương án, không phải ngưỡng cho phép phun mới.
Cấy dùng đúng khoảng tuổi đã kiểm, không hỏi lại cây đã đến tuổi hay chưa.
`weather_reference.py` rút câu giải thích dưới35°C và gió; số và bảng nguồn
giữ nguyên. Không thay prompt, WeatherAI, kho, embedding hay reranker.

Đo cùng17saved và10HTTPsaved, tách hai cohort development; baseline là
temperature_wind_meaning01 đã niêm phong. Reproduce bằng `python
reports/development/20261209_farmer_synthesis_review01/METHOD_REPLAY.py.txt`
với `PYTHONPATH=backend;.` và `DATABASE_URL=sqlite://`; không gọi mạng.
Protocol, draft, từng lời trước/sau, review tác giả, JUnit và shared scorecard
lưu tại report. Trạng thái triển khai và kết quả cuối xem `RESULTS.md`;
không lấy số test hoặc rút chữ làm bằng chứng đúng nông học độc lập.
Đã chuyển Docker local sau680 tests và9HTTP; codehash/ready8000/8080 khớp,
rollback `agro-weather-backend:pre-synthesis-20261209`. Cùng27 ca giữ nguồn
và ứng viên; tự rà nhận6/17 và3/10 ca ích lợi hơn, các ca còn lại ngang về
nội dung. Shared vẫn16 lỗi V3 cũ/0mới; chưa nhận toànG6 đạt.
Phụ thuộc sau vòng này vẫn là nguồn theo đúng sản phẩm/quy trình và đánh giá
độc lập; không mở lại Weather training hoặc Top-K để sửa lỗi diễn đạt.

## G6.5D — diễn giải nhiệt độ/gió ngay cạnh số liệu, 09/12/2026

Vòng `reports/development/20261209_temperature_wind_meaning01` kiểm việc nối
bảng ngưỡng đã có vào lời đáp. Dữ liệu nằm ở
`configs/rag_sources/weather_reference_v1.json` và bản catalog chỉ đọc
`.runtime/work_advice_v12/catalog.json`, không phải ngưỡng trong prompt.
Nguồn nhiệt35/37/39°C đã kiểm lại từ Cục KTTV; thang mô tả gió có trong
catalog. Không có căn cứ để bịa thang “mát/nóng” dưới35 cho mọi cây hoặc
gọi nắng gắt chỉ từ nhiệt độ, cũng không coi gió nhẹ là quyền phun.

`weather_reference.py::hourly_magnitude_descriptions` so trị số nhiệt và
tốc độ gió tại các mốc với bảng nguồn, giữ riêng formal daily/mean class là
null, không điền giá trị thiếu. `work_answer.py` đưa nhận xét ở phần Weather
cho mọi nhóm công việc, giữ nguồn NOAA có quote của nhánh phun, không lặp
lại đoạn nhận xét gió cũ phía dưới. Bảng gió đầy đủ tới32,6m/s dùng cho mô tả
trị số; ngoài phạm vi giữ chưa phân loại. Phép làm tròn0,1m/s được ghi rõ
trong packet. Tuổi/stage và chênh lệch so nguồn cây vẫn là lớp riêng.

Đầu vào đóng băng:17case của multicriteria và10responseHTTP đã lưu ở vòng
serving_acceptance; đầu ra `pairs.jsonl`, `ANSWERS.md`, `SOURCE_REVIEW.json`,
JUnit và shared scorecard ở report mới. `tests/test_weather_reference.py`
thêm kiểm ranh35/37/39, tốc độ lớn, làm tròn, thiếu biến và hash đầu vào.
Đã áp dụng lên Docker local, codehash và readiness8000/8080 đã kiểm.
Full1404tests qua trước chỉnh thứ tự, final677tests trên4module qua;
27cặp giữnguồn/context,3HTTPthật nhậnsauphụchồinguồn,0Gemini.
Trạng thái vàgiới hạn trong `RESULTS.md`; không suy activation từ preview.
Chạy/rollback vẫn dùng profile `compose.work-advice.yaml`; WeatherAI, index,
SQLknowledge và catalog giữ nguyên. Subtask diễn giải nhiệt/gió đã đóng;
tiếp source-contractlegacy/reviewđộc lập theo kếhoạch, không gọi batchGemini
bị chặn hoặc mở lạiTopK. Shared vẫn16V3cũ/0mới, không nhận toànG6đạt.

## G6.5D — tích hợp bản lời đáp đã xem trước, 09/12/2026

Vòng hiện hành: `reports/development/20261209_serving_acceptance01/`.
Đã chuyển backend local bằng profile work-advice sau kiểm image riêng: 1.391
tests qua; 17 packet/lời cũ giữ nguyên; chín nhóm công việc qua HTTP có nguồn
và lưu hội thoại, thêm kiểm triển vọng 15 ngày. Kết quả cuối, kiểm sức khỏe
sau chuyển và cách quay lui nằm trong `RESULTS.md` của vòng này.
Đây là nghiệm thu local theo phạm vi, không nhận toàn G6 hoặc đúng nông học
độc lập: shared còn 16 lỗi V3 tuyến cũ, không có nhãn chuyên gia mới.

Trace thực chín ca: 8 Qdrant/BGE, 6 E5 mới và 2 cache E5; một ca phân lá cải
cúc dùng nguồn bổ sung đã kiểm, không có hàng hybrid phù hợp. Kiểm HTTP dùng
Gemini tắt; automatic approval review chặn batch provider mới. Cấu hình
Gemini phục vụ do `.env` hiện hành quản lý, không đổi khóa hoặc quota.

Luồng của bản work-answer: nguồn Weather theo giờ → BM25/E5/Qdrant/RRF/BGE
trên nguồn canonical → chọn nguồn theo cây, tuổi, giai đoạn và công việc →
kiểm điều kiện/so các khung giờ → dựng dữ kiện và lời giải thích có trích nguồn.
Gemini chỉ sắp xếp các câu đã kiểm; khi không gọi được, bộ dựng tại máy giữ
nguyên nội dung và nguồn. Weather AI vẫn phục vụ các chế độ AI riêng.

Các file phục vụ thay đổi trong vòng này:

- `compose.work-advice.yaml`: cấu hình triển khai local riêng, image tag
  `agro-weather-backend:work-advice-v12`, catalog mount chỉ đọc ở
  `.runtime/work_advice_v12`; không sửa mặc định của `compose.yaml`.
- `backend/app/main.py`: kiểm phụ thuộc và catalog trước khi nhận request,
  rồi làm nóng model/index thật của tuyến primary retrieval.
- `backend/app/services/agronomy/work_answer.py`: `validate_work_runtime`
  kiểm tuyến V2/canonical/hourly và binding catalog với corpus; compiler và
  renderer giữ nguyên bản multicriteria đã xem trước.
- `backend/app/services/chat/service.py`: giữ cache-key 168 giờ cho câu ngắn,
  lấy dài hơn theo thời điểm kết thúc câu hỏi và giới hạn nguồn cho câu dài;
  không nội suy phần thiếu hoặc tự chuyển sang model Weather.
- `tests/test_operational_work_answer.py`: kiểm deployment thiếu cờ,
  catalog đổi nội dung và nguồn cha thay đổi phải bị từ chối.
- `tests/test_canonical_chat.py`: kiểm câu dài 15 ngày và giới hạn 72/168/384
  giờ, giữ nguyên dữ liệu nguồn và không gọi model thay thế.

Chạy bản đã kiểm bằng
`docker compose -f compose.yaml -f compose.work-advice.yaml up -d --no-deps backend`.
Dựng image trước bằng cùng hai file với `build backend`. Quay về image/cấu hình
cũ bằng `docker compose -f compose.yaml up -d --no-deps backend`; không xóa volume.
Không áp migration, đổi model Weather hoặc xây lại index trong bước chuyển này.
Đầu vào/đầu ra: catalog v12 và corpus canonical chỉ đọc; cache sắp xếp ở
`.runtime/reference_generation/operational_work`; HTTP answers, trace và
checksum triển khai nằm trong report hiện hành. Bước tiếp thuộc nghiệm thu
G6.5D, gồm HTTP, bảo toàn nguồn và quyết định bật/giữ; không mở lại Top-K.

Vòng multicriteria_windows01 đã chốt:1.383tests qua/0skip/1warning; shared
100RAG+450Decision giữ16V3/no new failure,47metrics nguyên/28NA/4p95 thấp
hơn/1p95 cao hơn (Weather-only135,856→158,337ms). Không nhận dao động latency
là tác động của code hoặc điểm chất lượng lời. Gate shared vẫnNO_GO.


**G5/G6.5D — đã so thêm khung giờ và tự rà lời giải thích trước khi nhận preview.**
[Báo cáo](reports/development/20261209_multicriteria_windows01/RESULTS.md),
[xem lời thực](reports/development/20261209_multicriteria_windows01/QUICK_PREVIEW.md).
`work_feasibility.py::compare_hourly_spray_options` xét toàn bộ giờ đủ dữ
liệu, giữ điều kiện nguồn trước so, so các điểm được/mất về thời gian không
mưa/nhiệt/bức xạ/gió/giật; RH không bị gán hướng càng cao càng tốt. Toàn bộ
candidate/exclusions được lưu, không có điểm trọng số hoặc quyền phun mới.
`work_answer.py` nêu lợi ích và bất lợi ngay ở đề xuất, in dòng ngắn tương
thích kênh text hiện tại. Không đổi UI. Cùng17cases,5spray đổi/12nguyên;
nguồn/Weather/tuổi/phép so/work selection giữ. Codex tác giả nhận đạt phần
so lựa chọn trong preview, không phải gold hoặc giờ tốt nhất cho mọi sản
phẩm. `METHOD_FINAL.txt`/`METHOD_AUDIT.txt`, `publication_final02` là cách
chạy/output cuối. Chưa bật chat; next chốt sản phẩm cần nhãn có nguồn và
thời gian thực hiện, rồi nghiệm thu nội dung/serving theo kế hoạch.


Kết quả cuối work_window_synthesis01: 1.373 tests qua/0skip/1warning kế thừa;
shared100RAG+450Decision giữ16V3/no new failure,47metrics nguyên/28NA/5p95
thấp hơn. Lượt này chạy riêng, baseline có tải tests đồng thời; không nhận
đây là tối ưu tốc độ do code hoặc nâng chất lượng tư vấn. Gate shared vẫnNO_GO.


**G5/G6.5D — đã nối kiểm mưa sau giờ đang xét vào lời tư vấn.**
[Báo cáo](reports/development/20261209_work_window_synthesis01/RESULTS.md),
[lời thật do code tạo](reports/development/20261209_work_window_synthesis01/QUICK_PREVIEW.md).
`work_feasibility.py::hourly_rain_availability` kiểm giờ không mưa liên tục,
không nối qua giờ thiếu và lưu khoảng mưa kế tiếp; `work_answer.py` nối kết
quả với candidate và lý do phun, gom tóm tắt Weather và phần giải thích.
Cùng17câu/catalogv12,5câu phun có lý do mới/12đổi bố cục; nguồn/Weather/tuổi/
phép so và work selection giữ nguyên. Không tự đặt rainfastness hoặc bật
chat. `METHOD_CLOSED.txt` và `METHOD_AUDIT.txt` trong report ghi cách chạy;
`publication_closed03` là output cuối. Next: nhãn đúng sản phẩm và thời gian
thực hiện nếu cần chốt giờ phun; nghiệm thu nội dung/serving trên preview.


**G6.5D — review nội dung nối Weather–nông nghiệp (không đổi code).**
[Đánh giá và năm bản viết lại](reports/development/20261209_advice_synthesis_review01/REVIEW_AND_REWRITE.md).
User hỏi nếu tự chấm thì sửa thế nào. Nhận xét rõ từ14/17 không có nghĩa14lời
đã tư vấn tốt: phần chính vẫn ghép dữ kiện. Review phát hiện hai giờ06–07h/
17–18h sát mưa07h/18h, không phải lịch phun đã kiểm. Dependency thuộcG5 là
kiểm khoảng tránh mưa trước/sau theo nhãn; G6.5D tổng hợp kết luận theo công
việc. Năm bản mới là biên tập Codex, chưa phải output compiler hoặc gold;
không gọiAPI, không đổi Weather/RAG/config và chưa bật chat. Giữ baseline cũ.


Vòng plain_farmer_language01: 1.363 tests đạt; shared giữ16lỗiV3 cũ,
47metrics nguyên/28NA/5p95 chậm hơn (có tải kiểm thử đồng thời, chưa quy nguyên
nhân). Không công bố đạt hiệu năng hoặc bật chat; chi tiết trong RESULTS.md.

**G6.5D — diễn đạt lời đáp bằng từ dễ hiểu, đã đo cùng 17 câu.**
[Báo cáo](reports/development/20261209_plain_farmer_language01/RESULTS.md),
[xem lời thực do code tạo](reports/development/20261209_plain_farmer_language01/QUICK_PREVIEW.md).
`backend/app/services/agronomy/work_answer.py` thay cách nói về tuổi/giai đoạn,
nhiệt–ẩm và gió/bức xạ; giữ nguyên nguồn, số liệu, lựa chọn công việc, Weather
và quyền hành động. Không phải sửa prompt hoặc thêm dữ liệu. Baseline tái tạo
nguyên văn17/17, hồi quy24 giữ5controls. Codex tác giả tự rà14rõ hơn/3mixed,
không phải expert accuracy. Phần chính dài hơn254từ do viết đầy đủ thuật ngữ.
`METHOD_CLOSED.txt` và `METHOD_AUDIT.txt` trong report ghi cách chạy hiện tại,
`publication_final03` là output cuối. Chưa bật chat mới; next G6.5D nghiệm thu
nội dung/serving, giữ các ca nhiều việc còn dày thông tin. Các mục cũ dưới đây
là lịch sử, không thay kết quả vòng này.


**G6.5D — đã chấm17lời và sửa tiếp bảyca yếu trên cùng dữ liệu v12.**
[Báo cáo cuối](reports/development/20261209_answer_clarity_review01/FINAL_RESULTS.md),
[xem nhanh4lời](reports/development/20261209_answer_clarity_review01/QUICK_PREVIEW.md),
[17lời có nguồn](reports/development/20261209_answer_clarity_review01/publication_final03/ANSWERS.md).
Codex tự chấm development:16/17đạt cả ba tiêu chí diễn đạt, câu phun–tưới còn
dày dữ liệu; không phải accuracy nông học hoặc nhãn độc lập. Phần chính giảm
6,8%;1.363tests qua. Weather/tuổi/work selections giữ17/17;16source sets
nguyên, shade-only bỏ card FAO-tưới không dùng nhưng giữ full quote nguồn che.
24hồi quy có5controls nguyên. Shared100RAG/450Decision vẫn16V3legacy, không
đổi evaluator để nhận pass. Chưa bật chat/`.env`/SQL/index; không gọi API mới.

`work_answer.py::render_work_answer` gom câu đã kiểm theo đề xuất, bối cảnh cây,
giờ làm và lưu ý; giữ đủ atom/citation, nguyên văn và điều kiện nguồn. Điều kiện
giống nhau chỉ hiện một lần với đủ số nguồn, không bỏ khỏi packet. Compiler
không nhắc lại lý do rửa trôi khi đề xuất đã nói cùng ý và dẫn cùng nguồn;
vẫn giữ lý do nếu đề xuất đang giải thích lệch tuổi/mốc ngừng bón. Các tests
ở `tests/test_operational_work_answer.py` kiểm các ranh giới này và ghép đúng việc.
Đo17câu đã lưu và24hồi quy, phương pháp cuối ở
`reports/development/20261209_answer_clarity_review01/METHOD_PUBLICATION_FINAL03.txt`;
output mới, không ghi đè vòng đã khóa. Codex tác giả tự chấm đúng trọng tâm,
dễ hiểu, lặp ý; không thay nhãn chuyên gia. Chưa đổi nguồn, Weather, retrieval,
tuổi, quyền, `.env` hay chat phục vụ. Next: kiểm cách xem câu đa việc ngắn hơn
mà giữ đủ điều kiện, rồi nghiệm thu serving sau preview; không quay lại đổi K.

**G6.5C/D — source-stage links v12 và kiểm công việc sau cắt.**
[Báo cáo](reports/development/20261209_stage_environment_links01/RESULTS.md),
[lời cuối](reports/development/20261209_stage_environment_links01/FINAL_ANSWERS.md).
`configs/rag_sources/crop_stage_environment_reviews_v1.json` thêm hai liên kết
nhiệt độ chung, không thêm interval sinh học: cải cúc cùng quy trình tại mốc
quan sát khoảng14DAS; rau muống nối nguồn Đà Nẵng với quan sát phân nhánh PROSEA.
`weather_reference.py` kiểm scope/crop/fact/version/quote của liên kết và đơn vị;
`development_evaluation.py::prepare_work_runtime_catalog` kiểm ảnh đơn vị OCR
trước khi dựng `.runtime/work_advice_v12` (6 profiles, các trường catalog khác
giữ nguyên v11). Không sửa prompt để tạo ngưỡng, không ingest SQL/Qdrant.

`work_answer.py` diễn đạt đúng tham chiếu chung/cùng quy trình/khác nguồn,
không gọi đó là nhiệt tối ưu riêng theo tuổi. Đồng thời hạ ưu tiên nguồn chỉ
dùng sau cắt khi chưa có gốc tuổi DAC hoặc sự kiện thu đã báo; nguồn sau cắt
còn lại được ghi điều kiện giữ gốc, không lặp thành ràng buộc của chính nó.
`tests/test_operational_work_answer.py` kiểm các liên kết, đơn vị và ca sau cắt.
Chạy stage bằng `prepare-work-runtime`, `work-answer-replay` và methods lưu
trong thư mục báo cáo với output mới; báo cáo có cùng câu/clock/Weather trước/sau.
1.358 tests qua. Đây là cải thiện truy nguyên/đúng phạm vi trên development,
không phải accuracy nông học. V12 vẫn preview; cờ và catalog phục vụ giữ nguyên.
Tiếp theo là đối chiếu nội dung độc lập, gap nguồn theo tuổi/RH và nhãn đúng
sản phẩm khi người dùng có yêu cầu thuốc cụ thể; không tự phát minh ngưỡng.


**G6.5C/D — đã sửa mất nguồn trong lời canonical, chưa rollout v11.**
[Kết quả và năm lời sau sửa](reports/development/20261209_legacy_source_retention01/RESULTS.md).
`farmer_answer.py::farmer_sections` gọi chế độ giữ nguồn V2: đặc điểm cây và
giới hạn che mưa còn công khai; xử lý sau ngập là tham khảo có điều kiện, không
thành bước phải làm ngay. Helper V1 còn để tái lập lịch sử. Không đổi retrieval,
threshold, Weather, tuổi, ngưỡng thuốc hoặc serving flags.

Cùng 50 câu/clock/source/Weather fixture: 5 lời đổi, 45 giữ; V4 bảo toàn nguồn
43/48 → 48/48, hai câu không có packet cần làm rõ vẫn giữ riêng. 50 controls
preceding-reference và 13 lời work-preview không đổi. 1.354 kiểm thử qua; V3
cũ còn 16 ca, scorecard vẫn NO-GO theo định nghĩa đó, không thay bằng V4 để
nhận pass. Độ trễ hai lần chạy được lưu riêng, không claim tăng tốc. Không có
API, E5/BGE, training hoặc SQL/index writes mới. Methods/input/output ở
`reports/development/20261209_legacy_source_retention01/`, chạy method với
output mới và giữ run cũ. Tiếp theo là data đúng tuổi/stage/môi trường còn thiếu
và nhãn phun, rồi review nội dung độc lập; không lặp lại kiểm nguồn năm ca đã xong.

**G6.5C/D — vòng nghiệm thu tích hợp đã hoàn tất, preview v11; chưa rollout.**
[Báo cáo](reports/development/20261209_integrated_acceptance01/RESULTS.md),
[13 lời thật](reports/development/20261209_integrated_acceptance01/publication_final05/ACTUAL_ANSWERS.md)
và [review từng ca](reports/development/20261209_integrated_acceptance01/REVIEW.md).
17 lượt service-boundary probe: E5/Qdrant/BGE thực thi 16 lượt, Gemini hợp lệ
17 lượt (19 attempt entries); một ca không có hybrid row dùng reviewed overlay.
1.353 kiểm thử qua; shared scorecard vẫn 17 lỗi nguồn V3 legacy, không có lỗi
mới. Không coi số test/hợp đồng nguồn là độ chính xác tư vấn độc lập.

Luồng preview: nguồn giờ đã kiểm → Weather facts/cửa sổ mưa đúng thời lượng;
bối cảnh cây/gốc tuổi → stage/profile đúng phạm vi; BM25 + E5/Qdrant → RRF →
BGE và reviewed relations → compiler chọn nguồn/đối chiếu → Gemini sắp xếp
phát biểu đã kiểm → lời kèm nguyên văn/link. Weather Model/TCN riêng được giữ;
probe nguồn giờ không thay hoặc huấn luyện Weather AI.

- `backend/app/services/agronomy/work_answer.py`: ưu tiên nguồn khớp cách trồng,
  mốc tuổi/sự kiện có thể đối chiếu; giữ hướng dẫn có điều kiện nếu method chưa
  rõ; planned transplant không bị nhầm với already transplanted. Đọc quan hệ
  phun–tưới làm ướt bề mặt từ data, giữ ngày/tháng cho cửa sổ nhiều ngày.
- `weather_reference.py::hourly_rain_outlook`: kiểm nguồn giờ và tổng mưa 24 giờ
  trong outlook; không suy flood hoặc cường độ từ tổng 15 ngày. Bộ so môi
  trường/stage và khí tượng trước đó vẫn được dùng, không tự thêm ngưỡng.
- `configs/rag_sources/work_runtime_source_reviews_v1.json::work_relations`:
  một quan hệ cơ chế có quote/version/điều kiện từ nguồn chính; builder trong
  `pipelines/development_evaluation.py` kiểm nguồn và tạo catalog v11. Đây là
  data versioned, không phải chèn thêm system prompt hay tự upsert Qdrant.
- `core/config.py`, `schemas/hourly_weather.py`, `.env.example`: trần nguồn giờ
  384, default request 72; không sửa `.env`, không điền zero cho missing.
- `pipelines/development_evaluation.py operational-hourly-replay --cases <jsonl>`:
  cohort tường minh 1–32 ca, cùng acquisition location, source-only current
  mode; trace E5/BGE/LLM thực thi và giữ hash đầu vào. Probe đọc SQL/index,
  cô lập ghi hội thoại; không thay HTTP/auth/load test. Các test liên quan nằm
  trong `tests/test_operational_work_answer.py` và `tests/test_hourly_weather.py`.

Input/output: source registries ở `configs/rag_sources/`; catalog explicit ở
`.runtime/work_advice_v11/`; raw acquisition, methods, snapshots, CSV, PNG và
manifest ở `reports/development/20261209_integrated_acceptance01/`. Dùng command
và method trong [METHODS](reports/development/20261209_integrated_acceptance01/METHODS.md)
với output mới; giữ run cũ bất biến. Không ghi `.env`, key, index vào evidence.

Trạng thái thực đọc: hai flag hourly-primary/work-answer vẫn false, default
catalog v4. V11 mới chạy tường minh, chưa tự bật chat trước bước người dùng xem
lời cuối. Next cố định: bảo toàn nguồn tuyến legacy → nguồn stage/môi trường
còn thiếu và nhãn phun phù hợp → review nội dung độc lập của bản khóa → rollout.
Ba cây còn thiếu profile đúng tuổi/stage không được lấp bằng ngưỡng AI tự đặt.

**G6.5C/D — sửa metadata theo mục tài liệu (đã đo, preview v10).**
`work_runtime_source_reviews_v1.json::section_metadata_reviews` lưu bản duyệt
heading và ranh giới QTSX 05 xà lách trong PDF Đà Nẵng. Builder kiểm document/
excerpt/quote SHA và scope crop/version/URL/page trước khi hiệu chỉnh tiêu đề
thẻ nguồn; giữ original title/review ID, không đổi quote/identity hoặc tri thức.
`pipelines/development_evaluation.py::reviewed_section_titles` áp dụng quy tắc
này cho projection mới, không sửa canonical/SQL/vector index. Các trang khác,
cây khác và locators thiếu/đi qua ranh giới không bị đổi tên.
Kết quả đo ở [báo cáo](reports/development/20261209_source_section_binding01/RESULTS.md):
1.345 tests đạt; 32 work rows/2 stage records sửa title. Cùng24câu có1thẻ
đổi tên;15ca nối nguồn có2thẻ đổi tên, quote/ID/điều kiện/phép so giữ nguyên.
Shared giữ17lỗi cũ/0mới,47metrics giữ/28NA,4p95giảm/1tăng, không claim accuracy;
chạy các lệnh prepare/replay như vòng v9 với output mới và catalog v10.
Phục vụ vẫn v4, chưa bật chat. Thêm metadata không lấp các ô nhiệt/ẩm còn thiếu.

**G6.5C/D — vị trí dữ liệu và source intake, 09/12.**
Nguồn mới đã duyệt được mô tả trong `configs/rag_sources/crop_stage_environment_reviews_v1.json`,
biên dịch sang `.runtime/work_advice_v9/catalog.json` để compiler tra theo cây/
giai đoạn/đại lượng. Đây là dữ liệu tri thức có cấu trúc; chưa nhập thêm SQL,
canonical corpus hoặc Qdrant/embedding và không sửa prompt. Tài liệu/quote/
receipt ở evidence local. [Sơ đồ dữ liệu và trách nhiệm](docs/development/WORK_KNOWLEDGE_DESIGN.md).

Vòng intake này kiểm thêm bốn nguồn/đầu mối cho ba cây thiếu nguồn, **0 hồ sơ môi
trường được nhận thêm**; giữ các ngưỡng thí nghiệm/nguồn dẫn chưa phù hợp ngoài
catalog. [Audit và lý do nhận/loại](reports/development/20261209_source_intake02/RESULTS.md),
59 focused tests đạt. Không chạy lại toàn hệ thống hoặc nhận có chất lượng mới;
v9 preview/v4 serving giữ nguyên. Next: nguyên bản/nguồn tương thích cho các
source gaps rồi mới tạo catalog kế tiếp, đo paired và ingest retrieval nếu cần.

**G6.5C/D — nguồn tuổi/giai đoạn và phép so môi trường, 09/12 (preview v9).**
Bổ sung một mốc quan sát cải xanh 7–10 ngày sau cấy và bốn hồ sơ môi trường:
ba hồ sơ riêng giai đoạn, một nhiệt độ chung quy trình. Luồng mới:
`gốc tuổi + cây/hệ trồng → mốc nguồn hoặc giai đoạn đã báo → tham chiếu tương
thích → độ lệch °C/điểm phần trăm → lời công việc cùng nguồn/điều kiện`.
Không coi quan sát tuổi là xác nhận hình thái, không suy gây hại/liều/quyền phun.

```text
configs/rag_sources/crop_stage_environment_reviews_v1.json  nguồn, phạm vi, quote/span/SHA, ngoại lệ
backend/app/services/agronomy/weather_reference.py         chuẩn hóa đơn vị và chọn dải đúng stage/lineage
backend/app/services/agronomy/canonical_reference.py       bối cảnh nguồn bổ sung, không hard-filter retrieval
backend/app/services/agronomy/work_answer.py              chọn dải, so độ lệch, phân biệt sau cấy với yêu cầu cấy
pipelines/development_evaluation.py                       kiểm nguồn, dựng projection và replay bất biến
.runtime/work_advice_v9/{catalog,manifest}.json            projection xem trước; không SQL/vector index
reports/development/20261209_crop_stage_sources01/         nguồn đã đọc, 24 cặp cũ/15 ca mới, code, metrics
```

Cấu hình phục vụ vẫn `.runtime/work_advice_v4`, cờ work-answer mặc định false;
không đổi `.env` hoặc triển khai container. [Cách chạy](reports/development/20261209_crop_stage_sources01/METHODS.md)
dùng `prepare-work-runtime`/`work-answer-replay` với catalog/output mới tường
minh. Dữ liệu nguồn tải về và projection giữ local/ignored, không commit.
V 9 giữ 2.048 rows/6 general references cũ, stage records 57→58 (không phải 58 giai đoạn),
thêm 4 stage/environment profiles. Builder kiểm full document/excerpt/quote và
không sửa cached stage list; dữ liệu nguồn không nằm trong prompt.

Chốt: **1.343 tests đạt** (59 operational-work tests), cùng 24 câu cũ giữ nguyên;
15 ca nối nguồn riêng có 6 lời đổi/9 giữ, 15/15 contract qua. Năm ca dương là cùng
một bối cảnh 9 DAT cải xanh qua 5 công việc; xà lách dùng stage đã báo. Không nhận
đây là accuracy, held-out hoặc 5 ruộng độc lập. Shared 100 RAG+450 Decision giữ 17 lỗi
cũ/0 mới,47 metricsgiữ/28 NA/5 latencyp 95 tăng; không có cải thiện câu cũ hoặc forecast
skill mới. Không gọi lại Weather/Gemini/E5/BGE trong replay, không bỏ Weather Model.
[Báo cáo và lời xem trước](reports/development/20261209_crop_stage_sources01/RESULTS.md).

**Next G6.5C/D:** nguồn tuổi/giai đoạn–môi trường còn thiếu ở ba cây và nhiều
bối cảnh khác, nhãn sản phẩm khi phun; kiểm lại metadata/ChatService v9 và
nhãn nội dung độc lập trước rollout. Nguồn ngoài vùng/nhà lưới và khoảng thuận
lợi chưa là ngưỡng gây hại. Các mục bên dưới là lịch sử; kết quả mới chỉ
supersede việc “chưa có phép so stage-specific” ở các ca đủ điều kiện mới,
không supersede số 0 trên cohort 24 cũ hoặc các giới hạn nông học.

**G6.5C/D — nối quan hệ môi trường vào work runtime, 09/12 (preview).**
Đã sửa việc projection bỏ mất `environment_relations` khi thay bộ ghép lời:
`weather_reference.py::hourly_work_environment_relations` nối các mẫu giờ cùng
mốc vào bộ kiểm quan hệ đã có; `work_answer.py` nhận căn cứ T–RH khi phun, độ
lớn gió, cân bằng nước và chăm cây mới cấy. Không chuyển gió điểm thành cấp gió
duy trì, không biến quan hệ Canada thành nhãn thuốc Việt Nam hoặc lượng tưới.

`configs/rag_sources/work_advice_reference_enrichment_v2.json` giữ nguồn/span/SHA,
mở nguyên văn cơ chế và bổ sung đúng hai dải gió thấp từ bảng NOAA. Builder trong
`pipelines/development_evaluation.py` kiểm snapshot/anchor trước khi đưa vào
`.runtime/work_advice_v6/{catalog,manifest}.json`. V4 vẫn là đường dẫn cấu hình
phục vụ; v5 là trung gian, v6 chạy đánh giá qua `--catalog` tường minh, không
tự bật cờ hoặc đổi `.env`. Không rebuild container/SQL/index cho vòng này.

Chạy giai đoạn: dùng các lệnh `prepare-work-runtime`, `work-answer-replay` ở
[METHODS](reports/development/20261209_environment_runtime_relations01/METHODS.md),
luôn chọn output mới. `tests/test_operational_work_answer.py` thêm kiểm biên,
không ghép cực trị khác giờ, không áp nhầm vật tư, endpoint giờ và gió thấp.
Chốt:1.322tests; baseline tái tạo24/24; 13lời đổi/11giữ, 19ca giữ nguồn chính,
tuổi và tham chiếu cũ. Chín packet runtime đã lưu được replay cùng Weather;
không gọi lại Weather/Gemini/E5/BGE. Shared550 executions giữ17lỗi cũ/0mới,
47metricsgiữ/28NA,4p95tăng/1giảm; không tuyên bố cải thiện accuracy/latency.

[Báo cáo và lời xem trước](reports/development/20261209_environment_runtime_relations01/RESULTS.md).
**Next dependency G6.5C/D:** nguồn tuổi/gốc tuổi–stage/mốc công việc–môi trường
tương thích cho cả năm cây và giới hạn đúng sản phẩm. Ba stage references hiện
là `SOURCE_OBSERVATION_ONLY`, không phải khoảng stage đầy đủ; vẫn chưa có phép
so môi trường riêng stage. Source data/labels độc lập còn thiếu, không coi
thêm trích dẫn là bằng chứng “tư vấn tốt nhất”. Chưa bật chat mới.

**G6.5C/D — operational work composition, bản kiểm tích hợp 09/12.**
Luồng mới có cờ riêng `RAG_WORK_ANSWER_ENABLED=false`: nguồn giờ đã kiểm →
hybrid BM25/E5/Qdrant/RRF/BGE → chọn bằng chứng đúng công việc/vật tư/mốc tuổi →
câu dữ kiện và đề xuất có điều kiện → Gemini sắp xếp các câu đã kiểm → trích nguồn.
Gemini trong tuyến này **sắp xếp**, không tự sinh tri thức, liều hoặc ngưỡng.
Đây không phải thay thế kết quả nghiên cứu Weather Model hoặc công bố độ chính xác
tư vấn. Cờ nguồn giờ và cờ ghép lời đáp là hai điều kiện riêng; không tự bật chat.

Các tệp/đường dẫn mới và trách nhiệm:

```text
backend/app/services/agronomy/work_answer.py   chọn một quy trình/công việc, so tuổi,
                                             mốc bón/thu, nguồn giờ, đối chiếu nhiệt/ẩm,
                                             giữ điều kiện + trích dẫn và ghép đáp án
configs/rag_sources/work_runtime_source_reviews_v1.json
                                             kiểm đoạn nguồn bổ sung về thu lúc ráo
.runtime/work_advice_v4/{catalog,manifest}.json
                                             projection tham khảo bất biến, không SQL/index
tests/test_operational_work_answer.py         hồi quy công việc, gốc tuổi, vật tư,
                                             cách ly, source atoms, cache/provider ordering
reports/development/20261209_work_runtime_finish01/
                                             lời thật, trước/sau, phép đo và quyết định
```

`pipelines/development_evaluation.py prepare-work-runtime` dựng projection từ
canonical đã niêm phong và các nguồn bổ sung có kiểm span/SHA. `work-answer-replay`
chạy lại đúng 19 work/5 controls, với clocks và nguồn giờ hồi cứu đã lưu;
`operational-hourly-replay --work-catalog .runtime/work_advice_v4` kiểm chín ca
prospective qua ChatService thật, hybrid và Gemini, cách ly hội thoại/database.
Không dùng forecast mới thay forecast lịch sử. `backend/app/main.py` warm đúng
mô hình khi tuyến mới được bật; `chat/service.py` nối bộ ghép mới khi có packet
giờ hợp lệ; config/Compose khai báo cờ và mount readonly catalog. Frontend
`source-list.tsx` nhận quote/conditions/restrictions qua kiểu `AdvisorySource`,
hiện nguyên văn và link đọc thêm. `advisory-answer.tsx::SourceLinkedText` chỉ
render HTTP(S) links trong lời, giữ URL nguyên vẹn khi đổi cách gọi tên provider;
không render HTML từ nguồn hoặc đổi thuật toán Weather trên frontend.

Đã chốt:1.306tests đạt; cùng19work/5controls,21thao tác,20có nguồn chính và1ca
phun chưa nêu vật tư cần làm rõ.22phép so nhiệt/ẩm; chỉ3/19ca có stage được
resolver xác định. Probe9:9provider responses hợp lệ,8hybrid executions và1source
overlay gieo; đọc lại đã sửa PHI/tuổi thu/giữ cách thu nhẹ tay/tuổi cây chưa gieo.
Frontend build và quote/link render checks qua. Shared giữ17lỗi cũ,0mới;
47metrics giữ/28NA,2latency nhanh/3chậm. [Lời và báo cáo vòng tích hợp](reports/development/20261209_work_runtime_finish01/RESULTS.md).
Giới hạn còn lại là độ phủ tham chiếu môi trường riêng giai đoạn và hướng dẫn
đúng sản phẩm; không biến ngưỡng chung thành ngưỡng gây hại/cấp quyền phun.
Không rollout mặc định trước khi người dùng xem lời đáp theo yêu cầu đã chốt.
Các mục lịch sử dưới đây giữ để truy vết; kết luận mới supersede phần “chưa nối
work-focused runtime”, không supersede các giới hạn dữ liệu/nhãn độc lập.

**G6.5C/D — runtime hourly-primary (opt-in, chưa rollout).**
`RAG_REFERENCE_HOURLY_PRIMARY_ENABLED=true` nối nguồn giờ vào canonical ChatService
cho hỏi đáp current/thông thường; cờ mẫu mặc định false để không tự bật tuyến mới.
`Settings`/Compose/.env.example khai báo cờ; `/weather/source.advice_default_mode`
là nguồn chat, độc lập `default_mode` của Weather AI/chart. Hook farm-context dùng
nguồn chat khi chưa có lựa chọn cụ thể, giữ lựa chọn AI/hourly đã chọn rõ.
`HourlyWeatherContextResponse` và reader service/snapshot giữ SHA JSON payload,
URL và clock thu thập. `work_decision.operational_hourly_work_context` dùng chung
gate khoảng giờ/nguồn/expiry, giữ request/evaluation clocks thật, không MOS fallback.
`reference_rag.build_context` chỉ nhận facts giờ của packet đã kiểm, chặn native
Weather trộn vào; `farmer_answer` không chọn giờ phun chỉ bằng gió thấp nhất khi
policy này bật. Không bật G6.5 generation hoặc đổi Weather Model/SQL/index.

Đo thực nguồn hiện tại: gói thu thập và reader probe tại
[hourly_runtime01](reports/development/20261209_hourly_runtime01/RESULTS.md).
Lệnh `python -m pipelines.development_evaluation operational-hourly-replay
--acquisition <receipt-folder> --output <new-dir>` chạy chín câu prospective
bằng ChatService, chỉ đọc SQL/canonical, cách ly hội thoại/trace và tắt LLM;
nguồn thật nhưng không là chấm chất lượng hoặc toàn tuyến hybrid RAG. Replay
hồi cứu 19/5 vẫn riêng, không lấy forecast hiện tại thay snapshot lịch sử.
Next dependency là chọn nguồn/công việc và lời đáp runtime còn sai trọng tâm;
không rollout chỉ vì gate nguồn, số test hoặc status answered.

Đo runtime: 9 ca nguồn thật/5 cây, không model call; full1.284tests pass và
cache217tests pass, frontendtypecheck/4tests/build pass. Shared17lỗi cũ/0mới.
Còn lỗi work selection/assembly được công khai; chưa rollout chat mới.

**G6.5C/D, 09/12 — nguồn giờ làm căn cứ tư vấn trong preview.**
`work_decision.py` và evaluator có `weather_policy='hourly_primary'` /
`--weather-policy hourly_primary` (cùng `--hourly <sealed-bundle>`).
Chế độ này tính lại tổng mưa, điểm nhiệt/ẩm/gió và chênh lệch tham chiếu cây từ
nguồn giờ; số model 6 giờ chỉ ở hồ sơ nghiên cứu. Không tự fallback nếu nguồn
giờ không được chấp nhận. Các ứng viên ngày khác chưa có Weather giờ không được
coi đã kiểm. Giữ Weather Model, dữ liệu và bộ đo riêng; không khẳng định nguồn
giờ dự báo tốt hơn. Mặc định API cũ chưa đổi, chưa triển khai chat.
Gói Single Runs cũ cần `--retrospective-hourly`: không là dữ liệu đã lưu đúng lúc
câu hỏi lịch sử. Kết quả/preview mới ở
[hourly_primary01](reports/development/20261209_hourly_primary01/RESULTS.md).
Sau bước này cần snapshot giờ vận hành đúng clock và kiểm lời cuối/điều kiện
công việc, không dùng số test làm accuracy.

Đo vòng nguồn giờ: 19/19 work, 5/5 controls, 1.256 tests đạt; shared giữ17lỗi V3
cũ/0mới. 47 metrics giữ/28NA, 3latency chậm/2nhanh; không advice accuracy.

**G6.5C/D, 09/12 — kiểm lại lịch và ứng viên, dự báo giờ là nhánh dữ liệu riêng.**
`chat/context.py::current_harvest_context` xử lý lời báo ngày thu mới theo clock
của câu hỏi, chỉ thay mốc tương đối cũ khi rõ ràng; giữ mâu thuẫn ngày tuyệt đối/
cùng clock. `work_dossier.py::resolve_work_context` dùng chung resolver, không
đổi thời điểm của các quan sát ruộng khác. Lỗi “hai ngày nữa” trong ca phun gần
thu được sửa từ07/12 thành08/12, lịch cũ còn trong trace.

`work_decision.py::compile_candidate_work_plan` tính lại196ứng viên trên cùng19
work/5controls; `checked_hourly_work_windows` đọc snapshot nguồn riêng, kiểm
clock/vị trí/khoảng giờ, không chia6h. `publish_candidate_work_plan` công bố lịch
mới, giữ source cards/raw/điều kiện; ứng viên giờ được tính lại tuổi và lịch thu.
Các API này chưa được nối vào tuyến generation mới đang phục vụ.

CLI mới: `python -m pipelines.development_evaluation candidate-plan-replay`
với `--payloads`, `--baseline`, `--native`, `--output <new-dir>`; tùy chọn `--hourly`
nhận gói snapshot đã niêm phong. Chỉ `--retrospective-hourly` mới nhận các model
run lưu trữ tải bổ sung sau clock thí nghiệm; không sửa fetched_at, không coi là
snapshot vận hành as-of. Hai run Open-Meteo/ECMWF được thu từ endpoint Single Runs,
lưu raw/request/receipt/hash trong `reports/development/20261209_candidate_context_finish01/`.
Không ghi index/SQL hay đổi Weather model. Đây là can thiệp thêm nguồn dữ liệu,
không phải chứng minh model dự báo tốt hơn hoặc một backtest vận hành.

Khi nguồn giờ có dữ liệu, compiler so các giờ không mưa có ánh sáng bằng Pareto
của nhiệt độ điểm và bức xạ tới trung bình; không tự đặt trọng số hoặc tối thiểu
hóa gió thành “an toàn phun”. Giữ gió/giật/ẩm, điều kiện nguồn và nhãn để kiểm;
không tự chọn một hành động. Overlap6h so tổng đúng khoảng và giữ bất đồng giữa
hai dự báo. Weather AI vẫn là nhánh mô hình riêng, không gắn nhãn nguồn giờ làTCN.
Chưa bật chat; next gate là chất lượng phương án, điều kiện sản phẩm và bộ đo
prospective có clock phát hành, thay vì dùng test count làm accuracy.
Kết quả tại [báo cáo C/D](reports/development/20261209_candidate_context_finish01/RESULTS.md):
paired1lời sửa/18giữ; intervention17đổi/2giữ,19raw/source/constraints và5controls
nguyên.1.252tests đạt; shared còn đúng17V3fail cũ/0mới;3latency nhanh/2chậm.
Không códeployment/restart; sửa calendar dùng chung trong source không đồng
nghĩa container đang chạy đã nhận bản mới. Đường ứng viên mới chưa bật serving.

**G6.5B/C/D, 09/12 — đã đo quan hệ Weather–công việc, chưa bật chat.**
`weather_reference.py::work_environment_relations` ghép nhiệt–ẩm đúng cùng thời
điểm (chuẩn hóa `Z` và `+00:00`), giữ lượng mưa từng khoảng và quy đổi lít/m²,
đối chiếu độ lớn vận tốc gió, giữ bức xạ thuần đúng đại lượng. Quy tắc nhiệt/ẩm
về phát tán thuốc chỉ áp dụng cho pesticide; không chuyển sang phân lá/phun nước.
`work_decision.py::render_work_environment_relations` nối các quan hệ vào lời
công việc, giữ nguyên nguồn, điều kiện và lời sinh thô trong trace. Không suy
giờ tạnh, độ ẩm đất, liều tưới hoặc quyền phun từ một tiêu chí thời tiết.

Dữ liệu mới: `configs/rag_sources/work_advice_reference_enrichment_v2.json`,
gồm snapshot/quote/offset/checksum nguồn NOAA, Health Canada, FAO và khuyến nông
Đà Nẵng, cùng bước tưới nước sạch sau tưới phân trong quy trình ngò rí của
Đà Nẵng 94/2025 (đã xem trang gốc); v1 và kết quả trước giữ nguyên. Chạy cùng CLI `three-layer-replay`
bên dưới với `--enrichment configs/rag_sources/work_advice_reference_enrichment_v2.json`
và một output mới. Phương pháp/kết quả/đủ lời đáp ở
`reports/development/20261209_weather_work_relations01/`. Bản này chưa bật chat.
Nguồn về chăm cây sau trồng là hướng dẫn có điều kiện, không ghép lịch bón/bứng
của hai quy trình. Cần tiếp tục kiểm nguồn theo vật tư và dữ liệu giờ phù hợp
để chọn giờ làm; nguồn hiện hành không tái tạo được giờ mưa của snapshot cũ.
Đo cuối cùng19work/5controls:13main đổi/6giữ,5controls nguyên;1.222tests đạt.
Shared giữ17V3fail cũ/0mới,3latency chậm/2nhanh; không phải advice accuracy.
Rà tác giả4ca thêm thông tin hữu ích/4mixed/10unchanged/1lỗi ngày thu cũ;
tiếpG6.5C context/planner, không nhận toàn bộ lời mới là đã đạt.

**G6.5B/C/D — bổ sung tham chiếu và trả lời công việc trước.**
[Nguồn, phép đo và lời đáp](reports/development/20261208_work_answer_completion01/RESULTS.md).
`growth_reference.py::component_reference_profiles` tạo view dải nhiệt đã rà,
giữ day/night/preferred riêng; `work_advice_reference_enrichment_v1.json` lưu
review nguyên trang/quote/hash, nhiệt chung ngò và hướng dẫn chăm sóc. Xà lách
8–25°C và cải cúc15–20°C chỉ là tham chiếu chung, không phải ngưỡng stress theo tuổi.
`weather_reference.py::explain_rain_amount` giải thích bậc mưa và các cận bằng số
trước link, đúng12/24/48h; dùng bản Công báo đã ký thay link draft trong lời mới.
`work_decision.py::practical_work_publication` đưa kết luận có điều kiện lên đầu,
giữ điều kiện cây/nhãn, thêm chăm sóc trước/sau có nguồn. Không chọn giờ tạnh từ6h.
Tuyến mới vẫn development preview; serving hiện hành không đổi trong lượt này.

CLI `three-layer-replay` thêm `--enrichment configs/rag_sources/work_advice_reference_enrichment_v1.json`;
các input khác như vòng ba tầng bên dưới. Output mới ở
`reports/development/20261208_work_answer_completion01/replay_final04` gồm đủ19work/
5controls, packets/checks/source references. Tests trong `test_work_decision.py`,
`test_weather_reference.py`, `test_growth_reference.py`; code source và shared
scorecard lưu ở vòng report. Không có API LLM/training/index/DBwrite mới.
1.209tests đạt; shared còn đúng17V3 lỗi như baseline,0mới.1ca có đủ phần giải
thích tham khảo ba tầng có điều kiện; chưa có chuẩn stress riêng theo tuổi mới.
Next: lịch/candidate cần dự báo giờ hoặc nowcast có nguồn;6h không thể tự tách ra
giờ tạnh. Nguồn đúng giai đoạn/vật tư dùng để tăng độ chắc, không làm điều kiện
chặn mọi hướng dẫn trực tiếp đã có chỉ vì thiếu ngưỡng sinh lý riêng theo tuổi.

**G6.5B/C — nối ba tầng có bằng chứng, không chỉ đưa số Weather vào lời đáp.**
[Trạng thái từng tầng và ví dụ thật](reports/development/20261208_three_layer_join01/RESULTS.md).
Luồng development: **Weather facts → mô tả theo nguồn → tuổi/giai đoạn và
tham chiếu môi trường cây → điều kiện công việc → lời khuyên có trích dẫn**.
`work_decision.py::compile_three_layer_evidence/verify_three_layer_evidence`
recompute source/Weather/age bindings và giữ quan hệ còn thiếu; hàm
`render_three_layer_context` xuất mô tả phù hợp công việc, không tự tạo ngưỡng.
Trên cùng19work/5controls:14ca có mô tả mưa từ bảng12/24h;8ca có23 phép so
tham chiếu cây,6ca hiển thị đúng trọng tâm (2giữ trace vì hỏi phương pháp tiêu
hoặc chưa biết phun gì).1ca có ước tính cây con theo cửa sổ tuổi nguồn;3ca có
đối chiếu lịch công việc. **0ca có đủ chuỗi ngưỡng môi trường riêng theo tuổi
→tác động→quyết định.** Không coi lịch bón/cấy/thu là toàn bộ giai đoạn sinh học.

Evaluator `pipelines/development_evaluation.py::three_layer_replay` tái dùng
input/profiles/native/interpretations đã niêm phong;0API/training/DBwrite.
Output: `reports/development/20261208_three_layer_join01/replay_final02` gồm
`three_layers.jsonl`, `checks.jsonl`, `answers.jsonl`, `PREVIEW.md`, manifest.
Chạy `python -m pipelines.development_evaluation three-layer-replay --help`;
lệnh đầy đủ, đầu vào và baseline ở RESULTS. Test ở `tests/test_work_decision.py`.
1.202tests đạt; shared vẫn đúng17lỗi V3 như baseline,0mới. Không thay accuracy
bằng số test hoặc số quan hệ; chưa có nhãn nông học độc lập mới.
Không bật chat mới. Next G6.5B: dữ liệu liên kết stage–environment–effect đúng
scope, ưu tiên khoảng trống trong bộ cố định; C kiểm phương án, D đo lời cuối.

**G6.5D — xuất lời đáp nông dân, giữ cảnh báo kỹ thuật trong trace.**
[Kết quả, lời đáp thật và giới hạn](reports/development/20261208_farmer_advice_finish01/RESULTS.md).
Luồng vẫn là **Weather + Agricultural RAG + Farm Context → Decision → câu trả lời có nguồn**.
`farmer_answer.py::farmer_weather_publication` là bộ lọc hiển thị cuối tuyến hiện hành:
chỉ bỏ năm đoạn chẩn đoán rỗng đã xác định, lưu bản gốc trong `weather_display_audit`;
không xóa số liệu, nguồn, điều kiện hoặc đổi quyết định. Câu hỏi trực tiếp về thiếu
Weather vẫn được trả lời. Đây là thay đổi mặc định hẹp; không bật toàn tuyến v9.

Nhánh development `weather-first-v9` trong `work_conclusion.py` giữ cùng các bộ kiểm,
nguồn và điều kiện; khi provider lỗi, `render_source_reference_fallback` tạo lời tham
khảo từ nguồn đã chọn và ghi rõ xuất xứ máy chủ. Không gọi đó là Gemini thành công.
`work_decision.py` liên kết bản dịch hiển thị với hash/offset/URL của nguyên văn;
`configs/rag_sources/source_display_translations_v1.json` lưu bản dịch đã được tác giả
Codex rà, không phải nhãn chuyên gia. Trích nguyên văn và phạm vi nguồn giữ bên dưới.
`weather_reference.py::summarize_outlook_rain` đối chiếu cực đại các khung24h đầy đủ
trong câu hỏi dài với bảng nguồn đã có; không suy cường độ, úng hoặc quyền gieo.

`pipelines/development_evaluation.py` phụ trách chuẩn bị sửa các ca lỗi và replay
xuất lời đáp trên cùng24 ca (19 công việc,5 đối chứng). Đầu vào cố định:
`reports/development/20261208_work_recommendations01/payloads`; kết quả/manifest:
`reports/development/20261208_farmer_advice_finish01/publication_final03`.
Chạy lại offline tới thư mục mới (một dòng):
`python -m pipelines.development_evaluation farmer-advice-finish --payloads reports/development/20261208_work_recommendations01/payloads --execution reports/development/20261208_farmer_advice_finish01/repair_execution --source-preview reports/development/20261208_source_role_completion01/replay_final02 --interpretations reports/development/20261208_weather_interpretation01/replay_final04 --catalog configs/rag_sources/weather_reference_v1.json --output NEW_DIR`.
Tests: `tests/test_farmer_answer.py`, `tests/test_work_conclusion.py`,
`tests/test_weather_reference.py`; không dùng test count thay chất lượng tư vấn.
Kiểm cuối1.193tests đạt; shared100RAG/450Decision còn17 lỗi V3 như baseline,
0 mới.19lời đã được rà nội dung, vẫn có ca thiếu thông tin/xung đột ngày nên
không nhận toànG6.5 hoặc bật v9. Chi tiết và phản ví dụ trong báo cáo liên kết trên.

Vòng source_role_completion01 trước vẫn được giữ: giữ nguồn theo vai trò trên50 ca,
V4 43/48→48/48 (2 loại trừ), không thay17 lỗi V3. Phần prose của báo cáo cũ bị lỗi
mã hóa dấu; bản giải thích mới supersede prose đó, không sửa dữ liệu đã niêm phong.
Cùng vòng trước, Weather phối hợp T/Td ra VPD, SSR+STR ra netflux; không có ngưỡng
stress hay quyền tưới mới. Next: G6.5B/C bổ sung quan hệ đúng cây/giai đoạn/vật tư,
kiểm phương án đa biến; D tiếp tục kiểm trọng tâm câu trả lời trước activation.

**G6.5B — đã hoàn tất lượt kiểm chung sau khi khôi phục Docker/data services.**
[Kết quả và đối chiếu](reports/development/20261208_weather_resume01/RESULTS.md):
hai run mới cùng100RAG/450Decision/80metrics; vẫn đúng17case fail V3 của baseline,
không ca lỗi mới.47metrics không đổi/28NA;5latency_p95 vẫn chậm hơn baseline,
dù lượt lặp nhanh hơn lượt đầu. Không nhận performance hoặc answer-quality gain.
PostgreSQL/MinIO/Qdrant đã start lại từ container/volume hiện có; backend healthy.
Không đổi source code/serving/prompt/model; không gọi provider. Diagnostic V4
được lưu riêng, không thay metric V3. Nguồn discovery mới chưa admission.
Next G6.5B: xác minh source tuổi–stage–environment, rà5case mưa/gió thiếu mảnh
nguồn theo vai trò; sau đó candidate và lời cuối. Run/cách tái tạo ở report,
không ghi đè các run lỗi hoặc kết quả cũ đã niêm phong.

**Dọn dung lượng 08/12/2026:** đã xóa 3.506 tệp thừa (19 ZIP upload cũ,
892 bản sao staging và 2.595 tệp cache), thu hồi **21,284 GiB**; ổ C còn khoảng
**26,18 GiB trống** tại thời điểm kiểm kê. 738 tệp quan trọng và 3.678 lượt đối
chiếu bản thay thế đạt kiểm SHA-256. Không xóa tệp trong `data/`, `reports/`,
`outputs/` hoặc tệp `.xlsx`/`.xls`; dữ liệu Weather, hình và kết quả gốc vẫn giữ.
G6.5B và dependency phát triển không đổi.
[Danh sách, vị trí dữ liệu và cách lấy lại tệp staging](reports/maintenance/20261208_disk_cleanup/RESULTS.md).
`reports/maintenance/20261208_disk_cleanup/audit_cleanup.py` chịu trách nhiệm
lập kế hoạch/áp dụng/kiểm chứng; JSON và JSONL cùng thư mục lưu đầu vào, ánh xạ
bản giữ lại và nhật ký xóa. Một số ZIP lịch sử ở hồ sơ 04/12 đã được thay bằng
ánh xạ mới; dùng `plan.json` của vòng này khi cần tệp staging cũ.

**G6.5B — đối chiếu số liệu với bảng nguồn đã triển khai trong development.**
Ba tầng yêu cầu (số liệu→ý nghĩa; tuổi→giai đoạn→tham chiếu; điều kiện công việc
→phương án có nguồn) đã lưu trong `AGENTS.md` và `WORK_KNOWLEDGE_DESIGN.md`.
Vòng này làm tầng1, tái dùng tầng2 đã có; chưa nhận hoàn tất tầng3 hoặc bật chat.
`weather_reference.py` thêm validate/interpret/verify: phân cấp mưa đúng tổng
12/24/48h, kiểm thống kê nhiệt/gió, đổi năng lượng SSR/STR sang thông lượng
trung bình đúng khoảng. Gió tức thời không thành mean/gust; STR giữ dấu âm.
Tổng phần có dữ liệu vẫn được giữ riêng khi chưa đủ cả khoảng hỏi; không đổi
thiếu tổng24h thành phủ nhận các tổng6/12/18h thực sự có dữ liệu.
Adapter opt-in `include_reference_metadata=True` đọc đúng raw snapshot để giữ
Td/STR và kiểm lại QC, hai thành phần và phép tính gió; mặc định cũ giữ nguyên.
`configs/rag_sources/weather_reference_v1.json` là dữ liệu bảng nguồn từ catalog
đã niêm phong, có parent path/hash; runtime_enabled vẫn false. Không sửa prompt.

Chạy: `python -m pipelines.development_evaluation weather-interpretation-replay
--output NEW_DIR --payloads reports/development/20261208_work_recommendations01/payloads
--native reports/development/20261207_native_work_candidates01/run01
--catalog configs/rag_sources/weather_reference_v1.json` (một dòng).
Evaluator cùng module dùng raw HTTP đã lưu/niêm phong, không gọi API; xuất
interpretations/reference_facts/metrics/preservation/PREVIEW/manifest. Tests tại
`tests/test_weather_reference.py`. Trách nhiệm file/cây repo hiện có ở dưới.
[Phép đo và phần còn thiếu](reports/development/20261208_weather_interpretation01/RESULTS.md).
Next: nguồn môi trường theo cây/giai đoạn + quan hệ tác động/công việc phù hợp,
đánh giá các candidate và lời cuối cùng19/5; không dùng nhãn mưa làm quyền phun.

**G6.5 — làm rõ hợp đồng kết luận và truy xuất:**
[Thiết kế hiện tại](docs/development/WORK_KNOWLEDGE_DESIGN.md) bổ sung hồ sơ cho
từng phương án, bốn loại kết luận và truy xuất theo các ô bằng chứng cần cho
công việc. Ràng buộc có nguồn không bị điểm thuận lợi bù mất; không đưa toàn
đồ thị vào prompt. Phần bổ sung này là thiết kế B/C, chưa triển khai/đo hoặc
đổi serving; kết quả graph v1 và các report đã niêm phong giữ nguyên.

**G6.5 — triển khai lớp dữ liệu quan hệ có nguồn, thay vì tiếp tục sửa prompt.**
[Thiết kế dữ liệu/RAG/graph](docs/development/WORK_KNOWLEDGE_DESIGN.md) ·
[Đồ thị thực và cách đo](reports/development/20261208_work_knowledge_graph01/RESULTS.md).
Luồng thử: **RAG chọn bằng chứng → scope cây/tuổi/công việc → graph quan hệ nguồn/
điều kiện/ảnh hưởng/hướng dẫn → đối chiếu Weather → candidate checks → diễn đạt**.
Database hiện có source/version/evidence/fact/stage/requirement/practice; graph
là view có phiên bản trên dữ liệu đó, không thêm kho tài liệu hay chọn Neo4j mặc định.

Code mới `backend/app/services/agronomy/work_knowledge.py` chịu trách nhiệm validate
catalog, tạo/query/recompute evidence graph, tách TRUE/FALSE/UNKNOWN khỏi việc có
nguồn tham khảo. `configs/rag_sources/work_relations_v1.json` là6quan hệ seed có
quote/offset/review, không phải danh sách trả lời theo câu hỏi. CLI
`pipelines.development_evaluation work-evidence-graph` đọc frozenpayload/native/
catalog, xuất graph/querypaths/metrics/preservation/manifest. Tests ở
`tests/test_work_knowledge.py`. Không sửa prompt, serving, ORM/migration hoặc SQL.
Các file source khác và cây repo được mô tả trong bảng trách nhiệm ở dưới.

Input vẫn work_recommendations01/payloads và native_work_candidates01/run01;
output work_knowledge_graph01/replay_final03. Cùng19work/5controls/21operation,
12relationpaths ở9operation; không có numericclassification được tự tạo từ6
nguồn định tính. Có thông tin có ích vẫn được giữ, UNKNOWN không đồng nghĩa từ
chối mọi chăm sóc. Đây là data/trace readiness, chưa đo gain câu trả lời/Weather.
Next: nhập/duyệt nguồn phạm vi số và quan hệ đa biến còn thiếu; dùng compare/gate
hiện có và kiểm candidate thay vì bịa threshold. Chưa bật chat; SQL schema nêu
trong design là phần đề xuất, chưa migrate. Chi tiết phép đo cuối ở RESULTS.

**G6.5 — đã tổng hợp bảng căn cứ đủ7biến Weather:**
[Định nghĩa, ngưỡng có nguồn và phần chưa có chuẩn](reports/development/20261208_weather_reference_catalog01/RESULTS.md).
`catalog.json` cùng thư mục là reference data, chưa được runtime đọc; sources,
unit/statistic/interval/height và ngưỡngthiếu có ghi rõ. u/v phải ghépvector,
SSR/STR lànetenergy, khôngtựgán nắnggắt. Input `configs/weather_contract.yaml`;
output catalog/verification/report; không thêm source-code file hoặc đổiflow
serving. Khớp7target và kiểm reference/sốhọc; chưađo forecast/answergain mới.
Next: source-boundnumericcomparison+gates và kiểmđa biến cùng19/5 trướcchat.

**Weather đủ7biến gốc:** `2t,2d,10u,10v,tp,ssr,str`; RH và tốc độ/hướng gió là
đại lượng suy ra. Hợp đồng G6.5 đã ghi vai trò/đơn vị/thời gian của cả7biến;
chưa có triển khai hay phép đo đa biến mới. Xem development plan/evidence log.

**Ngưỡng diễn giải Weather:** đã tra nguồn QCVN84:2024 (mưa12/24/48h) và CụcKTTV
(nắng nóng theo Tmax ngày); chưa áp vào code. Không dùng ngưỡng24h cho6h hoặc
ngưỡngnắngnóng chung thay khoảngphùhợp của cây. Chi tiết/nguồn ở development log.

**Yêu cầu G6.5 tiếp theo đã chốt:** đánh giá mưa–T–RH–gió–bức xạ cùng
cây/giai đoạn để so phương án từng công việc, thay vì có mưa là né. Hiện là
PROPOSED/NOT_MEASURED; code/serving không đổi trong lượt ghi yêu cầu này.
[Hợp đồng đa biến, đầu vào và gate đánh giá](docs/development/AGRO_WEATHER_DECISION_PLAN.md)
· [Lý do và hiện trạng đã kiểm](docs/development/DEVELOPMENT_EVIDENCE_LOG.md).
Baseline lời vẫn source_bound_advice01, không có phép đo cải thiện mới.

**G6.5 — bản thử v8: phát biểu bám đoạn nguồn, câu hỏi gắn dữ kiện còn thiếu; chưa bật chat.**
[Preview](reports/development/20261208_source_bound_advice01/QUICK_PREVIEW.md) ·
[Kết quả và giới hạn](reports/development/20261208_source_bound_advice01/RESULTS.md) ·
[Tái lập](reports/development/20261208_source_bound_advice01/RUN_VI.md).
Luồng vẫn **Weather + RAG + Farm Context → chọn nguồn/quy trình/clock → quan hệ
nguồn–Weather → lời sinh đã kiểm → publication có provenance → review**. V8 là
opt-in: nhánh chưa có join dùng đoạn nguyên văn của quy trình đã chọn; câu hỏi
cuối lấy dependency có nguồn (ngày thúc1, tên thuốc/PHI, quan sát lá), không hỏi
“có muốn kiểm tra”. Giữ Weather gọn và quote/link; không tự cấp phép làm chung
hoặc chọn giờ tạnh. Đây là sửa publication, chưa phải bằng chứng LLM suy luận tốt hơn.

Trách nhiệm file: `work_decision.py` thêm compiler exact source spans/dependency
followup và chuẩn bị thoát nước cho gieo dựa premise sẵn có; `work_conclusion.py`
v8 xuất owner/quan hệ chưa giải quyết; `reference_rag.py::source_cards_markdown`
phân biệt quote với metadata điều kiện/giới hạn; `development_evaluation.py`
cho cache override v8; `test_work_decision.py` kiểm nguồn/clock/recipe/PHI/joint.
Không thêm source-code file; cây repo và trách nhiệm các file còn lại ở dưới.
Input là work_recommendations01/payloads + execution_backend (cùng24/19work/5control,
21operation); output source_bound_advice01/publication_final02 + benchmark_final02,
review/scores/compare và kiểm chung. Lượt này không gọi provider/Weather/E5/BGE.

Đính chính nhận xét cũ về xa_lach: “lá ướt và bệnh” có trong restriction của kho,
nhưng không trong quote. Vì vậy không gọi đây là ý hoàn toàn không có trong input;
so sánh mới có baseline reassessment riêng và giữ nguyên báo cáo cũ. Còn thiếu
quan hệ tưới–phun/aftercare, nguồn và dự báo đúng khung đêm, các lượt thiếu/bị chặn.
G6.5 vẫn PARTIAL/NO-GO; phạm vi tưới/tiêu/phân/phun/gieo/cấy/thu/nóng–che giữ nguyên.
Kết quả đo cuối và dependency kế tiếp ở RESULTS; các mục dưới là lịch sử.

**G6.5 hiện tại — thêm khuyến cáo từ quan hệ nguồn–Weather, đã chạy19câu mới;
chưa bật chat.** [Xem lời và lỗi còn lại](reports/development/20261208_work_recommendations01/QUICK_PREVIEW.md) ·
[Lượt mới có quote/link/nhãn](reports/development/20261208_work_recommendations01/ACTUAL_ANSWERS.md) ·
[Phương pháp/kết quả](reports/development/20261208_work_recommendations01/RESULTS.md) ·
[Chạy lại](reports/development/20261208_work_recommendations01/RUN_VI.md).

Luồng thử: **Weather + RAG + Farm Context → nguồn/quy trình/clock → join predicate
nguồn–Weather theo công việc/vật tư → model nguồn → guard → Weather gọn, conditional
recommendation có owner, điều kiện nguồn, quote/link → review**. V7 kế thừa cách
ghi Weather v6. Các quan hệ đã có dữ liệu: chuẩn bị tiêu nước, tránh tưới quá nhiều,
tránh mưa khi phun, kiểm PHI trước phun gần thu. Không dùng bảng câu hỏi/caseID,
không tự tạo ngưỡng/liều/giờtạnh hoặc chọn ngày chỉ vì ít mưa. Quan hệ cá thể không
chứng minh tưới–phun làm liền; chưa phải bộ chọn lịch tối ưu.

Code: `work_decision.py::compile_work_recommendations` kiểm nguồn/material/hash
và dependency; `work_conclusion.py` v7 xuất join có owner, giữ điều kiện gió/nắng/
thời điểm và PHI; `development_evaluation.py --recommendations` prepare/generate
hữu hạn cùng input; `test_work_decision.py` kiểm substitution/PHI/unknownWeather/
JOINT và bảo toàn nguồn. Không thêm source-code file; cây/trách nhiệm repo ở dưới.

Cùng24prepared/19work/5controls/21operation. Cache10cặp:4main đổi, task1tốt,
focus4tốt,readability2tốt theo authorAIreview. Fresh19call/19result:13ADMITTED/
2reject/4providerfail.13không đồng nghĩa13lời tốt: xa_lach thêm ý láướt/bệnh ngoài
nguồn (sourceFAIL), sowing tăng mứcnguycơ (PARTIAL). Chỉ7cặp fresh so baseline:
task1kém/6giữ,source2kém/4giữ/1NA; không chọn best-of hoặc lấp lỗi bằng cache.
620tests cuối; shared100RAG/450Decision/80rows vẫn17legacyfail, không gọi v7.

Input: `20261208_compact_weather01` baseline và generation01/recovery_payloads.
Output `20261208_work_recommendations01`: cache_publication/cache_scores và
execution_backend/fresh_benchmark/fresh_scores tách riêng, code_snapshots/source
lúc gửi ở payloads/source. LocalSDKfail1intent đối soát known-unsent, backend19
requests/result,0unknown; approval đầu đã được xét lại cho phép dựa audit19data
cũ, không còn block cần user xác nhận. Không gửi key/đổi model/retry/serving.

**G6.5 vẫnPARTIAL/NO-GOactivation.** Tiếp: kiểm từng phát biểu với evidence ở
nhánh chưa có join (ý bổ sung/mức chắc chắn), câu hỏi gắn dependency thật và
premise quan hệ phối hợp/source-clock. Giữ toàn tưới/tiêu/phân/phun/gieo/cấy/thu/
nóng–che, Weather/RAG/context và preview trước bật. Các mục sau là lịch sử.


**G6.5 — preview mới gộp thời tiết, ngày nêu một lần.**
[Xem bản gọn](reports/development/20261208_compact_weather01/QUICK_PREVIEW.md) ·
[Đo và tái lập](reports/development/20261208_compact_weather01/RESULTS.md).
Luồng vẫn Weather + RAG + Farm Context → điều kiện → raw cache → compositor →
Weather gộp, khuyến cáo, mốc nguồn, quote/link. Opt-in `weather-first-v6` trong
`work_conclusion.py` chỉ gộp nhiệt/RH/tổng mưa, bỏ ngày trùng ở khoảng cùng ngày;
qua ngày/nhiều ngày giữ ngày. `development_evaluation.py` cho cache override v6.
Không thêm source-code file, cây/trách nhiệm repo vẫn ở dưới.
Input `20261208_weather_first_advice01/publication` + payloads generation01;
output `20261208_compact_weather01/publication`, `benchmark`, `scores`, preview.
Cùng24input/19work/5controls,0API;10lời giữ số/nguồn/khuyến cáo,9slot thiếu giữ.
Ca phân lặp ngày9→1;92tests liên quan qua; không nhận advice/Weather skill gain.
Chưa bật chat; G6.5 còn dependency kết luận công việc/quan hệ và các lời thiếu.
Các đoạn dưới ghi lịch sử, không sửa artifact cũ; lệnh chạy trong RESULTS mới.


**G6.5 hiện tại — bản xem theo mạch thời tiết → khuyến cáo → mốc cây/tài liệu.**
[Ca tưới phân đã sửa](reports/development/20261208_weather_first_advice01/QUICK_PREVIEW.md) ·
[Lời thực, nguồn/trang/link](reports/development/20261208_weather_first_advice01/ACTUAL_ANSWERS.md) ·
[Kết quả và cách đo](reports/development/20261208_weather_first_advice01/RESULTS.md) ·
[Chạy lại offline](reports/development/20261208_weather_first_advice01/RUN_VI.md).

Luồng thử: **Weather + RAG + Farm Context → điều kiện công việc có kiểm → raw đã
lưu → compositor weather-first-v5 → thời tiết, khuyến cáo theo mưa, mốc cây/nguồn,
lưu ý và quote/link → paired review**. Phản hồi mới của người dùng thay thứ tự
preview trước đây; không đổi cấu hình hoặc khởi động lại chat hiện hành.

Ca tưới phân nay hiện nhiệt24,36–27,19°C/RH80,68–92,43% tại các mốc dự báo trước
mưa5,23mm/01–19giờ, rồi khuyên tránh tưới khi đang mưa và cân nhắc lúc tạnh nếu
đến đợt. Sau đó mới giải thích thúc2 cách thúc1 10–15ngày; cây16DAS không tự
xác nhận đợt. Nguồn17–20DAS giữ riêng. Đây là dữ liệu case07/12 lịch sử, không
phải dự báo mới hôm nay. Không suy thân nhiệt cây, ẩm đất hoặc giờ tạnh từ tổng6h.

Code cập nhật: `work_conclusion.py` thêm presentation opt-in và conditional option
do server sở hữu từ premise đã rà; `development_evaluation.py` thêm override
presentation **cache-only** có provenance; hai test module giữ nguồn, clock,
recipe/clock guards và multi-work cases. Không thêm source-code file; cây repo và
trách nhiệm toàn source ở dưới. `code_snapshots/` lưu source cuối trong report.

Cùng24prepared/19work/5controls/raw/source/Weather/plan, không gọi Gemini lại.
10lời hợp lệ/5reject/4providerfail giữ;133nhãn author AI cùng rubric v2: focus và
readability tốt hơn1ca/9giữ, task/Weather chưa tăng;9NV giữ mẫu số, không giả gold.
615tests cuối đạt;shared100RAG/450Decision/80rows vẫn17legacyfail, không gọi v5.
Input: `20261208_work_decision_generation01/publication_final` và `recovery_payloads`;
output: `20261208_weather_first_advice01/publication`, `benchmark`, `scores`,
`answer_compare`, `system`, `system_compare`. RUN_VI ghi lệnh chạy/so sánh.

**G6.5 vẫn PARTIAL; GO preview, chưa bật chat.** Bước sau còn kết luận công việc/
quan hệ phối hợp và các lời thiếu, giữ đủ tưới/tiêu/phân/phun/gieo/cấy/thu/nóng–che.
Đổi thứ tự và bớt lặp không chứng minh chọn lịch tốt hơn. Các mục dưới là lịch sử.


**G6.5 hiện tại — đã kiểm compiler quyết định trước lời, chưa đạt để bật chat.**
[Lời thực và nhận xét](reports/development/20261208_work_decision_generation01/QUICK_PREVIEW.md) ·
[19 trạng thái, quote/trang/link](reports/development/20261208_work_decision_generation01/ACTUAL_ANSWERS.md) ·
[Phương pháp/kết quả](reports/development/20261208_work_decision_generation01/RESULTS.md) ·
[Chạy lại offline](reports/development/20261208_work_decision_generation01/RUN_VI.md).

Luồng thử: **Weather + Agricultural RAG + Farm Context → nguồn/quy trình và clock
công việc → compiler điều kiện/quan hệ → Gemini proposal → kiểm nội dung →
Weather/căn cứ/trích nguyên văn → review**. `work_decision.py` mới làm rõ nghĩa vụ
quyết định: đúng gốc tuổi, điều kiện đổi lựa chọn, nguồn độc lập và quan hệ nhiều việc.
Đây chưa phải bộ chọn phương án tối ưu; không tự dời lịch bằng lượng mưa hoặc tuổi.
V4 opt-in giữ proposal thực và phần giải thích model; chưa thay cấu hình phục vụ.

Cùng 24 prepared/19 work/5 controls/21 operation, Weather/source/clock/plan giữ nguyên.
Đã gọi Gemini3.5 hữu hạn 23 lượt: 15 phản hồi/8 lỗi provider; cuối còn 10 lời qua kiểm,
5 bị chặn, 4 lỗi API. Codex tác giả rà 133 nhãn rubric v2: task4PASS/6PARTIAL/9NV.
Trong 10 cặp hợp lệ: task9giữ/1kém, focus5giữ/5kém, readability7giữ/3kém; chưa có
task gain. Không coi ADMITTED hoặc 610 tests là chất lượng tư vấn/nông học độc lập.

Nguyên nhân đã quan sát: nguồn đúng vẫn bị kể lại thay vì tổng hợp việc; v4 giữ cả
giải thích model/server nên lặp. Nhánh decision view đưa lại source text đầy đủ,
vượt fragment đã rà; projection đã sửa và guard recipe/clock đã kiểm lại cache,
nhưng **chưa có lời sinh mới bằng projection cuối**. Không ghi đã sửa xong 5 câu.
Shared tuyến hiện hành 100RAG/450Decision/80rows vẫn17lỗi nguồn cũ; không gọi v4.
Không huấn luyện/chạy lại Weather/E5/BGE/Qdrant/index/SQLwrite/serving change.

Các file của lượt này (cây và trách nhiệm toàn repository tiếp tục ở dưới):

```text
backend/app/services/agronomy/
  work_decision.py       # mới: nghĩa vụ/điều kiện/quan hệ trước diễn đạt
  work_conclusion.py     # model view/v4 opt-in, guard, xuất Weather/nguồn
  reference_rag.py       # kiểm prose và ngoại lệ số lá/phủ định có nguồn
pipelines/development_evaluation.py  # prepare, finite execution, cache revalidate
tests/test_work_decision.py          # frozen24 và các counterexample
reports/development/20261208_work_decision_generation01/
  payloads/ recovery_payloads/ execution/ recovery_execution/
  publication_final/ benchmark_final/ scores_final/ answer_compare/
  ACTUAL_ANSWERS.md BEFORE_AFTER.md DECISIONS.md METHODS.md RESULTS.md RUN_VI.md
```

Input tái dùng `20261208_answer_ownership01/repair_payloads`; baseline chấm v2 ở
`20261208_work_decision_calibration01/scores_after`. `code_snapshots/` lưu code cuối;
`payloads/source/` giữ code lúc gửi. `safe_model_views_unexecuted.jsonl` chưa gửi API,
không được tự chạy tiếp trong ngân sách đã hết. Xem RUN_VI cho lệnh kiểm cache và test.

**Trạng thái: G6.5 PARTIAL, NO-GO activation.** Tiếp: lập kết luận trả lời việc cụ thể
từ predicate nguồn và dữ kiện có sẵn trước model; một owner lời giải thích; truy xuất
premise còn thiếu cho phối hợp/so lựa chọn. Đo lại đủ 19 câu/5controls và các regression
trước bật. Giữ đủ tưới/tiêu/phân/phun/gieo/cấy/thu/nóng–che. Không chỉ sửa phân hoặc
đổi TopK để che lỗi quyết định. Các mục sau là lịch sử, không thay kết luận hiện tại.


**G6.5 — sửa cách chấm quyết định công việc; chưa bật chat.**
[Hai ca tưới phân trước/sau](reports/development/20261208_work_decision_calibration01/QUICK_PREVIEW.md) ·
[19 lời thực](reports/development/20261208_work_decision_calibration01/ACTUAL_ANSWERS.md) ·
[Phương pháp/kết quả](reports/development/20261208_work_decision_calibration01/RESULTS.md) ·
[Tái lập và trách nhiệm source](reports/development/20261208_work_decision_calibration01/RUN_VI.md).

Luồng vẫn **Weather + RAG + Farm Context → nguồn công việc → kết luận có kiểm →
raw model → composer opt-in → lời/nguồn → review**. V3 phục hồi nguồn K5 và
phép so A5 đã truy xuất nhưng bị bỏ khỏi lời: ngò16DAS còn trước mốc bón lần2
17–20DAS của một quy trình. Đây là thông tin đối chiếu riêng, không đổi primary
protocol, không suy16DAS là giai đoạn bón tốt. Mưa5,23mm giữ đúng01–19giờ và
hiện3khoảng6giờ; không nói chung rằng không có dữ liệu hoặc tự chọn giờ tạnh.

Rubric v2 chấm khả năng giải quyết công việc, không nhận citation/con số/điều kiện
chung là PASS. Đã rút kết luận12/19taskPASS cũ: chấm lại cùng19câu bằng v2,
baseline và candidate đều7PASS/12PARTIAL. Đây là recalibration, không regression
mô hình. Chỉ context2ca tốt hơn, chưa chứng minh lời khuyên cuối tốt hơn.
266labels Codex tác giả, không expert/blind/farmer/held-out.597tests cuối đạt;
source identity/test không thay đánh giá nông học hoặc an toàn ngoài ruộng.

24prepared/19raw/5controls/21operations giữ;14main đổi,2ca phục hồi source window.
Không API/Weathertraining/forecast/E5/BGE/Qdrant/index/SQLwrites/serving change.
Shared100RAG/450Decision/80rows vẫn17legacyfail;47unchanged/28NA/2latencyimproved/
3regressed, khôngcausalgain. ToànG6.5PARTIAL/NO-GOactivation; user xem lời thật trước.

Source đổi: `work_conclusion.py` v3 xuất source-window context và rain scope;
`answer_benchmark.py` anchors/rubric v2, lưu source_window_context;
`test_work_conclusion.py` regression hai ca và giữ default/nguồn/quy trình.
Không thêm source-code file hoặc tiny script; snapshots/paths trong RUN_VI.
Cây repo/trách nhiệm toàn source vẫn ở dưới. Các status cũ phía dưới là lịch sử.
Tiếp: kết luận công việc thống nhất theo quy trình, lịch bón đã có và các lựa chọn
Weather; cùng hợp đồng áp dụng tưới/tiêu/phân/phun/gieo/cấy/thu/nóng–che.
Không tiếp tục nâng điểm bằng sửa nhãn chữ. Handoff: DEVELOPMENT_EVIDENCE_LOG.md.

**G6.5 — lượt tích hợp/sinh/chấm đã xong: 19/19 lời thực, kèm nguồn.**
[Xem nhanh](reports/development/20261208_full_work_generation01/QUICK_PREVIEW.md) ·
[Đủ19 lời](reports/development/20261208_full_work_generation01/ACTUAL_ANSWERS.md) ·
[Phương pháp/kết quả](reports/development/20261208_full_work_generation01/RESULTS.md) ·
[Tái lập/đường dẫn/trách nhiệm từng file](reports/development/20261208_full_work_generation01/RUN_VI.md).

Luồng: **Weather + Agricultural RAG + Farm Context → chọn nguồn đúng vật tư/công việc →
kết luận tuổi/điều kiện/lịch → Gemini → kiểm quan hệ và số liệu → đề xuất trước,
lý do Weather và trích nguyên văn/trang/link sau**. Không đổi cấu hình serving; người dùng
xem lời thực trước khi bật như đã yêu cầu. Các mục tiến độ dưới đây là lịch sử;
trạng thái provider còn thiếu16câu đã được supersede bởi kết quả đủ19câu này.

Codex tác giả tự rà19câu:13trả lời công việc/6một phần. Cặp cùng input/model có4câu trả lời
việc tốt hơn,5câu tập trung hơn,3câu khó đọc hơn; xem mẫu số/exclusions trong report.
578tests đạt; preview nguồn48/48qua V3cũ (17fail→0). Shared tuyến hiện hành vẫn17legacyfail
vì phụ lục mới chưa bật. Không lấy số test/coverage thay xác nhận nông học hoặc Weather skill.
Nguồn/clock/Weather/model traces và các thất bại được giữ;38attemptmarkers gồm2unknown.

Phạm vi vẫn tưới, tiêu, phân, phun, gieo/cấy, thu và nóng/che; không chỉ phân.
Weather/E5/BGE/Qdrant không chạy lại trong lượt này. TiếpG6.5:6dependency nguồn/kết luận
(harvest/heat/joint-spray-water/leaf-misting/2night-irrigation) và3hồi quy dễ hiểu;
chưa nhận toàn hệ thống đã đạt. `work_feasibility.py` giữ brief nguồn–Weather;
`work_conclusion.py` kiểm điều kiện/PHI/ngày và xuất lời; `reference_rag.py` giữ scope/vai trò;
`farmer_answer.py` có phụ lục nguồn offline. Các file khác và cây repo ở phần dưới.

**G6.5,08/12 — gói sinh lời hoàn chỉnh đã tích hợp nguồn mới; đã xử lý17lỗi bảo toàn
nguồn trong bản xem, chưa bật chat.** [Actual/status đủ19câu](reports/development/20261208_full_work_generation01/ACTUAL_ANSWERS.md) ·
[Phương pháp/kết quả](reports/development/20261208_full_work_generation01/RESULTS.md).

Current flow: **Weather + Agricultural RAG + Farm Context → source/age/work scope →
checked conclusion → Gemini → numeric/source checks → proposal, Weather reasons,
exact source excerpts/page/links**. New source premises are explanatory, not permission.
Current iteration fixes the non-spray material filter and integrates source completion
into fresh generation. Proposal is first; optional duplicate paraphrase stays in audit,
full source conditions remain published. Weather and all farm task families stay core.

Source appendix preview uses unchangedV3 on48source-eligible cases:17fail→0;2scope
clarifications have no source expectation. No serving config change. Generation had
real provider503s across models/endpoints; preserve raw/unknown/missing outcomes and
see report for final availability. Never count missing outputs as correct advice.

Updated source responsibilities (full repository tree/older stages below):
- `backend/app/services/agronomy/work_dossier.py`: typed source overlays and material/scope metadata.
- `backend/app/services/agronomy/reference_rag.py`: source-role lanes, checked schema and material filtering.
- `backend/app/services/agronomy/work_conclusion.py`: source/age/PHI conclusions, new source publication, focused proposal-first composition.
- `backend/app/services/agronomy/farmer_answer.py`: offline complete-source appendix with exact original conditions/citations.
- `backend/app/services/llm/gemini.py`: explicit structured transport option; default serving transport unchanged.
- `pipelines/development_evaluation.py`: `completed-work-generation-prepare`, `checked-expression-run`, `canonical-publication-finish`, same-cohort cache/audits.
- `pipelines/answer_benchmark.py`: frozen7criterion packets/labels and strict compatible comparisons.
- `tests/test_work_conclusion.py`, `test_checked_work_generation.py`, `test_system_evaluation.py`: material/source/transport/composition/appendix regressions.
- `reports/development/20261208_full_work_generation01/`: local sealed inputs/provider traces/reviews/previews (ignored by Git).

Run current stage using that report's `RUN_VI.md`: prepare new immutable generation
packets; execute only permitted bounded requests; publish source appendix from saved
SQL output; freeze/score/compare compatible answer packets. Never overwrite old runs.
Next dependency: provider availability for remaining actual answers; user reads actual
preview before activating. Tests/source IDs do not establish agronomic quality or
Weather skill. Older progress summaries below remain historical.

**G6.4 → G6.5, 08/12 — bổ sung nguồn thời điểm tưới ngò và quan hệ mưa–phân.**
[Bản thực chạy để duyệt](reports/development/20261208_source_work_completion01/run_final/PREVIEW.md) ·
[Phương pháp/kết quả](reports/development/20261208_source_work_completion01/RESULTS.md) ·
[Tái lập](reports/development/20261208_source_work_completion01/RUN_VI.md).

Luồng giữ **Weather + Agricultural RAG + Farm Context → truy xuất nguồn đúng
công việc → kiểm điều kiện/tuổi/khoảng dự báo → diễn đạt kèm nguồn**. Lượt này
kiểm lại đoạn tưới ngò của Đại học Cần Thơ và nguồn Khuyến nông Quốc gia về mưa–phân.
CTU đã có trong hệ thống nhưng đoạn được chọn thiếu phần thời điểm tưới; đây là
bổ sung trích xuất, không khẳng định cây cần tưới chỉ từ tuổi hoặc độ ẩm không khí.

Cùng24development/19work/5controls:5ca có brief bổ sung (3tưới,2phân),19ca không thêm.
Giữ mọi nguồn/clock/Weather/điều kiện cũ. 5controls không đổi;318 kiểm thử liên quan
qua. Các brief là phần máy chủ thực chạy, không phải câu Gemini hoàn chỉnh mới.
Không chuyển5providerfail/2reject thành PASS; không reuse nhãn khác snapshot nguồn.
Chưa đo chất lượng lời đáp đầy đủ mới hoặc hiệu quả ngoài ruộng; chưa bật chat.
Đất vẫn chỉ là lưu ý. Nhánh Weather, E5/BGE/Qdrant và cấu hình serving không đổi.

Nguồn và trách nhiệm cập nhật (cây nguồn đầy đủ/lịch sử nằm bên dưới):
```text
backend/app/services/agronomy/work_dossier.py    # typed source overlay, append IDs without replacing earlier evidence
backend/app/services/agronomy/work_feasibility.py # source-weather checks, new-source briefs with exact quotes/conditions
backend/app/services/agronomy/work_conclusion.py # existing full-answer and mandatory-source publication checks
pipelines/development_evaluation.py              # work-source-completion; immutable source/payload/native replay
pipelines/answer_benchmark.py                    # full answer rubric, frozen packets and compatible comparisons
configs/rag_sources/work_weather_predicates_v1.json # previous six reviewed predicates, unchanged
 tests/test_work_feasibility.py                 # same24, source/crop/material/clock/soil and integrity counterexamples
reports/development/20261208_source_work_completion01/ # local raw/source reviews/briefs/checks/manifests, ignored by Git
```

Chạy: `python -m pipelines.development_evaluation work-source-completion` với
`--output`, `--baseline`, `--payloads`, `--native`, `--source-texts`, `--reviews`
như RUN_VI. Lượt trước giữ nguyên trong
[weather_work_reasoning01](reports/development/20261207_weather_work_reasoning01/RESULTS.md).
Shared scorecard đọc PostgreSQL:100RAG/450Decision, vẫn17source checks fail; không
dùng nó thay chấm lời RAG/LLM độc lập hoặc nhận GO toàn hệ thống.

**Tiếp theo G6.5:** lập gói sinh lời mới dùng đồng thời nguồn bổ sung, ràng buộc và
Weather; chấm đủ19work cùng rubric, ghi knowledge change. Không ghép nguyên lời cũ
đang nói thiếu nguồn giờ tưới với brief mới. Phun/tiêu/gieo/thu/cấy/che vẫn là
regression scope; không suy thuốc/PHI, giờ tạnh, cường độ hay ẩm đất từ tổng6h.
User xem actual trước kích hoạt. Các mục bên dưới là lịch sử.

**G6.5 — đã đo nguồn/quy trình và kết luận công việc, chưa bật chat.**
[Phương pháp và kết quả](reports/development/20261207_work_conclusion01/RESULTS.md) ·
[Actual answers có trích nguồn](reports/development/20261207_work_conclusion01/QUICK_PREVIEW.md) ·
[Tái lập bằng cache](reports/development/20261207_work_conclusion01/RUN_VI.md).

Luồng development: **Weather + RAG + Farm Context → source compatibility → work
conclusion → Gemini → kiểm nội dung → server Weather/nguồn/trang/link**.
Source age/crop/system/event có scope;calendar khác nguồn có thể bổ sung action
nhưng không ghép ngưỡng quy trình. Đất chỉ là note,không thành input bắtbuộc hoặc
suy từRH.759tests cuối;14same-modelrawpairs self-review3better/3mixed/2worse/6unchanged.
Compiler/guard làGOoffline;G6.5PARTIAL/NO-GOchat. User xempreview trướcactivation.

Bổ sung cây nguồn (các mục lịch sử phía dưới được giữ):
```text
backend/app/services/agronomy/work_conclusion.py   # protocol/context predicate,source roles,work conclusions
backend/app/services/agronomy/reference_rag.py     # checked selection,age-bound prose,source/numeric publication guards
pipelines/development_evaluation.py               # prepare/execute/cache/audit same24,model-aware comparisons
tests/test_work_conclusion.py                    # frozen24,adversarial age/event/soil/PHI,exact spans,executor/cache
tests/test_checked_work_generation.py            # existing relation/generation suite;model provenance in audit
```
`work_conclusion.py` thêm exact fragment projection,harvestcalendar và outputagreement;
`reference_rag.py` vẫn giữ route legacy và mặc định,không bật compiler mới vào chat.
Không sửa Gemini client/Weather model/retrieval modules/DB/config trong vòng này.

Input: reports/development/20261207_checked_work_generation01/run02 +
20261207_checked_propositions01/run03. Output: reports/development/20261207_work_conclusion01.
Runstage: `python -m pipelines.development_evaluation work-conclusion-prepare` với
contexts/plans/consent/output mới;then `checked-expression-run/revalidate/audit`.
RUN_VI có cachecommands;khôngchạylại57HTTPđãđóng.Ba thí nghiệm (hai model, hai biến thể compiler)
khônggộpcâutốttheocase.Model-list chỉmetadata;khôngghiAPIkeys.
Sharedscorecard read-only100RAG/450Decision vẫn17source-preservationfail của tuyến
canonical;khôngphải end-to-end chất lượng của compiler mới. Weather metrics dùng
bảngacceptedtestcũ,khôngclaimforecastcảithiện.
Tiếp vẫnG6.5: source–Weather work conclusion/content,gỡ source mô tả bị làm action,
trả lời đúng khung công việc,đo providercoverage riêng;không tiếp tục sửa độdài/nhãn.



**G6.5 — đã tách vai nguồn/Weather và đo actual; chưa bật chat.**
[Report](reports/development/20261207_role_expression01/RESULTS.md) ·
[Preview thật có nguồn](reports/development/20261207_role_expression01/QUICK_PREVIEW.md) ·
[Chạy bằng cache](reports/development/20261207_role_expression01/RUN_VI.md).
`reference_rag.py`: role_checked_expression_view/RoleCheckedWorkExpression/render_role_checked_expression;
model viết source prose, server giữ clock/Weather/độ lệch và constraint nguyên văn.
Derived observation annotations ở server cards; không biến thành input đất bắt buộc.
CLARIFY_MATERIAL publisher hỏi đủ nước/phân lá/thuốc; generated raw giữ, không fake model win.
`gemini.py`: express_role_checked_operations dùng structured schema; không thêm parser call.
`development_evaluation.py`: checked-expression-prepare --expression-view role-separated-v2,
executor/cache/audit giữ legacy và versions; không thêm module/dependency/default route.
Input same24/2clocks/source/Weather/16choices từ run02 + run03 + selection_admission01;
output reports/development/20261207_role_expression01, hai biến thể16HTTP (32 tổng), không pooling.
V2 có6admitted/4reject/6providerfail/3missing/5controls; baseline4 và bản cũ5 không đổi.
Codex author10rawpairs:3tốt/4mixed/3kém,711tests không advice accuracy. Phun/leaf watering
có ví dụ khá hơn nhưng cấy ghép quy trình và đất-gate còn; optional note0published actual.
Flow thử nghiệm: Weather + RAG + farm context → checked selection → role-separated expression
→ admission → server Weather/constraint/source cards. Không đổi flow/config phục vụ.
Tiếp G6.5: source protocol compatibility và kết luận công việc nối source–age–Weather trước prose;
không nhận tách hai khối đúng đã thành một khuyến cáo thông minh hoặc whole-stage pass.


**G6.5 — đã đo lời đáp Gemini thực; chưa nhận bản sinh lời mới, chưa bật chat.**
[Report](reports/development/20261207_soil_expression01/RESULTS.md) ·
[Lời đáp có trích nguồn/trang/link](reports/development/20261207_soil_expression01/QUICK_PREVIEW.md) ·
[Chạy lại bằng cache](reports/development/20261207_soil_expression01/RUN_VI.md).
Cùng 24 ca/16 choices: 16 HTTP mới → 15 raw, 1 timeout; 3 admitted ban đầu,
sau sửa false positive kiểm chứng cây con là 4, baseline cùng validator v4 vẫn 5.
Codex tác giả đọc 15 pairs: 2 tốt/8 mixed/5 kém; 648 tests không là advice accuracy.
Tưới còn 7 reject/1 timeout; phun 2/6 admitted, phân 1 reject/1 thiếu, gieo/tiêu thiếu.
`reference_rag.py`: optional soil note và guard phân biệt kiểm chứng với lệnh thao tác;
giữ note là bổ sung, không input/gate. Không nhận raw mới đã đáp ứng yêu cầu đất.
`development_evaluation.py`: reuse sealed selection với fresh budget bound,
checked-expression audit đọc sections/raw note và chỉ đúng baseline provenance.
Flow thử nghiệm giữ Weather + RAG + farm context → checked choice → expression
→ admission → số và source cards. Không đổi flow/config phục vụ hiện hành.
Input/outputs: checked_work_generation01/run02 + checked_propositions01/run03 +
checked_expression01/selection_admission01 → reports/development/20261207_soil_expression01;
execution/source/consent sealed, cache không gọi API. Không thêm source module.
Tiếp G6.5: tách dữ kiện đã biết, điều kiện nguồn, lưu ý và quan hệ Weather có chứng cứ
trong packet; kiểm lại cùng 24 và baseline, không vá prompt rồi gửi lại để chọn đáp án đẹp.


**G6.5 — đã thêm lưu ý đất tùy chọn có nguồn; chưa bật chat.**
[Report](reports/development/20261207_soil_reminder01/RESULTS.md),
[minh họa controlled](reports/development/20261207_soil_reminder01/EXAMPLE.md).
`reference_rag.py`: CheckedExpressionSection.soil_note và selected-only renderer;
hiện Lưu ý thêm sau primary, giữ citation/source, bỏ riêng note không đạt và ghi
omitted_optional_notes. Không dùng note như input/candidate gate, không ép đo đất.
Đây là clarification mới, supersede cách hiểu cũ cấm mọi lời nhắc, không đổi serving.
Cache24/16raw nguyên:24statuses và5main/source/facts giữ;9controlled cases,
637tests liên quan qua,0API/0actual answers mới, không claim cải thiện advice mới.
Input checked_expression01/expression01 + expression_payloads01; baseline admission02.
Output reports/development/20261207_soil_reminder01; chạy checked-expression-revalidate
với --run/--payloads/--output mới, tests01.xml và source snapshots để tái lập.
Tiếp G6.5 actual generation cùng cohort theo policy note, giữ Weather/role/cấy gates.

**G6.5 — đã nối validated choice vào diễn đạt và đo actual, chưa bật chat.**
[Report](reports/development/20261207_checked_expression01/RESULTS.md),
[xem output thật/nguồn](reports/development/20261207_checked_expression01/QUICK_PREVIEW.md).
Cùng24(19work/5controls),342facts/196candidates;16raw mới,13same-model pairs:
Codex tác giả4tốt/6mixed/3kém, không gold/held-out.16selection qua kiểm nhưng chỉ5
expression qua admission;11bị chặn,3work thiếu.628tests cuối đạt, không là advice accuracy.
Flow thử nghiệm: existing interpretation → RAG/Weather checked plan → model selection
→ local relation validation → selected-only expression → admission → số/quotes/conditions.
Chưa sửa serving/config/Weather/E5/BGE.47lượt tính budget gồm46 có attempt_log +1
recorder crash có marker/trace; raw đầu mất, không gửi lại. Corrective representation,
cache-only gate changes và mọi regressions đã ghi; không pure one-factor ablation.
`reference_rag.py`: selection/view/schema/packet/renderer, giữ action/condition/numeric roles;
`gemini.py`: select_checked_operations/express_checked_operations, bounded structured calls;
`development_evaluation.py`: checked-expression-prepare/run/revalidate/audit và
checked-selection-revalidate; không thêm source module hay parser call.
Input run02 contexts + checked_propositions01/run03; output checked_expression01.
[Chạy/I-O và manifest](reports/development/20261207_checked_expression01/RUN_VI.md).
Subtask nối+đo xong, **toàn G6.5 PARTIAL, NO-GO chat**: còn hỏi đất, mưa rải rác,
RH→bất lợi/mean và cấy regression. Tiếp G6.5: Weather typed expression và coverage
quan hệ gieo/tiêu, so cùng24; không chỉ sửa nhãn hoặc tập trung phân. Các mục sau là lịch sử.

**Đính chính G6.5:** hai ca generation thiếu output là HTTP503 do tải cao;
hai APITimeoutError thuộc intent. Counts/nhận xét16 drafts không đổi, report
gốc giữ nguyên. [Diagnostic và đính chính](reports/development/20261207_provider_failure_correction01/RESULTS.md).

**G6.5 — lớp quan hệ trước diễn đạt đã dựng và kiểm offline.**
[Report hiện tại](reports/development/20261207_checked_propositions01/RESULTS.md),
[ví dụ tuổi khớp nhưng mưa không ít hơn](reports/development/20261207_checked_propositions01/WORKED_EXAMPLE.md).
Cùng19 work/5 controls,196 candidates và342 facts giữ nguyên;429 claim occurrences,
836 phép so lượng mưa cùng độ dài tính lại,0 API/0 model answers mới;592 kiểm thử liên quan đạt. Đây là
source/clock/arithmetic evidence, không phải forecast skill hoặc quality score.

`reference_rag.py` thêm build_operation_claim_plan / CheckedOperationChoice /
validate_operation_choice: A/X không thành action source, nguồn lệch mốc chỉ
giải thích, ngày khác phải có clock/Weather riêng, constraint/trigger/timing/
crop/system giữ nguyên. Không cho chọn chỉ tuổi rồi bỏ Weather đang có; không
có slot free prose trong selection. `development_evaluation.py` thêm
operation-claim-plans xuất plans/preview/proof và seal; không gọi model/serving.
[Chạy/I-O](reports/development/20261207_checked_propositions01/RUN_VI.md).
Hồi quy các quan hệ sai nằm trong test_checked_work_generation.py.

Subtask checked-plan offline xong; **toàn G6.5 vẫn PARTIAL**. Chưa nối selector
mới vào generation, chưa dùng nó để relabel16 raw drafts cũ thành đạt hoặc bật
chat. Tiếp: nối selection có kiểm → diễn đạt chỉ từ phát biểu đã chọn → actual
paired review cùng cohort, giữ toàn bộ farm-work scope, không thêm parser call.
Các mục dưới là evidence những vòng trước, gồm actual38 HTTP đã khóa.

**G6.5 07/12 — đã sửa operation routing và đo lời đáp thực, chưa thay chat.**
[Report](reports/development/20261207_operation_answer_round01/RESULTS.md),
[xem lời đáp và trích nguồn](reports/development/20261207_operation_answer_round01/QUICK_PREVIEW.md),
[review từng câu](reports/development/20261207_operation_answer_round01/REVIEW.md).
Audit02 có [Weather/clock/proof đọc thêm](reports/development/20261207_operation_answer_round01/audit02/weather.json),
xuất đúng frozen evidence để link Weather không trỏ file thiếu; raw/admission không đổi.
Cùng24/hai clock/source/Weather:19 work/5 controls,342 facts giữ nguyên.
38 HTTP thực (20 intent,18 generation),16 raw drafts;5 qua phần mềm hiện tại,
không có nghĩa5 lời khuyên đã đạt. Hai timeout generation và một ca không gửi
vẫn trong cohort. Code cuối586 tests qua, một warning cũ.

**Subtask xong:** tách operation/material/dependency khỏi topic retrieval;
phân lá một việc, gần thu là ràng buộc, tưới+phun giữ đủ hai. Bộ nối
`operation_intent_from_interpretation` tái dùng interpreter đã bind request,
0 extra calls/không lấy clock cũ. Quote/title/trang/link do server trích, không
model tự viết. Preview vẫn dùng Weather + RAG + farm clock → candidate/roles →
proposal/reason → admission → số/nguồn. Default chat không gọi đường mới.

Trên14 cặp với draft v1 gần nhất: tác giả nhận xét2 tốt hơn/11 được-mất/1 kém;
hai cặp inline cũ báo riêng. Cấy/tiêu có tiến bộ; mưa bị suy rải rác, soil inputs,
áp một quy trình bón và điểm→cả khoảng còn lỗi. Không chốt toàn G6.5, không gọi
structural role match19 là accuracy. Một fallback3.5 ngoài dự kiến ở intent02
đã được ghi, dừng và khóa đúng setting; không có fallback trong generation.
Cap39 bị review chặn và không chạy, phương án18 generation giữ tổng38 đã chạy.

Trách nhiệm/I-O bổ sung trong cây hiện có:
- `reference_rag.py`: OperationIntent/Answer, bộ dịch từ interpretation hiện
  có, projection/context decoder, clause-local weather guard, xuất source cards.
  Full ledger/v1/default path giữ nguyên; const→enum wire fix chưa gọi lại API.
- `gemini.py`: hai methods opt-in; full local validation và raw capture.
- `development_evaluation.py`: operation-answer-round (durable finite sends),
  operation-intent-decode (projection/reuse), operation-answer-revalidate
  (cache-only), operation-answer-audit (actual pairs/source; không gold).
- `test_checked_work_generation.py`: role/quote/material/request binding,
  fake whole transport, fallback guard và phản chứng điều kiện mưa.
- `reports/development/20261207_operation_answer_round01/`: consent/scope,
  failed startup/deviation, raw intent/generation, decoder/admission/audit,
  source previews/review, tests09, latency/environment/verification/manifest.
  [Cách đọc/tái lập offline](reports/development/20261207_operation_answer_round01/RUN_VI.md).

**Tiếp vẫn G6.5 — kiểm quan hệ của phương án/phát biểu trước diễn đạt.**
Dùng intent có sẵn; tổng6h không tạo kiểu mưa/giờ ráo, A/X mô tả không cấp
phép thao tác. So cùng24 theo họ việc, giữ cải thiện cấy/tiêu, giảm lỗi thật/
mất thông tin và từ chối thừa. Không tăng K/crawl/đổi Weather/E5/BGE để né lỗi
generation. Các mục dưới giữ lịch sử, gồm WIP cũ đã được cập nhật ở đây.

**Đang thực hiện G6.5 — operation intent / checked answer plan v2.**
Người dùng cho phép tiếp tục gọi Gemini, không cần hỏi lại. Vòng mới giới hạn
38 lượt (19 parse câu hỏi +19 sinh lời đáp), cùng24 ca/two clocks/source/Weather,
không retry/fallback/đổi key/bật chat. [Gói và quyền](reports/development/20261207_operation_answer_round01/provider_consent.json).
Đã kiểm offline19 projection,342 fact blocks giữ nguyên,5 controls không sinh;
88 kiểm hẹp qua. Chưa có kết quả provider mới tại thời điểm ghi dòng này.

Source/I-O mới trong cây hiện có:
- `reference_rag.py`: OperationIntent/OperationAnswer, parse vai trò công việc,
  build_operation_answer_packet và render_operation_answer tách operation khỏi
  topic, giữ full ledger/Weather/quote server. Đây là đường preview versioned;
  các hàm v1/default chat không đổi.
- `gemini.py`: generate_operation_intent/answer dùng schema compact và local
  validation, giữ raw draft cả khi bị loại.
- `development_evaluation.py`: operation-answer-round (intent rồi answers),
  durable single attempt, cap38, cohort24, source snapshots và manifest.
- `test_checked_work_generation.py`:19 phép projection theo kỳ vọng tác giả
  development và guard số/soil/mưa/material/nguồn; không là expert gold.
- `reports/development/20261207_operation_answer_round01/`: consent, kỳ vọng
  structural đã ghi trước API, offline projection, các run mới vào thư mục con.

Tiếp: đo intent thực trước generation, in source-bound answers, rà hồi quy
từng họ việc. Chưa đóng G6.5 hoặc thay chat. Mục dưới là kết quả các vòng cũ.

**G6.5 07/12 — đã nhận 17 draft Gemini mới; chưa đạt để đưa lên chat.**
[Kết quả và phương pháp](reports/development/20261207_work_answer_plan_generation02/RESULTS.md),
[xem lời đáp thực kèm trích nguồn](reports/development/20261207_work_answer_plan_generation02/QUICK_PREVIEW.md),
[17 cặp trước/sau đầy đủ](reports/development/20261207_work_answer_plan_generation02/audit01/ACTUAL_ANSWERS.md).
User đã duyệt đúng transport01: gửi17 mới bằng3.1, cộng2 HTTP400 cũ là19,
không retry/fallback/sửa output. Grammar sửa được provider nhận;17/17 draft
bị admission loại,5 controls giữ nguyên. Supersede trạng thái “chờ duyệt /
chưa có draft mới” của vòng trước; không đảo NO-GO serving.

Codex tác giả rà17 cặp cùng model:2 tốt hơn về trọng tâm,10 có được/mất,5 kém
hơn; không phải gold, held-out, accuracy hay cải thiện so chat đang phục vụ.
548 kiểm thử đạt; tests không chứng minh tư vấn đúng. Nguồn hiện title,
statement, trang/section, điều kiện và link đọc thêm. Weather/index/E5/BGE,
SQL, cấu hình chat và container phục vụ giữ nguyên.

Luồng preview đang kiểm: context Weather + RAG ledger + clock → candidates →
task/evidence projection → typed proposal/reasons/fact_ids → admission →
server trích số/nguồn. Đã thấy lỗi projection coi topic retrieval thành việc
người dùng muốn làm: phun phân lá bị tách FERTILIZATION/SPRAY; gần thu bị
thành một việc riêng. Mưa sáu giờ còn bị suy thành rải rác. **G6.5 PARTIAL.**

Bổ sung trách nhiệm trong cây source:
- `pipelines/development_evaluation.py`: `local` đọc đường tương đối Windows
  trên Linux với boundary/hash giữ nguyên; `work-answer-plan-audit` đọc cache
  trước/sau cùng model, xuất raw prose đọc được và source cards, không API.
- `tests/test_checked_work_generation.py`: hồi quy đường dẫn tương đương /
  không thoát workspace cùng các kiểm scope/admission hiện có.
- `reports/development/20261207_work_answer_plan_generation02/`: copy gói
  đã duyệt, consent, cache19, generation01, audit01, author reviews, preview,
  environment/verification, tests03 và manifest. [Cách đọc/I-O](reports/development/20261207_work_answer_plan_generation02/RUN_VI.md).

**Tiếp G6.5 — operation intent và checked answer plan:** tách việc thực sự
được hỏi khỏi vật tư/bối cảnh/ràng buộc, kiểm proposal trước prose trên cùng24
ca đủ tưới/tiêu, phân, phun, gieo/cấy, thu/nóng. Giữ số chênh và nguồn, không
hỏi đất hoặc suy ngưỡng/kiểu mưa; không chạy thêm provider dưới consent đã hết.
Các mục dưới giữ lịch sử của những vòng trước, không phải trạng thái hiện tại.

**G6.5 07/12 — đã thử provider:2 HTTP400, chưa có draft; đang chờ duyệt grammar sửa.**
[Kết quả/chẩn đoán](reports/development/20261207_work_answer_plan_generation01/RESULTS.md),
[gói17 câu chưa gửi và so schema](reports/development/20261207_work_answer_plan_generation01/transport01/TRANSPORT_REVIEW.md),
[trích đoạn nguồn](reports/development/20261207_work_answer_plan_generation01/transport01/SOURCE_PREVIEW.md).
Probe xác nhận provider từ chối schema do too many states. Bản sửa giảm nested
array bounds/annotations trong grammar API, giữ đầy đủ PlannedWorkAnswer và
admission tại máy chủ. **Chưa xác nhận provider nhận schema sửa; chưa có actual
advice mới hoặc chất lượng tốt hơn, chat giữ nguyên.**

547 tests cuối đạt. Same24/clock/source/Weather:19 work giữ cả2 lỗi API,17 chưa
gửi,5 controls nguyên. Không retry/fallback/đổi model/Weather/E5/BGE/index/DB.
Automatic approval review chặn lần gửi schema sửa trước thực thi; chưa tạo
generation02 hoặc consent mới. Không sử dụng quyền gốc19 để gửi grammar khác.

Bổ sung trách nhiệm trong source tree hiện có:

- `reference_rag.py`: planned_work_provider_schema, full local validation giữ
  nguyên; redacted chained-error diagnostic và raw local-rejected draft cache.
- `gemini.py`: optional provider_schema/capture_raw_output, default callers
  không đổi; work-plan dùng smaller grammar rồi validate cùng full model.
- `development_evaluation.py`: work-answer-plan-probe (diagnostic cũ),
  work-answer-transport (offline), work-answer-plan-continue (explicit schema/
  eligible17 consent, cumulative19, preserve old failures, no retries).
- `test_checked_work_generation.py`: error redaction, actual SDK-method fake
  transport, unchanged local bounds, rejection of old consent for new grammar.
- `reports/development/20261207_work_answer_plan_generation01/`: immutable
  original package copy, scoped original consent, generation01/probe01/cache,
  transport01/schema review, rejection receipt, tests03 và source hashes.

[Lệnh/I-O](reports/development/20261207_work_answer_plan_generation01/RUN_VI.md).
Tiếp **G6.5 provider transport → actual answer review**: duyệt cụ thể transport01
rồi tối đa17 câu chưa gửi bằng3.1, giữ2 failure/5 controls trong cohort; in actual
answers kèm quote/page/link, chấm hữu ích/trọng tâm/source/conditions/số/clock/
regressions trên cùng model/input rồi user xem trước activation. Không gọi
software/schema checks là forecast skill hoặc lời khuyên đúng nông học.

**G6.5 07/12 — chọn bằng chứng theo candidate/công việc và trích nguồn, offline.**
[Kết quả](reports/development/20261207_work_answer_plan01/RESULTS.md),
[xem trích đoạn và link](reports/development/20261207_work_answer_plan01/run03/SOURCE_PREVIEW.md),
[lệnh/I-O](reports/development/20261207_work_answer_plan01/RUN_VI.md).
Cùng24 ca:19 work packets mới,5 controls nguyên;118 lượt trích nguồn có URL/
locator,23 quote so số khớp packet gốc,196 options/342 fact blocks giữ nguyên.
542 tests đạt (một warning SQLAlchemy cũ). Đây là identity/role/software checks,
**chưa có lời đáp model mới hoặc kết luận lời tư vấn tốt hơn; chat không đổi.**

Luồng preview mới: Weather + RAG/source ledger + farm clock → candidates →
evidence_use theo từng task/candidate → model trả proposal/reasons/fact_ids →
server xuất khối số riêng và trích source_statement +điều kiện+trang/link.
Projection bỏ primary-list cũ rộng, nhưng ledger đầy đủ không bị xóa. Monitoring
có thể giải thích, không cấp phép application. Không sử dụng whole-sentence
inline tokens của thí nghiệm NO-GO dưới đây trong payload mới.

Trong cây source hiện có:

- `backend/app/services/agronomy/reference_rag.py`: build_work_answer_packet,
  typed PlannedWorkAnswer, role/candidate admission, work_source_cards,
  render_planned_work_answer và durable single-attempt preview synthesis.
- `backend/app/services/llm/gemini.py`: generate_work_answer_plan cho schema
  development mới; luồng chat mặc định không gọi method này.
- `pipelines/development_evaluation.py`: work-answer-plans (không API),
  work-answer-plan-generate (đòi consent đúng sealed package, max19, một model,
  không retry/fallback/repair/serving). Không thay evaluator hiện có.
- `tests/test_checked_work_generation.py`: source/role/clock/citation/format/
  cache regressions và synthetic plumbing probes; không nhãn nông học.
- `reports/development/20261207_work_answer_plan01/`: run03 package cuối,
  SOURCE_PREVIEW/payloads/selection audit/source cards/manifest, XML/tests và
  report; run01/02 giữ lịch sử. Không commit generated reports/cache/raw data.

Tiếp vẫn **G6.5 actual generation + answer review**: chuẩn bị19 payload3.1,
chưa gửi vì consent cũ đã hết24 lượt và chỉ dành run02 trước. Sau xác nhận đúng
package mới mới gửi; so cùng19 initial3.1 đã lưu, giữ5 controls, chấm hữu ích/
trọng tâm/nguồn/điều kiện/số/clock/hồi quy cho mọi họ việc, user xem trước bật.
Weather/E5/BGE/index/DB giữ nguyên; stage AIR/product-label gaps không tự lấp.
Các entry sau là lịch sử, không ghi đè NO-GO của thí nghiệm cũ.

**G6.5 07/12 — đã đo lời đáp Gemini thực; biến thể này NO-GO, chat không đổi.**
[Kết quả](reports/development/20261207_checked_work_generation01/RESULTS.md),
[lời đáp thực trước/sau](reports/development/20261207_checked_work_generation01/audit03/ACTUAL_ANSWERS.md),
[xem nhanh các lỗi](reports/development/20261207_checked_work_generation01/QUICK_PREVIEW.md).
Cùng24 ca:19 mới/5 controls;24 HTTP attempts được user duyệt, gồm sửa lỗi.
2/19 draft qua admission cuối vẫn chưa trả lời đủ hữu ích, không nhận phiên bản.
Giữ raw outputs,21 attempts lượt đầu/sửa +3 targeted repairs, một timeout;
không gửi lại context timeout. Không lấy số pass/citation làm quality accuracy.
453 tests +frontend typecheck đạt; không chạy Weather/E5/BGE/index/DB hoặc bật chat.

Luồng development đã kiểm: frozen Weather + RAG/source profiles/overlay + crop
clock → G6.4 candidates → G6.5 context/checked numeric statements/source roles →
Gemini preview → source/number/publication guards → actual output audit. Luồng
phục vụ giữ nguyên. Whole-sentence inline token experiment chưa đạt: model vẫn
copy số, chèn nguyên câu như scalar, kéo nguồn ngoài công việc và hỏi đất.

Source/trách nhiệm bổ sung trong cây hiện có:

- `backend/app/services/agronomy/reference_rag.py`: checked context assembly,
  token/exact-sentence materialization, source/page binding, opt-in synthesis,
  no-soil/whole-sentence admission, citation renderer và evidence ledger.
- `backend/app/schemas/chat.py::SourceCitation`: score nullable cho nguồn review
  không có retrieval rank; `frontend/src/types/index.ts` giữ đúng nullable type.
  Không tạo score0/1 hoặc đổi giao diện/chức năng.
- `pipelines/development_evaluation.py`: checked-work-contexts/generate/repair/
  audit; immutable preparation, HTTP-budget/cache accounting và actual previews.
- `tests/test_checked_work_generation.py`:28 kiểm publication/nguồn/cache/scope
  và lỗi thật; không expert labels. Các evaluator/tests Weather/RAG khác giữ.
- `reports/development/20261207_checked_work_generation01/`: protocol, run02,
  provider consent/cache, generation02/repair01, audit03, diagnostics, failures,
  XML/source snapshots và manifest. Không commit raw documents/cache/reports.

[Lệnh và I/O](reports/development/20261207_checked_work_generation01/RUN_VI.md).
Tiếp vẫn **G6.5 evidence selection / answer plan**: primary bằng chứng phải theo
role/timing của chính candidate, tách phương án/lý do khỏi khối số; giữ đủ tưới/
tiêu, phân, phun nước/thuốc/phân lá, gieo/cấy, thu/nóng. Không tiếp tục vá nhãn
hoặc bật biến thể chỉ vì đúng số. Đo hữu ích/trọng tâm/source/clock/scope trên
actual answers cùng cohort trước user preview/activation. Source AIR theo tuổi,
product labels và semantic gold còn thiếu đúng như báo cáo, không tự lấp.
Các entry phía dưới là lịch sử các phần đã hoàn tất riêng.


**G6.4 07/12 — đã kiểm khoảng thay thế, chưa thay chat.**
[Kết quả](reports/development/20261207_native_work_candidates01/RESULTS.md),
[ví dụ tuổi–mưa–nguồn](reports/development/20261207_native_work_candidates01/QUICK_PREVIEW.md).
Cùng24 ca/hai clock/nguồn:19 khoảng hỏi giữ lại,177 native alternatives;
18/19 ca công việc dùng forecast superset đã kiểm run/grid/SHA/cutoff/giá trị.
Tính lại tuổi, source clock, thu hoạch và67 packet T/RH;836 so mưa chỉ cùng độ
 dài và đủ tổng, không tự chọn khoảng ít mưa. 5 control source-only giữ nguyên.
425 tests đạt; không chạy Weather/E5/BGE/API hoặc đổi serving. Chưa có lời đáp
mới/quality labels, toàn G6.4 vẫn PARTIAL.

Luồng development hiện tại: source profiles/overlay + frozen forecast → native
candidate windows → tuổi ngày làm và source/event/conditions kiểm lại → Weather
đa biến và comparisons có binding → candidate packet/preview. Đây là library
planning offline; primary E5/Qdrant/BM25/RRF/BGE và chat hiện hành không đổi.

Cây/trách nhiệm bổ sung trong repo hiện có:

- `backend/app/services/agronomy/work_dossier.py::plan_native_work_candidates`:
  kiểm forecast superset, lập hữu hạn cửa sổ gốc/native, tuổi/nguồn/harvest,
  hypothetical sowing follow-up và số mưa; không cấp phép công việc.
- `pipelines/development_evaluation.py native-work-candidates`: replay24 frozen
  cases, kiểm SHA/seals, output candidates/summary/PREVIEW/source manifest.
- `tests/test_native_work_candidates.py`:24 kiểm phần mềm planning/binding/
  số học/mutation/QC/material; không phải24 nhãn nông học hoặc câu hỏi mới.
- `reports/development/20261207_native_work_candidates01/`: protocol/I-O,
  run01, XML, audit, failures, source archive, kết quả và preview.

[Lệnh/input/output](reports/development/20261207_native_work_candidates01/RUN_VI.md).
Tiếp **G6.5 context assembly/validator/answer generation**: nối packets, nguồn
và candidates có kiểm; actual paired answers cùng24 ca, review ích lợi/trọng tâm/
source/clock/hồi quy và user xem trước activation. Không coi196 khoảng là196
lời đáp hoặc đo forecast skill. Các entry phía dưới giữ như lịch sử.


**G6.4 07/12 — đã bổ sung nguồn chọn thời tiết cho4/6 ca phun, chưa bật chat.**
[Kết quả và phương pháp](reports/development/20261207_work_evidence_completion01/RESULTS.md),
[preview phần nguồn thêm vào từng câu](reports/development/20261207_work_evidence_completion01/run01/PREVIEW.md).
Library7 exact-span components từ4 tài liệu gốc:2 hướng dẫn thời tiết,2 label
dependencies và3 aftercare. Cùng24 câu/clock/Weather:4 context có thêm8 G entries,
20 nguyên văn,5 source controls giữ nguyên. Không chèn thuốc vào câu phun nước,
không lấy chăm sóc sau tưới phân làm sau phun lá; sáu ca vẫn thiếu nhãn sản phẩm
cụ thể. 401 kiểm thử cuối đạt. Chưa có actual new answers hoặc semantic win rate.

Luồng nhánh development: nhu cầu thiếu bằng chứng của G6.4 → rà kho/section →
discovery/relevance/source validation → reviewed span/scope compiler → finite
retrieval theo task/material/crop/method → context overlay + citation IDs. Đây
là overlay nghiên cứu, không thay primary E5/Qdrant/BM25/RRF/BGE hoặc giả thành
canonical facts. Corpus/views/indexes và chat phục vụ giữ nguyên.

Source/trách nhiệm mới trong cây repo hiện có:

- `backend/app/services/agronomy/work_dossier.py::compile_work_components`:
  kiểm source text/scope/quote/offset; không tự tạo ngưỡng hoặc label.
- `work_dossier.py::supplement_work_context`: giữ C/W/K/D/source/clock cũ, chỉ
  thêm evidence đúng task/vật tư và cập nhật task_evidence cho bước generation.
- `pipelines/development_evaluation.py work-evidence-completion`: replay/manifest,
  coverage24 ca, output components/enriched_contexts/PREVIEW và source seal.
- `tests/test_work_evidence_completion.py`:24 ca kiểm binding, material routing,
  aftercare/scope và compatibility của evidence IDs với validator.
- `reports/development/20261207_work_evidence_completion01/`: protocol, source
  reviews, discovery/screening/download receipts, page renders, output và tests.

[Input/output/lệnh chạy](reports/development/20261207_work_evidence_completion01/RUN_VI.md).
Raw hai HTML mới chỉ ở report; PDF reuse, không commit/index/publish. Aftercare3
chưa được chèn vào24 ca vì không khớp nhu cầu; không tăng coverage bằng lệch việc.
Tiếp finite candidate checks rồi G6.5 nối packets/overlay/validator/renderer và
actual paired answers để user xem trước activation. Các entry cũ dưới là lịch sử.

**G6.4 07/12 — đã nối nguồn công việc với Weather; chưa đưa vào chat mới.**
[Kết quả](reports/development/20261207_weather_work_links01/RESULTS.md),
[xem nhanh phần đã nối được](reports/development/20261207_weather_work_links01/QUICK_PREVIEW.md).
Cùng 24 context cũ, giữ 104/104 đoạn nguồn/điều kiện/citation claims và 5 control
source-only; tái kiểm 23 phép so nhiệt/RH, bổ sung mưa/gió/bức xạ native. Phân biệt
lịch sau gieo/sau bón, tiêu nước/cứu ngập, IPM/phun, gieo/cấy và tuổi/thao tác thu.
377 kiểm thử cuối đạt; không gọi provider, DB, Weather/E5/BGE hoặc đổi phục vụ.

Luồng development hiện tại: Weather + source profiles/RAG context đã khóa + tuổi
tại ngày làm → packet đối chiếu có kiểm → operation/role/conditions theo nguồn →
liên kết Weather liên quan → preview quan hệ. Chưa chọn lịch dời hoặc đưa packet
mới cho generator/validator. Luồng chat phục vụ vẫn như trước; bộ nối offline
không thay Hybrid RAG hoặc tự phê duyệt điều kiện/nguồn.

Trách nhiệm bổ sung trong cây source hiện tại:

- `backend/app/services/agronomy/work_dossier.py::link_weather_work`: operation,
  vai trò/clock/điều kiện nguồn, saved claim identity và các liên kết Weather;
  giữ cả đoạn chưa ánh xạ/không làm ý chính, không cấp phép thao tác.
- `backend/app/services/agronomy/weather_reference.py`: thêm native rain/net
  shortwave/wind facts và exact-window summary; không chia đều mưa theo giờ,
  không lấy min/max mẫu làm cực trị ngày hay năng lượng làm liều tưới.
- `pipelines/development_evaluation.py work-weather-links`: frozen replay 24 ca,
  output `links.jsonl`, summary/PREVIEW và code/manifest trong output mới.
- `tests/test_weather_work_links.py`: 32 test hợp đồng native và hồi quy exposed
  trên đủ các họ việc; không phải gold nông học hoặc phép đo forecast skill.
- `reports/development/20261207_weather_work_links01/`: protocol/source reviews,
  ba run bất biến (run03 cuối), audit verification, XML, preview và phương pháp.

Input/output/lệnh chạy ở [RUN_VI](reports/development/20261207_weather_work_links01/RUN_VI.md).
Toàn G6.4 còn PARTIAL: sáu ca phun thiếu application guidance đúng vật tư trong
nguồn đã lấy, aftercare có cấu trúc còn 0, chưa đo dời lịch. Tiếp điền đúng nhu cầu
bằng chứng/candidate, G6.5 tích hợp packet/citation/validator và paired actual
answers để user xem trước activation. Không tuyên bố chất lượng advice tốt hơn
từ số liên kết hoặc test counts. Entry G6.3 dưới giữ như lịch sử phần đã hoàn tất.

**G6.2/G6.3 07/12 — đã tính và kiểm độ lệch Weather–nguồn, chưa bật chat.**
[Kết quả](reports/development/20261207_weather_reference_comparison01/RESULTS.md),
[xem nhanh số thực từ snapshot](reports/development/20261207_weather_reference_comparison01/QUICK_PREVIEW.md).
Giữ nguyên 24 câu/clock/Weather và 668 source profiles; 8 câu có 23 packet nhiệt/RH
(11 cặp profile–observation khác nhau), 5 câu source-only không thêm Weather,
11 câu công việc còn thiếu tham chiếu AIR số phù hợp. Cả 23 chỉ là đối chiếu mô
tả với nguồn chung/thiếu measurement basis, không thành ngưỡng stress hay advice.
191 kiểm thử đạt; kiểm Decimal/tuổi độc lập khớp 23/23. Không đổi Weather model,
chỉ mục, prompt, validator hoặc serving; không gọi provider/retrieval/DB.

Luồng development mới: profile có nghĩa số đã kiểm → candidate cùng crop/metric
→ Weather native gốc/QC/run binding → tuổi tại từng mốc → kiểm scope/unit/kỳ/độ
cao đo → phép tính và packet → tái tính xác minh → preview. Ví dụ qua nửa đêm
tính đúng tuổi tại 01:00, không dùng tuổi đầu khoảng 22:00 cho mọi mốc. Không
đòi số đo đất, không biến RH thành ẩm đất hoặc số mốc 6h thành số giờ stress.
Đây là source-candidate filter offline, không thay Hybrid RAG/E5/Qdrant/RRF/BGE.

Source bổ sung trong cây hiện có:

- `backend/app/services/agronomy/weather_reference.py`: adapter point gốc, chọn
  reference numeric có review, compatibility, Decimal conversion/subtraction,
  recompute verification và renderer preview; không cấp phép công việc hoặc đổi lịch.
- `pipelines/development_evaluation.py weather-reference-audit`: đọc snapshot
  và raw HTTP gzip đã seal, output summary/comparisons.jsonl/PREVIEW, archive source.
- `tests/test_weather_reference.py`: 39 ca số học/adapter/scope tổng hợp, không
  phải expert gold; các test source/RAG/evaluator cũ vẫn giữ.
- `reports/development/20261207_weather_reference_comparison01/`: protocol,
  hai run bất biến, kiểm số riêng, preview, phương pháp, kết quả và gate.

Lệnh/tất cả input-output trong [RUN_VI](reports/development/20261207_weather_reference_comparison01/RUN_VI.md).
G6.2 coverage và gate dữ liệu G6.3 vẫn PARTIAL; tiếp G6.4 nối hậu quả/hướng dẫn
đúng công việc cùng mưa/gió/bức xạ và aftercare, giữ mọi họ việc. G6.5 cần cấp
packet cho generation/validator với citation đúng rồi in actual answers để user
xem trước activation; phép tính đúng chưa chứng minh lời tư vấn tốt hơn.

**G6.1/G6.2 07/12 — đã chuẩn hóa thêm số nguồn và nối tuổi tại ngày hỏi.**
[Kết quả](reports/development/20261207_growth_source_binding01/RESULTS.md),
[preview dữ kiện/case](reports/development/20261207_growth_source_binding01/SOURCE_PREVIEW.md).
Thêm năm component nhiệt từ ba profile, có quote/span/unit và đối chiếu raw asset;
giữ riêng nhiệt ngày/đêm và tham chiếu chung. Bộ nối nhận tuổi đã tính theo ngày
hỏi, tách DAS/DAT và nguồn stage/chung, không tự suy giai đoạn. Trên đúng 24
context, một case cải cúc 31 DAS khớp khoảng nguồn 30–40 DAS (hai profile cùng
một evidence). Cả 668 profile và 24 context giữ nguyên so vòng trước; dữ kiện mới
lưu riêng, không tự đưa toàn kho vào prompt hoặc xem đây là retrieval benchmark.
152 kiểm thử cuối đạt; không gọi API/DB hoặc đổi Weather/index/chat.

Luồng development bổ sung: source views → profile → reviewed numeric components
và source-age bindings → kiểm scope/coverage. **Chưa có phép so forecast hoặc lời
đáp mới.** G6.1/G6.2 vẫn PARTIAL về coverage/nguồn tương thích; tiếp G6.2 nối
stage–tuổi–điều kiện khi nguồn có căn cứ, rồi G6.3 tạo packet tính độ lệch. Giữ
phạm vi mọi họ việc và không yêu cầu đo đất; cần preview actual answer trước bật.

Trách nhiệm trong cây source hiện có được mở rộng:

- `backend/app/services/agronomy/growth_reference.py`: thêm
  `reviewed_value_components` kiểm số theo character span và
  `bind_reference_profile` kiểm phạm vi tuổi/giai đoạn/hệ trồng; không promote
  thí nghiệm, nguồn chung hoặc system label thành điều kiện vận hành đã xác nhận.
- `pipelines/development_evaluation.py growth-reference-audit`: thêm protocol
  `component_review`/`bind_contexts`, output `reviewed_components.jsonl` và
  `age_bindings.jsonl`, giữ nguyên những evaluator khác.
- `tests/test_growth_reference.py`: thêm ca OCR/range/không cắt dấu số, tuổi
  tương lai/biên/mốc và giữ dependency thu hoạch cho phun.
- `reports/development/20261207_growth_source_binding01/`: protocol, source
  verification, ảnh kiểm nguồn, annotation, hai run, paired comparison và tests.

Lệnh tái lập và input/output trong [RUN_VI](reports/development/20261207_growth_source_binding01/RUN_VI.md).
Không cần chạy cell Kaggle hay gửi provider để tái lập vòng này. Các số của vòng
G6.1 dưới là lịch sử tương thích, không cộng lượt kiểm hoặc gọi normalization là
chất lượng tư vấn tốt hơn.

**G6.1 — đã triển khai kiểm nguồn/hồ sơ tham chiếu; coverage theo tuổi còn thiếu.**
[Kết quả và phương pháp](reports/development/20261206_growth_reference_profiles01/RESULTS.md):
668 hồ sơ bảo toàn nguồn từ 2.016 view rows; 104 hàng nhiệt/RH được phân loại riêng
giữa hướng dẫn, thí nghiệm và quan sát. Ba ứng viên số hiện là tham chiếu chung
cho cây, chưa có khoảng tuổi nguồn đi kèm; không gán chúng thành chuẩn 0–15 ngày.
Trên cùng 24 context development, giữ nguyên nguồn/Weather/tuổi; sửa năm vai trò
bằng chứng thu hoạch ở hai ca. Chưa sinh lời đáp v4 hoặc tính chênh lệch Weather.
394 kiểm thử đạt, không gọi provider/DB hoặc thay serving. Các trạng thái
“chưa triển khai” bên dưới chỉ còn đúng với comparator/generation, không với compiler.

Luồng bổ sung hiện tại: view có nguồn → `growth_reference.py` biên dịch hồ sơ
đại lượng/số/phạm vi → audit coverage; vai trò công việc được `reference_rag.py`
dùng chung. Nhánh Weather và Hybrid E5/Qdrant/BM25/RRF/BGE giữ nguyên. Phạm vi
vẫn tưới/tiêu, phân, phun/IPM, gieo/cấy, thu và che nóng; nhãn có mặt không chứng
minh đủ căn cứ tư vấn cho mọi việc. Không yêu cầu nông dân đo đất.

Source và đường dẫn bổ sung:

- `backend/app/services/agronomy/growth_reference.py`: hồ sơ nguồn không mất dữ
  liệu, phân biệt đại lượng/ý nghĩa số, annotation review ràng buộc quote/hash và
  vai trò dữ kiện tuổi thu hoạch. Không tự suy stage hoặc cấp phép thao tác.
- `pipelines/development_evaluation.py growth-reference-audit`: compiler audit,
  coverage từng cây, replay vai trò trên 24 context cố định và manifest.
- `tests/test_growth_reference.py`: kiểm phạm vi đại lượng, numeric layout,
  nguồn bất biến và không nâng điều kiện thí nghiệm thành optimum.
- `reports/development/20261206_growth_reference_profiles01/`: protocol,
  source reviews, hai run bất biến, paired contexts, coverage và kết quả kiểm thử.

Chạy giai đoạn này bằng lệnh trong [RUN_VI](reports/development/20261206_growth_reference_profiles01/RUN_VI.md),
luôn chọn output mới. Tiếp theo chuẩn hóa số còn ở text/day–night, nối với
tuổi tại ngày hỏi (G6.2), rồi mới làm phép so có căn cứ (G6.3). NO-GO serving giữ.

**G6 / yêu cầu đầu ra: hiện mức nguồn, dự báo và độ lệch nhiệt/RH trong lời đáp.**
[Đặc tả và gate mục3.1](docs/development/AGRO_WEATHER_DECISION_PLAN.md): chênh lệch
do server tính/kiểm, đi kèm ngày/giờ, tuổi cây và nguồn; nhiệt dùng°C, RH dùng điểm
phần trăm. Dùng đúng mốc/cận của nguồn, không tự biến thành lượng tưới hoặc ngưỡng
gây hại. Cần evidence cho kết quả tính trước khi qua validator; đây là kế hoạch,
chưa triển khai/đo mới. Giữ phạm vi không yêu cầu người dùng đo đất.

**G6 / phạm vi mới nhất: không yêu cầu nông dân nhập hoặc đo điều kiện đất.**
[Kế hoạch đã sửa trực tiếp](docs/development/AGRO_WEATHER_DECISION_PLAN.md): dùng
cây, tuổi/ngày gieo/cấy, ngày muốn làm, địa điểm, Weather và tài liệu. Không chặn
tư vấn do thiếu số đo đất; bỏ nhánh cảm biến/cân bằng nước đất khỏi dependency
hiện tại. Vẫn so nhiệt/RH/chuỗi mưa và hướng dẫn chăm sóc theo nguồn, không tự
khẳng định trạng thái đất từ dự báo. Đây là thay đổi thiết kế, chưa sửa API/UI
hoặc đo chất lượng mới. Các mục cũ yêu cầu điều kiện đất dưới đây đã được thay thế.

**G6 / kế hoạch đối chiếu Weather đã bổ sung chuỗi mưa nhiều ngày cho gieo/cấy.**
[Mục4.1 và các gate](docs/development/AGRO_WEATHER_DECISION_PLAN.md): xét ngày làm,
các ngày sau gieo, RH, trạng thái đất/thoát nước và điều kiện nguồn; khi dời gieo
tính lại mốc tuổi và cửa sổ sau làm. Không suy đất quá ẩm chỉ từ mưa hoặc coi tạnh
là đất đã ráo. Đây là bổ sung thiết kế, chưa triển khai/đo mới, serving giữ nguyên.

**G6 — đã chốt kế hoạch chi tiết đối chiếu điều kiện sinh trưởng với dự báo.**
[Mối quan hệ dữ liệu,5bước và gate đánh giá](docs/development/AGRO_WEATHER_DECISION_PLAN.md).
Nguồn tuổi/giai đoạn→điều kiện nhiệt/RH/ẩm đất/nước→so Weather đúng đại lượng→hướng
dẫn công việc→lời đáp có lý do và nguồn. Có thể liên kết nhiều tài liệu; giữ mốc
tham chiếu/optimum/thí nghiệm/giới hạn gây hại riêng.36vs24là ví dụ giả định, không
phải ngưỡng cây thật. Bắt đầuG6.1kiểm nguồn hiện có; chưa triển khai comparator mới
hoặc gọi provider. Trách nhiệm source/evaluator giữ như bên dưới; kế hoạch nêu rõ
lỗi,metric/gate và hiện vật từng subtask. Trạng thái NO-GO phục vụ giữ nguyên.

**G6 — mạch suy luận nhiệt độ theo giai đoạn chưa hoàn tất.**
[Trạng thái đã kiểm và yêu cầu dữ liệu](docs/development/DEVELOPMENT_EVIDENCE_LOG.md).
Đã có tính tuổi theo ngày làm, phân giải giai đoạn và Weather; bộ so điều kiện
nhiệt theo nguồn chưa hoàn thiện (`agronomic_weather_threshold_comparison=False`).
Ca nóng ngò13DAS đã lưu còn thiếu giai đoạn và ngưỡng số phù hợp, dù có dự báo2t.
Tiếp tục nối tuổi/giai đoạn, điều kiện nhiệt và hướng dẫn công việc từ nhiều nguồn
tương thích; so đúng đại lượng/thời gian rồi giải thích phương án, tính lại tuổi
khi đổi ngày. Không gọi đây là khả năng đã nghiệm thu hoặc bật serving. Audit này
chỉ đọc capability/context, không phải kết quả thí nghiệm mới; nguồn/code không đổi.

**G6 mới nhất — đã đo contract v3, NO-GO generation/serving.**
[Kết quả và nguyên nhân](reports/development/20261206_work_answer_results01/RESULTS.md),
[24 cặp lời đáp có nguồn](reports/development/20261206_work_answer_results01/PREVIEW.md).
Sau ủy quyền rõ phạm vi, chạy 35 payload Gemini (18 đầu/17 repair), dưới cap38;
không retry/đổi key/billing. 24/24 input/Weather/giai đoạn/evidence/nguồn giữ nguyên.
Codex tác giả rà core14: 0 tốt hơn rõ,6 được/mất,4 kém hơn,4 không đổi đáng kể.
Năm ca tưới qua đêm:2 tốt hơn,1 được/mất,2 không đổi;5 control nguồn chỉ bỏ scope
note bằng cache. Không gọi đó là accuracy.96 request HTTP200 gồm48 offline và48
đo candidate, không phải96câu;2 candidate reject/fallback. Chat phục vụ giữ nguyên.

Output `reports/development/20261206_work_answer_results01/`: METHODS/RUN_VI chỉ
phương pháp/tái lập; core/secondary offline và after giữ raw API/context/manifest;
author_reviews/paired_reviews lưu nhận xét, PREVIEW in cả hồi quy; provider_records
giữ35prompt/draft; audit và manifest ràng buộc dữ liệu. Source code/trách nhiệm vẫn
như entry chuẩn bị dưới; vòng này chỉ đo, không sửa logic hoặc mô hình.
Tiếp G6: sửa vai trò dữ kiện tuổi/mốc, kiểm false-positive điều kiện/guarantee từ
draft đã lưu và rà vì sao hai ca phun có K=0; chưa cần gọi model. Sau đó mới đo
ứng viên tiếp và user preview, rồi xét gate hội thoại/liveHTTP/latency/activation.
Các mục “chờ duyệt gửi” dưới là lịch sử, đã giải quyết; run cũ giữ bất biến.

**G6 mới nhất — augmentation theo từng việc đã chuẩn bị; generation mới chờ duyệt gửi Gemini.**

[Kết quả thực đo](reports/development/20261206_work_answer_contract01/RESULTS.md),
[5 câu chỉ hỏi nguồn đã sửa bằng cache](reports/development/20261206_work_answer_contract01/SOURCE_ONLY_PREVIEW.md),
[gói gửi cụ thể cần duyệt](reports/development/20261206_work_answer_contract01/APPROVAL_REQUEST.md).
511 kiểm thử đạt. 24/24 context giữ evidence IDs và mọi trường nguồn/điều kiện cũ;
5/5 câu nguồn bỏ đúng ghi chú mưa/úng do server. Chưa có điểm chất lượng cho 18 câu
cần sinh theo contract mới: automatic review đã từ chối xuất dữ liệu tới Gemini.
Đã chuẩn bị toàn văn request, chưa gửi; không bật chat, không đổi Weather/index/model.

Source/trách nhiệm và đường dẫn hiện hành:

- `backend/app/services/agronomy/reference_rag.py`: giữ metadata đơn vị/đại lượng;
  `_work_evidence_use` và `_with_work_answer_contract` tách bằng chứng theo từng
  công việc, ràng buộc thu hoạch, aftercare và mô tả; giữ LIGHT cho tưới/che.
  Câu chỉ hỏi nguồn không tự thêm scope note Weather; cache ràng buộc đúng policy.
- `backend/app/services/agronomy/work_dossier.py`: nhận đúng thoát nước không có
  từ mưa, phân biệt thực thể rau muống với công việc mương/rãnh trong bối cảnh.
- `pipelines/development_evaluation.py primary-rag-api`: kiểm thêm hash của
  work_dossier để phát hiện source đổi giữa lượt. Các evaluator cũ vẫn giữ nguyên.
- `tests/test_reference_rag.py`: đơn vị chưa rõ cơ sở không bị mất metadata,
  nguồn theo từng việc/aftercare, HARVEST không là chỉ dẫn SPRAY, WATER/LIGHT không
  đánh rơi lựa chọn, policy đổi không được dùng cache cũ.
- `reports/development/20261206_work_answer_contract01/`: baseline core14,
  hai run budget0, `context_v3/`, `augmentation_final.csv`, 18 request templates
  cuối tại `provider_review_v3/`, source theo bước và manifest. Hai clock giữ riêng.

Lệnh tái lập trong RUN_VI. Chưa chạy lệnh provider dương khi chưa giải quyết
`approval_block.json`; gói xin duyệt là provider_review_v3, không dùng v1/v2.
Sau chấp thuận đúng gói: đo 14 ca công việc + 10 ca giờ/nguồn, chấm từng cặp cả
hồi quy, in lời đáp trước khi xét activation. Không chạy lại Kaggle/Weather/E5/BGE,
không mở câu mới hoặc rút phạm vi còn bón phân. Các đoạn bên dưới là lịch sử.


**G6 mới nhất — đã sửa và đo giờ qua nửa đêm, tên cây và kiểm mốc thời gian; chưa bật chat.**

[Kết quả và giới hạn](reports/development/20261206_time_crop_routing_fix01/RESULTS.md),
[30 cặp lời đáp để xem](reports/development/20261206_time_crop_routing_fix01/PREVIEW.md),
[lệnh tái lập](reports/development/20261206_time_crop_routing_fix01/RUN_VI.md).
Cùng 100 input gốc: 5/5 khoảng 22h–2h đúng (trước 0/5), 20/20 câu Weather route đúng
(trước 16/20). API kiểm 25 ca và 5 đối chứng nguồn; 70 request, 30 câu độc nhất.
Sau revalidation, cả 5 ca đêm có draft được nhận; không đồng nghĩa tư vấn đúng nông học.
468 kiểm thử cuối đạt. Lượt sửa bối cảnh dùng 10 payload mới; revalidation dùng 0. Không train, re-embed,
đổi model/index/nguồn hoặc sửa điểm 100 câu lịch sử. `.env`/serving không đổi.

Các file thay đổi và trách nhiệm:

- `backend/app/services/chat/service.py`: đọc hai clock có “giờ”, ngày tương đối
  theo từng đầu, giữ ưu tiên thời gian viết trong câu hơn dashboard.
- `backend/app/services/weather/explanation.py`: phân biệt thực thể rau muống
  và công việc mương/rãnh; giữ truy vấn chăm sóc ở tuyến RAG.
- `backend/app/services/agronomy/reference_rag.py`: validator v8 nhận riêng
  clock/ngày trùng biên server; không cho giờ biến thành liều, ngưỡng hoặc thời lượng.
- `pipelines/development_evaluation.py context-routing-audit`: static replay
  100 input và nhãn mục tiêu trước/sau, không provider; API evaluator cũ đo tích hợp.
- `tests/test_chat_time_windows.py`, `tests/test_reference_rag.py`: clock rời,
  dashboard xung đột, đủ năm cây và các trường hợp sai số/ngưỡng/rain distribution.
- `reports/development/20261206_time_crop_routing_fix01/`: protocol, hai context
  run, hai API run, CSV, preview, 157 draft đã lưu để revalidate, source và manifest.

Còn yếu ở câu trả lời: phần trăm độ ẩm chưa rõ cách hiểu; có main không nhắc lại
khung giờ hoặc đổi sang sáng/chiều mà chưa giải thích. Câu hỏi nguồn còn ghi chú
forecast/úng lệch trọng tâm. Bước tiếp G6: chọn và tổng hợp bằng chứng đúng công việc/
thời gian; so tưới, phân, phun, gieo/cấy và thu hoạch, giữ thông tin có ích trước.
Không lấy validator pass, lời ngắn hoặc số test làm điểm chất lượng nông học.
Các cập nhật bên dưới là lịch sử, không thay trạng thái mới nhất này.


**G6 — đã hoàn tất đo lại các bộ gốc; chưa bật chat mới.**

[Kết quả sáu bộ, số đo và lỗi](reports/development/20261206_release_measurement01/RESULTS.md),
[100 cặp lời đáp API](reports/development/20261206_release_measurement01/answers_report02/QUICK_PREVIEW.md),
[phương pháp và lệnh](reports/development/20261206_release_measurement01/RUN_VI.md).
Đã chạy 300 câu kỹ thuật, 60 câu chất lượng retrieval, 50 câu kho tri thức,
50 ca TCN × ba nhánh và 100 câu API trước/sau. Weather và 150 ca Decision mô phỏng
không đổi, tái dùng số đo tương thích. Pool retrieval giữ 544 nhãn AI cũ và thêm
34 cặp chấm rõ nguồn; mọi baseline tính lại trên cùng 578 cặp, không expert gold.
Recall@6 canonical → primary: 0,4435 → 0,6270; nDCG: 0,5688 → 0,6723, nhưng Hit giảm.
BGE trên cùng sáu ứng viên nâng nDCG 0,6544 → 0,6723, không đổi Recall@6.

Bộ 100: 55 generation được nhận, 29 bị từ chối, 16 không gọi; 100 phản hồi có văn
bản không có nghĩa 100 câu đúng. 19 ca checkpoint được tiếp đúng phần chưa gửi,
không retry 81 kết quả đã kết thúc. Tổng 147 provider payload mới; mọi attempt được
lưu. Hai lỗi thật: khoảng 22h–2h bị thành 00–24h, “rau muống” bị hiểu là mương.
Một citation lỗi ở baseline được giữ nguyên trong preview, không gán nguồn giả.
`.env`, DB bền vững và backend serving không đổi; NO-GO activation.

Trách nhiệm source và đầu ra của lượt này:

- `pipelines/development_evaluation.py release-retrieval`: 300 truy xuất thực,
  giữ split/binding/resume, unknown không thành nhãn 0; `primary-rag-api` đo 100 câu.
- `pipelines/knowledge/view_retrieval.py score-primary-release`: chấm 60 câu bằng
  cùng pool nhãn có provenance, so canonical/RRF/BGE và A–F lịch sử tính lại.
- `pipelines/knowledge/agronomy_evaluation.py primary-reference-benchmark`: 50
  fixture gốc, retrieval/SQL assembly, không Gemini; đã xử lý scope exception trong wrapper.
- `pipelines/knowledge/answer_confirmation.py release-api-report`: tổng hợp đủ
  100 câu; chỉ tiếp NO_PROVIDER_BUDGET, giữ rejected/citation lỗi, điểm ngữ nghĩa để null.
- `tests/test_development_evaluation.py`, `tests/test_answer_confirmation.py`:
  kiểm split/unknown, giữ citation lỗi và không cho thay failed job bằng retry đẹp hơn.
- `reports/development/20261206_release_measurement01/`: `retrieval300/`,
  `quality60/`, `knowledge50/`, `decision_tcn50_final/`, `answers100/`,
  `answers_remaining19/`, `answers_report02/`, nguồn thực thi, CSV, hình màu và manifest.

Lệnh tổng hợp không gọi model tại RUN_VI; dùng thư mục đầu ra mới. Không gửi lại
API đã xong. Bước kế tiếp **G6 — parser thời gian và định tuyến cây/công việc**,
đo đúng các ca đã lộ, sau đó kiểm source–work entailment và dùng gió/nhiệt đúng.
Giữ tưới/tiêu, phân, phun, gieo/cấy và thu hoạch trong phạm vi, in lời đáp trước bật.

**G6 hiện tại — đo toàn tuyến API và chất lượng lời đáp, chưa bật chat.**

[Kết quả từng thành phần và toàn hệ thống](reports/development/20261206_rag_system_api01/RESULTS.md),
[14 cặp lời đáp API để xem](reports/development/20261206_rag_system_api01/report01/QUICK_PREVIEW.md).
Đã chạy 56 request / 28 payload trước/sau qua production `/api/chat` router (ASGI),
SQL Decision và trace/persistence trong transaction rollback. Sau chuẩn hóa còn
14 câu/profile/window độc nhất; không gọi đây là 28 câu độc lập hoặc test network/GUI/auth.
Candidate gọi primary 28 lượt; 25 có Qdrant/BGE, ba no-scope; 27 draft Gemini,
một hỏi vật liệu. Chỉ hai payload Gemini mới cho ca thoát nước, còn lại dùng cache.
API05 và trace06 dùng 0 new calls. Codex tác giả rà 14 cặp: năm cải thiện có giới
hạn, bảy tradeoff, hai hồi quy. Phun lá/nước thiếu nguồn, gần thu hoạch chuyển scope,
nóng/phun chưa dùng đủ nhiệt/gió: **NO-GO serving**, validator pass không phải tư vấn đúng.

Luồng candidate: farm/work/time → scope → BM25 top10 + E5/Qdrant top10 → RRF6 →
BGE → Weather native TCN → SQL Decision → Gemini/source-bound cache → citation và
AdviceTrace. Cờ primary vẫn default false; `.env` và backend phục vụ không đổi.
Index 2.016 view prefix256 khác index 2.982 chunk256/32; không chuyển benchmark
chunk cũ sang chất lượng projection mới. Bảng 644 dòng có path/hash/mẫu số, không chạy lại grid.

Trách nhiệm file và cây đường dẫn giai đoạn này:

```text
backend/app/services/agronomy/reference_rag.py  # strict citation-only cache reuse, validation
backend/app/services/agronomy/farmer_answer.py # native TCN projection shared by API/preview
backend/app/services/weather/explanation.py   # route farm drainage away from pure weather
backend/app/services/chat/service.py          # native projection, persisted Hybrid trace
pipelines/development_evaluation.py           # primary-rag-api and primary-rag-api-report
tests/test_reference_rag.py                  # cache/fact binding and drainage routing
tests/test_canonical_chat.py                 # API flag-on/off, native facts, persisted trace
reports/development/20261206_rag_system_api01/
  protocol_api.json, review_protocol.json     # frozen 28 payloads, author review of 14 cases
  api05/, api06_trace/                        # complete replay and logging verification
  report01/                                  # preview, rubric, case review, API trace, manifest
  component_metrics.csv, component_inputs.json #644 saved measurements with provenance
  scorecard/, scorecard_compare/              #100 RAG/450 Decision;17 source-check failures
```

Dùng Docker/model cache/DB như phần integration bên dưới, thay phần sau `python -m`:
`pipelines.development_evaluation primary-rag-api --protocol reports/development/20261206_rag_system_api01/protocol_api.json --output <new-directory> --max-new-calls 0`.
Tổng hợp: `pipelines.development_evaluation primary-rag-api-report --run <api-run> --reviews reports/development/20261206_rag_system_api01/review_protocol.json --output <new-report>`.
Không ghi đè sealed run. Counter observer lồng repair có đính chính riêng: hai
payload thật, giữ nguyên API04. Chỉ reuse khi citation numbering khác; source,
time, tuổi, Weather hoặc policy đổi thì không reuse.

**Tiếp G6:** sửa nguồn hỗ trợ từng mệnh đề theo công việc và dùng Weather có ích
trong main, so cùng 14 case/28 payload; rồi user preview, hội thoại và network trước
activation. Weather giữ mô hình và số đo lịch sử; không bỏ nhánh hoặc chỉ test phân.

**G6 mốc trước — dẫn nguồn có link và sửa ba lỗi công việc, chưa bật chat.**

[Bản trả lời thực tế để xem](reports/development/20261206_primary_rag_citations01/QUICK_PREVIEW.md),
[phương pháp và kết quả](reports/development/20261206_primary_rag_citations01/RESULTS.md).
Cùng 28 output / 14 câu development: 27 draft qua integrity/dependency và một
clarification; nguồn, điều kiện và Weather giữ 28/28. Codex tác giả so preview08:
4 tốt hơn, 23 main giữ nội dung, một được/mất; không phải accuracy chuyên gia.
975 tests đạt, một skip. Cả vòng dùng 8 provider payload mới, lượt cuối chỉ đọc cache.
25 output có trace BGE/Qdrant thực (được dùng lại), 3 không có đoạn đúng scope nên
không rerank danh sách rỗng. Serving và `.env` chưa đổi.

Đã sửa nguyên nhân: record giữ thông rãnh bị gate từ khóa mưa loại; phục hồi routine
DRAINAGE và loại cover ngoài việc. Chỉ một ca trong 28 đổi eligible set; nguồn và
threshold gốc giữ. Bón không hoãn nguyên ngày từ tổng 6h; coverage thiếu do server
luôn in; thu hoạch bỏ lời hứa không úng. Còn source entailment phun/heat/rainfast
và khoảng trống phun lá/nước, chưa GO toàn G6.

Trách nhiệm cập nhật: `reference_rag.py` có `reference_preview` in `[n](URL)`, nguồn
Weather riêng, guard theo paragraph/support role và server-owned coverage note.
`canonical_reference.py` lọc topic đúng công việc; `development_evaluation.py` có
`reuse_generation_from` đọc final/first draft hash-bound, kiểm lại rồi repair đúng
lỗi, `refresh_retrieval_cases` khai báo ca cần retrieval mới, không lặp cả grid.
`tests/test_reference_rag.py` thêm regression scope/link/guarantee.
Artifacts mới ở `reports/development/20261206_primary_rag_citations01/`: protocol,
`scope_delta_final.json`, `payload_review.json`, `final04/`, `QUICK_PREVIEW.md`,
`RESULTS.md`, `review.jsonl`, `metrics.json`, `citations.csv`, `retrieval_trace.csv`,
`provider_outputs.jsonl`, `scorecard/`, `scorecard_compare/`, `tests_release.xml`.
Giữ các run lỗi và sealed run trước đó. Chạy protocol05 bằng `primary-rag-preview`
với output mới, `--cached-only --max-new-calls 0`; full Docker command trong report.
Tiếp G6: kiểm nguồn cho mệnh đề phun/heat, giữ gió/nhãn trong lead; in user xem,
sau đó gate hội thoại/liveHTTP/latency rồi mới xét bật. Các mốc bên dưới là lịch sử.

**G6 — đã chạy Hybrid RAG + Gemini bằng preview; chưa bật phục vụ.**

Ứng viên hiện thực thi `scope -> BM25 + E5/Qdrant -> RRF -> BGE -> full nguồn/điều kiện + Weather/bối cảnh -> Gemini -> kiểm/repair/cache/fallback`.
Tuyến pure-weather giữ Weather; nguồn chưa đúng scope không bị ép thành hướng dẫn.
Serving vẫn canonical/BM25/Weather/Decision/renderer của image cũ, không nhầm với preview.
[Bản trả lời thực tế để xem](reports/development/20261206_primary_rag_integration01/QUICK_PREVIEW.md),
[phương pháp, lỗi và quyết định](reports/development/20261206_primary_rag_integration01/RESULTS.md).

Cùng28 đầu ra/14 câu development:25 có candidateHybrid,3không scope;26draft qua kiểm,
1clarification,1fallback. Nguồn/điều kiện/Weather28/28 giữ;970tests đạt/1skip.
Codex tác giả rà:3better/21mixed/3worse/1main giữ; không accuracy chuyên gia.
**NO-GO serving:** còn hồi quy thoát nước/coverage15ngày/hoãn cả ngày, cần sửa semantic
liên kết nguồn–hành động rồi in lại để người dùng xem. Không coi toànG6đã qua.

Trách nhiệm nguồn mới/thay đổi:
- `backend/app/services/agronomy/reference_rag.py`: projection canonical views, primary retrieval,
  context giờ Việt Nam/cây/mốc tuổi, nguồn/Weather, Gemini grounded JSON, guard/repair1lần,
  cache durable và fallback; không phê duyệt nông học/hành động.
- `canonical_reference.py`: giữ scope và expose eligible candidates; supplement cũ giữ nguyên.
- `chat/service.py`: route opt-in sau cờ `RAG_REFERENCE_GENERATION_ENABLED=false`, trace thực;
  không nhân đôi supplement cũ khi primary bật.
- `llm/gemini.py`: `generate_reference`, schema và attempt log model (không key).
- `core/config.py`, `.env.example`, `compose.yaml`: cờ tắt mặc định, cache/index mounts.
- `main.py`: warm đúng model primary khi cờ bật, tránh E5 instance không dùng.
- `pipelines/development_evaluation.py`: index/baseline/preview/resume/cached-only;
  `tests/test_reference_rag.py`: scope gọi thật, grounding, nguồn, clock/material, cache/repair.

Cây đường dẫn stage hiện tại:
```text
backend/app/services/agronomy/reference_rag.py
.runtime/reference_rag/views_v2/           # binding/receipt/126batch vectors
.runtime/reference_generation/primary_integration01/ # attempt/result từng prompt
reports/development/20261206_primary_rag_integration01/
  protocol*.json / preview01..08/          # frozen source + outcomes; giữ run lỗi
  QUICK_PREVIEW.md / RESULTS.md / review.jsonl / metrics.csv
  provider_inventory.csv / provider_outputs.jsonl / index_summary.json
  scorecard02/ / scorecard_comparison/ / tests_release_clause.xml
```
2.016view hiện có được embedding sang collection riêng (577prefix256cho retrieval,
full nguồn giữ); index chunk nghiên cứu cũ2.982điểm và model weights không đổi.
Không gọi representation này là chunk256/32 serving đã được benchmark.
116provider prompt attempts qua các phiên bản được lưu; replay cuối0calls.
Không thaykey/bật thanh toán; token/cost không đo. Không train/inferenceWeather mới.

Chạy stage bằng `python -m pipelines.development_evaluation` trong one-off Docker/source host:
`reference-view-index --output .runtime/reference_rag/views_v2 --allow-index-write` chỉ khi
chưa có index/binding; dùng receipt sẵn cho các lần sau.
`primary-rag-baseline --protocol <frozen-protocol> --output <new-directory>`;
`primary-rag-preview --protocol reports/development/20261206_primary_rag_integration01/protocol08.json --output <new-directory> --cached-only --max-new-calls 0`.
Không dùng lại thư mục đã seal. Bản đã sinh có cache; không tự gọi quota khi cached-only.
Full command, input hashes, Weather scope và các gate còn thiếu trong báo cáo trên.
Không đổi `.env`, rebuild hoặc restart backend phục vụ trước bước review đã yêu cầu.

**Kiểm tra serving 06/12 — G6 / tích hợp RAG, chỉ đọc:** backend đang chạy có
`rag_v2_enabled=true`, `rag_canonical_reference_enabled=true`,
`rag_canonical_hybrid_enabled=false`. Tuyến giao diện `v2/reference` dùng
canonical views + BM25 + Weather/Decision + renderer, không gọi Gemini.
12 trace đã lưu xác nhận LLM không gọi; replay một request trong container
gọi BM25, không gọi E5/Qdrant/RRF/BGE. Preload embedding và Qdrant đang chạy
không đồng nghĩa query chat dùng chúng. Host preview khác image phục vụ.
[Cách kiểm, runtime snapshot và giới hạn](reports/development/20261206_runtime_rag_audit01/RESULTS.md).
Không đổi code/config/deploy. Bước tiếp là đánh giá hợp đồng tích hợp Hybrid
và câu trả lời cuối nếu muốn dùng làm tuyến chính; không tự bật để khớp sơ đồ.

**Cập nhật G6 — nối lượng mưa với lý do chọn lúc tưới/bón, chưa bật.**

[16 bản trả lời thử](reports/development/20261206_rain_work_reason01/run01/ANSWERS.md),
[phương pháp/kết quả](reports/development/20261206_rain_work_reason01/RESULTS.md).
farmer_answer.py sửa preview_farmer_work_sections: nối số mưa với lý do chọn lúc ráo,
không phân loại cường độ từ tổng6h hoặc suy giờ tạnh. Cùng16output:8phân/tưới phân
đổi,8tưới/phun giữ; nguồn/điều kiện/Weather16/16;80focusedtests qua.
Input TCN paired02; comparison là wording01/run03. Chạy farmer-work-render với
protocol reports/development/20261206_rain_work_reason01/protocol.json và output
mới, env DATABASE_URL=sqlite://, PYTHONPATH=backend;. . Không API/model mới.
Tiếp G6: review lời khuyên, giữ yêu cầu kiểm context/mốc thu/hội thoại trước phục vụ.


**Hiện hành — Bước 6 / viết lời khuyên theo công việc cho người trồng.**

[Chỉ xem 16 câu trả lời mới](reports/development/20261206_farmer_work_wording01/run03/ANSWERS.md),
[phương pháp và kết quả](reports/development/20261206_farmer_work_wording01/RESULTS.md).
Cùng TCN/source/clock của16 lượt cũ: mở đầu bằng phương án tưới/phun/tưới phân/
bón có điều kiện, sau đó mới giải thích mưa/gió. Bỏ diễn giải kỹ thuật không
được hỏi và yêu cầu lịch/lượng tưới chung chung; giữ metadata trong trace.
Nguồn, các điều kiện/giới hạn và số Weather giữ16/16. 944 tests đạt, một skip.
Chưa bật chat; đang chờ người dùng xem bản sau.

farmer_answer.py thêm preview_farmer_work_sections chỉ dùng offline; dùng intent
công việc và TCN trace đã có, không case IDs hoặc ngưỡng mới. Các câu lượng/liều,
multi-work, ngập/gần thu hoặc field_observations giữ bản cũ. development_evaluation.py
thêm farmer-work-render, xuất ANSWERS.md (sau-only) và PREVIEW.md (so cặp).
tests/test_reference_planning.py kiểm scope, điều kiện, nguồn và số liệu.
Input: reports/development/20261206_tcn_work_preview01/paired02/.
Output: reports/development/20261206_farmer_work_wording01/run03/.
Replay: farmer-work-render --protocol
reports/development/20261206_farmer_work_wording01/protocol.json --output <new-directory>
với `DATABASE_URL=sqlite://`, `PYTHONPATH=backend;.`. Không API/SQL/model mới.
Tiếp G6: review wording, sau đó kiểm trường hợp có quan sát/mốc thu và hội
thoại trước tích hợp; không tự bật hoặc coi giữ nguồn là accuracy tư vấn.


**Mới nhất — Bước 6 / TCN → lời đáp tưới, phun và bón, đang chờ duyệt.**

[16 cặp câu hỏi/lời đáp thật từ TCN đã lưu](reports/development/20261206_tcn_work_preview01/paired02/PREVIEW.md).
Bốn câu ngò rí 15 ngày: tưới nước, phun thuốc sâu, tưới phân và bón phân;
mỗi câu kiểm 4 khoảng khớp/lệch mốc 6 giờ. Baseline SQL 16 lượt chỉ đọc,
sau đó render lại offline. Không inference/huấn luyện/provider hoặc thay serving.
930 tests đạt, một skip; không phải điểm đúng nông học.

Lỗi đã thấy: có gió nhưng lead phun dễ hiểu là thiếu gió; ranh giới calendar
lệch native 6 giờ bị gọi là thiếu dữ liệu; profile bỏ mốc gió cuối; một khoảng
duy nhất vẫn được gọi là ít mưa nhất. Preview phân biệt đủ native, lệch ranh
giới và thiếu thật; nêu từng mốc gió, không gán trung bình/giật hoặc chia mưa.
8 ca native đủ, 8 ca lệch ranh giới; 16/16 giữ đoạn có citation/source objects.
Giữ thông tin nhiệt/ẩm/bức xạ và điều kiện RAG, không cấp phép phun/tưới/bón.

Trách nhiệm source:
- farmer_answer.py: preview_tcn_window_sections là projection offline; không nối ChatService.
- development_evaluation.py: tcn-work-preview đọc cube/packet đóng băng và
  chạy SQL READ ONLY; tcn-work-render so trước/sau bằng 16 response đã lưu.
- tests/test_reference_planning.py: điểm cuối, native/biên/gap/QC, unit/mưa
  âm/overlap, nguồn và tránh gọi tối ưu khi chỉ có một khoảng.

Input: .runtime/weather_ai_current/e7826d0d3549bd4d2d6fe00b93144b0545dba909747a4f391c6a6d5618401f75/
và hai cohort cũ trong protocol. Output:
reports/development/20261206_tcn_work_preview01/{baseline01,paired01,paired02}/.
[Phương pháp, số thật, lỗi và replay](reports/development/20261206_tcn_work_preview01/RESULTS.md).
Bước tiếp: người dùng xem lời đáp, rồi mới xét tích hợp. Không tự bật bản mới
hoặc coi test này là đã chọn được lịch nông học tối ưu. Mốc dưới là lịch sử.


**Mốc mới nhất — Bước 6 / chạy thử bảo toàn nguồn, chờ người dùng xem lời đáp.**

[Toàn bộ câu hỏi và lời đáp trước/sau](reports/development/20261206_source_publication_preview01/run01/PREVIEW.md).
Chạy lại từ 100 output SQL đã lưu, không gọi API/SQL mới: 48 canonical có packet,
2 ca clarification giữ riêng, 50 control nguyên văn. V4 phân biệt đúng các alias
đã công bố và phạm vi gắn citation: 12/17 lỗi V3 do khác biểu diễn; 5 ca mất 9
đoạn nguồn công khai. Bản preview phục hồi đúng 9 đoạn ở 5 câu; 95 output còn
lại nguyên văn. V4: 5 lỗi trước → 0 sau; V3 giữ nguyên cách đo: 17 → 16, không
gọi đổi metric là chất lượng tăng. Kiểm cuối: 921 tests đạt, một skip. Chưa bật lên chat; người dùng yêu cầu đọc
lời đáp trước khi cho phép bật.

Source bổ sung, không nối runtime:
- pipelines/knowledge/agronomy_evaluation.py: canonical_publication_audit V4
  kiểm claim/điều kiện/phạm vi theo chủ citation công khai; V3 không đổi.
- backend/app/services/agronomy/farmer_answer.py: preview_source_publication
  chỉ phục hồi đoạn nguồn thiếu vào tham khảo có điều kiện; không cấp phép làm.
- pipelines/development_evaluation.py: source-publication-preview kiểm manifest,
  replay raw đã lưu, xuất pairs/metrics/PREVIEW và seal; không dùng DB/provider.
- tests/test_system_evaluation.py: xóa claim/điều kiện, sửa số/mốc tuổi, sai
  citation, ledger giả không thay được nội dung công khai.

Input: reports/system_evaluation/manual_20261206_candidate_binding01/.
Output: reports/development/20261206_source_publication_preview01/.
Replay: dùng source-publication-preview --protocol
reports/development/20261206_source_publication_preview01/protocol.json
--output <thư-mục-mới>. DATABASE_URL=sqlite://, PYTHONPATH=backend;. như hướng dẫn dưới.
Bước tiếp: review 5 lời đáp, nhất là đoạn tham khảo rộng ở rau muống; chỉ tích
hợp khi người dùng duyệt và gate lời đáp đạt. Không tự rebuild/deploy backend.
Mốc G4–G6 bên dưới là kết quả lịch sử, không thay quyết định chờ duyệt này.


**Trạng thái chốt 06/12 — Bước 6, kiểm tích hợp sau vòng G4–G5–G6 offline.**

[Báo cáo tổng hợp và ví dụ](reports/development/20261206_candidate_answer01/RESULTS.md).
Đã hoàn thành vòng offline trên cùng 55 development + 12 diagnostic:
G4 chỉ 3 API mới/64 ca dùng lại; phục hồi đủ 67 lời đáp V9 trước G6.
G5 kiểm 108 cửa sổ, ghi 37 lượt căn cứ lệch mốc và 92 cửa sổ thiếu mưa;
32 khoảng mưa bằng 0 lấy từ các khoảng gốc đã kiểm. G6 thêm giờ không mưa
ở 15 câu, 52 câu nguyên văn; sửa một lỗi coi cây dự định gieo là đã gieo.
Codex tác giả rà 15 cặp; đây là review development, không phải điểm chuyên gia.
891 kiểm thử đạt, một bỏ qua; không dùng số test làm chất lượng tư vấn.

**Chưa thay chat phục vụ.** Bảng SQL chỉ đọc đo 100 lượt RAG + 450 lượt Decision,
còn 17 lỗi source_text_present; không lỗi thực thi/citation. Đổi chữ, nhóm phạm
vi và chọn nhánh theo việc chưa khớp hợp đồng kiểm công khai cũ; chưa chứng minh
mọi ca là báo sai. Giữ NO_GO_TECHNICAL_FAILURES và nguồn kết quả bất biến.
[Scorecard](reports/system_evaluation/manual_20261206_candidate_binding01/results.md).
So với run 04/12 bị loại vì metric đổi ý nghĩa; không ghi cải thiện tương đối.

Luồng phát triển optional: input/clock → parser chọn ID câu hỏi → kiểm vai trò
và nối bối cảnh có nguồn → RAG theo nhu cầu công việc → kiểm phương án ngày/giờ
với Weather + điều kiện nguồn → bản nháp thông tin đã kiểm → review/gate.
Phun, tưới, phân và gieo/cấy đều có ca được đo; thu hoạch là ràng buộc liên quan.
Weather giữ mô hình hiện tại; không huấn luyện hoặc chạy lại E5/BGE.

Trách nhiệm source cập nhật:

- backend/app/services/agronomy/work_interpretation.py: roles_spans_v4, registry
  ID → nguyên văn, kiểm/cache theo toàn input và clock; không coi schema-valid
  là đúng ngữ nghĩa. Các version cũ vẫn được đọc.
- backend/app/services/agronomy/work_dossier.py: bind_explicit_work_context giữ
  lịch hồ sơ riêng với output model; compare_work_candidates tính lại tuổi,
  mốc nguồn và kiểm mưa gốc; không tự chọn lịch hoặc tạo ngưỡng nông học.
- backend/app/services/agronomy/farmer_answer.py: render_candidate_information
  thêm khoảng khô có provenance và sửa mốc gieo dự kiến; chỉ dùng offline,
  chưa nối ChatService.
- pipelines/development_evaluation.py: giải mã/ghép raw, work-candidates và
  candidate-answers; ghi mỗi run mới cùng protocol, snapshot, manifest và cặp so.
- tests/test_work_interpretation.py, tests/test_work_dossier.py,
  tests/test_development_evaluation.py: ràng buộc ID/clock, tuổi/ngày/nguồn,
  mưa thiếu và khoảng gốc, giữ điều kiện/citation trong phần bổ sung.

Input/output chính: G4 reports/development/20261206_work_span_runtime01/
(regression_context, diagnostic_context), cache outputs/work_roles_cache01/;
G5 reports/development/20261206_candidate_validation01/run03/;
G6 reports/development/20261206_candidate_answer01/run03/.
[Hướng dẫn replay không API](reports/development/20261206_candidate_answer01/RUN_VI.md).
Giữ cây thư mục và trách nhiệm các source còn lại trong các phần dưới.

**Việc kế tiếp bắt buộc:** Bước 6 / hợp đồng bảo toàn nguồn công khai ở ChatService.
Phân loại 17 ca; chốt version metric trước khi sửa, bắt được mất điều kiện/sai
số/mốc tuổi/citation và đo lại cùng cohort. Sau gate này mới nối candidate và
kiểm hội thoại. Không mở nguồn/graph/K/cohort để né lỗi đang có.
Các mục “hiện hành/tiếp theo” lịch sử bên dưới đã được mốc này thay thế.


**Đang thực hiện — Bước4, nối quoteID vào parser động.**
`work_interpretation.py`: contract `roles_spans_v4` đưa registryID câu hỏi vào
payload/schema,decoderID→nguyênvăn→validator,cache gắnclock/input;không đổi chat.
`development_evaluation.py`: đọc/ghép v4 bằng cùngguard,giữ raw vàfallback riêng.
Chỉ3ca lỗi mới,64reuse;source/protocol/raw/draft/report nằm ở
`reports/development/20261206_work_span_runtime01/`,cache `outputs/work_roles_cache01/`.
[Phương pháp,ngân sách và gate](reports/development/20261206_work_span_runtime01/METHODS.md).
Replay: `python -m pipelines.development_evaluation work-interpretations --protocol reports/development/20261206_work_span_runtime01/protocol.json --cache outputs/work_roles_cache01 --output <new-directory> --max-new-calls 0`.
Tiếp: đo3role,ghép vàso67answer/vòngfocus/V9,quyết định GO/NO-GO đúngphạmvi.

**Hiện hành — Bước 4, sửa role/anchor và chuẩn bị binding bằngID.**
`work_interpretation.py` thêm prompt `roles_minimal_v3_1`, cùng schema/validator
v3: làm rõ parser nhận nhu cầu dự báo chứ không tự dự báo, tách ngày thu khỏi
việc phun và yêu cầu quote cho anchor. `development_evaluation.py` tiếp nhận
version mới bằng cùng decoder/guard. Không đổi prompt chat, Weather hay nguồn.
Chỉ5ca lỗi gọi mới,62ca reuse; protocol/code/raw/output ở
`reports/development/20261206_work_roles_focus01/`, cache vẫn
`outputs/work_roles_cache01/`. [Phương pháp và ngân sách](reports/development/20261206_work_roles_focus01/METHODS.md).
Replay không gọi API:
`python -m pipelines.development_evaluation work-interpretations --protocol reports/development/20261206_work_roles_focus01/protocol.json --cache outputs/work_roles_cache01 --output <new-directory> --max-new-calls 0`.
Đã đo:4/5raw hợp lệ,2/5khớp đủ role kỳ vọng tác giả. Hybrid18:13→15khớp;
replay55/12 có67answer nguyên văn, **chưa cải thiện lời đáp thêm**. Chưa thay
serving/G5. [Kết quả và lỗi còn lại](reports/development/20261206_work_roles_focus01/RESULTS.md).
`question_evidence_registry`/`span_role_schema`/`project_span_roles` đã có offline:
ID→nguyên văn,boundinput/clock,không sinhquote;16savedrole roundtrip giữ routing.
Chưa nối codecID vào provider. Tiếp: version/payload dùngID và đo ca lỗi còn lại,
giữ riêng material/status sai; không coi chọnID là hiểu đúng hay có lời đáp tốt.
Kiểm cuối867tests đạt,1skip;16codec roundtrip không gọiAPI.

**Mốc trước — Bước 4, thu gọn hợp đồng hiểu yêu cầu: phục hồi năm câu.**
`work_interpretation.py` thêm `roles_minimal_v3`: giữ work/material/hazard,
quan hệ và anchor/dependency có quote; bỏ needs không được retrieval sử dụng.
Projection vẫn qua kiểm role cũ, không cấp phép công việc. Evaluator
`development_evaluation.py` dùng lại cache/decoder/guard và full55/12.
Protocol, phương pháp, source snapshots và đầu ra ở
`reports/development/20261206_work_intent_minimal01/`; cache vẫn
`outputs/work_roles_cache01/`. Tối đa18 request phiên bản mới, chỉ cùng18 ca đã
đóng băng; chưa đổi serving. [Phương pháp](reports/development/20261206_work_intent_minimal01/METHODS.md).
Chạy bằng `work-interpretations --protocol reports/development/20261206_work_intent_minimal01/protocol.json --cache outputs/work_roles_cache01 --output <new-directory> --max-new-calls 0`
để xuất lại cache, không gọi API. [Kết quả và ca còn lỗi](reports/development/20261206_work_intent_minimal01/RESULTS.md):
18 request mới, strict10/18; bỏ slot material không áp dụng từ raw giúp15/18
qua kiểm,13/18 khớp role theo kỳ vọng tác giả. So vòng trước cùng55/12:5câu
đúng trọng tâm hơn theo Codex-author,62 nguyên văn; soV9 còn1câu phun gần thu
kém. Nguồn che nắng ngoài trọng tâm được bỏ ở một ca; số Weather giữ67/67.
856tests,1skip. Chưa đổi chat, chưa qua toànG4. Next: xử lý role/dependency/status
ở phun gần thu, gieo-outlook, heat/input-age và ngoài phạm vi; không thêm nguồn/K.
`decode_saved_minimal` chỉ bỏ slot ngoàiSPRAY, raw/strictstatus giữ nguyên.
`work_role_contract_checks` đo từng role trên đủ18, không tính fallback là model mới đúng.

**Mốc trước — Bước 4, sửa công việc/mục đích/thời gian: phục hồi ba câu.**
[Bản đo và phần còn thiếu](reports/development/20261206_work_roles_repair01/RESULTS.md).
Giữ cùng 55 development/12 diagnostic; chỉ 18 ca repair/control gọi version mới,
49 input dùng lại. So parser động v1: hai câu che mưa/gió bỏ nhánh che nắng,
một câu phun gần thu có lại nhắc ngày thu/PHI có điều kiện; 64 câu nguyên văn.
Một câu phục hồi qua fallback, không coi là model hiểu đúng. Còn sáu câu chưa
bằng V9 tác giả; **chưa đổi chat**. 845 kiểm thử đạt, một skip; không suy độ
đúng nông học từ kiểm thử.

Luồng optional: model trả work/hazard/material/time riêng/dependency → kiểm
binding/quote → adapter nguồn → draft có guard → so trước/sau. Bảo vệ mưa/gió
khác che nắng. Các công việc khác anchor chưa được gộp ngày; còn cần G5.
Guard giữ material cụ thể khi bản mới chỉ trả unknown, không xác nhận model
cũ là gold. Weather/E5/BGE/K và provider/prompt phục vụ giữ nguyên.

Trách nhiệm source hiện có:

- `work_interpretation.py`: schema, projection per-role, cache; `decode_saved_roles`
  chỉ gom quote đã có, `interpretation_update_guard` giữ specificity.
- `work_dossier.py`: kiểm projection/hazard/scope/source, không tạo ngưỡng.
- `farmer_answer.py`: nhắc mốc thu đã xác nhận khi chất phun chưa rõ ở đường v2.
- `development_evaluation.py`: thêm `work-role-repair-decode`, tái tạo từ raw
  đã niêm phong, không gọi provider; giữ các evaluator cũ.
- `tests/test_work_interpretation.py`, `tests/test_work_dossier.py`: kiểm role,
  thời gian, hazard, unknown-material/harvest, guard và decoder.

I/O: `outputs/work_roles_cache01/`; `reports/development/20261206_work_roles_repair01/`
chứa protocol/code, raw 18 outcome, decoded01/02, đầy đủ 55/12 draft, so v1/V9,
review và tests_adoption. Năm response v2 ban đầu lỗi được giữ. V2.1 chỉ 5/18
qua hợp đồng ngay; local quote decode cho 9/18, sau guard dùng tám decode.
Không gọi những số này là accuracy.

[Tái tạo không gọi API](reports/development/20261206_work_roles_repair01/RUN_VI.md).

```powershell
$env:DATABASE_URL='sqlite://'
$env:PYTHONPATH='backend;.'
python -m pipelines.development_evaluation work-role-repair-decode --protocol reports/development/20261206_work_roles_repair01/decode_protocol.json --output <new-directory>
```

**Tiếp vẫn G4:** chốt contract tối thiểu các field thực dùng cho retrieval,
bỏ danh sách needs bị model chọn dư; kiểm năng lực parser trên các ca còn thiếu
trước G5/G6. Không thêm graph/nguồn/K để chữa hiểu sai câu hỏi.
[Nhật ký lý do và dữ liệu](docs/development/DEVELOPMENT_EVIDENCE_LOG.md).

**Mốc trước — Bước 4, diễn giải động v1: NO-GO cho serving.**
[Phương pháp, 67 phản hồi và quyết định](reports/development/20261206_dynamic_work_intent01/RESULTS.md).
Đã đo GPT-OSS-20B/Groq trên cùng55 development +12 diagnostic:65 output qua hợp
đồng,2 invalid;35 work request vào adapter. So V9:55 câu có7đổi/48giữ,
12 diagnostic có1đổi/11giữ. Codex tác giả rà cả8 cặp đổi:8kém về trọng tâm/mất ý;
không áp dụng vào chat. Weather số giữ toàn bộ nhưng ca phun gần thu mất nhắc
cách ly, nhóm che mưa/gió bị hiểu thành che nắng. Không đổi model/prompt phục vụ,
Weather/E5/BGE/K.835 test đạt,1 skip; không gọi test/schema là độ đúng chuyên gia.

Luồng mới **offline, optional**:
request + clock → LLM structured interpretation → validator/hash/quote + cache
→ `retrieve_work_needs` kiểm nguồn/scope → draft → paired evaluation → GO/NO-GO.
Không còn cần bảng caseID để model hiểu câu; caseID chỉ ghép phép đo. Ngân sách
CLI mặc định0, không tự retry/đổi key. Kết quả thành công không gửi lại.

Phần source/I/O mới trong cây hiện có:

```text
backend/app/services/agronomy/work_interpretation.py  # schema/prompt, single-call Groq transport, durable bound cache
backend/app/services/agronomy/work_dossier.py         # shared validator + source-bound evidence adapter
pipelines/development_evaluation.py                   # work-interpretations + work-interpretation-report; existing draft/intent evaluators
tests/test_work_interpretation.py                    # cache/privacy/interrupt/quota resume/report-loss guards
outputs/work_intent_cache01/                          # per-request cache, no credentials
outputs/work_intent_provider_recovery01/              # isolated one-call recovery of prior429, retained invalid outcome
reports/development/20261206_dynamic_work_intent01/   # protocols, raw outcomes, 55/12 drafts, comparisons, review, tests, manifest
```

[Chạy/đọc lại không tốn request](reports/development/20261206_dynamic_work_intent01/RUN_VI.md).

```powershell
$env:DATABASE_URL='sqlite://'
$env:PYTHONPATH='backend;.'
python -m pipelines.development_evaluation work-interpretations --protocol reports/development/20261206_dynamic_work_intent01/execution_protocol03.json --cache outputs/work_intent_cache01 --output <new-directory> --max-new-calls 0
python -m pipelines.development_evaluation work-interpretation-report --protocol reports/development/20261206_dynamic_work_intent01/comparison_protocol.json --output <new-report-directory>
```

**Tiếp theo vẫn G4:** tách công việc khỏi mục đích/hazard, điều trị khỏi thao tác
phun và ngày làm khỏi ngày thu; thống nhất material ngoài phun; giữ dependency
quan trọng khi parser chưa rõ. Replay cùng55/12, không vá theo caseID, không
lấy độ dài làm gate, không mở thêm graph/cohort hoặc chạy lại GPU. Chưa chuyển
G5/G6 hoặc thay chat từ kết quả này. [Nhật ký lỗi và dữ liệu](docs/development/DEVELOPMENT_EVIDENCE_LOG.md).

**Mốc G4 trước vòng diễn giải động — nối nhu cầu vào truy xuất/nháp:**
[Phương pháp/kết quả so V8](reports/development/20261206_work_needs_retrieval01/RESULTS.md),
[hai cặp đổi](reports/development/20261206_work_needs_retrieval01/PAIR_EXAMPLES.md).
Luồng offline: request + diễn giải có schema/hash/quote →
`work_dossier.py::retrieve_work_needs` → lookup nguồn đúng cây/work/subtype
và source-version đã truy xuất → `farmer_answer.py::draft_work_answer`
với `work_interpretation`/`evidence_map` → kiểm mốc/điều kiện/Weather → lời đáp.
Caller cũ vẫn V8; đường mới V9 offline, chưa nối serving hoặc đổi prompt.
`development_evaluation.py work-answer-drafts` nhận thêm hai đường dẫn
`work_interpretations` và `work_needs_evidence_map`, kiểm nguồn và Weather.
Đã chạy toàn bộ 55/12 cũ tách riêng, dùng 31 diễn giải Codex-author offline:
55 nguyên văn so V8, diagnostic 2 đổi/10 nguyên. Cấy có lại bước chuẩn bị
1–2 giờ trước nhổ và điều kiện lá từ nguồn; tưới/che rõ lựa chọn nhưng chưa
có căn cứ che mới. Phun/phân/tưới/gieo còn lại chưa có cải thiện lời đáp mới.
816 tests đạt, 1 skip; không mất nguồn V8/số Weather, không chạy GPU/API hoặc
thu nguồn mới. Chưa đo accuracy của bộ hiểu câu hỏi tự động/giám khảo độc lập.
I/O: `reports/development/20261206_work_needs_retrieval01/{interpretations.jsonl,
diagnostic_protocol.json,regression_protocol.json,diagnostic03/,regression03/,
evidence_packets.jsonl,paired_audit.json,review.jsonl,PAIR_EXAMPLES.md,tests01.xml}`.
Hướng diễn giải động của mốc này đã được đo ở vòng NO-GO nêu trên;
ưu tiên tiếp hiện hành là sửa hợp đồng/ngữ nghĩa và dependency trước G5/G6.
```powershell
$env:DATABASE_URL='sqlite://'
$env:PYTHONPATH='backend;.'
python -m pipelines.development_evaluation work-answer-drafts --protocol reports/development/20261206_work_needs_retrieval01/diagnostic_protocol.json --output <new-diagnostic-directory>
python -m pipelines.development_evaluation work-answer-drafts --protocol reports/development/20261206_work_needs_retrieval01/regression_protocol.json --output <new-regression-directory>
```

**Phạm vi triển khai hiện tại — G4 truy xuất và lời đáp:** phun,
tưới/bón phân, tưới nước, gieo/trồng/cấy. Node là cấu trúc mở rộng kiến thức
về sau; giữ bản đồ đã có, dùng phần liên quan và chuyển sang so lời đáp với
V8. Không cần thêm node hoặc xử lý hết 24 context để bắt đầu. Thu hoạch là
điều kiện phụ thuộc cho phân/thuốc; Weather, thoát nước và nóng/che vẫn
phục vụ quyết định. Dữ liệu và hồi quy mọi nhóm giữ nguyên. Lượt làm rõ
phạm vi này chỉ đổi tài liệu, chưa có phép đo/lời đáp mới.
[Phạm vi và bước tiếp hiện hành](docs/development/AGRO_WEATHER_DECISION_PLAN.md).

**Mốc trước G4 — đã dựng bản đồ và tra cứu bằng chứng cho năm nhóm:**
[Kết quả, phương pháp và phần chưa xong](reports/development/20261206_work_evidence_map01/RESULTS.md),
[bảng năm cây × năm nhóm](reports/development/20261206_work_evidence_map01/COVERAGE.md).
Luồng offline: kho canonical/view đã kiểm → `work_dossier.py::build_work_evidence_map`
→ nút cây/việc/fact/context + liên kết có nguồn → `lookup_work_evidence`
kiểm lại scope bằng `_reference` → ứng viên bằng chứng cho planner/lời đáp.
Đã ánh xạ 153 fact công việc và 35 context, 198 nút/352 cạnh; 11 context có
cùng span với work fact, 24 còn cần rà quan hệ. Không biến mốc công việc
thành giai đoạn sinh học, IPM thành nhãn thuốc hoặc liên kết thành quyền làm.
Kiểm nguồn giữ nguyên 68 lượt reference của 55 và 20 của 12 diagnostic riêng;
489 tests liên quan đạt. Chưa có lời đáp mới hoặc đo cải thiện nông học.
`pipelines/development_evaluation.py::work_evidence_map_audit` phụ trách đóng
băng bản đồ, bảng 25 ô, kiểm nguồn đã dùng và scope lookup; không gọi provider.
I/O: `reports/development/20261206_work_evidence_map01/{protocol.json,map02/,
COVERAGE.md,LOOKUP_EXAMPLES.jsonl,tests03.xml,RESULTS.md}`; map01/tests02 là mốc
trung gian, không cộng lượt. Các module Weather/lifecycle/serving giữ vai trò cũ.
Tiếp G4: nối nhu cầu công việc vào lookup, rà phần có sẵn chưa nối rồi so lời
đáp với V8 trên 55/12 riêng; sau đó G5 phương án, G6 tích hợp. Không thu nguồn
mới hoặc chạy Weather/E5/BGE/K trong vòng lập bản đồ.
```powershell
$env:DATABASE_URL='sqlite://'
$env:PYTHONPATH='backend;.'
python -m pipelines.development_evaluation work-evidence-map --protocol reports/development/20261206_work_evidence_map01/protocol.json --output <new-directory>
```

**Cụ thể hóa G4 — nút và liên kết bằng chứng:** gom năm nhóm nước (tưới/tiêu),
phân, thuốc, thu hoạch, gieo/trồng/cấy. Cây → mốc/giai đoạn → việc → điều kiện,
thao tác và chăm sóc sau; Weather/nhật ký đối chiếu theo nơi/giờ. Ánh xạ fact
đã có trước, tách chưa nối với thực thiếu/không hợp/xung đột rồi thu bổ sung
có mục đích. Mỗi liên kết giữ nguồn/phiên bản/locator/phạm vi; không thêm
đáp án theo keyword. [Hợp đồng, thứ tự và gate](docs/development/AGRO_WEATHER_DECISION_PLAN.md).
Đây là thiết kế trước vòng đo bản đồ ở mục hiện hành bên trên; kết quả lập
index đã có, cải thiện lời đáp vẫn chưa đo. Không đổi hạ tầng hoặc chạy lại
Weather/E5/BGE. Các lệnh và đường dẫn baseline bên dưới giữ nguyên.

**Hiện hành 06/12 — Bước 4, hiểu yêu cầu và nhu cầu bằng chứng dùng chung:**
[Phương pháp, quan sát và gate kế tiếp](reports/development/20261206_shared_intent01/RESULTS.md).
Đính chính ưu tiên phun/bón theo keyword: chọn năng lực chung từ lỗi đã thấy.
Luồng cần phát triển: câu hỏi + farm context → diễn giải việc/bối cảnh/mục
tiêu/quan hệ/thời hạn → nhu cầu RAG/Weather → kiểm phương án → lời đáp.
**Mới xong baseline đánh giá**, chưa có bộ diễn giải mô hình được đo, chưa
cải thiện lời đáp hoặc đổi chat trong vòng này. Router hiện vẫn nhiều rule.
`pipelines/development_evaluation.py::work_intent_audit` tái sử dụng 12 input
đã khóa, lưu routing hiện tại và chấm candidate JSONL có input hash/quote;
missing/invalid giữ trong mẫu. Nhãn Codex tác giả là development, không phải
độc lập/gold. 52 tests evaluator đạt; code vận hành V8/nguồn/Weather giữ nguyên.
I/O: `reports/development/20261206_shared_intent01/{protocol.json,
baseline_findings.json,audit01/,tests01.xml,RESULTS.md}`.
Tiếp: diễn giải có cấu trúc bằng mô hình trên packet đã lưu, chấm từng trường
trước khi nối retrieval; giữ mọi việc trong ma trận, 55 cũ/12 diagnostic riêng.
Không chạy lại Weather/E5/BGE/K hoặc gọi API để lập baseline này.
```powershell
# Env backend/SQLite như các lệnh development bên dưới; output luôn mới.
python -m pipelines.development_evaluation work-intent-audit --protocol reports/development/20261206_shared_intent01/protocol.json --output <new-directory>
# Khi có bản diễn giải đã lưu, thêm --candidate <saved-interpretations.jsonl>
```


**Mốc trước 06/12 — Bước 4, phun và lựa chọn theo từng công việc:**
[Ma trận kết quả và phần còn thiếu của mọi nhánh](reports/development/20261206_multiwork_spray01/RESULTS.md).
Luồng offline: mục đích công việc + farm context + RAG + Weather →
`work_dossier.py::spray_evidence_context` phân vai thuốc/phân lá/nước/chưa rõ,
`work_focus_context` tách tưới/tiêu và gieo/tỉa → `farmer_answer.py` V8 dùng
bằng chứng đúng việc, hiển thị Weather cả khi chưa có hướng dẫn sản phẩm.
IPM không thay nhãn phun, cutoff bón không thay cách ly thuốc; vẫn giữ tưới
khi hỏi cả tưới và phun. Không đổi route chat, system prompt, E5/BGE/K/Weather.
Đã đo **12 ca diagnostic riêng** (sáu ca có phun, sáu ca việc khác), cùng
snapshot/site/clock trước/sau; 12 reference lệch vai trò theo quy tắc→0,
10 câu đổi/2 nguyên văn, không phải accuracy nông học. Hồi quy **55 cũ tách
riêng**: 53 nguyên văn, hai câu chỉ bỏ bức xạ/ET0 không được hỏi, nguồn và số
liệu Weather giữ. 786 tests đạt, một skip. 134 practice record chưa có method
phun sản phẩm dạng cấu trúc; không tuyên bố đã chọn được giờ/phun an toàn.
I/O: `reports/development/20261206_multiwork_spray01/{diagnostic_inputs/,
diagnostic_protocol.json,before01/,after_protocol.json,after03/,
regression_protocol.json,regression03/,paired_metrics.csv,paired_audit.json,
review.jsonl,PAIR_EXAMPLES.md,tests01.xml,experiment_manifest.json}`.
**Tiếp:** bước 4 nối bằng chứng phun sản phẩm và điều kiện cấy/thu; bước 5
kiểm phương án theo từng việc, sau đó bước 6 tích hợp. Bón giữ hồi quy, không
là ưu tiên mặc định. Chất lượng là hữu ích/đúng trọng tâm/đúng điều kiện.
Lệnh (env như bên dưới, luôn output mới):
```powershell
python -m pipelines.development_evaluation work-answer-drafts --protocol reports/development/20261206_multiwork_spray01/after_protocol.json --output <new-directory>
python -m pipelines.development_evaluation work-answer-drafts --protocol reports/development/20261206_multiwork_spray01/regression_protocol.json --output <another-new-directory>
```

**Mốc trước 06/12 — Bước 4, chọn thông tin hữu ích theo công việc:**
[Phương pháp, ba cặp trước/sau và giới hạn](reports/development/20261206_useful_work_evidence01/RESULTS.md).
Tiêu chí là giúp giải quyết việc đang hỏi, có căn cứ và đúng điều kiện; độ dài
không phải gate. Nháp V7 giữ kiểm vật tư ngoài budget lịch; nối kiểm phân và
phòng ngừa rãnh từ cùng kho đã có, chỉ dùng tài liệu đã truy xuất. Ngữ cảnh
tập huấn chung vẫn pending, không trở thành thí nghiệm riêng cho cây.
Luồng offline: Weather + RAG + farm context → `work_dossier.py` kiểm phạm vi,
`supplement_work_references` nối vai trò còn thiếu → `farmer_answer.py` chọn
hướng dẫn/đối chiếu/vật tư → evaluator so thông tin và điều kiện. Không đọc
DB/provider trong replay, không đổi route chat hay truy xuất đang phục vụ.
`development_evaluation.py work-answer-drafts` kiểm reference cũ còn nguyên,
phần thêm đúng sealed record và Weather không đổi. Cùng 55 câu: ba câu có lại
thông tin liên quan, 52 nguyên văn; 774 tests đạt, một skip. Ba phép kiểm hiện
diện thông tin 0→3 không phải accuracy; Codex tác giả tự rà, chưa chọn xong giờ.
I/O: `reports/development/20261206_useful_work_evidence01/{protocol.json,
work_records.jsonl,evaluation03/,paired_audit.json,paired_metrics.csv,
review.jsonl,PAIR_EXAMPLES.md,tests01.xml,experiment_manifest.json}`.
**Tiếp:** xong chọn theo lịch sử công việc của bước 4 mới bước 5 kiểm phương án
giờ/ngày và bước 6 tổng hợp/tích hợp; không giữ draft offline chỉ vì câu dài.
Giữ cả Weather và các việc tưới–tiêu, bón, phun, gieo/cấy, thu hoạch.
Lệnh replay (env như bên dưới, output mới):
```powershell
python -m pipelines.development_evaluation work-answer-drafts --protocol reports/development/20261206_useful_work_evidence01/protocol.json --output <new-directory>
```

**Mốc trước 06/12 — Bước 4, chọn vai trò bằng chứng theo bối cảnh:**
[Kết quả, phương pháp và ví dụ](reports/development/20261206_context_evidence_selection01/RESULTS.md).
Luồng nháp: Weather + nguồn RAG + bối cảnh bước 3 → đối chiếu từng nguồn →
`farmer_answer.py::_select_work_evidence` → lời đáp có citation. Lịch chắc chắn
không khớp tuổi/sau sự kiện/lá hiện tại chỉ dùng để đối chiếu, không đưa nguyên
hướng dẫn vào phương án; chưa rõ/cắt ranh giữ thông tin có điều kiện. Cutoff
trước thu và việc tưới đi kèm được giữ riêng, không gộp quy trình khác nguồn.
V6 vẫn offline; không đổi route chat, system prompt, Weather/E5/BGE hoặc K.
`development_evaluation.py` kiểm bộ nguồn/Weather giống V5, điều kiện hiển thị
của hướng dẫn còn dùng và full source trong trace của phần chỉ đối chiếu.
Cùng 55 câu: 7 đổi, 48 nguyên văn; khối hướng dẫn không khớp tuổi giảm 5→0.
Codex tác giả tự rà năm câu rõ hơn ở việc áp dụng lịch, hai câu dài thêm 11 từ,
chưa chứng minh chất lượng tăng. Mười probe hội thoại riêng qua kiểm ngày;
768 kiểm thử đạt, một bỏ qua, không phải độ chính xác nông học.
I/O: `reports/development/20261206_context_evidence_selection01/{protocol.json,
probes_protocol.json,evaluation03/,dialogue_probes02/,paired_audit.json,
paired_metrics.csv,review.jsonl,PAIR_EXAMPLES.md,tests02.xml}`.
GO cho phần chọn vai trò offline, chưa nghiệm thu toàn G4 hoặc thay serving.
**Tiếp theo vẫn bước 4:** khôi phục claim vật tư/phòng ngừa đã có nhưng ngoài
inventory, so cùng 55 câu; sau đó bước 5 kiểm phương án và bước 6 tổng hợp lời
đáp. Không dùng hồi quy bón phân để tuyên bố tất cả công việc đã tốt hơn.
Lệnh chạy (env như bên dưới, luôn output mới):
```powershell
python -m pipelines.development_evaluation work-answer-drafts --protocol reports/development/20261206_context_evidence_selection01/protocol.json --output <new-directory>
python -m pipelines.development_evaluation work-context-probes --protocol reports/development/20261206_context_evidence_selection01/probes_protocol.json --output <another-new-directory>
```

**Mốc trước 06/12 — Bước 3, cầu nối bối cảnh hội thoại → lịch công việc:**
[Phương pháp, kết quả và bước tiếp](reports/development/20261206_dialogue_work_context01/RESULTS.md).
`chat/context.py` lưu `calendar_reports` có đoạn gốc/clock/phạm vi và cung cấp
`dialogue_work_context`: hiểu ngày đầy đủ/một số mốc tương đối, giữ thiếu năm,
phủ định/giả định/unknown/conflict, không nhập ngày khác cây/ruộng. `chat/service.py`
truyền timestamp khi lưu trace; không đổi route trả lời sang draft.
`farmer_answer.py::draft_work_answer` v5 nhận `dialogue_state` tùy chọn, đưa
riêng lịch vào resolver bước 3, không tạo quan sát đất/lá/bệnh hoặc quyền thao tác.
`development_evaluation.py work-context-probes` nay đo được packet hội thoại với
renderer trước chưa có bridge. 10/10 kiểm hành vi qua; 55 câu cũ nguyên văn,
nguồn/Weather giữ nguyên. 748 tests đạt, 1 bỏ qua; không là điểm nông học.
I/O: `reports/development/20261206_dialogue_work_context01/{protocol.json,
evaluation01/,dialogue_probes_protocol02.json,dialogue_probes03/,
paired_audit.json,DIALOGUE_EXAMPLES.md,tests01.xml}`.
GO offline cho phạm vi ngày đã kiểm, chưa nghiệm thu mọi NLP hoặc thay đáp án
phục vụ. **Tiếp theo: bước 4, chọn bằng chứng theo bối cảnh** đã tính; giữ
giới hạn trước thu và các việc song song, không gộp lịch nguồn, phục hồi ý
vật tư/phòng ngừa còn ngoài inventory. Không đổi Weather/E5/BGE/K.
Lệnh offline (env như bên dưới, output mới):
```powershell
python -m pipelines.development_evaluation work-context-probes --protocol reports/development/20261206_dialogue_work_context01/dialogue_probes_protocol02.json --output <new-directory>
```

**Mốc trước 06/12 — Bước 3, bối cảnh cây/công việc (Context Augmentation):**
[Kết quả đối chiếu ngày đã cung cấp và bước tiếp](reports/development/20261206_work_context01/RESULTS.md).
`schemas/chat.py` nhận thêm `FarmWorkEvent`, `FieldObservations.work_history`
và `planned_harvest_date` tùy chọn. `work_dossier.py::resolve_work_context`
đối chiếu ngày thúc đầu/lần bón trước, ngày thu dự kiến ở từng ứng viên; không
suy ngày đã bón từ tuổi, không chọn một trong các ngày mâu thuẫn. Resolver
dùng được `days_to_harvest` đã có, không đánh dấu thiếu khi dữ liệu đã đủ.
`farmer_answer.py::draft_work_answer` v4 chỉ offline, không hỏi lại ngày đã có.
`development_evaluation.py work-context-probes` so renderer cũ/mới trên bối
cảnh có kiểm soát, tách khỏi 55 câu nông dân: 6/6 kiểm hành vi qua; các cờ thiếu
sai với dữ liệu đã cung cấp giảm 11→0 (fact × trường, không phải số câu).
Hồi quy 55 câu giữ nguồn/Weather; một câu sửa gốc sau thúc đầu, 54 nguyên văn.
699 tests đạt, 1 bỏ qua; kiểm tập trung cuối 120 đạt có chồng tập, không cộng.
I/O: `reports/development/20261206_work_context01/{protocol.json,evaluation02/,
context_probes_protocol.json,context_probes01/,CONTEXT_EXAMPLES.md,paired_audit.json}`.
Chưa có UI/DB nhật ký mới, chưa nối typed context từ ghi chú hội thoại, chưa
thay chat phục vụ. **Tiếp theo vẫn bước 3:** nối các báo cáo hội thoại đúng
cây/ruộng/clock vào bối cảnh có cấu trúc; rồi **bước 4** chọn bằng chứng từ đó.
Không đổi Weather/embedding/reranking hoặc mở lại K. `AGENTS.md` yêu cầu mọi
cập nhật ghi rõ số bước, subsystem, kết quả và phụ thuộc còn lại.
Lệnh tái hiện (offline env như bên dưới, output mới):
```powershell
python -m pipelines.development_evaluation work-context-probes --protocol reports/development/20261206_work_context01/context_probes_protocol.json --output <new-directory>
```

**Mốc trước 06/12 — đối chiếu từng lịch nguồn:**
[Phương pháp, kết quả và thứ tự tiếp tục](reports/development/20261206_work_schedule_choices01/RESULTS.md).
`farmer_answer.py::_work_schedule_choices` giữ từng fact/source/version/locator,
phân biệt mốc tuổi, sau thúc đầu/sau lần bón trước, tham chiếu đợt đầu và mốc
trước thu; ghi dữ liệu còn thiếu và không nối quy trình chỉ vì cùng PDF.
Quan sát lá thật không được tự giữ nguyên cho ngày khác. `draft_work_answer`
v3 vẫn chỉ offline. Cùng 55 câu: 8 đổi so nháp trước, 47 nguyên văn; bộ nguồn,
điều kiện và Weather giữ nguyên. Tự rà delta có được/mất: phần thân tám câu
tăng 38–49 từ, **chưa thay serving hoặc tuyên bố lời đáp tốt hơn**.
687 kiểm thử đạt, 1 bỏ qua. I/O:
`reports/development/20261206_work_schedule_choices01/{protocol.json,evaluation03/,
paired_audit.json,paired_metrics.csv,review.jsonl,PAIR_EXAMPLES.md,tests02.xml}`.
Lệnh chạy offline `development_evaluation work-answer-drafts` bên dưới vẫn dùng,
với protocol mới và thư mục output mới. Bước tiếp thuộc kế hoạch hiện hành:
nối bối cảnh/lịch sử công việc để chọn đúng mốc, rồi chọn bằng chứng và kiểm
phương án; không tiếp tục nối dài lời đáp bằng các nhãn. Phạm vi không chỉ bón.

**Phạm vi lời đáp cần giữ xuyên suốt:** tưới–tiêu, bón/tưới phân, phun/dịch hại,
gieo/trồng/cấy, thu hoạch và lập lịch ứng phó nóng/mưa/gió. Sửa bón phân hiện
tại không thu hẹp sản phẩm thành trợ lý bón phân. [Ma trận yêu cầu và kiểm tra](docs/development/DEVELOPMENT_EVIDENCE_LOG.md#phạm-vi-bắt-buộc-phải-giữ-qua-mọi-lần-bàn-giao)
đã ghi ví dụ người dùng, dữ liệu cần đối chiếu và trạng thái chưa đo; `AGENTS.md`
yêu cầu đọc lại sau bàn giao context và báo phạm vi thực đo khi sửa phần chung.
Lượt ghi nhận này không chạy thêm câu, đổi model hoặc thay chat phục vụ.

**Đầu mối ghi lý do và bàn giao phát triển:**
[Nhật ký dữ liệu → khó khăn → cách sửa → bằng chứng → việc tiếp theo](docs/development/DEVELOPMENT_EVIDENCE_LOG.md).
Tài liệu này phục vụ cả tiếp tục code và viết báo cáo: phân biệt thiếu dữ liệu,
dữ liệu chưa được pipeline nối đúng, và lỗi tổng hợp lời đáp. `AGENTS.md` yêu
cầu đọc trước mỗi vòng Weather/RAG/Decision và cập nhật sau vòng có ý nghĩa;
ghi cả hồi quy, nhãn thực dùng và quyết định có thay serving hay không.
Chỉ cập nhật tài liệu/quy tắc ở lượt này, không đổi code, kho hoặc kết quả cũ.

**Bản nháp tập trung theo điều kiện công việc:**
[Kết quả sửa bảy lỗi cụ thể, cùng cohort và hai đối chứng](reports/development/20261205_work_answer_focus01/RESULTS.md).
`farmer_answer.py::draft_work_answer` v2 tách yêu cầu Weather để lập lịch khỏi
câu hỏi xác suất bệnh, loại nhánh sự kiện chưa xác nhận khỏi phương án chính,
giữ mốc lá/từng đợt bón và gom điều kiện trùng với đủ citation. Kết luận mốc
tuổi và Weather đứng trước phần đối chiếu chi tiết. Chỉ là bản nháp offline;
không đổi chat phục vụ, kho, prompt, Weather/E5/BGE.
`development_evaluation.py work-answer-drafts` nay so cả baseline đang dùng và
bản nháp trước, kiểm cùng input/hash và ghi số quay lại đúng đáp án cũ. Kết quả
55 cặp: 25 đổi, 30 giữ; **0 quay lại nguyên đáp án phục vụ**. Bảy kiểm lỗi nhắm
đúng lỗi trước qua, **681 tests đạt, một bỏ qua**. Đây chưa là bảy câu được
chuyên gia xác nhận tốt. Codex tự rà 25 cặp mới so baseline: 8 tốt hơn, 12 có
được/mất, 5 tương tự; vẫn NO-GO thay chat vì nhiều lịch bón và chi tiết dài.
I/O: `reports/development/20261205_work_answer_focus01/{protocol.json,
evaluation04/,review.jsonl,targeted_error_checks.json,PAIR_EXAMPLES.md,tests04.xml}`.
Lệnh offline (đặt `DATABASE_URL=sqlite://` chỉ import, `PYTHONPATH=backend;.`):
```powershell
python -m pipelines.development_evaluation work-answer-drafts --protocol reports/development/20261205_work_answer_focus01/protocol.json --output <new-directory>
```
**Việc còn lại trước tích hợp:** xác định lịch/đợt bón đang áp dụng hoặc hỏi đúng
thông tin để chọn lịch, xuất kết luận ngắn từ lịch đó; phục hồi thông tin vật tư/
phòng ngừa còn ngoài inventory. Đo lại cùng câu, không mở thêm khảo sát K.

**Đã đo bản nháp trả lời từ hồ sơ (05/12/2026):**
[Phương pháp, chấm từng câu và quyết định NO-GO](reports/development/20261205_work_answer_draft01/RESULTS.md).
`farmer_answer.py::draft_work_answer` là nhánh offline mới: dùng chỉ dẫn có nguồn,
giữ điều kiện/mốc tuổi, phân biệt tuổi nhập với tuổi ở ngày dự báo, xuất Weather
đa biến và ngày đối chiếu còn thiếu dữ liệu. `work_dossier.py` vẫn cung cấp bối
cảnh; chat phục vụ chưa gọi hàm nháp. Không đổi model, nguồn, prompt, E5/BGE.
`pipelines/development_evaluation.py work-answer-drafts` đọc hồ sơ/đáp án đã seal,
lưu từng cặp trước/sau, trace và metrics; không truy xuất lại, DB hoặc provider.
Cùng 55 case: **25 đổi, 30 giữ nguyên**. Tự rà soát bằng Codex trên 25 cặp đổi:
8 tốt hơn, 10 được/mất, 7 kém hơn; 30 cặp khớp hash không được coi là 30 nhãn
nội dung mới. Đây không phải chấm độc lập/chuyên gia hoặc accuracy nông học.
**674 tests đạt, 1 bỏ qua**. Quyết định **chưa thay chat** vì chọn nhánh điều kiện
chưa đúng trọng tâm và còn mất thông tin quan trọng khi giới hạn phần hiển thị.
I/O: `reports/development/20261205_work_answer_draft01/{protocol.json,
evaluation04/,review.jsonl,review_summary.json,PAIR_EXAMPLES.md,tests03.xml,RESULTS.md}`.
Sau khi đặt `DATABASE_URL=sqlite://` (chỉ import offline), `PYTHONPATH=backend;.`,
chạy vào thư mục mới:
```powershell
python -m pipelines.development_evaluation work-answer-drafts --protocol reports/development/20261205_work_answer_draft01/protocol.json --output <new-directory>
```
**Tiếp theo:** sửa bộ chọn bằng chứng theo điều kiện/sự kiện thực sự liên quan,
giữ các mốc quan trọng và loại khối Weather không phục vụ câu hỏi; so lại cùng
cohort trước khi tích hợp. Không mở thêm khảo sát Top-K hay huấn luyện Weather.

**Cập nhật hồ sơ công việc (05/12/2026):**
[Kết quả mở rộng nguồn và giữ điều kiện](reports/development/20261205_work_conditions01/RESULTS.md).
`work_dossier.py` hiện đọc hướng dẫn chăm sóc đã gắn nguồn, không chỉ bản ghi
tuổi/giai đoạn. Mỗi hướng dẫn giữ nguyên thao tác, điều kiện trước làm, chống chỉ
định, mốc tương đối và liên kết sau làm nếu metadata nguồn xác lập rõ. Không tự
biến câu hỏi nhiệt độ thành yêu cầu tưới/che, không suy chăm sóc sau bón từ tài
liệu tưới chung. `canonical_reference.py` dùng chung phần kiểm nguồn, nhưng giữ
nguyên tập dữ liệu/ranh giới kiểm của đường đọc giai đoạn cũ.
Trên cùng 50 câu development, số hồ sơ có tham khảo tăng **15→26**; nhóm 5 biến
thể tăng **4→5**. Đây là độ phủ hồ sơ, chưa phải chất lượng câu trả lời. Đáp án
hiện hành và Weather/tuổi/giai đoạn giữ nguyên **55/55**. **662 tests đạt**, một
test bỏ qua; lỗi trung gian và lý do loại nguồn được lưu, không xóa dấu vết.
38 tham chiếu môi trường đều chưa có hợp đồng đo đủ để so với forecast; chưa
thực hiện phép so ngưỡng. Quan hệ sau làm chưa được trả về trong 55 hồ sơ này.
Luồng mới vẫn là reference offline, chưa ghép vào chat phục vụ.
I/O mới: `reports/development/20261205_work_conditions01/{protocol.json,
before_sources/,evaluation03/,tests03.xml,RESULTS.md,experiment_manifest.json}`.
Sau khi đặt `DATABASE_URL=sqlite://` (chỉ hỗ trợ import offline) và
`PYTHONPATH=backend;.`, tái lập bằng:
```powershell
python -m pipelines.development_evaluation work-dossier --baseline reports/development/20261205_work_dossier01 --previous reports/development/20261205_work_dossier01/evaluation06 --output <new-directory>
```
**Bước kế tiếp có điều kiện:** hoàn thiện liên kết nguồn trước/sau công việc và
hợp đồng đo còn thiếu; rồi ghép hồ sơ thành bản nháp lời đáp, chấm hữu ích/đúng
nguồn/đúng Weather trên cùng cohort trước khi nối chat. Giữ nguyên Weather hiện
hành; không huấn luyện, đổi prompt hay chạy lại E5/BGE trong bước này.

**Mốc phát triển mới (05/12/2026):**
[Baseline offline và hồ sơ công việc có mốc nguồn/ngày ứng viên](reports/development/20261205_work_dossier01/RESULTS.md).
`backend/app/services/agronomy/work_dossier.py` là module mới cho hồ sơ reference:
tính tuổi theo ngày Việt Nam, giữ DAS/DAT/DAC, lấy khoảng thu làm dependency của
công việc, so từng cửa sổ nguồn và gắn Weather đa biến/coverage/provenance.
Không cấp quyền thao tác, chọn giờ tốt nhất hoặc sinh liều. Chưa nối module vào
chat phục vụ; model, prompt và kho không đổi. `tests/test_work_dossier.py` kiểm
hợp đồng nguồn/thời gian/Weather bằng fixture phần mềm, không phải expert gold.
`pipelines/development_evaluation.py work-dossier` đọc hai nhóm đã khóa (50 cũ,
5 biến thể người dùng), tạo baseline assembler hiện hành với Engine/Weather lưu,
ghi từng hồ sơ và metrics ngay khi xong case. Không DB/provider/model inference.
I/O: `reports/development/20261205_work_dossier01/{protocol.json,case_index.jsonl,
baseline_sources/,evaluation06/}`; 53 đáp án tổng hợp offline,2 cổng làm rõ giữ
nguyên;182 tests đạt; hồ sơ và hash đáp án tái lập khớp. Chưa chấm semantic mới.
PowerShell: đặt `DATABASE_URL=sqlite://` chỉ để import offline,
`PYTHONPATH=backend;.` rồi chạy `python -m pipelines.development_evaluation
work-dossier --baseline reports/development/20261205_work_dossier01 --output <new-directory>`.
Mốc này là baseline bất biến của lần mở rộng hồ sơ ở trên; không coi khớp tuổi
là được phép làm.

**Kế hoạch phát triển hiện hành (05/12/2026):**
[Hệ thống hỗ trợ quyết định canh tác dựa trên bằng chứng và sáu gate](docs/development/AGRO_WEATHER_DECISION_PLAN.md).
Luồng đề xuất: yêu cầu + bối cảnh cây + Weather có nguồn → truy xuất bằng chứng
theo công việc → công cụ kiểm các phương án ngày giờ → lời đáp có căn cứ.
Lý do chọn năng lực đã gắn với yêu cầu đầu ra: đúng điều kiện canh tác, giữ
ngữ cảnh nguồn, điều phối truy xuất/công cụ, kiểm lịch và dùng Weather đa biến.
Khảo sát chín lớp phương pháp gồm cả nghiên cứu canh tác 2026, adaptive/
corrective retrieval, truy xuất phân cấp/đồ thị và bộ giải ràng buộc nằm trong
cùng tài liệu, với điểm phù hợp, giới hạn và phép kiểm. Không chốt KAG hoặc
một framework duy nhất làm nền; không cài/thử toàn bộ danh sách nghiên cứu.
Mỗi lựa chọn phải trả lời cùng sáu câu hỏi về lỗi đích, bằng chứng, khả năng
chuyển giao, phương án đơn giản hơn, chi phí và dấu hiệu bác bỏ. Bảng mức bằng
chứng và ưu tiên theo nhu cầu giúp tránh chọn hoặc loại công nghệ theo gợi ý
gần nhất trong hội thoại; gate không phụ thuộc tên framework.
Tài liệu nằm trong `docs/development/`, mô tả trách nhiệm module, đầu vào/đầu ra,
cách đánh giá, lỗi dự kiến và điều kiện chốt; roadmap cũ giữ lịch sử kết quả.
Chưa thay runtime, prompt, model hay kho trong lượt lập kế hoạch này. Gate mới
đang PROPOSED. **Việc kế tiếp:** khóa manifest baseline hiện hành trên bộ đã có,
rồi hoàn thiện contract Weather và bối cảnh cây; không chạy lại model/grid cũ.
Shared scorecard: `python -m pipelines.system_evaluation run --output <new-directory>`;
so bằng `compare --before <before> --after <after> --output <new-comparison>` trong
môi trường backend chuẩn. Evaluator hẹp mới phải có trước khi nhận gate mới.

**Hiện hành — gợi ý tưới phân có điều kiện (05/12/2026):**
[Phương pháp, cùng5 câu và guard ngập/thu hoạch](reports/development/20261205_fertigation_option01/RESULTS.md).
`agronomy/farmer_answer.py` đưa phương án có thể cân nhắc trong khoảng dự báo
không mưa khi có nguồn cây và đủ phủ; gắn điều kiện lịch bón, đất không đọng nước,
mốc ngừng bón trước thu và khoảng tránh mưa của loại phân. Không gán ít mưa=ít ẩm,
không cam kết0 thất thoát, không sinh liều/hành động runtime hoặc ngưỡng mưa mới.
Thông tin ngập/thu hoạch ưu tiên kiểm trước; ngày3ở test là input, không phải cutoff.
Cùng5 request/clock/Weather/hourly/canonical:2lời tưới phân đổi,3giữ nguyên;
claims/nguồn giữ5/5; vẫn4 mm/10–15h06/12. Mỗi câu đổi tăng27 ký tự, không gọi
là accuracy hay tốiưu độ dài.991 tests/1 skip trước rút hai câu chữ;8 ca đích đạt
sau sửa chữ. Backend cập nhật,health/ready 200 và hash khớp. Không provider/model.
I/O:`reports/development/20261205_fertigation_option01/` giữ `paired_before.json`,
`paired_final.json`, `REPLAY_CODE.txt`, `comparison.json`, examples,tests,metadata.
Tái lập: đưa `REPLAY_CODE.txt` vào `docker exec -i agro-weather-backend-1 python -`,
lưu stdout mới; SQL read-only,forecast đóng băng,không ghi chat/trace.
**Tiếp theo:** thống nhất binding nguồn biểu đồ/chat và tách câu hỏi nhiều việc;
không mở thêm benchmark hoặc chạy lại Weather/E5/BGE cho chỉnh lời đáp.
Các mốc dưới là lịch sử.

**Hiện hành — sửa nhầm tưới phân thành tưới nước (05/12/2026):**
[Đúng trace người dùng,5ca trước/sau và nguồn mô hình](reports/development/20261205_fertigation_intent01/RESULTS.md).
`chat/context.py`, `canonical_reference.py`, `planning.py` và `farmer_answer.py`
nhận“tưới phân”là fertilization; vẫn giữ cả2ý khi hỏi tưới nước và bón riêng.
`presentation.py` dùng intent planner; `explanation.py` không biến tổng mưa
thành lệnh hoãn tưới cả ngày. Lượng và giờ mưa thật lên đầu câu tưới phân.
Cùng5request/clock/hourly/canonical:2ca tưới phân sửa đúng intent; lời hoãn tưới
bổ sung3→0ca. Forecast gốc4mm, mưa10–15h06/12, cao nhất3,1mmtrong12–13h.
Không gán lượng mất phân hoặc liều.3đáp án dài hơn; không coi là accuracy/dễ đọc
đã hoàn tất.984 tests/1 skip trước chỉnh layout cuối;338 tests vùng ảnh hưởng sau
chỉnh; backend cập nhật, health/ready200,6hashkhớp. Không provider/model calls.
Nguồn4mm đúng trace làOpen-Meteo (`current`); modelTCN riêng vẫn phục vụ ở
`.runtime/weather_ai_current/`, nhánhL8_neighbor_mean__M0, đầu vàoIFS; checkpoint
khai báo trong `reports/weather_ai/surface_runs/phase4b_surface18_v3_20261124/model_registry.json`.
Không trộn nguồn hoặc tự cấp nghiệm thu vận hành cho forecastAI thử nghiệm.
I/O/replay: `reports/development/20261205_fertigation_intent01/` giữ
`actual_before.json`, `REPLAY_CODE.txt`, `paired_before.json`, `paired_final.json`,
`comparison.json`, snapshots mã,tests và metadata triển khai/model. Đưa
`REPLAY_CODE.txt` vào `docker exec -i agro-weather-backend-1 python -`, lưu stdout
ở file mới; SQLread-only, Weather đóng băng, không ghi chat/trace.
**Tiếp theo:** thống nhất hiển thị và binding nguồn giữa biểu đồ/chat ở admin
và người dùng; tách câu hỏi nhiều công việc, kiểm cùng snapshot/runID.
Các mốc dưới là lịch sử.

**Hiện hành — kiểm câu hỏi bón phân cải15 ngày trên backend thật (05/12/2026):**
[Phương pháp, sáu ca và đáp án trước/sau](reports/development/20261205_fertilizer_user_case01/RESULTS.md).
RAG (`canonical_reference.py`) và Decision (`planning.py`) cùng loại bón lót
trước gieo khi cây đã có tuổi dương, kể cả chưa rõ DAS/DAT. `chat/context.py`
ghi nhận tuổi đã nhập, hỏi gốc tuổi thay vì hỏi lại và nhận từ “mai”.
`chat/service.py` hỏi loại cải cụ thể khi chưa chọn cây. Quan sát4lá thật không
còn kéo mô tả mô hình trình diễn vào câu bón phân; mốc hiển thị theo cách trồng
được ràng buộc trong packet để kiểm nguồn và replay đồng nhất.
Cùng6đầu vào/clock/Weather/canonical: bón lót sai pha2→0ca; hỏi lại tuổi2→0;
đoạn demo lạc đề1→0. Forecast thực lưu thiếu cho khoảng hỏi, không giả0mm hay
chốt được bón ngày mai. Một đáp án tăng7ký tự; chưa tuyên bố dễ đọc tối ưu.
Bộ rộng927pass/1 skip trước chỉnh SQL cuối; vùng ảnh hưởng278pass sau chỉnh;
backend đã cập nhật, health/ready200 và4hashkhớp. Không gọi provider/model,
không ghi chat/trace; truy vấn SQL read-only. Weather, E5/BGE và K giữ nguyên.
Đầu vào/ra: `reports/development/20261205_fertilizer_user_case01/` gồm
`before_probe.json`, `after_probe_final.json`, `comparison.json`, `protocol.json`,
`PROBE_CODE.txt`, `paired_examples.txt`, tests và deployment receipt. Tái lập:
đưa `PROBE_CODE.txt` vào `docker exec -i agro-weather-backend-1 python -`, lưu
stdout ở đường mới; chỉ đọc canonical/SQL, Weather/clock lấy từ snapshot đóng băng.
**Tiếp theo:** tổng hợp câu bón theo phương pháp trồng/mốc nguồn/lần bón trước,
giữ trường hợp thiếu forecast và đo lại cùng6ca; không quay về sửa nhãn thu hoạch.
Các mốc dưới là lịch sử.

**Hiện hành — chọn đúng pha công việc thay vì ghép toàn bộ tham khảo (05/12/2026):**
[`Phương pháp, năm review đủ sáu tiêu chí và ví dụ`](reports/development/20261205_task_focus01/RESULTS.md).
`task_focused_sections` trong `agronomy/farmer_answer.py` nhận câu hỏi chuẩn bị
che mưa cho ngày mai/trước mưa: giữ nguyên các khối chuẩn bị, điều kiện/safety,
Weather và thông tin đầu vào; không ghép nhánh phục hồi sau ngập hoặc nền cây
không phải việc chuẩn bị. Nếu câu hỏi/quan sát có ngập, bệnh, hư hại hoặc pha
không rõ, giữ đáp án đầy đủ. Không suy ruộng khô/khỏe từ việc không nhắc ngập.
Cùng50 câu:5 đổi/45 giữ,7 khối ngoài công việc được ghi lý do tách; toàn bộ khối
chuẩn bị và giới hạn còn lại giữ nguyên. Không áp dụng metric giữ toàn bộ public
của vòng trước cho bước chọn nhánh này. Raw all-claim contract28/45 vẫn lưu.
Codex đọc lại cả6 tiêu chí trên5 câu:30 nhận xét mới,270 outcome kế thừa; dễ đọc
42→44/50,2 lên(cải xanh07/rau muống07),0 lùi,6 vẫn yếu. Same-agent development,
không phải accuracy chuyên gia.917 tests đạt,1 skip; backend cập nhật, hash và
health/ready đã kiểm. Không gọi API/SQL/retrieval hoặc chạy Weather/E5/BGE.

```text
reports/development/20261205_task_focus01/
  protocol.json, before_sources/, after_sources/
  paired_accepted/ # đúng baseline chain, pha công việc và retained-block gates
  paired_review.jsonl, paired_six_criteria.csv, paired_readability.csv
  judge_packets.jsonl, judgments.jsonl, scored/, paired_examples.txt
  tests_accepted.xml, deployed_probe.json, RESULTS.md, manifest.json
```

Tái lập `work-reference-compare --run <saved-run> --baseline-parent <clarity-pair>
--baseline-parent <information-first-pair> --baseline-layout <compaction-pair>
--baseline-task --output <new-directory>`. `verify_preparation_selection` kiểm
độc lập đúng khối được tách và cấm mất hướng dẫn chuẩn bị hoặc điều kiện.
**Tiếp theo:** thu hoạch phải đối chiếu đúng mốc gieo/cấy/cắt, dạng rau/cách thu
và giữ cảnh báo nguồn mâu thuẫn; chưa áp quy tắc chọn nhánh mưa cho tưới/thu.
Các mốc dưới là lịch sử và giữ nguyên kết quả đã có.

**Hiện hành — đã đo và chấm lại phần rút lời tham khảo (05/12/2026):**
[`Kết quả, tám câu còn yếu và ví dụ`](reports/development/20261205_reference_compaction01/RESULTS.md).
`compact_reference_annotations` trong `agronomy/farmer_answer.py` gộp đúng nhãn
phạm vi nguồn trùng hệt, công khai nguyên văn một lần với đầy đủ citation owners;
12 cặp câu khuôn được rút theo bảng tương đương cố định, không sinh tự do.
Không bỏ nhánh chăm sóc, nguồn, số liệu, gốc tuổi hoặc điều kiện thực hiện.
Trên50 câu:17 đổi/33 giữ; tổng80.830→79.443 ký tự. Riêng8 câu yếu25.701→24.857
(-844,3,28%). Codex chấm lại17 câu:42→42/50 dễ đọc,8 vẫn FAIL,0 lùi;283 outcome
còn lại kế thừa. Đây là review AI development, không phải chuyên gia/held-out.
Phép đảo trên **public text thực tế** kiểm cả annotation+owners và các cặp từ
đã công bố:50/50 bảo toàn, không dựa riêng vào bản gốc trong trace. Raw literal
contract29/45; contract sau kiểm public/inverse45/45, hai metric ghi riêng.
915 tests đạt,1 skip; backend đã cập nhật và kiểm health/ready/code hash.

```text
reports/development/20261205_reference_compaction01/
  protocol.json, protocol_amendment.json, before_sources/, after_sources/
  paired01/, paired02/, paired_final/ # lỗi evaluator, thử gộp nhãn, bản chốt
  wording_equivalents_review.json, eight_weak_answers.csv, paired_readability.csv
  judge_packets.jsonl, judgments.jsonl, scored/, paired_examples.txt
  tests_accepted.xml, deployed_probe.json, RESULTS.md, manifest.json
```

Tái lập bằng `pipelines.development_evaluation work-reference-compare --run
<saved-system-run> --baseline-parent reports/development/20261205_farmer_clarity01/paired02
--baseline-layout reports/development/20261205_information_first01/paired_final
--baseline-information --output <new-directory>`. Parent là lớp baseline có thật,
không phải bộ câu hỏi mới. **Đóng vòng sửa nhãn/câu khuôn:** đã có lợi về độ dài,
chưa tăng số câu dễ đọc. Bước sau phải cải thiện cách tổng hợp câu trả lời theo
công việc và điều kiện nguồn, đo cả thông tin hữu ích, độ dài và đúng phạm vi;
không tiếp tục sửa từng nhãn rồi tuyên bố8 câu đã xong. Các mốc dưới là lịch sử.

**Hiện hành — trả thông tin đã biết trước, giới hạn phần chưa thể chốt (05/12/2026):**
[`Phép so và ví dụ đầy đủ`](reports/development/20261205_information_first01/RESULTS.md).
`information_first_sections` trong `agronomy/farmer_answer.py` chuyển nguyên khối
thông tin nguồn kèm điều kiện lên trước câu chưa chốt lịch/liều/thu hoạch. Với
Weather thiếu giờ, số mưa luôn đi cạnh cảnh báo phủ giờ; không suy giờ thiếu là khô.
Cùng50 câu:18 đổi,32 không đổi; mọi đoạn công khai/số/nguồn/claim/trạng thái/Engine
giữ50/50, không lọc bỏ khối nào.45/50 lời đáp có thông tin được dẫn nguồn trước/sau
(presence proxy, không accuracy);5 trường hợp còn lại không tự được điền tri thức.
Trên18 câu đổi, audit thứ tự ghi nhận0→18 có thông tin cụ thể trước phần chưa chốt;
đây là đổi vị trí thông tin đã có, không bổ sung18 sự thật hoặc chứng minh người dùng hiểu.
Codex đọc lại18 câu: dễ đọc vẫn42/50,0 lên/0 xuống;282 outcome khác kế thừa.
910 tests đạt,1 skip; đã cập nhật riêng backend và kiểm health/ready/hash.

```text
reports/development/20261205_information_first01/
  protocol.json, before_sources/, after_sources/ # phạm vi và mã trước/sau
  paired01/, paired_final/ #13 câu ban đầu, mở rộng bón phân thành18; bản chốt giữ50/50
  information_order_audit.csv, paired_readability.csv, judgments.jsonl, scored/
  paired_examples.txt, tests_accepted.xml, deployed_probe.json, RESULTS.md, manifest.json
```

Tái lập bằng `pipelines.development_evaluation work-reference-compare --run
<saved-system-run> --baseline-layout reports/development/20261205_farmer_clarity01/paired02
--baseline-clarity --output <new-directory>`. Evaluator tắt riêng lớp mới ở phía
baseline, giữ nguyên các cải tiến đã nhận. Không gọi API/SQL/retrieval/training.
**Tiếp theo:** phần nhiều nhánh của8 câu còn dài cần được xử lý từ phạm vi nguồn
và thông tin canh tác thực có; không dùng thiếu nhãn/thiếu dự báo để chặn phần có
thể trả lời. Các mốc dưới là lịch sử, Weather/K6/prompt giữ nguyên.

**Hiện hành — cách diễn đạt cho người trồng (05/12/2026):**
[`Báo cáo, ví dụ và cách đo`](reports/development/20261205_farmer_clarity01/RESULTS.md).
Đã cập nhật backend: giải thích RH/DAS/DAT/DAC/ETc/PPFD bằng tiếng Việt;
phân riêng tham khảo tưới cho cây bệnh/cây mới gieo-cấy, ruộng/vườn ươm,
đưa thông tin nền về cách che xuống sau việc cần kiểm tra. Điều kiện vẫn hiện đủ.
`farmer_terms` và `clarify_farmer_sections` trong `agronomy/farmer_answer.py`
phụ trách lớp diễn đạt; không đổi Weather/RAG retrieval/Decision/system prompt.
`pipelines/development_evaluation.py work-reference-compare` nhận thêm
`--baseline-layout <prior-paired-directory>` để so đúng bản bố cục đã nhận.
Cùng50 câu/clock/nguồn/Engine:22 đổi,28 giữ nguyên; tám kiểm bảo toàn đều50/50.
Kiểm literal cũ40/45; kiểm có phép mở rộng từ vựng công bố45/45, không gộp hai số.
Codex chấm lại22 mục dễ đọc, kế thừa278 outcome:38→42/50,4 cải thiện,0 lùi;
8 vẫn yếu. Đây là same-agent development review, không phải accuracy chuyên gia.
Tổng80.228→80.836 ký tự;905 tests đạt,1 skip symlink. Health/ready200, code hash khớp.

```text
reports/development/20261205_farmer_clarity01/
  protocol.json, before_sources/ # scope và mã trước sửa
  paired01/, paired02/ # lượt đầu NO-GO được giữ; paired02 là phép so chốt
  judge_packets.jsonl, judgments.jsonl, scored/ #22 nhận xét mới,278 outcome kế thừa
  paired_readability.csv, paired_examples.txt, readability_before_after.png
  tests_final.xml, deployed_probe.json, RESULTS.md, manifest.json
```

**Tiếp theo:** xử lý nguyên nhân nhiều nhánh và lặp ở8 câu còn khó đọc bằng
quy tắc chọn phạm vi công việc có lưu lý do giữ/bỏ, trước khi diễn đạt; không
xóa điều kiện nguồn hoặc ép tất cả thành PASS. Mốc bố cục dưới đây là lịch sử.

**Hiện hành — đã nhận bố cục chung bón phân/che mưa/thu hoạch (05/12/2026):**
[`Kết quả trước/sau, cách chấm và backend đã cập nhật`](reports/development/20261205_work_reference_layout01/RESULTS.md).
Cùng50 câu/clock/nguồn/Weather/Engine:15 câu đổi bố cục,35 giữ nguyên; mọi đoạn
công khai, điều kiện/citation, nguồn/claim và trạng thái giữ50/50. Nhóm thông tin
cần bổ sung đặt trước tham khảo; phân riêng mốc bón, trước mưa/sau ngập và mốc thu.
`organize_work_references` trong `backend/app/services/agronomy/farmer_answer.py`
chỉ chuyển nguyên khối; `agronomy/presentation.py` xuất các nhóm không lồng bullet.
Dùng nhánh phân tích công khai đã có, không đổi frontend/API/prompt/Decision.

Codex chấm lại15 câu đổi, giữ285 outcome đã có: dễ đọc32→38/50,6 cải thiện,0 lùi;
12 câu vẫn yếu. Đây là same-agent development review, không phải accuracy nông học.
Độ dài toàn bộ79.504→80.228 ký tự do thêm tiêu đề, không tuyên bố ngắn/nhanh hơn.
900 tests đạt,1 skip Windows symlink; backend đã build/recreate riêng, code hash
khớp và health/readyHTTP200. Giữ Weather baseline/K6 và mọi thí nghiệm đã chốt.

```text
reports/development/20261205_work_reference_layout01/
  protocol.json, before_sources/ # scope và mã trước sửa
  paired_final/ # so đường ghép thật, frozen Weather/Engine, không SQL/provider
  paired_readability_review.jsonl, judgments.jsonl, scored/ #15 nhận xét mới,285 outcome kế thừa
  paired_examples.txt, layout_metrics.csv, readability_before_after.png # dẫn chứng/biểu đồ màu
  tests_final.xml, deployed_probe.json, RESULTS.md, manifest.json # chốt và tái lập
```

`pipelines/development_evaluation.py` phụ trách lệnh `work-reference-compare
--run <saved-system-run> --output <new-directory>`; lệnh tính lại ledger ở báo cáo.
**Tiếp theo:** sửa ngôn ngữ kỹ thuật/nhánh ngoài trọng tâm trên đúng12 câu còn yếu,
chỉ chấm lại phần đổi; không mở grid, chạy model hoặc ghi đè kết quả cũ.

**Cập nhật rà nội dung (05/12/2026):** đã dùng Codex chấm trực tiếp **50 lời đáp
hiện tại ×6 tiêu chí =300 nhận xét**, lưu từng câu cùng lý do/quote/hash trong
[`báo cáo rà nội dung`](reports/development/20261205_answer_content_review01/RESULTS.md).
32/50 câu đạt dễ đọc,18 còn khó đọc; chủ yếu bón phân–che mưa–thu hoạch. Có4 nhận
xét source-support và2 applicability chưa xác minh, giữ riêng với các mục không
áp dụng. Đây là AI review cùng agent phát triển trên development, không phải
accuracy chuyên gia; không gộp với điểm GPT-OSS-20B hoặc bộ281×10 cũ.
`pipelines/development_evaluation.py` tiếp tục phụ trách validate/ghi/tổng hợp
nhận xét; không có module mới. `judge_packets_complete.jsonl` là đầu vào chấm,
`judgments.jsonl` là50 nhận xét đã lưu, `scored/` chứa CSV/summary; biểu đồ màu
PNG/SVG nằm cùng thư mục. Dùng lệnh `development_evaluation score` trong báo cáo
để tính lại từ ledger vào output mới, không chấm lại hoặc gọi provider.
Luồng Weather+RAG+Farm Context→Decision giữ nguyên; không sửa mã ứng dụng, DB,
prompt, K6 hay chạy lại model. **Tiếp theo:** một thay đổi chung ở lớp ghép lời
đáp cho ba công việc trên, so cùng50 câu và giữ claim/điều kiện/gốc mốc. Chưa
tuyên bố đã sửa18 câu hoặc tăng chất lượng trước/sau ở lượt rà này.

**Hiện hành: đã nghiệm thu thành phần trên PostgreSQL và cập nhật backend đang chạy (05/12/2026).**
[`Kết quả nghiệm thu, phiên bản phép kiểm và backend thực tế`](reports/development/20261205_runtime_acceptance01/RESULTS.md).

Luồng giữ nguyên: **Weather + Agricultural RAG + Farm Context → Decision → lời đáp
có dẫn nguồn**. Đã khởi động lại các container dữ liệu hiện có, dùng môi trường
backend Python3.12/SQLAlchemy2/psycopg3 để chạy **100 lượt RAG +450 lượt Decision**
trong transaction PostgreSQL **READ ONLY**; snapshot tri thức trước/sau không đổi.
Không gọi API/LLM, chạy E5/BGE, train Weather hoặc tạo hội thoại trong benchmark.

Bộ kiểm kỹ thuật sau đối chiếu phiên bản đạt: **48/48 packet nguồn** qua kiểm toàn
bộ claim/điều kiện/citation, không có lỗi thực thi hoặc lỗi kỹ thuật còn lại. Hai
ca làm rõ loài/mốc không nằm trong mẫu số48. Kết quả v2 ban đầu có11 false flag do
đòi nguyên đoạn liền nhau được giữ bất biến; v3 cho phép tách/gộp có giữ nguồn và
phân biệt câu scope-only. `recheck` chỉ đọc lại kết quả cũ, không chạy lại550 lượt.
Khi so mốc04/12, metric đổi nghĩa bị loại riêng; không gọi đây là tăng accuracy.

**Backend phục vụ đã được build/cập nhật sang code mới**, checksum các tệp chính
khớp workspace; `/health` và `/ready` đều HTTP200, PostgreSQL/Redis sẵn sàng.
**51 test evaluator liên quan đạt**; đợt sửa ứng dụng trước có507 test đạt, không
cộng hai phạm vi thành số test độc lập. Weather baseline, K6 phục vụ và prompt giữ
nguyên. Năm metric độ trễ p95 của lượt mới cao hơn mốc04/12; không tuyên bố nhanh hơn.
Các metric chất lượng thiếu nhãn độc lập vẫn NOT_AVAILABLE.

```text
pipelines/knowledge/agronomy_evaluation.py # source projection v3: mọi claim/điều kiện hiển thị, source membership và scope-only có kiểm
pipelines/system_evaluation.py # run SQL chỉ đọc; recheck kết quả cũ; compare cùng cohort và loại metric đổi nghĩa
tests/test_system_evaluation.py # không chấp nhận đổi số/gốc/phủ định, mất claim/source hoặc chỉ giữ trong trace
reports/development/20261205_runtime_acceptance01/
  protocol.json, current/ # code/case khóa và550 kết quả SQL gốc, giữ NO-GO của check v2
  rechecked/ # check v3,80 metric và tham chiếu raw Decision gốc;0 lần SQL mới
  comparison/ # so baseline04/12:46 metric không đổi,28 chưa đo,1 loại,5 p95 cao hơn
  deployed_backend_probe.json, tests.xml # code thực sự phục vụ, HTTP200 và51 tests
  RESULTS.md, artifact_verification.json, manifest.json # kết luận, giới hạn và checksum
```

```powershell
# Dùng môi trường backend khóa cùng PostgreSQL; output mới, không ghi đè:
python -m pipelines.system_evaluation run --output reports/system_evaluation/<new-run>
python -m pipelines.system_evaluation recheck --run <saved-run> --output <new-recheck>
python -m pipelines.system_evaluation compare --before <compatible-baseline> --after <new-run-or-recheck> --output <new-comparison> --record-incompatible-metrics
```

Nghiệm thu môi trường Docker/PostgreSQL của đợt trước đã hoàn tất trong phạm vi
thành phần và readiness. Không cần chạy lại Kaggle, chấm AI hoặc sửa diễn đạt nhỏ
để kết thúc đợt này. Chưa kiểm tải/HTTP chat đầy đủ hoặc tạo nhãn chuyên gia; những
việc đó không được suy ra từ550 lượt kỹ thuật. Báo cáo Word chưa sửa trong lượt này.
Các trạng thái “Docker chưa sẵn sàng” bên dưới là lịch sử, không phải tình trạng hiện tại.

## Mốc trước: chốt development và phương án toàn dự án

**Đã hoàn tất: chốt đợt hoàn thiện lời đáp v8 và phương án toàn dự án (05/12/2026).**
[`Báo cáo tổng hợp, bảng chốt bảy nhóm và giới hạn`](reports/development/20261205_release_completion01/RESULTS.md).

Luồng hiện tại: **Weather + Agricultural RAG + Farm Context → Decision → lời đáp có
dẫn nguồn**. Cây/tuổi sau gieo–cấy hoặc quan sát được đối chiếu giai đoạn có nguồn;
tài liệu điều kiện/chăm sóc có thể đến từ nguồn khác và không bắt buộc có tuổi.
Giữ mốc bón/thu và điều kiện từng nguồn; không suy lịch, liều hay trạng thái ruộng
từ nhãn giai đoạn hoặc mưa dự báo.

Đợt này đã hoàn thiện phần ghép: gộp điều kiện trùng nguyên văn cùng mọi citation,
giữ nguyên mốc khác nhau, sửa ngắt dòng PDF/CRLF và dấu câu/chữ hoa, giữ giải thích
stage một lần và không chèn stage vào câu chỉ hỏi Weather. **Cùng50 development:**
20 đáp án thay đổi,30 giữ nguyên; dòng điều kiện trùng **11→0**, tổng ký tự
**80.718→79.504**, không câu nào dài hơn. Nguồn/claim IDs, điều kiện và citation,
trường còn thiếu, Weather/Engine giữ50/50 theo các phép kiểm phần mềm. **507 test đạt**.
Không coi đây là50/50 đúng nông học, held-out accuracy hoặc điểm dễ đọc mới.

**Đã chốt phương án:** Weather giữ baseline (ablation mưa không được promote);
kho/stage giữ nguồn/phạm vi đã kiểm; E5/chunking/retrieval giữ kết quả đã chạy;
K6 phục vụ giữ nguyên, K10 chỉ là lựa chọn nghiên cứu trong phép đo cũ; BGE và
prompt không được promote từ chỉ số thiếu đối chứng đáp án cuối; nhận bộ ghép v8.
Các nhãn AI cũ và trường chưa đo giữ mẫu số/backend riêng, không chấm lại để đổi kết luận.

**Đợt sửa development đã đóng.** Shared scorecard được thử lại nhưng local lỗi
`NoSuchModuleError`; môi trường backend chuẩn nằm trong Docker, hiện daemon không
kết nối được. Chưa nghiệm thu PostgreSQL/Docker/HTTP vận hành; không lấy replayoffline
thay kết quả này. Công việc còn lại là nghiệm thu trên môi trường chuẩn khi sẵn sàng,
không phải mở tiếp một vòng sửa nhỏ, Top-K, API hay Kaggle. Chưa sửa Word trong đợt mã này.

```text
backend/app/services/agronomy/farmer_answer.py # source_wording_v8: nhóm điều kiện chính xác/citation ledger, ngắt dòng, stage không lặp
backend/app/services/agronomy/canonical_reference.py # stage có nguồn, lọc phạm vi và giữ gốc mốc tưới/bón; giữ từ mốc trước
pipelines/development_evaluation.py # answer-completion: cùng50, điều kiện/citation/material words/state/độ dài, CSV+manifest
tests/test_farmer_answer.py # không gộp phủ định/sai mốc/nguồn lạ, idempotent, stage và Weather trực tiếp
reports/development/20261205_release_completion01/
  protocol.json, before/ # toàn bộ50 đáp án/code trước sửa, input hashes và gate
  release_replay/ # lấy nguồn và ghép đáp án cuối với Weather/Engine đã lưu
  release_comparison/, source_comparison/ # phép kiểm và CSV từng câu; giới hạn được ghi riêng
  checks/, source_snapshot/ #507 test, kiểm checksum, mã/protocol cuối
  system_scorecard/ # lỗi môi trường thật, không tạo score thay thế
  RESULTS.md, adoption_decision.json, manifest.json # đầu mối tổng hợp và quyết định
```

```powershell
$env:DATABASE_URL='sqlite://'
python -m pipelines.development_evaluation stage-context-replay --output reports/development/<new-release-replay>
python -m pipelines.development_evaluation answer-completion --before reports/development/20261205_release_completion01/before --after reports/development/<new-release-replay> --output reports/development/<new-release-comparison>
```

SQLite chỉ phục vụ importoffline; nghiệm thu shared scorecard cần backend chuẩn
SQLAlchemy2/psycopg và PostgreSQL, không dùng biến SQLite cho phép đo đó. Giữ output
cũ bất biến. Các mục dưới là lịch sử; những dòng “bước tiếp theo” trong đó không
mở lại công việc đã chốt ở báo cáo tổng hợp này.

## Mốc trước: hiện mốc tưới/bón và điều kiện nguồn

**Đã hoàn tất: hiện rõ mốc tưới/bón và gắn điều kiện với nguồn (05/12/2026).**
[`Phương pháp, kết quả và bước tiếp`](reports/development/20261205_care_timing_results01/RESULTS.md).

Luồng: **cây + tuổi/quan sát → stage có nguồn → truy xuất đúng công việc/phạm vi →
Weather + Farm Context + Decision → lời đáp có citation**. Đã kiểm toàn bộ **58 dòng
GENERAL tưới/bón, 51 evidence** của năm cây. Nguồn chăm sóc không bắt buộc có tuổi;
mốc sau lần bón trước, trước thu hoạch, DAS/DAT/DAC và số lá giữ riêng.

`care_timing_reference` đọc mốc đã có cấu trúc và hiện cạnh điều kiện của nguồn,
không tính ngày phải tưới/bón hoặc liều. Điều kiện tưới không còn gom thành một
danh sách cuối đáp án. Bản chiếu cùng action/citation/phạm vi được gộp điều kiện
trùng, giữ mọi claim ID; các nguồn hoặc action khác nhau giữ riêng.

**Phép đo:** chín hợp đồng hiển thị mốc **1/9 → 9/9**; điều kiện ở đúng block nguồn
**33/53 → 53/53** dòng có điều kiện. Đây là kiểm phần mềm trên đoạn thật, không phải
expert accuracy. Protocol v2 sửa một cách đếm quá chặt sau lần đo đầu, ghi rõ parent
hash và lý do; cải cúc vốn đã hiện đúng gốc mốc là đối chứng, không nhận là cải thiện mới.
Cùng **50 câu development**: 10 đáp án đổi, 40 giữ nguyên; đoạn được chọn và nguồn
công khai **50/50 giữ nguyên**, Weather/Engine guards giữ nguyên. **484 test đạt**.
Nhóm 10 đáp án dài trung bình 2.235,4→2.412 ký tự; chưa chứng minh chất lượng nông học
tăng hoặc lời đáp gọn hơn. Weather giữ baseline đã chốt, K6/prompt giữ nguyên.

```text
configs/development_care_timing_v1.json # 58 dòng/51 evidence, baseline/hash, 9 hợp đồng trước sửa ứng dụng
configs/development_care_timing_v2.json # sửa tiêu chí đo một đối chứng; parent hash và thời điểm công khai
backend/app/services/agronomy/canonical_reference.py # đọc mốc cấu trúc, giữ gốc/nhánh, gắn điều kiện và gộp bản chiếu trùng chính xác
pipelines/development_evaluation.py # care-timing-audit: source chain/section hash, render trước/sau, CSV và manifest
tests/test_canonical_chat.py # mốc sai/thiếu/xung đột, không lấy số thô làm lịch, điều kiện/citation/claim ID giữ nguyên
reports/development/20261205_care_timing_before01/ # baseline code và toàn bộ 58 dòng trước sửa
reports/development/20261205_care_timing_audit03/ # 51 ngữ cảnh nguồn, 58 render trước/sau, 9 hợp đồng và code/hash
reports/development/20261205_care_timing_after02/ # replay cuối cùng 50 câu với Weather/Engine lưu
reports/development/20261205_care_timing_comparison02/ # so với stage_care_after02, giữ cohort/clock/kho
reports/development/20261205_care_timing_validation03/ # 484 test và kiểm artifact
reports/development/20261205_care_timing_results01/ # báo cáo, độ dài 50 đáp án, quyết định và manifest
```

```powershell
$env:DATABASE_URL='sqlite://'
python -m pipelines.development_evaluation care-timing-audit --output reports/development/<new-care-timing-audit>
python -m pipelines.development_evaluation stage-context-replay --output reports/development/<new-care-timing-after>
python -m pipelines.development_evaluation stage-context-compare --before reports/development/20261205_stage_care_after02 --after reports/development/<new-care-timing-after> --output reports/development/<new-care-timing-compare>
```

Output cũ bất biến; SQLite chỉ phục vụ import offline. Lượt này không đo live SQL/HTTP
(kết nối PostgreSQL còn thiếu như hồ sơ trước), không gọi API, chạy E5/BGE hoặc training.
**Tiếp theo:** rút gọn điều kiện lặp ở lớp ghép lời đáp, ưu tiên 10 đáp án vừa đổi,
đo trên cùng 50 câu về độ dài/lặp và giữ mốc, citation, thông tin cần bổ sung. Không
lược điều kiện chưa hiểu hoặc lấy số thô trong tài liệu để tự tạo lịch. Chưa sửa Word.

## Mốc trước: kiểm điều kiện nguồn chăm sóc

**Đã hoàn tất: kiểm điều kiện nguồn chăm sóc và sửa bộ lọc (05/12/2026).**
[`Phương pháp, phép đo trước/sau và bước tiếp`](reports/development/20261205_stage_care_results01/RESULTS.md).

Luồng hiện tại: **cây + tuổi sau gieo/cấy hoặc quan sát → giai đoạn có nguồn →
chọn tài liệu theo công việc và điều kiện áp dụng → ghép Weather + Farm Context +
Decision → lời đáp có dẫn nguồn**. Tài liệu chăm sóc không bắt buộc có tuổi cây;
nhãn giai đoạn giống nhau giữa hai tài liệu chưa đủ để xác nhận chúng tương đương.

Đã duyệt toàn bộ **13 cặp ứng viên stage–chăm sóc**, dùng 9 evidence đích:
6 cặp che nắng cho cây mới trồng, 3 tiêu chí chọn cây giống, 2 tiêu chí đem cấy,
2 cặp khác hệ trồng. Giữ điều kiện của từng nguồn; không tự tạo mốc tuổi hay ngưỡng
nhiệt độ. Bộ lọc giờ phân biệt **mới trồng với tuổi cây**, **chọn cây giống khỏe với
chẩn đoán sâu bệnh**. Câu nêu rõ vừa cấy có thể nhận tham khảo che nắng có điều kiện,
không cần tự gán stage hoặc ghi sự kiện đó thành quan sát hiện trường.

**Đánh giá:** cùng hai đoạn nguồn thật và năm hợp đồng thành phần: 1/5 → 5/5 đạt,
không hồi quy. Đây là kiểm phần mềm do Codex soạn sau đọc nguồn và triển khai,
không phải năm câu hỏi nông dân độc lập hay nhãn chuyên gia. Cùng **50 câu development
cũ**, so với mốc stage context: nguồn và đáp án **50/50 giữ nguyên**, Weather/Engine
guards giữ nguyên, stage/citation 2→2. **472 test đạt**. Chưa chứng minh chất lượng
đáp án nông học tăng; không chuyển các cặp này thành tương đương stage tự động.

```text
configs/development_stage_care_v1.json # toàn bộ 13 cặp, data hash, phạm vi khóa trước sửa
configs/rag_sources/development_stage_care_review_v1.json # nhận xét nguồn, locator/version, điều kiện giữ/bỏ; không phải serving allowlist
configs/development_stage_care_contracts_v1.json # 5 hợp đồng thành phần, 2 đoạn thật, baseline module/hash; ghi rõ thời điểm tạo
backend/app/services/agronomy/canonical_reference.py # nhận diện vai trò đoạn, kiểm mới trồng/chọn giống, qualifier cạnh nguồn
pipelines/development_evaluation.py # stage-care-review/contracts và replay/compare cùng 50 câu
tests/test_canonical_chat.py # ngữ cảnh mới trồng, phủ định/kế hoạch, chọn cây/chọn thuốc và hồi quy cũ
reports/development/20261205_stage_care_review03/ # kết quả duyệt 13 cặp + ngữ cảnh nguồn/hash
reports/development/20261205_stage_care_contract_check03/ # bảng 5 phép kiểm trước/sau
reports/development/20261205_stage_care_after02/ # replay nguồn/lời đáp với Weather/Engine lưu
reports/development/20261205_stage_care_comparison02/ # so cùng 50 với stage_context_after04
reports/development/20261205_stage_care_validation03/ # 472 test và kiểm checksum
reports/development/20261205_stage_care_results01/ # báo cáo, quyết định và manifest
```

```powershell
$env:DATABASE_URL='sqlite://'
python -m pipelines.development_evaluation stage-care-review --output reports/development/<new-care-review>
python -m pipelines.development_evaluation stage-care-contracts --output reports/development/<new-care-contracts>
python -m pipelines.development_evaluation stage-context-replay --output reports/development/<new-care-after>
python -m pipelines.development_evaluation stage-context-compare --before reports/development/20261205_stage_context_after04 --after reports/development/<new-care-after> --output reports/development/<new-care-compare>
```

Dùng thư mục mới, giữ output cũ. SQLite chỉ phục vụ import offline; shared scorecard
SQL/HTTP còn phụ thuộc kết nối PostgreSQL đã ghi ở hồ sơ trước. Không gọi API, chạy
lại E5/BGE hoặc huấn luyện Weather. Weather giữ baseline đã chốt, K6 và prompt giữ nguyên.

**Tiếp theo:** rà điều kiện tưới và mốc bón trong nguồn **GENERAL hiện có của cả năm
cây**. Phân biệt sau gieo/cấy, sau lần bón trước, trước thu hoạch và quan sát cây;
không đổi mốc bón thành tuổi sinh trưởng. Sửa extraction/filter nếu nguồn đã có,
chỉ thu thêm khi thiếu thật; đo cùng ngữ cảnh và ghi cả điều kiện sai/thiếu. Không
coi thiếu cặp cùng nhãn stage là thiếu mọi dữ liệu tưới/bón. Chưa sửa Word.

## Mốc trước: nối giai đoạn có nguồn vào truy xuất

**Đã hoàn tất: nối giai đoạn có nguồn vào truy xuất và lời đáp (05/12/2026).**
[`Phương pháp, kết quả và bước tiếp`](reports/development/20261205_stage_context_results01/RESULTS.md).

Luồng reference hiện tại: **ngữ cảnh cây/tuổi có mốc hoặc hình thái → resolver
có nguồn → effective stage + công việc → canonical retrieval → ghép Weather
và SQL Decision khi cần → lời đáp**. Giữ stage người dùng nêu tách khỏi stage
suy được; không ghi đè request để biến ước tính thành xác nhận. Nguồn điều kiện/
chăm sóc không bắt buộc có tuổi. Nhãn stage trùng ở nguồn khác chỉ chọn tài liệu
tham khảo có điều kiện, chưa chứng minh tương đương định nghĩa hoặc cho phép
thao tác. Kiểm mốc tuổi, phương pháp, giống, sự kiện mới trồng và hệ canh tác;
chưa suy được vẫn giữ tài liệu chăm sóc chung. Nếu nhãn của Engine khác, ghi rõ
cần đối chiếu; không ghi đè kết quả Engine. Citation canonical/Engine được ghép theo alias
định danh đã ghi để không hiển thị trùng; không gộp theo URL hoặc tên gần giống.

**Cùng 50 development: hai ngữ cảnh có căn cứ suy stage được truyền vào truy
xuất 0→2; dẫn nguồn giữ 2→2 sau đối chiếu ID alias; cùng 50 tập đoạn được chọn giữ nguyên, hai đáp án thêm
thông tin stage. Weather/Engine/response guards giữ nguyên. 460 test đạt.**
Hai ngữ cảnh là cải xanh 12 DAS từ cùng một fact quan sát nhóm rau cải; không
phải hai thực nghiệm độc lập, accuracy hoặc cải thiện chất lượng canh tác.
Phần 48 ngữ cảnh còn lại không được tự gán stage. Replay dùng Weather/Engine
lưu trữ, chưa phải kiểm SQL/HTTP đang chạy. Không gọi API/E5/BGE hoặc training.

[`Audit trước sửa`](reports/development/20261205_stage_chain_results01/RESULTS.md)
đã kiểm 2.684 facts và 3.221 liên kết định danh: 14 khai báo tuổi–stage, 20 định
nghĩa hình thái nhưng chưa có khoảng tuổi xác minh để chia trọn các giai đoạn.
Bản sửa nối thông tin đã có, không tự tạo khoảng tuổi hoặc sửa dữ liệu nguồn.

```text
configs/development_stage_context_v1.json # frozen50, source audit, data hashes, primary measure and guards
backend/app/services/agronomy/canonical_reference.py # bound lifecycle projection, resolver context, scope filtering, stage citations
backend/app/services/chat/service.py # keep stage note after formatting; disclose different Engine stage labels
pipelines/development_evaluation.py # stage-context-replay/compare and previous stage-chain-audit
tests/test_canonical_chat.py # cross-source/no-age target, age origins, scope, provenance, formatter and Engine discrepancy
tests/test_development_evaluation.py # paired population/clock and missing-citation/regression checks
reports/development/20261205_stage_context_before01/ # frozen before code and50 traces
reports/development/20261205_stage_context_after04/ # final50 after; only changed responses copied
reports/development/20261205_stage_context_comparison03/ # per-case measures, decision, manifest
reports/development/20261205_stage_context_validation07/ # final460 tests
reports/development/20261205_stage_context_results01/ # methods, measured limits and next stage
```

```powershell
$env:DATABASE_URL='sqlite://'
python -m pipelines.development_evaluation stage-context-replay --output reports/development/<new-stage-context-after>
python -m pipelines.development_evaluation stage-context-compare --before reports/development/20261205_stage_context_before01 --after reports/development/<new-stage-context-after> --output reports/development/<new-stage-context-compare>
```

Giữ output cũ; SQLite chỉ phục vụ import offline. Bước tiếp theo là duyệt
định nghĩa/phạm vi của các liên kết stage–chăm sóc thật sự hữu ích cho tưới,
bón, nóng/mưa hoặc phun; chỉ bổ sung dữ liệu cho mắt xích thiếu thật. Không
quay lại tìm ngưỡng nảy mầm chỉ để lấp bảng. K6, prompt và Weather baseline giữ
nguyên. Shared scorecard còn phụ thuộc kết nối PostgreSQL đã ghi ở hồ sơ router.

## Mốc trước: bản sửa phân luồng câu hỏi

**Đã hoàn tất: sửa phân luồng câu hỏi và chọn nguồn (05/12/2026).**
[`Phương pháp, kết quả và bước kế tiếp`](reports/development/20261205_task_router_results02/RESULTS.md).
`question_plan` phân biệt tuổi/tưới, giờ/gió, thu rau/thu hoạch, loại phân,
phương pháp gieo/cấy và phun thuốc/phân bón lá/nước/chưa rõ. Câu chưa rõ hỏi
đúng thông tin cần bổ sung, không mặc định lấy tài liệu gieo hoặc dùng bón gốc
làm hướng dẫn phun lá. Predicate chat dùng cùng phân luồng; câu hỏi định phun gì
được giữ trong đáp án sau formatterWeather và publicfollow-up/missingfields. Khi hỏi nhiều việc,
không lấy đối tượng của phần bón để đoán chất phun; giữ nguồn cho phần tưới/bón
độc lập đã rõ, hỏi riêng phần phun còn thiếu.

**Cùng48 development:34→48 đạt hợp đồng phân luồng,0hồi quy. Cùng50: packet,
đáp án/citation,Weather vàEngine lưu trữ giữ nguyên. 514 test đạt.** Nhãn48 là
hợp đồng phần mềm do agent soạn trước sửa, không phải accuracy nông nghiệp,
nhãn chuyên gia hoặc test độc lập. Replay50 lấy nguồn lại nhưng dùngWeather/
Engine đã lưu, không chứng minh liveSQL/HTTP. ScorecardPostgreSQL đã thử nhưng
chưa chạy được: lỗi driver runtime rồi lỗi mở kết nốiDB; không có số đo toàn
hệ thống mới. Chỉ giữ kết quả kiểm hẹp đã hoàn tất, không gọi là nghiệm thu release.

Luồng giữ nguyên: **cây+tuổi sau gieo/cấy → giai đoạn có nguồn → điều kiện/chăm
sóc + công việc đang hỏi → Weather → Decision → lời đáp**. Không đổi bộ suy giai
đoạn, dữ liệu,systemprompt,K6,E5/BGE hayWeather model; không gọiAPI/training.
Bước tiếp theo là rà chuỗi liên kết tuổi–giai đoạn–điều kiện/chăm sóc giữa các
nguồn hiện có cho năm cây, rồi mới xác định gói dữ liệu cần bổ sung. KhiDBsẵn
sàng, kiểm scorecardSQL đầy đủ trên snapshot tương thích. Chưa sửaWord.

```text
configs/development_task_router_v1.json #48 hợp đồng/inputhash/baseline/chiều đo khóa trước sửa
backend/app/services/agronomy/canonical_reference.py #question_plan,source routing/guard,mơ hồ không giả thành một task
backend/app/services/chat/service.py #predicate tưới chung; câu làm rõ hiển thị cùngWeather và follow-up
pipelines/development_evaluation.py #routing_contract_metrics,task-router-compare;50 regression từ nguồn mới/Engine lưu
tests/test_canonical_chat.py #ý định/câu mơ hồ/source scope/formatter vớiDBWeatherfixture
tests/test_development_evaluation.py #contract population/hash,falsepositive,clarification và metric thiếu mẫu số
reports/development/20261205_task_router_after04/ #48 probe cuối, không đụngvalidation/test
reports/development/20261205_task_router_comparison04/ #before/after topics,50hashguards; chỉ lưu đáp án đổi
reports/development/20261205_task_router_validation06/ #514 testpass cuối, log kiểm lỗiformatter trước ởvalidation04
reports/development/20261205_task_router_results02/ #phương pháp,quyết định/giới hạn và bước tiếp
```

```powershell
$env:DATABASE_URL='sqlite://'
python -m pipelines.development_evaluation user-task-audit --output reports/development/<new-probes>
python -m pipelines.development_evaluation task-router-compare --after reports/development/<new-probes> --output reports/development/<new-compare>
```

Dùng thư mục mới. SQLite chỉ phục vụ import offline, không giả runPostgreSQL.
Các mốc dưới là lịch sử, phần“chưa sửa mã” trong audit cũ đã được thay bởi mốc này.


**Làm rõ nguyên tắc ghép tri thức (05/12/2026):** mỗi tài liệu có thể đóng góp
một phần, không bắt buộc có cả tuổi/giai đoạn/nhiệt độ/RH. NguồnA định nghĩa
giai đoạn có thể nối nguồnB nêu điều kiện ở giai đoạn tương ứng mà không có
tuổi, nếu định nghĩa/phạm vi phù hợp và giữ được citation của cả hai nguồn.
Tuổi là một cách nhận giai đoạn; hình thái có nguồn là cách khác. Không ghép
chỉ vì cùng gọi“giai đoạn2”, không chép tuổi củaA như thểB đã công bố. Nguồn
chung vẫn có thể dùng làm tham khảo đúng phạm vi; chưa rõ ánh xạ không biến
thành kết luận chắc chắn cho ruộng. Chi tiết và cách kiểm trong
[`nguyên tắc liên kết nguồn`](docs/development/DEVELOPMENT_ROADMAP.md#nguyên-tắc-dữ-liệu-liên-kết-bằng-chứng-giữa-các-tài-liệu).
Lượt làm rõ này chỉ cập nhật thiết kế, không đổi mã/model phục vụ hoặc kết quả đo.

**Mốc audit trước khi sửa: chọn việc phát triển từ công việc người trồng (05/12/2026).**
[`Rà nhu cầu, lỗi chọn nguồn và phương pháp làm tiếp`](reports/development/20261205_user_tasks_results01/RESULTS.md).
Đã đối chiếu bộ50 với16 nhóm farmer-answer và chạy48 câu development có sẵn
qua canonical source router. Không gọiAPI/model, chạyE5/BGE, sinh đáp án mới
hoặc chấm validation/test. Có12 nhận xét source-route với quote/hash: nhầm
“tuổi”/“tưới”, thiếu “thu rau”, “loại phân” rơi sang gieo, câu phun thiếu đối
tượng, giai đoạn lẫn phương pháp trồng, fallback chung sang tài liệu gieo.
Đây là probe tầng chọn nguồn, không suy12/48 là tỷ lệ sai của đáp án cuối.
**29 test evaluator đạt. Mã serving và tri thức chưa thay đổi ở lượt audit này.**

Luồng: Weather + RAG + Farm Context → Decision → diễn đạt → giao diện.
**Thứ tự tiếp theo đã điều chỉnh:** nhận đúng việc/đối tượng/kiểu hỏi/thời gian,
ngữ cảnh và điều chưa biết → rà bằng chứng theo việc → chỉ bổ sung nguồn còn
thiếu → đo lại đầu ra kết hợp. Không tự lấy khoảng thiếu trong50 câu làm ưu
tiên nông dân; chưa có thống kê sử dụng thực tế. Nảy mầm là một căn cứ cho gieo
hạt, không thay tưới/bón/phun/cấy và không tự đứng đầu backlog.

```text
configs/development_user_tasks_v1.json #9 task contracts/16 family mappings; ngân sách0/splitdevelopment
pipelines/development_evaluation.py # user-task-audit: chỉ48 câu development, source router và inventory, không sinh điểm accuracy
tests/test_development_evaluation.py # chặn dùng validation/test, bỏ family, lệch mapping/split
reports/development/20261205_user_tasks_audit01/ #48 probes, source inventory/task requirements, code/config/hash
reports/development/20261205_user_tasks_results01/ # phương pháp,12 findings, quyết định thay thứ tự ưu tiên
reports/development/20261205_user_tasks_validation01/ #29 tests đạt
```

```powershell
$env:DATABASE_URL='sqlite://'
python -m pipelines.development_evaluation user-task-audit --protocol configs/development_user_tasks_v1.json --output reports/development/<new-task-audit>
```

Bước sửa kế tiếp là một ứng viên hiểu câu hỏi, khóa nhãn task/đối tượng/kiểu
hỏi/unknown trước sửa, so cùng48 và50 hồi quy; chưa dùng family label làm gold
ý định cho câu đứng riêng. Tiếp đó mới chọn can thiệp dữ liệu theo căn cứ thiếu
của tưới/bón/phun/gieo-cấy/thu/sau mưa. Giữ nguồn/đánh giá cũ khi đúng hash.
Weather giữ baseline theo ablation3seed/51epoch đã xong, không chạy lại cell
runtime cũ. Top-K giữK6, không gọi tối ưu: audit109 claim trước cho thấy K5–10
cùng packet/đáp án trên50 câu. Kết quả role nguồn và đọc hiểu giữ riêng, không
thành accuracy chuyên gia. Chưa sửa Word. Xem
[`roadmap`](docs/development/DEVELOPMENT_ROADMAP.md) để theo dõi việc tiếp theo.
Các mốc bên dưới là lịch sử; ưu tiên bổ sung nảy mầm trước đây đã được thay đổi.

**Đã hoàn tất vòng sửa năm câu khó đọc (05/12/2026):**
[`phương pháp, kết quả và các ca đã đóng`](reports/development/20261205_task_groups_results01/RESULTS.md).
Tách dự báo/chăm sóc/số liệu chưa đủ định nghĩa và nhánh chỉ dùng khi đã quan
sát ngập; gắn điều kiện đúng đoạn tưới, gom cảnh báo lặp, phân nhóm cải canh/cải
bẹ. Đổi tên hiển thị của đúng PDF Hưng Yên tổng hợp nhiều cây, giữ nguyên metadata
canonical và locator. **305 kiểm thử đạt**; không API, E5/BGE hoặc Weather training.

Cùng50 câu development: dễ đọc theo cùng Codex **45→50/50**, không PASS→FAIL.
Có9 thân đáp án đổi,27 ca chỉ đổi tên trong phần nguồn,14 giữ nguyên toàn văn.
Đây là nghiệm thu đọc hiểu trên bộ đã dùng để sửa, không phải accuracy chuyên
môn, đánh giá độc lập hoặc test mới. Thân tăng61ký tự; tổng kèm nguồn giảm379ký tự.
Không tuyên bố đã rút ngắn mọi câu. Canonical nguồn/claim IDs, số, citation và
Weather/Engine giữ nguyên; public SourceCitation.title chỉ đổi đúng luật pin phiên bản.

```text
configs/development_task_groups_v7.json # khóa nhóm sửa nội dung trước sửa
configs/development_task_groups_v8.json # bổ sung nhãn nguồn trước áp dụng metadata hiển thị
backend/app/services/agronomy/farmer_answer.py # grouping tác vụ, điều kiện gắn đúng khối, exact wording ledger
backend/app/services/agronomy/presentation.py # nhãn mô tả đúng PDF/phiên bản, render nguồn/ghi chú
backend/app/services/chat/service.py # public SourceCitation dùng cùng nhãn hiển thị
pipelines/development_evaluation.py # paired guard; opt-in title projection, vẫn chặn đổi URL/locator/version
tests/test_farmer_answer.py # ngập đã quan sát, mốc tuổi, hạn chế lạ, không áp dụng nhầm
tests/test_advice_presentation.py # title pin theo ID/version/URL, metadata gốc không đổi
tests/test_development_evaluation.py # comparator mặc định nghiêm, title hợp lệ và drift bị chặn
reports/development/20261205_task_groups_after04/ #50 đáp án và source snapshots cuối
reports/development/20261205_task_groups_review01/ #9 review mới,27 title audits,14 nguyên văn, nguồn alias/proof
reports/development/20261205_task_groups_comparison01/ # CSV matched before/after, remaining FAIL rỗng
reports/development/20261205_task_groups_results01/ # phương pháp/kết quả/decisions/closed_cases.csv
reports/development/20261205_task_groups_validation03/ #305 passed, log cuối
```

```powershell
$env:DATABASE_URL='sqlite://'
python -m pipelines.development_evaluation wording-replay --protocol configs/development_task_groups_v8.json --output reports/development/<new-replay>
python -m pipelines.development_evaluation wording-compare --before reports/development/20261205_irrigation_reading_after03 --after reports/development/20261205_task_groups_after04 --reviews reports/development/20261205_task_groups_review01/readability_reviews.jsonl --allow-display-title-projection --output reports/development/<new-comparison>
```

Luồng vẫn Weather + RAG + Farm Context → Decision → diễn đạt → giao diện.
**Vòng sửa đọc hiểu này đã xong**, không còn5 ca trong hàng đợi của vòng v6.
Weather giữ baseline theo ablation đã hoàn tất. Top-K/system prompt/Decision
không đổi; các phép đo trên cohort độc lập và review nội dung K đã lưu vẫn là
công việc nghiên cứu riêng, chưa được coi là đã đo từ kết quả đọc hiểu này.
Chưa sửa Word. Các mốc v4/v5 phía dưới là lịch sử, không phải trạng thái còn lỗi hiện tại.

**Cập nhật nông nghiệp v5 (05/12/2026):**
[`phương pháp, kết quả và lỗi còn lại`](reports/development/20261205_source_scope_results01/RESULTS.md).
Cùng50 câu development, dễ đọc theo cùng Codex **43→44/50**;3 câu đổi,47 giữ
nguyên, không PASS→FAIL. Tóm tắt đúng phần review liên quan bón phân xà lách,
giữ bản review đầy đủ trong trace và điều kiện phân hữu cơ; phân biệt nguồn cải
canh/cải bẹ và dịch đúng metadata đã biết. Không đổi nguồn/Weather/Engine/K,
không sửa system prompt. **295 kiểm thử liên quan đạt**; không gọi API hoặc E5/BGE.
Đây là nhận xét đọc hiểu cùng agent, chưa phải accuracy chuyên môn hoặc test độc lập.

```text
configs/development_source_scope_v5.json # protocol trước sửa, baseline/cohort/guardrails
backend/app/services/agronomy/canonical_reference.py # tóm tắt review đúng topic; nhãn dạng rau, giữ source/trace
backend/app/services/agronomy/farmer_answer.py # version trình bày source_wording_v5, không đổi Engine
tests/test_canonical_chat.py # regression topic bón/nước/hỗn hợp, restriction, cultivar group
reports/development/20261205_source_scope_after02/ # replay cuối50, source snapshots
reports/development/20261205_source_scope_review01/ #3 review mới,47 nhãn nguyên văn, guards
reports/development/20261205_source_scope_comparison01/ # CSV trước/sau, remaining FAIL
reports/development/20261205_source_scope_results01/ # kết luận và triage7, queue kiểm metadata nguồn
reports/development/20261205_source_scope_validation01/ # tests.xml,295 passed
```

```powershell
python -m pipelines.development_evaluation wording-replay --protocol configs/development_source_scope_v5.json --output reports/development/<new-replay>
python -m pipelines.development_evaluation wording-compare --before reports/development/20261205_fertilizer_sequence_after02 --after reports/development/20261205_source_scope_after02 --reviews reports/development/20261205_source_scope_review01/readability_reviews.jsonl --output reports/development/<new-comparison>
```

Luồng vẫn là Weather + RAG + Farm Context → Decision → diễn đạt → giao diện.
Giữ Weather baseline theo ablation đã hoàn tất bên dưới; không cần chạy lại Kaggle.
Còn6 câu khó đọc: ưu tiên nhóm tưới và thông tin ruộng cần hỏi; tiếp đó nhóm che
mưa/gió và đối chiếu metadata/chương tài liệu thu hoạch. Bản trung gian `source_scope_after01`
lặp quá nhiều ghi chú đã bị loại, không phải bản phục vụ. Chưa có kết luận K mới.

**Kết quả Weather đã nhận và sửa tiếp nông nghiệp (05/12/2026):**
[`báo cáo phương pháp/kết quả`](reports/development/20261205_fertilizer_weather_results01/RESULTS.md).
Đủ3 seed/51 epoch của ablation loss mưa. Kiểm archive/input/weights/commit/scaler,
reference identities và metric CSV/CI; không train/inference/đo lại forecast local.
Primary validation mean-seed RMSE ngày8–15 **3,4184→3,4020 (−0,48%)**, nhưng
MAE **1,3535→1,4940 (+10,38%)**, cả hai CI khối30/60 ngày chứa0 và còn regressions.
**Giữ Weather baseline**, không đổi model phục vụ; lượt Kaggle này đã hoàn tất.
Raw arrays giữ trong ZIP người dùng cung cấp ở Downloads, audit chỉ nhập bằng
chứng nhỏ (~2,3MiB), không nhân đôi ZIP325,9MB. Giữ ZIP nguồn theo đường dẫn/hash audit.

Nông nghiệp v4 sắp thứ tự **khối tham khảo** lịch bón, gom đúng điều kiện kiểm
nguồn lặp với citation binding, tách hai cách thu cải cúc. Cùng50 câu: **40→43 dễ
đọc theo Codex**,5 câu đổi,45 giữ nguyên; nguồn/Weather/Decision giữ50/50.
Giảm119 ký tự thân đáp án; còn7/50 chưa dễ đọc, không coi43/50 là accuracy chuyên gia.
Không gọi API, chạy lại E5/BGE hoặc thay system prompt/Engine/retrieval K.
**341 kiểm thử đạt**, gồm regression nguồn/clock, chronology, loss/runtime và audit ZIP/metrics.

```text
configs/development_fertilizer_sequence_v4.json # khóa baseline/cohort/guardrails trước sửa
backend/app/services/agronomy/canonical_reference.py # hai dòng thu cải cúc, giữ nguyên điều kiện nguồn
backend/app/services/agronomy/farmer_answer.py # thứ tự đọc nguồn bón, gom boilerplate đúng citation; không lập lịch ruộng
training/weather_ai_surface/rain_sensitivity.py # thêm audit-result: hash/identity/CSV/CI/epoch, ảnh tradeoff; không model call local
reports/development/20261205_fertilizer_sequence_after02/ # candidate cuối cùng50
reports/development/20261205_fertilizer_sequence_review01/ #5 review mới,45 nhãn giữ đúng hash
reports/development/20261205_fertilizer_sequence_comparison01/ # bảng so trước/sau + guard
reports/development/20261205_rain_loss_result_audit02/ # số liệu Weather đã xác minh, ảnh300DPI, checkpoint chọn, source snapshots
reports/development/20261205_fertilizer_weather_results01/ # kết luận/giới hạn/decisions
reports/development/20261205_fertilizer_weather_validation01/ # log kiểm thử cuối
```

```powershell
python -m pipelines.development_evaluation wording-replay --protocol configs/development_fertilizer_sequence_v4.json --output reports/development/<new-replay>
python -m training.weather_ai_surface.rain_sensitivity audit-result --archive C:/Users/user/Downloads/rain_sensitivity_results_20261204T192555088408Z.zip --bundle outputs/rain_sensitivity_20261205_run04 --output reports/development/<new-audit>
```

Bước tiếp theo: sửa các ca nông nghiệp lệch/dài còn lại và review nội dung K nhỏ
đã lưu; Weather không cần chạy lại lượt vừa nhận. Trạng thái “chưa train ứng viên”
ở các handoff phía dưới ghi lịch sử trước khi nhận ZIP, đã được cập nhật ở đây.

**Sửa bước chuẩn bị PyTorch trên Kaggle (05/12/2026):**
[`hướng dẫn hiện hành`](reports/development/20261205_weather_runtime_fix01/RUN_VI.md),
[`cell cài runtime`](reports/development/20261205_weather_runtime_fix01/RUNTIME_SETUP_CELL.txt),
[`notebook đã bổ sung bước runtime`](reports/development/20261205_weather_runtime_fix01/Rain_loss_sensitivity.ipynb).
Lỗi `Pinned Torch runtime required` dừng trước training. Dùng wheel chính thức
`torch==2.9.1+cu126`, sau cài phải Restart Kernel rồi chạy setup/pilot/tiếp tục.
Giữ dataset `outputs/rain_sensitivity_20261205_run04.zip`; không tải lại dữ liệu.
Notebook/runner chưa được kiểm GPU ở local; preflight Kaggle vẫn bắt buộc.
Đã xóa ba workdir đóng thử run01–03 và ZIP run02–03, giải phóng684.954.823 byte;
giữ metadata/code/log nhỏ cùng checksum và giữ toàn bộ baseline/kết quả khoa học.
15 kiểm thử runner/runtime đạt; bốn cell compile và checksum/CRC run04 vẫn đúng.

```text
training/weather_ai_surface/rain_sensitivity.py # thêm generator runtime cell trước notebook setup; science gate giữ nguyên
reports/development/20261205_weather_runtime_fix01/ # hướng dẫn/notebook/cell hiện hành + cleanup receipts + metadata cũ
outputs/rain_sensitivity_20261205_run04/ # gói input đã niêm phong, giữ nguyên model/data/science runner
outputs/rain_sensitivity_20261205_run04.zip # ZIP duy nhất cần upload cho thí nghiệm này
```

Chạy runtime cell **trên Kaggle**; không cài CUDA/Torch vào môi trường local để
chữa notebook. Kiểm phần mềm local: `python -m pytest tests/test_rain_sensitivity.py -q`.
Bước tiếp theo vẫn là Kaggle preflight/pilot rồi ba seed; chưa có cải thiện dự báo
ứng viên để công bố. Các liên kết notebook bên dưới thuộc handoff trước bước sửa
runtime; ưu tiên notebook và hướng dẫn hiện hành phía trên.

**Phát triển tiếp ngày 05/12/2026:**
[`kết quả và phương pháp`](reports/development/20261205_round3_handoff01/RESULTS.md),
[`chạy Kaggle`](reports/development/20261205_round3_handoff01/RUN_VI.md).
Đã gắn điều kiện thu hoạch/lịch bón với từng nguồn và tách đoạn. Cùng50 câu,
10 đáp án đổi,40 giữ nguyên; nguồn/Weather/Decision giữ50/50. Dễ đọc theo Codex
**38→40/50**, còn10 FAIL; thân đáp án tăng1.720 ký tự. Đây là nhận xét AI cùng
tác nhân, không phải accuracy chuyên gia hoặc kết quả độc lập.

Weather đã hiện thực **một** runner loss mưa, đối chứng3 seed có sẵn,
common cohort train9.274/validation1.404, giữ chọn checkpoint mean7scaledMAE.
Gói [`rain_sensitivity_20261205_run04.zip`](outputs/rain_sensitivity_20261205_run04.zip)
và [`notebook`](outputs/rain_sensitivity_20261205_run04/Rain_loss_sensitivity.ipynb)
đã chuẩn bị; chưa train model ứng viên. Gói không chứa test targets.
**330 kiểm thử đạt**; checksum26 file/CRC ZIP và ba cell notebook đã kiểm.
Luồng hiện hành vẫn Weather + RAG + Farm Context → Decision → diễn đạt → UI;
không thay model phục vụ, không chạy lại E5/BGE/grid hoặc gọi API.

```text
training/weather_ai_surface/rain_sensitivity.py # prepare/preflight/train-resume/evaluate/figures/archive một ablation tp
configs/development_rain_sensitivity_v1.json # protocol gốc trước code; trạng thái prepared tại thời điểm lập
configs/development_harvest_fertilizer_wording_v3.json # baseline/cùng50/guardrails trước sửa diễn đạt
backend/app/services/agronomy/canonical_reference.py # trích dẫn canonical, gắn điều kiện vào claim tương ứng
backend/app/services/agronomy/farmer_answer.py # tách đoạn điều kiện, không tạo quyết định hoặc liều mới
backend/app/services/agronomy/presentation.py # render tên phần và đoạn từ sections
tests/test_rain_sensitivity.py # fixture nhỏ: loss, resume, evaluator, notebook, không science local
reports/development/20261205_harvest_fertilizer_after02/ # replay cuối cùng50
reports/development/20261205_harvest_fertilizer_review01/ #10 review mới,40 tái dùng đúng hash
reports/development/20261205_harvest_fertilizer_comparison01/ # CSV trước/sau và guard
reports/development/20261205_round3_validation01/ # log kiểm thử, gồm thất bại/khắc phục
outputs/rain_sensitivity_20261205_run04/ # input + baseline archive + nguồn/manifest + notebook Kaggle
```

```powershell
python -m pipelines.development_evaluation wording-replay --protocol configs/development_harvest_fertilizer_wording_v3.json --output reports/development/<new-wording-run>
python -m training.weather_ai_surface.rain_sensitivity prepare --output outputs/<new-rain-bundle>
python -m pytest tests/test_rain_sensitivity.py tests/test_canonical_chat.py tests/test_farmer_answer.py -q
```

Preflight/train/evaluate khoa học chỉ chạy ở Kaggle; chuẩn bị input và kiểm thử
tensor giả lập chạy local. Bước tiếp: Kaggle một epoch pilot, rồi resume ba seed;
song song sửa trình tự lịch bón/điều kiện lặp và hoàn tất review nội dung K nhỏ đã
lưu. Chưa đổi K phục vụ hoặc sửa Word. Các khối phía dưới lưu tiến độ lịch sử;
trạng thái “runner chưa hiện thực” đã được thay bằng handoff này.

**Chuẩn bị đánh giá Weather toàn diện (05/12/2026):**
[`phương pháp và protocol`](reports/development/20261205_weather_metric_report01/RESULTS.md).
Không chọn model chỉ bằng MSE/accuracy. Bộ đo gồm MAE/RMSE/Bias theo biến/lead,
POD/FAR/CSI/ETS theo ngưỡng mưa, skill/coverage, và Brier/reliability hoặc
pinball/PICP/width **khi có đầu ra xác suất/phân vị thật**. ACC là anomaly correlation,
không phải accuracy%. `configs/development_rain_sensitivity_v1.json` chuẩn bị một
ứng viên thay riêng đuôi loss tp, giữ6 kênh khác, code/data/scaler/recipe/checkpoint
selection của baseline và3 seed; primary validation RMSE ngày8–15 cùng guardrails.
**Protocol đã có; training bundle/runner ứng viên chưa hiện thực, chưa train.**

`pipelines/development_evaluation.py weather-metric-preparation` đối chiếu400 dòng
contingency archive rồi tính binary/balanced accuracy và baseline luôn dưới ngưỡng,
không chạy lại model. Surface_L8 ở event≥10mm/6h có accuracy khoảng97,3% nhưng
POD/CSI=0 trên bốn nhóm lead lịch sử này: không coi đây là97% chính xác toàn thời tiết.
FAR trống khi không có forecast dương. Bộ22 test evaluator đã pass, bảo vệ cả
empty/absent-class/missing và công thức baseline. Hình màu300DPI đã kiểm trực quan.

```text
configs/development_rain_sensitivity_v1.json     # một ứng viên, controls, metric và GO/NO-GO trước training
reports/development/20261205_weather_metric_preparation03/ #400 dòng counts, metric dictionary, figure, manifest
reports/development/20261205_weather_metric_report01/ # giải thích accuracy/loss, nguồn học thuật và protocol
reports/development/20261205_weather_metric_validation01/ #22 kiểm thử evaluator
```

```powershell
python -m pipelines.development_evaluation weather-metric-preparation --output reports/development/<new-weather-metric-preparation>
python -m pytest tests/test_development_evaluation.py -q
```

Bước Weather tiếp theo: implement/seal adapter và Kaggle runner một ứng viên,
matched baseline, resume/curves/predictions trước GPU. RAG tiếp tục theo roadmap;
không đổi serving/model/RAG/Word vì vừa chuẩn bị protocol. Các trạng thái phía dưới
ghi lịch sử tiến độ, không phải kết quả của model ứng viên mới.

**Tiến độ tiếp theo ngày 05/12/2026:**
[`20261205_continuation01/RESULTS.md`](reports/development/20261205_continuation01/RESULTS.md).
Đã triage 13 câu khó đọc theo source/task và sửa ba câu: hai qualifier độ ẩm %
chưa rõ cách đo/đại lượng được đặt ngay cạnh số; câu chuyển thông số thủy sinh sang
trồng cạn không còn kéo theo tưới không được hỏi. Replay cùng50: **chỉ3 câu đổi,
47 giữ nguyên; 50/50 giữ nguồn/Weather/Decision**. Dễ đọc theo Codex **37→38/50**,
còn12 FAIL; 3 nhận xét mới, 47 nhãn không đổi được tái dùng bằng hash. Không gọi
đó là expert accuracy hoặc 50 lượt chấm mới.

`canonical_reference.py` giữ giới hạn đo lường đã có trong metadata cạnh đúng
source statement/variable/unit; `farmer_answer.py` nhận diện câu so hệ trồng không
có yêu cầu chăm sóc và lưu toàn projection cũ trong trace trước khi rút gọn lời đáp.
Không sửa system prompt, liều lượng, dữ liệu đầu vào hoặc cấu hình K.

Weather đã audit train/validation với **common L28/H60 =9.274 train/1.404 validation**
và scaler L28_H60 giống thí nghiệm Surface gốc, không nhầm với native L8 có9.334
train. Qua kiểm checksum, X/Y nhịp6h, QC, nonfinite, mưa âm, split không chồng.
Mưa ≥10mm/6h chiếm2,49%/2,54% unique target grid cells train/validation; không phải
số mẫu độc lập. Code và scaler khớp snapshot/manifest huấn luyện: **tp không log-transform**,
đầu ra softplus×scale, loss scaled Huber. Chưa inference/train hoặc đo cải thiện mưa.

`pipelines/development_evaluation.py` thêm `rain-training-audit` (QC/distribution/
representation, CSV + PNG màu300DPI, chỉ train/validation) và `cutoff-delta-audit`
(kiểm64 nhóm input mới giữ nguyên literal claim/Engine, lưu phát biểu bị bỏ và
kiểm citation index). Audit identity không thay content review: **K1–10 chưa chốt
về chất lượng câu trả lời cuối**. Snapshot K cũ giữ nguyên trước ba sửa trình bày này.
Kiểm thử cuối: **162 passed**; source/trace và dữ liệu thiếu được bảo vệ.

```text
configs/development_scope_wording_v2.json        # một ứng viên source-scope đã khóa trước sửa
configs/development_rain_training_audit_v1.json  # cohort/metric/QC, không đọc test values
reports/development/20261205_scope_wording_after04/ # raw đáp án phiên bản cuối
reports/development/20261205_scope_wording_review01/ #3 review mới,47 tái dùng, trace checks
reports/development/20261205_scope_wording_comparison01/ # matched50 CSV và quyết định
reports/development/20261205_cutoff_delta_audit01/ #64 nhóm input, omission/identity, không điểm ngữ nghĩa
reports/development/20261205_rain_training_audit01/ # Weather data-only, methods/results/CSV/figure
reports/development/20261205_continuation01/      #13 ca triage, bằng chứng nguồn và kết quả hai nhánh
reports/development/20261205_continuation_validation02/ # test log cuối
```

```powershell
$env:DATABASE_URL = 'sqlite://'
python -m pipelines.development_evaluation rain-training-audit --output reports/development/<new-rain-training-audit>
python -m pipelines.development_evaluation cutoff-delta-audit --study reports/development/20261205_current_cutoffs02 --output reports/development/<new-cutoff-delta-audit>
python -m pipelines.development_evaluation wording-replay --protocol configs/development_scope_wording_v2.json --output reports/development/<new-scope-replay>
python -m pipelines.development_evaluation wording-compare --before reports/development/20261205_wording_after03 --after reports/development/<new-scope-replay> --reviews reports/development/20261205_scope_wording_review01/readability_reviews.jsonl --output reports/development/<new-scope-comparison>
```

Bước kế tiếp: xử lý12 câu theo nhóm mốc thu hoạch/lịch bón và review nội dung các
đáp án đã lưu; Weather khóa một thử nghiệm độ nhạy loss mưa với guardrails và
runner tái lập trước GPU. Không huấn luyện để lấp báo cáo hoặc tự coi Huber là
nguyên nhân đã chứng minh. Các đoạn dưới là lịch sử checkpoint trước, không thay
trạng thái mới ở đầu README; Word/release chưa đổi.

**Kế hoạch toàn dự án hiện hành (05/12/2026):**
[`docs/development/DEVELOPMENT_ROADMAP.md`](docs/development/DEVELOPMENT_ROADMAP.md).
Thứ tự dựa trên lỗi đã đo: nguồn/điều kiện và 13 câu khó đọc → đủ bằng chứng/ghép
ngữ cảnh/Decision → công nghệ mới khi có lỗi đúng tầng → tích hợp và nghiệm thu.
Weather có luồng song song: audit train/validation lịch sử → khóa một ứng viên mưa
→ so cùng cohort/lead; không đợi nhánh fine-tune từ các ngày mới đủ dữ liệu.
Xem [`checkpoint toàn dự án`](reports/development/20261205_project_plan01/RESULTS.md)
để phân biệt phần hoàn tất và phần nội dung còn chờ chấm.

Đã mở phép đo hữu hạn ra **mọi K=1,2,3,4,5,6,7,8,9,10**, không chỉ 6/10.
Snapshot cũ: giữ 60 câu, 544 nhãn AI, tái tạo 90/90 metric; A–E có đủ tail,
F7–10 không có trace thì ghi chưa đo. Canonical hiện hành: **500 tổ hợp của 50 câu**,
**114 nhóm input**, chỉ **64 lượt ghép local mới**, tái dùng đúng 50 câu đã lưu.
**K5–10 cho cùng đáp án trên cả 50 câu**, vì tối đa chỉ trả năm phát biểu trong
cohort này. Đây không chứng minh K5 tối ưu toàn corpus hoặc K10 tốt hơn câu trả lời
cuối. Không đổi serving. Gói nội dung mới chưa được chấm, không giả scores từ Recall.

`pipelines/development_evaluation.py` thêm `cutoff-study` để đo canonical reader
và assembler hiện hành với Weather/Engine/clock đã lưu, cache theo toàn input;
`project-checkpoint` xác minh hồ sơ K cùng readiness/split/checksum Weather và
task gaps nông nghiệp, không chạy training/provider. Các test bảo vệ cache không
bỏ qua thay đổi câu hỏi, nguồn, clock hoặc trạng thái Weather/Engine; đủ K1–10,
không dựng tail F. **158 tests passed** ở checkpoint này.

```text
docs/development/DEVELOPMENT_ROADMAP.md           # kế hoạch chuẩn, thứ tự, metric và gate mọi nhánh
configs/development_project_round2.json          # protocol frozen50, rubric nội dung, ngân sách 0 API
configs/development_topk_all10_v1.json            # mọi cutoff 1..10, tái dùng nhãn và vector
reports/development/20261205_topk_all10_audit01/   # metric lịch sử đầy đủ mọi K, không phải đáp án cuối
reports/development/20261205_current_cutoffs02/   # raw 114 đáp án/input, bảng 500 tổ hợp, gói che nhãn K
reports/development/20261205_project_review_queue01/ # template trống và 50 readability labels tái dùng
reports/development/20261205_project_checkpoint01/ # readiness Weather và data_task_gaps.csv
reports/development/20261205_project_plan01/      # phương pháp/kết quả/quyết định toàn dự án
reports/development/20261205_project_validation01/ # log kiểm thử cuối
```

```powershell
$env:DATABASE_URL = 'sqlite://'
python -m pipelines.development_evaluation topk-audit --protocol configs/development_topk_all10_v1.json --output reports/development/<new-all-k>
python -m pipelines.development_evaluation cutoff-study --output reports/development/<new-current-cutoffs>
python -m pipelines.development_evaluation project-checkpoint --cutoffs reports/development/<new-current-cutoffs> --topk reports/development/<new-all-k> --output reports/development/<new-project-checkpoint>
```

Dữ liệu Weather lịch sử đã xác minh năm checksum, split đích không chồng và
phạm vi index chuẩn hóa train: **9.334 train / 1.404 validation / 2.124 test origins**
cho L8/H60. Đây là readiness metadata, chưa phải cải thiện dự báo hay audit toàn
giá trị QC. Các ngày ERA5 mới chỉ đủ năm ngày ở snapshot và chưa chia được H60;
điều đó chỉ chặn nhánh fine-tune dữ liệu mới. Test lịch sử đã xem vẫn là exposed,
không chọn tham số bằng test. Phương pháp Weather tiếp tục theo tài liệu reporting.

Trạng thái kế tiếp cụ thể: chấm/định vị lỗi các đầu ra nông nghiệp khác biệt đã lưu
và audit mưa train/validation. Không mở thêm grid/vector/câu hỏi để thay thế hai việc
này. Bản kế hoạch/đầu ra ở trên là hiện hành; các đoạn phía dưới lưu lịch sử các
bước trước, gồm lựa chọn K10 **chỉ cho retrieval nghiên cứu A–E cũ** và các run diễn đạt.

Cập nhật phát triển ngày **05/12/2026** — giữ cả Weather và Agricultural RAG:
**Weather + RAG + Farm Context → Decision → diễn đạt câu trả lời**.
Đã sửa bộ diễn đạt quy tắc, giữ nguyên đầu vào/nguồn/Weather/Decision của cùng
50 câu development. Nhãn dễ đọc của Codex tăng **17→37/50**, 20 cải thiện,
không có PASS→FAIL, còn 13 câu chưa đạt; không phải độ chính xác chuyên gia.
Xem [`20261205_wording_report01/RESULTS.md`](reports/development/20261205_wording_report01/RESULTS.md).
Không gọi API, chạy lại E5/BGE, đổi Top-K trong phép so sánh hoặc chỉnh Word.

`backend/app/services/agronomy/canonical_reference.py` dịch nguyên đoạn đã duyệt,
giữ đơn vị/điều kiện, rút gọn hai nhật ký kiểm nguồn theo hash và giữ toàn văn trong
trace. `backend/app/services/agronomy/farmer_answer.py` gộp hành động trùng nguyên
văn cùng điều kiện/citation, gom đầu vào thiếu và bỏ lời nhắc không liên quan.
`pipelines/development_evaluation.py wording-replay` chạy bộ ghép hiện tại với
snapshot Weather/reference/Engine đã lưu, không đọc DB; `wording-compare` kiểm
matched inputs/clock/nguồn/Decision, hash nhận xét và xuất bảng trước/sau.
`tests/test_farmer_answer.py`, `test_canonical_chat.py` và
`test_development_evaluation.py` bảo vệ các thay đổi này; cùng
`test_advice_presentation.py`: **156 tests passed**.

Các đường dẫn của giai đoạn hiện tại:

```text
configs/development_wording_round1.json          # protocol diễn đạt cùng50
configs/development_topk_choice_20261205.json    # quyết định K nghiên cứu, không phải runtime
reports/development/20261205_wording_before01/   # nguồn/code/đầu ra trước bất biến
reports/development/20261205_wording_after04/    # đầu ra ứng viên cuối cùng
reports/development/20261205_wording_review01/   # 50 nhận xét dễ đọc, không nhãn chuyên gia
reports/development/20261205_wording_comparison03/ # CSV delta và kiểm trường bảo vệ
reports/development/20261205_wording_evidence01/ # bản dịch, review thay đổi nghĩa, raw trace
reports/development/20261205_wording_validation02/ # kết quả kiểm thử cuối
reports/development/20261205_wording_report01/   # kết quả/phương pháp dễ đọc
reports/development/20261205_topk_decision01/    # paper, đánh đổi và quyết định K
```

Quyết định Top-K sau audit: **chọn cutoff K=10 cho các tuyến nghiên cứu A–E đã
đo**, gồm hybrid D và D+BGE E, vì pooled nDCG cao nhất trong các K khảo sát;
không có bằng chứng bão hòa tại 6. D phải đổi lại khoảng 2,04 lần ký tự bằng chứng.
Đọc [`cơ sở học thuật và quyết định`](reports/development/20261205_topk_decision01/RESULTS.md).
K truy xuất là số tối đa, chưa phải số đoạn tối ưu đưa vào LLM. **Serving F vẫn
giữ cấu hình hiện tại** vì đuôi >6 chưa được lưu/đo; không suy kết quả D/E sang F.
Không tuyên bố Top-6 tối ưu hoặc K=10 cải thiện câu trả lời cuối. Nội dung bên dưới
ghi lịch sử baseline/audit trước quyết định này, không ghi đè các run cũ.

```powershell
$env:DATABASE_URL = 'sqlite://'
python -m pipelines.development_evaluation wording-replay --output reports/development/<new-wording-replay>
python -m pipelines.development_evaluation wording-compare --before reports/development/20261205_wording_before01 --after reports/development/<new-wording-replay> --reviews reports/development/20261205_wording_review01/readability_reviews.jsonl --output reports/development/<new-wording-comparison>
python -m pytest tests/test_development_evaluation.py tests/test_canonical_chat.py tests/test_farmer_answer.py tests/test_advice_presentation.py -q
```

Chỉ tái dùng nhãn nếu hash câu trả lời khớp; không tự chấm đúng từ độ ngắn hoặc
gán lại năm tiêu chí chuyên môn chưa đánh giá. Bước kế tiếp: xử lý đúng 13 câu
còn khó đọc; giữ chẩn đoán đuôi mưa Weather đã có để chuẩn bị một thí nghiệm
train/validation riêng. Chưa huấn luyện, triển khai đổi K hoặc đo cải thiện Weather.

Bổ sung theo yêu cầu so sánh Top-K ngày 04/12/2026:
[`reports/development/20261204_topk_report02/RESULTS.md`](reports/development/20261204_topk_report02/RESULTS.md).
Đã dùng lại 544 nhãn AI và thứ hạng của cùng 60 câu để đo K=1/3/6/7/8/10,
không gọi API, chạy lại E5/BGE hoặc chấm thêm. Tái tạo 90/90 chỉ số cũ trước khi
đo mở rộng. **Chưa có bằng chứng Top-6 tốt hơn các K lớn hơn**: trên các nhánh
nghiên cứu A–E, K=10 có pooled Recall/nDCG cao hơn K=6; lượng văn bản cũng tăng.
Ví dụ hybrid D: Recall 0,6771→0,8369, nDCG 0,7489→0,8091; bằng chứng dài khoảng
2,04 lần. Nhánh mặc định F chỉ lưu tới 6 đoạn nên K=7/8/10 của F chưa được đo.
Đây là nhãn AI trên development trước sửa routing, không phải test độc lập hoặc
điểm chất lượng câu trả lời cuối. Giữ serving hiện tại; không viết Top-6 tối ưu.

`configs/development_topk_audit_v1.json` khóa phạm vi audit mở rộng do người dùng
yêu cầu, mẫu số/metric và ngân sách không gọi provider; không mở lại grid lớn.
`pipelines/development_evaluation.py topk-audit` xác minh nhãn–nguồn, đo cùng
prefix, báo riêng số trả thực/ô thiếu/độ phủ và paired delta; `topk-report` xuất
báo cáo cùng biểu đồ màu 300 DPI. `tests/test_development_evaluation.py` kiểm
không giả đuôi F, không coi thiếu nhãn là âm và không nhầm Precision/K với
Precision trên số trả thực. Hiện vật đo ở `reports/development/20261204_topk_audit01/`;
báo cáo cuối ở `20261204_topk_report02/`. Bước tiếp theo nếu đổi K: đối chiếu câu
trả lời cuối của baseline và một ứng viên trên cùng câu hỏi/clock/kho tri thức.

```powershell
python -m pipelines.development_evaluation topk-audit --output reports/development/<new-topk-audit>
python -m pipelines.development_evaluation topk-report --audit reports/development/<new-topk-audit> --output reports/development/<new-topk-report>
python -m pytest tests/test_development_evaluation.py -q
```

Đã thực hiện bước phát triển đầu tiên ngày 04/12/2026. Xem báo cáo dễ đọc tại
[`reports/development/20261204_round1_summary01/RESULTS.md`](reports/development/20261204_round1_summary01/RESULTS.md).
Đã chấm **50/50 câu, 300 nhận xét** bằng Codex agent đối chiếu nguồn, không gọi API;
33 câu chưa đạt đọc hiểu, một câu thiếu điều kiện áp dụng, các mục không đủ nguồn
được ghi riêng. Đây là nhãn AI của cùng agent phát triển, không phải expert gold.
Ledger lưu từng câu ở `reports/development/20261204_codex_review01/judgments.jsonl`;
score đã khóa ở `score01/`, không sửa kết quả baseline sau khi sửa code.

Bản vá đầu tiên ở `backend/app/services/agronomy/canonical_reference.py` giữ nguyên
trích đoạn che cải xanh có giới hạn **từ gieo đến 4–5 lá thật**, thay action diễn giải
đã làm rơi điều kiện. Replay cùng 50 gói: 48 có nguồn, 2 thiếu nguồn; chỉ một render
đổi, nguồn/ghi chú/claim IDs giữ nguyên. Đây là sửa giữ nghĩa ở reference renderer,
chưa phải cải thiện toàn bộ đọc hiểu, Decision hoặc kiểm định serving hiện hành.
Hồ sơ trước/sau ở `reports/development/20261204_condition_fix02/`;
`condition_fix01/failed_run.json` giữ lỗi môi trường lần đầu, không gọi là thành công.

Weather được phân rã từ bảng lịch sử đã lưu ở
`reports/development/20261204_rain_diagnosis01/`: nhóm reference ≥10 mm/6h chiếm
khoảng 2,7% ô hợp lệ nhưng đóng góp khoảng 86–88% SSE của TCN. Đã đối chiếu 8/8
nhóm model/lead với bảng gốc. Chưa huấn luyện, đổi loss, hiệu chỉnh hay promote mô hình.
Giữ Top-6 và kết quả E5/BGE; bước tiếp theo là một ứng viên diễn đạt cho nhóm lặp/
tiếng Anh, cùng kiểm tra đuôi mưa và biến đổi trên train/validation trước khi chọn
thử nghiệm mưa. Test lịch sử đã xem chỉ dùng chẩn đoán, không chọn tham số.

`pipelines/development_evaluation.py` có thêm `reference-replay` (renderer hiện tại
hoặc source snapshot), `reference-compare` (kiểm matched packet/hash và trường bảo vệ),
`rain-diagnosis` (phân rã sai số từ CSV đã niêm phong), `round-report` (bảng/phương pháp/
PNG 300 DPI từ kết quả thật). `tests/test_canonical_chat.py` bảo vệ điều kiện lá và
không mượn điều kiện cho nguồn khác; `tests/test_development_evaluation.py` kiểm thêm
đối soát bin mưa, mẫu số thiếu và lệch cohort trước/sau. Không có tệp nguồn nhỏ lẻ mới.

Chạy lại trong thư mục output mới; reference replay chỉ import model definitions,
không truy cập database, có thể dùng SQLite trong **tiến trình đánh giá riêng**:

```powershell
$env:DATABASE_URL = 'sqlite://'
python -m pipelines.development_evaluation reference-replay --packets reports/development/20261204_baseline02/judge_packets.jsonl --output reports/development/<new-reference-run>
python -m pipelines.development_evaluation reference-compare --before <before-renders.jsonl> --after <after-renders.jsonl> --output reports/development/<new-comparison>
python -m pipelines.development_evaluation rain-diagnosis --archive reports/weather_ai/final_point_runs/phase7_full20_v1_20261124_historical_exploratory_2025_2026 --output reports/development/<new-rain-run>
python -m pipelines.development_evaluation round-report --review reports/development/20261204_codex_review01/score01 --rain reports/development/20261204_rain_diagnosis01 --comparison reports/development/20261204_condition_fix02/comparison --output reports/development/<new-readable-report>
```

Hồ sơ dưới đây ghi lại baseline/kế hoạch trước audit; trạng thái thực hiện hiện tại
là báo cáo bước đầu nêu trên. Không coi dữ liệu component có Weather fixture là kết
quả dự báo/canh tác thực, hoặc các chỉ số giữ nguyên nguồn là độ đúng nông học.

Hướng sửa theo lỗi cũ ngày 04/12/2026 được chốt tại
[`configs/development_improvement_round1.json`](configs/development_improvement_round1.json).
Tệp này gắn từng triệu chứng Weather/RAG/chunking/reranking/diễn đạt/giám khảo
với nguồn bằng chứng, điều chưa biết về nguyên nhân, phép kiểm kế tiếp, metric
đích, phần phải giữ và điều kiện dừng. Không bắt buộc đổi mọi component.
Đặc biệt, bảng lịch sử cho thấy RMSE mưa tốt hơn B1 ở 6–24h nhưng kém hơn từ
ngày 2; ưu tiên phân rã lỗi hạn dài, chưa huấn luyện lại hoặc đổi toàn TCN.
Chín cấu hình chunk cũ có coverage khác nhau và chưa có kết luận chất lượng
source-span tương ứng: chỉ thử sửa chunk khi có ca mất điều kiện/truncation.
50 gói audit là component development có fixture Weather, không dùng để suy
forecast skill hay hiệu quả canh tác thực tế. Bước kế tiếp: chấm theo nguồn và
truy vết lỗi tới đúng tầng; Weather chẩn đoán độc lập bằng dữ liệu đã lưu.

Phát triển có đối chứng bắt đầu ngày 04/12/2026. Luồng sản phẩm vẫn là
**Weather + RAG + Farm Context → Decision → câu trả lời**. Quy tắc đo và chọn
ứng viên ở [`configs/development_evaluation_v1.json`](configs/development_evaluation_v1.json):
mỗi stage giữ baseline, thử tối đa một ứng viên, cố định cohort/clock/nguồn,
metric chính và ngân sách trước chạy; báo cả lỗi, loại trừ và trường hợp kém đi.
Giữ K=6 và kết quả E5/BGE đã đo; không tự mở thêm grid hoặc chấm lại để lấy điểm đẹp.
Weather được phát triển song song với RAG; không lấy kiểm tra kỹ thuật làm
độ chính xác dự báo hoặc độ đúng nông học.

`pipelines/development_evaluation.py` quản lý baseline từ hiện vật đã xác minh,
bảng chỉ số/phương pháp, gói chấm theo nguồn, lưu từng câu và tổng hợp kết quả.
`tests/test_development_evaluation.py` kiểm chống trích dẫn tự xác nhận, giả
quote, lệch hash, chấm trùng, gộp giám khảo và biến unknown thành điểm 0.
Đầu vào: run shared ngày 04/12, retrieval 60 câu/544 cặp nhãn AI, findings
Weather/Decision/tri thức/prompt đã lưu. Đầu ra hiện hành:
[`reports/development/20261204_baseline02/`](reports/development/20261204_baseline02/),
gồm `stage_plan.csv`, `metric_dictionary.csv`, `baseline_metrics.csv`,
`adoption_decisions.csv`, `judge_packets.jsonl`, rubric và manifest.
Các gói chấm là dữ liệu development của component đã lưu, không phải test mới
hoặc ảnh chụp serving hiện tại. Mỗi câu được giữ nguyên nguồn/Weather và hash;
không gọi thêm API để sinh lại câu trả lời. Nhãn Codex là AI agent review,
không phải chuyên gia hoặc gold độc lập; các model/backend khác được lưu riêng.

Chạy baseline mới, luôn dùng thư mục chưa tồn tại:

```powershell
python -m pipelines.development_evaluation baseline --output reports/development/<new-run>
python -m pytest tests/test_development_evaluation.py -q
```

Chấm một câu từ `judge_packets.jsonl` theo `judge_rubric.json`, điền một object
theo mẫu `judge_template.jsonl` và lưu ra `<one-case.json>`, sau đó ghi ngay:

```powershell
python -m pipelines.development_evaluation record --packets reports/development/20261204_baseline02/judge_packets.jsonl --rubric reports/development/20261204_baseline02/judge_rubric.json --judgment <one-case.json> --ledger reports/development/<judge-run>/judgments.jsonl
python -m pipelines.development_evaluation score --packets reports/development/20261204_baseline02/judge_packets.jsonl --rubric reports/development/20261204_baseline02/judge_rubric.json --ledger reports/development/<judge-run>/judgments.jsonl --output reports/development/<new-score-run>
```

`record` giữ outcome cũ, không ghi đè hoặc chấp nhận chấm trùng có nội dung khác;
`score` báo riêng PASS/FAIL/NOT_VERIFIABLE/NOT_APPLICABLE và số câu chưa chấm.
Trạng thái: baseline lịch sử đã có; replay shared mới dừng ở môi trường local
`NoSuchModuleError` và Docker daemon đang tắt, không coi là phép đo serving mới.
Lượt baseline01 đã tạo hiện vật nhưng in console lỗi encoding; baseline02 là
lượt dùng sau sửa stdout, không chạy mô hình lại. Bước tiếp: audit 50 đáp án đã
lưu theo sáu tiêu chí, chọn một nhóm lỗi để phát triển. Nghiệm thu 100 ca mới
mới là đề xuất, chưa tạo/chấm; không gán câu development thành heldout.

Dọn tiếp các bản Word cũ ngày 04/12/2026 theo yêu cầu người dùng: đã xóa 12 bản
báo cáo/đầu vào biên tập/bản nháp và ba tệp khóa Word không còn được mở, thu hồi
104.039.435 byte (99,22 MiB). Chỉ giữ bản Word báo cáo mới nhất tại
[`outputs/thesis_color_20261203/Bao_cao_KLTN_Weather_RAG_bieu_do_mau_20261203.docx`](outputs/thesis_color_20261203/Bao_cao_KLTN_Weather_RAG_bieu_do_mau_20261203.docx)
và ba tài liệu Word nguồn trong `data/agri_rag/canonical/assets/raw/`.
Bốn tệp giữ lại có SHA-256 không đổi; bản mới nhất được kiểm tính toàn vẹn ZIP.
Giữ PDF, hình, số liệu và hồ sơ phương pháp của các lượt biên tập trước.
Những đường dẫn Word cũ trong ghi chép lịch sử bên dưới là tham chiếu phiên bản,
không còn là đầu ra sẵn có; script dựng phiên bản cũ cần có lại đầu vào Word
tương ứng nếu muốn chạy lại. Không tạo bản ZIP sao lưu các Word đã yêu cầu xóa.
Danh sách và checksum: `reports/workspace_cleanup/20261204/word_cleanup/plan.json`;
kết quả và nhật ký xóa ở cùng thư mục. Trạng thái: dọn Word cũ hoàn tất; dùng
bản màu nêu trên cho các chỉnh sửa tiếp theo.

Dọn dung lượng workspace ngày 04/12/2026: đã kiểm kê toàn bộ cây thư mục, ngoại trừ
`.git` và các liên kết/reparse point. Đã xóa **7,86 GiB** gồm 477 tệp lớn trùng với
nội dung ZIP trong các bản Kaggle upload cũ và 46 thư mục cache Python/pytest.
Mỗi bản sao bị xóa đã được so SHA-256 với member trong ZIP, đồng thời kiểm checksum
ZIP theo biên nhận đóng gói. Giữ nguyên ZIP, sidecar, mã nguồn và trust anchor
trong payload; các payload cũ được thu gọn, không còn là bản giải nén đầy đủ.
Muốn dùng lại toàn bộ một payload cũ, khôi phục đúng member từ ZIP theo
`archive`, `member`, `sha256` trong hồ sơ dọn; không cần tải lại hay huấn luyện lại.
Các gói hiện hành, dữ liệu Weather/RAG, `data/weather/geography/`, trọng số, vectơ,
run thực nghiệm, bản Word/PDF và trạng thái worker đang chạy được giữ nguyên.
Đã đối chiếu 756 tệp nguồn/cấu hình/kiểm thử/bằng chứng quan trọng và chín ZIP;
không có thay đổi nội dung. Đây là dọn bản sao staging/cache, không đổi Weather,
RAG hay Decision và không gọi API/giám khảo hoặc chạy lại benchmark.

Hồ sơ: [`reports/workspace_cleanup/20261204/`](reports/workspace_cleanup/20261204/).
`audit_cleanup.py` kiểm checksum, lập kế hoạch và xác minh sau dọn;
`apply_cleanup.ps1` chỉ thực thi danh sách đã xác minh bằng đường dẫn literal
trong workspace, từ chối reparse point và từ chối chạy lại khi đã có nhật ký.
`inventory_before.json`, `inventory_after.json`, hai `cleanup_plan.json`,
`deletion_log.jsonl` và `verification_after.json` ghi rõ đầu vào, đích xóa và kết quả;
lượt bổ sung ở `additional/`. Trạng thái: dọn xong danh sách an toàn. Bước tiếp
theo nếu cần thêm dung lượng: lưu trữ hồ sơ nghiên cứu lớn sang ổ khác sau khi
kiểm các đường dẫn phụ thuộc; không xóa hàng loạt `.runtime/` hoặc `reports/`.

Bản Word với biểu đồ màu ngày 03/12/2026:
[`Bao_cao_KLTN_Weather_RAG_bieu_do_mau_20261203.docx`](outputs/thesis_color_20261203/Bao_cao_KLTN_Weather_RAG_bieu_do_mau_20261203.docx).
Đổi 38 hình: vẽ lại 23 biểu đồ từ số liệu đã lưu và khôi phục 15 hình màu gốc
có bản xám khớp từng pixel với hình trong bản chốt. Giữ số liệu, bảng, công thức,
kích thước hình và số trang; sửa một cụm chú thích từ “Màu xám” sang “Thang màu”,
giữ nguyên phép ánh xạ log(1+số dòng). Bản chốt cũ không bị ghi đè.
`reports/thesis_revision/20261203_color_figures/color_figures.py` quản lý vẽ,
thay media trong Word và gọi renderer của skill; input là CSV/bảng nghiên cứu
đã chốt và hình gốc, output là bản Word mới cùng `figures_final/`, manifest và
`qa/` trong cùng thư mục báo cáo. `--plot --revise` dùng môi trường Matplotlib
nghiên cứu; `--build --revise` và `--render --revise` dùng Python của Codex
primary runtime. Các bước có kiểm tra không ghi đè hồ sơ đầu ra đã tồn tại;
không chạy lại trên snapshot này. Đây chỉ là chỉnh trình bày, không đánh giá
lại, huấn luyện hay gọi giám khảo. Bước tiếp theo: dùng bản màu khi rà soát
và in thử báo cáo.

Diễn đạt trợ lý cập nhật 03/12/2026:
`backend/app/services/agronomy/farmer_answer.py` chuyển kết quả Weather + RAG +
Decision thành lời đáp, giữ từng đoạn tri thức riêng và giữ đầy đủ điều kiện ở
phần lưu ý. Không còn gom cả câu trả lời thành một mục dài vì giới hạn giao diện
cũ. Lượng mưa mm được giải thích bằng số lít/m² tương đương; câu hỏi lịch bón
không tự chuyển sang kết luận về rửa trôi. `agronomy/explanation.py` ghi rõ xác
suất mưa **theo giờ** cao nhất. `agronomy/presentation.py` giữ cùng nội dung
tham khảo và toàn bộ lưu ý trong bản văn API/phiếu tải về, như giao diện đã mở
sẵn. Không đổi dự báo, nguồn, trọng số, liều, ngưỡng hoặc điều kiện chọn hành động.
Đầu vào/đối chứng bất biến và kết quả kiểm tra có phạm vi tại
`reports/research_completion/20261203_farmer_readability06/`; bộ chín tình huống
gồm tám fixture phần mềm và một ngày 24 giờ từ snapshot API đã lưu. Đây là kiểm
tra cấu trúc, bảo toàn căn cứ và số học, không phải điểm đúng nông học.
Chạy kiểm tra hẹp: `python -m pytest tests/test_farmer_answer.py
tests/test_advisory_explanation.py tests/test_advice_presentation.py`.
Áp dụng backend: `docker compose up -d --build --no-deps backend`.
Đã áp dụng lên localhost: 364 kiểm thử liên quan qua, chín ca replay trong
container giữ lời văn như bản kiểm tra local và readiness HTTP 200. Biên nhận
`deployment.json` ghi rõ dung sai số thực 1e-12 giữa Python local/container;
không gọi provider hoặc ghi hội thoại. Tin nhắn lịch sử giữ nguyên.
Bước tiếp theo: đọc thử câu trả lời mới trên giao diện, giữ dữ liệu nghiên cứu
đã chốt; không gọi lại giám khảo hoặc mở khảo sát mới để sửa văn phong.

Giao diện Weather cập nhật 03/12/2026: lịch ngày, dải giờ, chỉ số trải hết chiều
rộng; khung trợ lý lớn nằm ngay dưới chỉ số nhiệt độ/độ ẩm, trước các biểu đồ
đường (cả trang người dùng và `/admin/customer-view`). Biểu đồ độ ẩm/gió/bức xạ
hiện sẵn. Nhãn hãng dự báo không xuất hiện trong thẻ, tooltip, bảng giờ hay câu
trả lời; dùng “Dự báo theo giờ” và liên kết nguồn có tên trung tính. Định danh,
URL nguồn và metadata API giữ nguyên. `frontend/src/lib/farmer-language.ts`
quản lý cách hiển thị tên nguồn cả ở câu trả lời cũ. Component chịu
trách nhiệm: `frontend/src/components/weather-intelligence-dashboard.tsx`;
ba thẻ hồ sơ/tóm tắt/bản đồ chia ba cột bằng nhau và cùng chiều cao trên desktop,
giữ bản đồ gọn 176 px thay vì kéo toàn hàng cao như trước. Bản đồ chứa nút
“Đổi vị trí” cạnh “Mở lớn”; nút dùng lại dialog đổi vị trí
hiện có. Khung đọc chat giảm nhẹ chiều cao, giữ chiều rộng và vị trí trước biểu đồ.
`frontend/src/components/advisory-answer.tsx` hiện toàn bộ lời giải thích, bước
thực hiện, lưu ý và nội dung liên quan ngay trong câu trả lời; nguồn/link ở cuối,
không dùng accordion hoặc cắt bớt ba mục. Trong chat, trả lời nằm trực tiếp trên
nền hội thoại, không có thẻ trắng ở giữa. `agricultural-chat.tsx` đưa vùng đọc
đến đầu câu trả lời mới thay vì nhảy xuống nguồn cuối bài; không cuộn trang ngoài
và không kéo người đang đọc tin cũ đi nơi khác. Điều kiện và bộ lọc căn cứ giữ nguyên.
Kiểm tra phần trả lời tại `.taste-skill/shots/weather-layout-20261203-chat05/`:
6/6 bố cục desktop/tablet/mobile và normal/reduced motion qua, 13 kiểm thử giờ/
chọn mốc qua, production build/typecheck qua. Fixture kiểm tra cả mục thứ 4–5
được hiển thị, không có accordion/thẻ trắng, đầu câu trả lời nằm trong vùng đọc
và link nguồn gốc còn nguyên; không gọi LLM hoặc tạo hội thoại thật.
`frontend/src/styles.css` bố trí hội thoại rộng và kết thúc route entrance bằng
`transform: none`, giữ thanh quản trị cố định khi cuộn. API, dữ liệu, Weather/RAG
và cấu hình nguồn không đổi. Kiểm tra frontend: `cd frontend`, `npm run typecheck`,
`npm run build`, `npm run test:hourly`, `npm run test:selection`.
Áp dụng vào localhost: `docker compose up -d --build --no-deps frontend`.
`frontend/scripts/verify-weather-layout.mjs` kiểm tra bố cục đầy đủ ở 1440/1024/
768/390/320 px, normal/reduced motion, thanh bên khi cuộn, menu mobile và gửi
câu hỏi theo mốc đã chọn bằng fixture giao diện (không gọi LLM hoặc ghi tài khoản).
Chạy từ repo root với Chrome headless riêng tại `CDP_PORT` (mặc định 9241),
`APP_ORIGIN` (mặc định `http://127.0.0.1:5173`), và bản API `overview.json` đặt
trong `LAYOUT_OUTPUT` (mặc định `.taste-skill/shots/weather-layout-20261203`):
`node frontend/scripts/verify-weather-layout.mjs`. Ảnh và số đo nằm cùng thư mục.
Đã áp dụng lên `localhost:8080`: production build qua, 33 kiểm thử hiện có qua,
10/10 tổ hợp kích thước/chế độ chuyển động qua trên bản phục vụ thật. Chi tiết:
`.taste-skill/shots/weather-layout-20261203/verification.json` và `checks.json`.
Bản chỉnh thứ tự chat và nhãn nguồn có cùng 10/10 kiểm tra qua tại
`.taste-skill/shots/weather-layout-20261203-refine02/`: nhãn thẻ/biểu đồ, mục nguồn
đã mở và metadata nguồn cũ trong fixture câu trả lời; không đổi snapshot dự báo.
Bản thu gọn thẻ và chat: `.taste-skill/shots/weather-layout-20261203-compact03/`.
Build production và 13 kiểm thử giờ/chọn mốc qua; 10/10 bố cục qua, đã đo vùng
đọc chat thấp hơn bản `refine02` trên cùng snapshot và kiểm tra mở/đóng dialog
từ nút trong bản đồ. `LAYOUT_BASELINE` nhận đường dẫn `checks.json` trước đó
để đối chiếu chiều cao trong cùng công cụ; không ghi thay đổi vị trí thật.
Chốt yêu cầu ba khung đều nhau: `.taste-skill/shots/weather-layout-20261203-equal04/`
kiểm tra desktop 1440 và mobile 390, normal/reduced motion (4/4 qua). Desktop có
ba cột cùng chiều rộng/cao và cùng mép trên; mobile xếp dọc theo nội dung.
`LAYOUT_WIDTHS=1440,390` chọn kiểm tra tập trung trong cùng script. Build/typecheck
qua và bản frontend đã được cập nhật tại localhost:8080.
Gate tổng quát của skill báo `GATE: ERROR` vì không đọc được route có đăng nhập
và checker timeout; không coi gate đó là PASS. Kiểm tra trình duyệt riêng bên trên
dùng auth/chat fixture, bản dự báo đã lưu từ API và không gửi yêu cầu LLM thật.

Đã chốt báo cáo Word ngày 03/12/2026 trên kết quả thực nghiệm đã lưu:
`Bao_cao_KLTN_Weather_RAG_chot_ket_qua_20261203.docx` là phiên bản lịch sử;
bản dùng hiện tại là bản màu ở đầu README. Hồ sơ chốt vẫn nằm tại
[`reports/thesis_revision/20261203_final_snapshot/`](reports/thesis_revision/20261203_final_snapshot/).
Bản này có 201 trang, 71 bảng và 60 hình được đánh số (Word có 77 đối tượng bảng,
63 ảnh kể cả biểu mẫu/logo); 312 tham chiếu trang đã cập nhật. Có 84 đối chiếu số
liệu/cấu trúc/nguồn và kiểm bản render; giữ nguyên các bảng Weather lịch sử.
Đã gộp Top-K 1/3/6, reranking D–E, 67 bộ ba văn phong, Decision và các snapshot
nội dung hợp lệ Groq/GGUF. Không chờ quota hoặc yêu cầu chấm đủ mọi ô để chốt.
Không huấn luyện, gọi giám khảo, thay Weather/MOS, corpus hay active release.

Hiện vật và trách nhiệm: `reports/thesis_revision/20261203_final_snapshot/finalize_thesis.py`
chỉ dựng bản sao Word từ CSV/snapshot; `export_word.ps1` cập nhật field và xuất
PDF bằng Word; `render_native_pdf.py` dùng renderer của skill documents để tạo
ảnh QA từ PDF đúng bản Word. `artifact_manifest.json` giữ checksum bản gốc,
đầu vào, bản cuối và kiểm chứng. Bản nguồn là Word 196 trang ngày 02/12 tại
`reports/thesis_revision/20261202_measured_results/`; không ghi đè nguồn.
Trạng thái: hoàn thành bản báo cáo theo phạm vi chốt. Công việc cá nhân còn lại
là điền tên/MSSV/GVHD và biểu mẫu nhà trường bằng thông tin thực; cập nhật kết
quả nghiên cứu khác chỉ khi người dùng yêu cầu một bản mới.

Phạm vi chốt giám khảo được người dùng rút gọn: nhận xét trên snapshot ý kiến hợp lệ
đã nhận, ghi đúng N câu/đáp án/tiêu chí, điểm số/null, lỗi và phần chưa chạy; không
bắt buộc đủ 72 lượt hoặc 2.000 ý kiến. Không chấm lại hoặc mở thêm mẫu để tăng điểm.
Snapshot đã nhập: 31 ý kiến hợp lệ (16 có điểm, 15 null); ZIP tiến độ mới chưa nhận.
Kết luận chỉ mô tả tập con hợp lệ, tách backend Groq/GGUF và không gọi là độ chính
xác toàn hệ thống. Chi tiết mới nhất: `reports/research_completion/20261202_run02/CURRENT_PROGRESS.md`.
Hướng dẫn chạy đủ 64 lượt bên dưới là phương án cũ, không còn điều kiện chốt.

Kết quả Kaggle đã nhập: [RESULTS_AND_CONTINUATION.md](reports/research_completion/20261203_local_judge_import01/RESULTS_AND_CONTINUATION.md).
Worker chạy 8/72 lượt rồi dừng theo điều kiện ba FAILED liên tiếp: đã thử 230 mục,
31 ý kiến hợp lệ, 199 bị loại; còn 64 lượt/1.770 mục chưa thử. GPU đã offload 25/25.
Chạy [CONTINUE_REMAINING64_CELL.txt](reports/research_completion/20261202_run02/CONTINUE_REMAINING64_CELL.txt)
trong cùng session: giữ nguyên 8 outcome cũ (kể cả lỗi), chỉ gửi tối đa 64 lượt mới,
không đổi prompt/evidence/validator, bỏ riêng early-stop của lịch hữu hạn bằng
adapter trong bộ nhớ có receipt; không sửa frozen bundle hoặc chạy lại build từ đầu.
`local_judge.py:run_jobs` cho phép cấu hình `stop_after_consecutive_failures=0`
cho lịch hữu hạn; mặc định 3 giữ nguyên. Output mới: `local_judge_results_remaining64_fix03.zip`.
Các cell driver/log trước đây chỉ dùng cho lỗi tương ứng, không chạy lại lúc này.
Chưa sửa Word; phép đo Weather vận hành mới không còn là điều kiện chốt đợt này.

Kaggle đã build thành công `llama-server` và tải mô hình đúng checksum, nhưng ZIP
`local_judge_results_cuda_fix01.zip` **chỉ có chẩn đoán, 0 lượt chấm**: worker
không thấy dòng full GPU offload trong log mặc định verbosity=3. Bằng chứng đã
kiểm manifest/hash tại `reports/research_completion/20261203_cuda_fix01_diagnostics01/`.
Chạy [GPU_LOG_RECOVERY_CELL.txt](reports/research_completion/20261202_run02/GPU_LOG_RECOVERY_CELL.txt)
trong cùng session để bật `LLAMA_ARG_LOG_VERBOSITY=5`, giữ worker/bundle bất biến,
kiểm full-offload và tận dụng build/mô hình cũ; không Run All. ZIP mới:
`local_judge_results_gpu_log_fix02.zip`, receipt: `gpu_log_recovery_fix02.json`.
Mã nguồn `local_judge.py` mới cũng truyền verbosity=5 và tắt màu trong lệnh server;
không thay gói đã khóa hoặc nới kiểm GPU. 23 kiểm thử phần mềm đạt, gồm chặn
request đã thử và khôi phục biến môi trường. Đây là checkpoint chẩn đoán trước khi nhận 31 ý kiến hợp lệ ở lượt gpu_log_fix02.

Khắc phục build giám khảo trên Kaggle khi CMake thiếu `CUDA::cuda_driver`:
[`CUDA_DRIVER_RECOVERY_CELL.txt`](reports/research_completion/20261202_run02/CUDA_DRIVER_RECOVERY_CELL.txt).
Dán vào một cell mới trong session đang lỗi; không Run All hoặc thay dataset.
Cell xác định driver thực đã nạp, truyền `CUDA_cuda_driver_LIBRARY` vào cache
CMake cũ, giữ commit/bundle và log lỗi, chặn chạy nếu đã có request chấm,
xuất `local_judge_results_cuda_fix01.zip` và receipt driver riêng.
`pipelines/knowledge/local_judge.py` hiện tự tìm driver thật trước configure,
ghi đường dẫn trong môi trường và hiện đuôi build.log khi lỗi; các package
đã đóng dấu trước đó giữ nguyên. `tests/test_local_judge.py` kiểm chọn thư
viện có version, từ chối stub/missing/ambiguous và bảo toàn log lỗi. Đây là
kiểm môi trường build, không phải lượt chấm hoặc kết quả GPU đã hoàn thành.

Bản làm việc chờ gộp Word:
[`REPORT_MERGE_NOTES.md`](reports/research_completion/20261202_run02/REPORT_MERGE_NOTES.md)
đã gom bốn bảng Top-K, đối chứng reranking, văn phong ba cách trả lời và
Decision từ CSV cũ; giữ đúng mẫu số, nhãn/giám khảo và các kết quả giảm.
`REPORT_MERGE_CHECKS.json` cùng thư mục lưu 43 đối chiếu số học/danh tính,
checksum nguồn và bản nháp; đây không phải benchmark hoặc điểm chất lượng mới.
Không sửa Word, không gọi provider hoặc suy luận mô hình trong bước tổng hợp.

Phần chờ gộp Word trong `reports/research_completion/20261202_run02/EVALUATION_METHODS.md`
đã có phương pháp và số đo đối chứng reranking D–E trên 60 câu: BGE tăng nhẹ
Recall/Hit@6 nhưng giảm Precision/MRR, nDCG gần như không đổi. Giữ nguyên
benchmark và nhãn AI đã có; không suy cải thiện toàn diện hoặc chạy lại.

Đã bổ sung nguồn nghiên cứu gốc về chọn Top-K/chunking (RAG, RAGChecker,
RankRAG, Rethinking Chunk Size) vào phần chờ gộp Word trong
`reports/research_completion/20261202_run02/EVALUATION_METHODS.md`.
Phân biệt K ứng viên với K ngữ cảnh; Top-10 có tiền lệ nghiên cứu, không có
cơ sở mặc định loại bỏ. Giữ nguyên thí nghiệm và cấu hình đang có.

Phạm vi đánh giá và nội dung chờ gộp Word:
[`EVALUATION_METHODS.md`](reports/research_completion/20261202_run02/EVALUATION_METHODS.md).
Giữ RAG 60 câu/K=1/3/6, văn phong trên 67 câu so sánh đầy đủ và bộ nội dung
100 câu cũ/281 đáp án/10 tiêu chí. Giữ Top-6 để ưu tiên Recall trong ba mức
đã đo; báo Precision giảm. Top-10 chưa có so sánh tương ứng, không kết luận
kém hơn. Đã lưu đoạn phương pháp, kết quả và trả lời bảo vệ; chưa sửa Word.
Không tăng cohort/K hoặc chấm lại outcome lỗi để lấy điểm khác.

[`FINAL_EVALUATION_HANDOFF.md`](reports/research_completion/20261203_evaluation_closeout01/FINAL_EVALUATION_HANDOFF.md)
gom kết quả 7 phần và lệnh chạy tiếp. Worker grid-qrels mở rộng đã dừng,
giữ 249 nhãn số và raw outcomes. Worker nội dung giữ nguyên, gói Kaggle
`outputs/local_judge_20261203_run02/` chỉ chấm 2.000 ô còn lại đã đóng gói,
không cần chạy BGE trước. Mọi điểm đã đo được giữ nguyên; lỗi và ô chưa
thực hiện báo riêng. Toàn bộ 7 phần/Word chưa được gọi là hoàn tất.

`reports/research_completion/20261203_evaluation_closeout01/CONTINUE_CONTENT_JUDGE.py`
là lệnh bàn giao: mặc định xem trạng thái, `--resume` tiếp tục đúng frozen
plan/queue cũ khi worker đã dừng; chặn chạy trùng và request chưa rõ kết quả.
Đầu vào/đầu ra: `outputs/llm_evaluation_20261203_answers_priority02/`.
Chạy: `python reports/research_completion/20261203_evaluation_closeout01/CONTINUE_CONTENT_JUDGE.py --resume`.

`pipelines/knowledge/retrieval_resume.py` và `tests/test_retrieval_resume.py`
phụ trách/kiểm cơ chế tiếp tục từ ứng viên và điểm đã lưu. Các gói
`outputs/retrieval_grid_bge_20261203_run03/` và
`outputs/retrieval_missing_only_20261203_run01/` đã được gác lại, không phải
bước cần chạy để công nhận benchmark A–F hiện có. Không sửa serving, Weather,
corpus hoặc trọng số trong các cập nhật phương pháp/bàn giao này.

Hệ thống hỗ trợ canh tác năm loại rau tại Bình Định trước đây / Gia Lai hiện
nay: cải xanh, xà lách, rau muống cạn, ngò rí, cải cúc. Dùng dự báo thời tiết,
tri thức có nguồn và thông tin vườn để hỗ trợ người trồng. Chưa có bằng chứng
để tuyên bố tối ưu tưới, tự động điều khiển hoặc tăng năng suất ngoài ruộng.

README này chỉ mô tả cách chạy và duy trì hiện tại. Toàn bộ README trước đây
được giữ nguyên tại [lịch sử nghiên cứu và triển khai](docs/archive/README_HISTORY_20261129.md).
Đường dẫn tương đối trong bản lịch sử tính từ gốc repository; lệnh của một phase
cũ không mặc nhiên là lệnh vận hành hiện tại.

## Bản chỉnh sửa khóa luận ngày 02/12/2026

Bản Word dẫn xuất từ tài liệu người dùng cung cấp được lưu tại
`outputs/thesis_revision_20261202/Bao_cao_KLTN_Weather_RAG_chinh_sua_20261202.docx`.
Luồng xử lý tài liệu: giữ bản gốc → chỉnh nội dung có đối chiếu hiện vật → cập
nhật tham chiếu trang bằng Word → xuất PDF tạm và kiểm tra bố cục. Hồ sơ sửa,
hash và kiểm tra nằm trong `.runtime/thesis_revision_20261202/`; đây là hiện
vật tài liệu, không là mã chạy hệ thống hoặc bộ dữ liệu RAG mới.

Bản sửa làm rõ quy trình nông nghiệp–RAG, nhãn/độ đo benchmark, truy vết
Decision và kết quả đối chiếu dự báo đã phát hành. Các kết quả lịch sử vẫn giữ
mốc dữ liệu riêng; rà soát ngày 02/12 không được diễn giải thành huấn luyện,
chấm LLM hoặc đánh giá chuyên gia mới. Bước nghiên cứu còn lại là hoàn tất
nhãn độc lập, phép đối chứng truy xuất và kiểm định tiến cứu; chỉnh báo cáo
không thay các phép đo đó. Weather, RAG phục vụ và active release giữ nguyên.

## Chấm sơ bộ retrieval bằng AI ngày 02/12/2026

Theo lựa chọn của người dùng, Codex đã đọc và đề xuất nhãn cho 177 cặp
câu hỏi–ứng viên thuộc năm câu development IRRIGATION-02, mỗi cây một câu.
Đầu vào là pilot đã khóa ở
`reports/research_completion/20261202_run02/phase3/annotation_pilot.csv`;
kết quả riêng ở `reports/research_completion/20261202_ai_review_run01/`.
`qrels_machine.csv` và `raw_agent_judgments.jsonl` giữ nhãn AI, đoạn nguồn,
locator và lý do từng cặp; `annotation_coverage.csv` giữ số dòng theo câu/tầng;
`review_summary.json`, `validation.json` và `artifact_manifest.json` giữ phạm
vi, kiểm tra nguồn gốc và checksum. Đây là dữ liệu review, không thêm corpus.

Chỉ điền `machine_suggested_label`; các nhãn người, phân xử và khả năng trả
lời độc lập còn trống. Codex tham gia xây hệ thống nên không là người đánh
giá độc lập. Đã kiểm 177 dòng giữ nguyên nguồn và bị bỏ qua ở bộ nhập nhãn
người; cả 177 thử chuyển nhãn AI thành nhãn người đều bị từ chối. Hai workbook
gốc giữ nguyên checksum. Chưa tính Precision/Recall/MRR/nDCG mới, chưa chấm
workbook Decision; còn 55 câu và 1.825 cặp của pilot cần review sơ bộ. Bước
tiếp theo là chấm các nhóm còn lại, kiểm trang nguồn/phạm vi và đối chiếu với
nhận xét người thật. Không dùng nhãn AI này để chọn cấu hình trên tập test.

## Luồng hiện tại

```text
IFS: 8 trạng thái đầu vào → Surface đã khóa → M0 → xác suất → gói dự báo lưu sẵn
                                                           ↓
Open-Meteo theo giờ → khoảng giờ người dùng chọn → Weather + Farm Context
                                                           +
Canonical corpus → view sinh trưởng/chăm sóc → RAG tham khảo có nguồn
SQL facts đã duyệt → quyền chọn hành động của Decision Engine
                                                           ↓
                                            Chat → lịch sử → PDF/HTML
```

- `/weather`: dự báo lưu sẵn, các biểu đồ chính hiện sẵn, dải dự báo theo giờ.
  Giữ riêng các nguồn và khoảng thời gian; không nội suy mốc sáu giờ thành giờ.
- `/chat`: trả lời việc đang hỏi trước; nguồn và điều kiện nằm trong phần tham
  khảo. Không đưa mã mô hình vào lời đáp cho người trồng.
- `/admin`: quản trị, monitoring, trace, xem xét evidence và ledger tác vụ.
- Weather AI hiện là tuyến thử nghiệm có forecast; các cổng phê duyệt nguồn,
  vận hành và dùng nông học vẫn được giữ. GET đọc gói, không huấn luyện lại.
- Canonical RAG mặc định diễn đạt bằng code, không gọi LLM ở mọi câu. E5,
  Qdrant, BM25/hybrid và reranking đã có thành phần/benchmark riêng; bật một
  tuyến phải theo cấu hình và phép đo của tuyến đó. Không đồng nhất có index
  với hybrid đã được bật hoặc câu trả lời đã đúng nông học.
- MOS SQL là tuyến lưu trữ/đối chứng riêng. Không dùng độ mới của MOS cũ để
  mô tả độ mới của gói Weather AI hiện tại. Không thêm đất vào runtime.

## Chạy local

Chuẩn bị `.env` theo [.env.example](.env.example); không ghi secret vào Git.
Khởi động Docker Desktop trước:

```powershell
docker compose up -d
docker compose ps
```

Trang web: `http://localhost:8080`; API health/readiness:
`http://localhost:8000/health`, `http://localhost:8000/ready`.
Admin và người trồng dùng phiên đăng nhập riêng. Readiness cho biết dịch vụ có
thể phục vụ request, không chứng minh độ đúng dự báo hoặc tư vấn.

```powershell
# Sau khi sửa backend; đợi healthy trước khi gọi API.
docker compose build backend
docker compose up -d --no-deps backend
# Sau khi sửa frontend.
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
docker compose build frontend
docker compose up -d --no-deps frontend
```

## Lấy dữ liệu và duy trì hằng ngày

| Việc | Cách chạy hiện tại | Khi nào / giới hạn |
| --- | --- | --- |
| IFS và gói dự báo mới | `python -X utf8 -m pipelines.weather.surface_operations tick` | Task kiểm tra mỗi giờ; cần đủ tám trạng thái; giữ gói cũ nếu nguồn chưa đủ |
| ERA5/ERA5T làm nhãn | `python -X utf8 -m pipelines.weather.surface_operations era5-watch` | Watcher riêng, giữ job CDS đã có, chờ và tải tiếp; không gửi lại POST chỉ vì chờ lâu |
| Trạng thái thu dữ liệu | `python -X utf8 -m pipelines.weather.surface_operations status` | Phân biệt có forecast, chờ nguồn, archive có nhãn và nhãn còn thiếu |
| Đánh giá thành phần | `python -X utf8 -m pipelines.system_evaluation scheduled --output reports/system_evaluation` | Mỗi ngày, chạy trong môi trường Docker; không gọi provider/LLM, train hoặc promote |
| Trạng thái đánh giá | `python -X utf8 -m pipelines.system_evaluation status` | Kiểm checksum, độ mới, mã nguồn đã đổi và lần chạy thất bại gần nhất |

```powershell
# Cài/kiểm tra hai task lấy dữ liệu đã có.
./infra/weather-surface-tasks.ps1 -Action Status
# Chỉ Install nếu cần đăng ký hoặc sửa task hiện hành.
./infra/weather-surface-tasks.ps1 -Action Install
# Đánh giá mỗi ngày 08:30 theo giờ Windows local và kiểm tra khi đăng nhập.
./infra/system-evaluation-task.ps1 -Action Install
./infra/system-evaluation-task.ps1 -Action Status
./infra/system-evaluation-task.ps1 -Action Run
```

Task dùng user hiện tại, quyền hạn chế, không lưu mật khẩu; máy phải thức, user
đã đăng nhập và Docker đang chạy. Không phải dịch vụ 24/7 khi máy tắt. Job đo có
khóa chống chạy trùng, timeout, bằng chứng bất biến và trạng thái thất bại; không
chạy lại trong 20 giờ khi vẫn dùng mã nguồn đã đo. Lần đo mới chỉ đối chiếu lần
trước nếu cohort, đồng hồ, snapshot tri thức, ý nghĩa và mẫu đo tương thích.
Đo thất bại không xóa hoặc che kết quả thành công trước.

### ERA5 và nút huấn luyện local

[Kết quả triển khai và kiểm tra](reports/system_maintenance/20261129_local_training/RESULTS.md).

`/admin/weather` hiển thị bộ ERA5 lịch sử (01/01/2014–31/07/2026), khoảng ngày
thực sự hoàn tất trong kho bổ sung, ngày nguồn công bố đến, yêu cầu đang chờ,
lần kiểm tra/tải gần nhất và số mẫu train/validation/test mới. Kho bổ sung chưa
hoàn tất ngày nào thì ghi rõ; không biến ngày nguồn quảng bá thành ngày đã tải.
Thông tin nông nghiệp hiện có vẫn được phục vụ; metric kiểm chứng nội bộ không
là công tắc đợi corpus hoàn chỉnh mới trả lời.

Theo lựa chọn chạy local, cài worker chờ yêu cầu từ giao diện:

```powershell
./infra/weather-training-task.ps1 -Action Install
./infra/weather-training-task.ps1 -Action Run
./infra/weather-training-task.ps1 -Action Status
python -X utf8 -m pipelines.weather.surface_training status
```

Worker dùng Python local có NumPy, pandas/pyarrow, PyTorch và matplotlib; không
gửi dữ liệu lên Kaggle. Nút **Bắt đầu huấn luyện** tạo job khi đủ dữ liệu và worker
có heartbeat; chọn tinh chỉnh từ trọng số hoặc huấn luyện ứng viên từ đầu. GET
`/api/admin/weather/learning` chỉ đọc trạng thái; POST `/api/admin/weather/training`
cần xác thực admin, `mode=fine_tune|retrain`, `confirm=true`, không nhận lệnh/path
tùy ý. Máy phải thức, đăng nhập; worker không tự khởi tạo job huấn luyện.

`configs/weather_surface_training.json` khóa pilot CPU 3 epoch, 2 thread, seed và
replay train cũ. Tám mốc lịch sử + 60 mốc nhãn mới phải liên tục; chia origin mới
60/20/20, bỏ nhãn chồng lấn với purge 360h. Old validation/test không vào train.
Validation chọn epoch, test so ứng viên với **một member L8 đã khóa**, không phải
ensemble phục vụ. Test dùng lại là development exposure, không gọi held-out mới.
Output riêng `.runtime/weather_surface_training/{jobs,runs}/`: snapshot/checksum,
code/config, trọng số, loss history, metrics CSV, raw predictions, PNG và báo cáo.
Lỗi/timeout được lưu; không thay active release, tự promote hoặc tuyên bố skill
IFS từ metric ERA5. Research trainer Kaggle cũ giữ nguyên, worker local mới là
luồng được người vận hành chủ động yêu cầu.

## Đánh giá để quyết định nâng cấp

| Thành phần | Bộ đo / baseline | Cách đọc kết quả |
| --- | --- | --- |
| Weather | `pipelines/system_evaluation.py`, `pipelines/weather/skill_evaluation.py`, các benchmark frozen Surface/MOS/RAW | MAE/RMSE/Bias, mưa/xác suất, cùng cohort và reference; bảng lịch sử không biến thành điểm IFS đang chạy |
| RAG | `pipelines/knowledge/agronomy_evaluation.py`, `pipelines/rag_evaluation.py` | Tách kiểm nguồn/phạm vi khỏi Recall/MRR/nDCG; nhãn relevance/chuyên gia chưa có thì giữ thiếu |
| Decision | `pipelines/knowledge/agronomy_evaluation.py` | Full / weather-only / rag-only, lỗi cấu trúc, abstention, coverage; số hành động không phải độ đúng |
| Văn phong/prompt | `pipelines/knowledge/answer_quality.py` | Chấm mù cùng câu/clock/forecast/knowledge; development để sửa, không dùng lại test như held-out mới |
| Vận hành | Prometheus + Loki + `/api/admin/evaluation` | Độ mới, lỗi, p95, task bị dừng, checksum; không gộp thành một “accuracy hệ thống” |

```powershell
# Đo thủ công trong SQL snapshot read-only, chọn thư mục mới.
docker compose run --rm --no-deps --volume "${PWD}:/workspace" --workdir /workspace --env PYTHONPATH=/workspace/backend:/workspace --entrypoint python backend -m pipelines.system_evaluation run --output reports/system_evaluation/NEW_RUN
python -m pipelines.system_evaluation compare --before reports/system_evaluation/BEFORE --after reports/system_evaluation/AFTER --output reports/system_evaluation/NEW_COMPARISON
$env:PYTHONPATH='backend;.'
python -m pytest tests/test_system_evaluation.py tests/test_metrics.py tests/test_monitoring_config.py -q
```

Sau mỗi thay đổi: cố định input/baseline → đo → xem cả giảm điểm và ca thiếu →
sửa development → đo lại → chỉ áp dụng trong phạm vi bằng chứng cho phép.
Không có lịch tự gọi LLM trả phí hoặc tự chọn/promote model. Prompt A/B cũ là
thí nghiệm riêng, không gán mọi tiến bộ của code cho system prompt.

### Hoàn thiện bằng chứng nghiên cứu (02/12/2026)

`pipelines/research_completion.py` kiểm tra chỉ đọc canonical, view, asset gốc,
benchmark/exposure, hồ sơ thực nghiệm và cohort Weather thực dùng. Các số SQL
và Qdrant lịch sử không thay cho truy vấn hiện tại. Probe Docker đã lọc thông
tin xác thực nằm tại `.runtime/research_completion/20261202/runtime_probe.json`.
Tại probe 02/12, PostgreSQL/MinIO/Qdrant dừng và backend restarting; điều này
chặn đo runtime mới nhưng không chặn khảo sát snapshot. Không thay active release.

```powershell
python -X utf8 -m pipelines.research_completion audit --output reports/research_completion/NEW_RUN/phase1 --runtime-probe .runtime/research_completion/20261202/runtime_probe.json
python -X utf8 -m pipelines.research_completion verify --output reports/research_completion/NEW_RUN/phase1
python -X utf8 -m pipelines.research_completion knowledge --audit reports/research_completion/NEW_RUN/phase1 --output reports/research_completion/NEW_RUN/phase2
python -X utf8 -m pipelines.research_completion retrieval-prepare --audit reports/research_completion/NEW_RUN/phase1 --output reports/research_completion/NEW_RUN/phase3
python -X utf8 -m pytest tests/test_research_completion.py -q
```

Output theo run bất biến: CSV kiểm kê, kiểm span/FK/hash, lịch sử tiếp xúc bộ
câu hỏi, cấu hình đã lọc, cohort train theo năm, danh sách bằng chứng thiếu và
manifest. Phase 2 tạo EDA theo các tổ hợp thực có, giá trị nguồn, review queue
chưa gán nhãn và PNG 300 DPI; không nhân toàn bộ cây × stage × đại lượng.
`tests/test_research_completion.py` kiểm tính bất biến, phát hiện đổi input/output,
span gốc, giá trị thiếu và việc technical review không biến thành local approval.

Phase 1 được chấp nhận tại `reports/research_completion/20261202_run02/phase1`
(44/44 kiểm cấu trúc/hash). Run01 được giữ để truy vết lỗi bộ audit: file
rejections không thuộc manifest bảng chính, phải kiểm qua input receipt của view;
không phải phát hiện corpus hỏng. Chưa hoàn tất toàn bộ nhiệm vụ bảy phase.
Phase 2 được chấp nhận ở `20261202_run02/phase2_attempt03`: 543 tổ hợp thực có,
92 mục thiếu stage trong view, 625 evidence khác nhau; không có nhãn chuyên gia
mới. Attempt đầu giữ marker lỗi đường dẫn CLI; attempt02 giữ kết quả đo nhưng
biểu đồ nhãn dài được thay bằng bản ngang ở attempt03 để tránh cắt chữ.
`retrieval-prepare` tạo pilot CSV che method/rank/score từ câu development cũ,
ánh xạ legacy ID đến canonical bằng alias và kiểm hash chunk/vector trước khi
đo cấu trúc. Chưa dùng nhãn máy để chọn chunking/hybrid/reranker; các điểm cần
nhãn độc lập vẫn trống. Thư mục run mới là đường dẫn dưới
`reports/research_completion/`, không phải đường dẫn corpus phục vụ.

### Bộ xác nhận câu trả lời và system prompt

`pipelines/knowledge/answer_confirmation.py` khóa 100 câu ứng viên (20 họ tình
huống, 20 câu/cây), prompt, lịch chấm và clock; replay chỉ đọc canonical/SQL và
một gói TCN nhận đầu vào IFS đã phát hành. Sau đó chuẩn bị gói gửi Gemini,
chấm mù qua Groq, xuất điểm và độ ổn định. Đây là replay bộ diễn đạt dùng chung,
không phải kiểm thử toàn bộ HTTP/auth/lịch sử hội thoại. Không tạo dự báo mới,
không ghi hội thoại, không đổi trọng số, release hoặc prompt phục vụ.

Input đã khóa ở `outputs/answer_confirmation_20261202_run01/dataset_02/`, clock
`2026-12-02T04:42:46Z`; capture có 100 đầu ra, không lỗi thực thi. Chưa chứng
nhận các họ độc lập ngữ nghĩa với dữ liệu cũ. Ba phương án là rule renderer,
Gemini base và Gemini candidate; final system là alias của rule renderer.
So sánh prompt chỉ hợp lệ khi cả hai đáp án thực tế dùng cùng model và context.
Không tự tạo đáp án thiếu, không đổi model giữa cặp và không tự retry API.
Gói gửi lần đầu chứa trace Decision dư thừa; giữ lại lỗi 429, gói đã sửa ở
`remote_requests03/` chỉ gửi đầu ra Decision đã khai báo và toàn bộ claims được
chọn. Raw trace đầy đủ vẫn nằm trong capture. `generation04/` tiếp tục các job
chưa gọi từ `generation03/`, giữ cả lỗi 503/504 cũ; lỗi transient từng ca không
được điền thành đáp án. Mọi lượt mới phải dùng thư mục mới.

`--rule-only` chạy chẩn đoán riêng đầu ra hiện tại, không đo hiệu ứng prompt và
không đo đảo thứ tự với một đáp án. `rule_judge03/` dự kiến 100 lượt thường và 20
lượt lặp, nhưng đã dừng ở biên yêu cầu hoàn tất khi Gemini sinh xong để ưu tiên
thí nghiệm chính; giữ riêng kết quả prefix, không trộn vào điểm chính.
`generation04/generation_manifest.json` khóa đủ 200 job: 181 đáp án và 19 lỗi,
81 cặp prompt hoàn chỉnh cùng phiên bản Gemini. `primary_judge01/` chấm 100 câu
với các phương án thực sự có, giữ mask phương án thiếu; so sánh prompt chỉ dùng
cặp đủ và tương thích. Lịch chính có thêm 20 đảo thứ tự và 20 chấm lặp. Phần
nguồn giống nhau được gửi một lần rồi nối nguyên văn vào từng đáp án; kiểm
quote vẫn dùng toàn bộ câu gốc. Không xóa nguồn để giảm token.
Nếu full verification context quá lớn, giữ đủ câu trả lời và panel
nguồn để chấm văn phong, ghi `JUDGED_STYLE_ONLY` và để trống content preservation.
Trường hợp vẫn quá lớn bị loại rõ ràng, không cắt câu trả lời để tăng điểm.
Điểm LLM và nhận xét của agent được giữ riêng, không phải nhãn người/chuyên gia.

`primary_judge01` dừng do quota sau 67 lượt (63 style opinions, bốn lỗi).
`judge --continue-from` kiểm cùng cohort/capture/model/protocol, kế thừa nguyên
byte cả thành công và thất bại, chỉ gọi job chưa attempted; orphan `.attempt`
phải được đối chiếu trước, không retry ngầm. `primary_judge02` thêm hai opinions
và một lỗi 429: tổng 65 hợp lệ, năm lỗi, 70 job chưa gọi trong lịch 140. Cả hai
process đã terminal, không còn báo đang chạy. `judge_schedule_status.csv` giữ
toàn bộ mẫu số kể cả NOT_ATTEMPTED. Không gọi 65 opinions là 65 câu độc lập.

Kết quả từng phần ở `reports/research_completion/20261202_primary_judge_stopped02/`
và `20261202_answer_partial_analysis01/`: 39 câu có đủ ba phương án/cặp Gemini
tương thích, thuộc mười họ; candidate có điểm trung bình sáu tiêu chí cao hơn
ở 12 câu, bằng ở 18, thấp hơn ở chín. Đây là nhận xét văn phong của LLM trên
prefix đã tiếp xúc, không độ đúng nông học hoặc kết quả đầy đủ 100 câu. Có
CSV, hình 300 DPI, stability và ví dụ nguyên văn của cả ba nhóm, chọn ID đầu
nhóm theo quy tắc khai báo; không chỉ giữ câu tốt. Quota và missing opinions
không thành điểm zero, chưa chọn/publish prompt. Source panels giữ nguyên;
content_preservation của các lượt STYLE_ONLY vẫn null.

Sau thời điểm provider gợi ý, `primary_judge03` dùng `--max-new-jobs 1` và chỉ
gọi một job chưa attempted rồi kết thúc: tổng mới 66 style opinions, năm lỗi,
69 job chưa gọi. Cờ này giới hạn số request mới mà vẫn giữ nguyên lịch 140 và
mọi outcome cũ; không tạo thành subset test mới. Báo cáo tổng ở
`reports/research_completion/20261202_primary_judge_bounded03/`. Các số 39 paired
cases và 12/18/9 của hình trước thuộc snapshot 65 opinions, không âm thầm gắn
chúng cho lượt mới có thêm câu. Chưa promote prompt.

`primary_judge04` hoàn thành thêm một job đảo thứ tự chưa attempted: tổng
67 opinions hợp lệ, năm lỗi và 68 job chưa gọi trong lịch 140; process đã kết
thúc. Báo cáo tại `reports/research_completion/20261202_primary_judge_bounded04/`.
Giới hạn quota vẫn áp dụng; không gọi lại các outcome đã thất bại. Các opinions
mới vẫn chỉ chấm văn phong, chưa có điểm content-preservation.

`primary_judge05` thêm một lượt chấm lặp hợp lệ: 68 style opinions, năm lỗi,
67 job chưa attempted; không còn process chấm chạy. Snapshot mới ở
`reports/research_completion/20261202_primary_judge_bounded05/`. Không gắn các
số tổng hợp của snapshot 65 opinions cho snapshot này.

`answer_confirmation audit-content` kiểm riêng nội dung từ đúng cohort/capture/
generation đã khóa; không gọi provider hoặc đổi prompt đang phục vụ. Hàm kiểm
hash toàn bộ generation, quét citation marker trong toàn bộ câu trả lời và
panel nguồn, rồi nhập nhận xét AI có quote và anchor vào context gốc. Các mục
chưa review giữ null, API failures không thành câu trả lời đúng hoặc điểm 0.
Artifact mới tại `reports/research_completion/20261202_answer_content_audit03/`:
281 câu trả lời có sẵn trong 300 phương án dự kiến; 181/181 panel Gemini giữ
nguyên, nhưng tám câu của prompt ứng viên thêm marker không có mục nguồn đối
ứng. Trên cùng 81 cặp Gemini tương thích, base có 0/81 lỗi marker, candidate có
8/81; 19 cặp thiếu hoặc không tương thích bị loại rõ ràng. Chỉ số này càng thấp
càng tốt, không phải độ đúng nội dung hoặc xác nhận nguồn hỗ trợ phát biểu.
Có CSV theo câu/cặp, hình đen trắng 300 DPI đã xem và bản evaluator đã chạy.

Review AI có chủ đích một họ câu hỏi về phân vị: năm cây, 14 câu trả lời có
sẵn, 15 nhận xét theo tiêu chí. Gặp nhầm dự báo điểm thành P90, gọi P50 là
trung bình, và gắn bộ số vào giờ không rõ/sai khoảng; bộ diễn đạt theo quy tắc
chưa trả lời khái niệm trong năm case đó. Nhận xét chỉ áp dụng cho tiêu chí đã
xem, không chứng nhận mọi nội dung của 14 câu hoặc accuracy của 100 câu. Chưa
chọn prompt ứng viên do các lỗi nội dung đã quan sát. Bước tiếp theo: hoàn tất
review các họ còn lại và lịch giám khảo, giữ riêng semantic/content với style.

```powershell
python -X utf8 -m pipelines.knowledge.answer_confirmation audit-content --run outputs/answer_confirmation_20261202_run01/dataset_02 --capture outputs/answer_confirmation_20261202_run01/capture --generation outputs/answer_confirmation_20261202_run01/generation04 --review-plan reports/research_completion/20261202_content_review_plan06.json --output reports/research_completion/NEW_RUN/content_audit
```

Plan chỉ ràng buộc câu trả lời/context snapshot tương ứng, không tái sử dụng
nhãn cho câu khác. `tests/test_answer_confirmation.py` kiểm quote/context drift,
citation mới khi panel rỗng và mẫu số khi generation thất bại. Bộ kiểm tra tập
trung sau thay đổi có 49 tests qua; không dùng số tests làm thước đo chất lượng.

`answer_confirmation audit-exposure` đối chiếu ngữ nghĩa sơ bộ theo họ với đúng
question banks đã khóa trước replay. Bản `20261202_answer_semantic_exposure01/`
đọc 20 đại diện họ, ràng buộc 36 câu đối chiếu literal từ 12 file lịch sử
(1.220 bản ghi, 211 dạng chữ sau chuẩn hóa cây; không phải 211 họ độc lập).
Agent đánh dấu bảy họ chồng lặp năng lực cũ, hai họ kết hợp các năng lực cũ,
chín họ cùng chủ đề nhưng khác tác vụ cụ thể và hai họ chưa xác định. Không
chuyển nhãn AI thành chứng nhận unseen; 100 câu là 20 họ × năm cây. Dataset,
đồng hồ, câu trả lời và lịch chấm gốc giữ nguyên để báo cả kết quả bất lợi.
Các câu đã dùng phân tích lỗi không được tái dùng làm test cuối sau sửa chữa.

```powershell
python -X utf8 -m pipelines.knowledge.answer_confirmation audit-exposure --run outputs/answer_confirmation_20261202_run01/dataset_02 --review-plan reports/research_completion/20261202_exposure_review_plan01.json --output reports/research_completion/NEW_RUN/semantic_exposure
```

CLI kiểm hash population lịch sử, quote câu cũ/mới, đủ mọi họ và không lan nhãn
đại diện nếu các câu trong họ thực sự khác tác vụ. `tests/test_answer_confirmation.py`
kiểm các ràng buộc này và không cho nhãn AI xác nhận độc lập. Bộ checks tập trung
mới có 50 tests qua, không phải độ đúng ngữ nghĩa/nông học của benchmark.

Đối chiếu luận văn mới nhất bổ sung tại
`reports/research_completion/20261202_thesis_reconciliation03/`: 34 nhận xét ở
31 block có quote chính xác, gắn 55 evidence files. Bốn đề nghị mới giữ riêng
kết quả pilot lịch sử và bổ sung chồng lặp họ câu hỏi, lỗi citation 8/81, lỗi
nội dung nhóm P90 và chín hồ sơ cảnh báo nguồn. Chưa sửa DOCX, chưa duyệt mới
bố cục hoặc mọi đoạn của báo cáo; chưa chọn prompt ứng viên hoặc đổi phục vụ.

Checkpoint thống nhất mới: `reports/research_completion/20261202_evidence_bundle07/`,
giữ liên kết SHA đến raw runs và chỉ chép bảng/hình cần đọc. Bảng 42 yêu cầu ghi
riêng NO-GO cho chọn prompt ứng viên có lỗi nội dung, không diễn giải thành độ
đúng của phương án cơ sở hoặc cho rằng toàn mục tiêu đã hoàn thành. Các bundle
trước giữ nguyên; trạng thái watcher là quan sát lúc 08:19:55 UTC, không hứa dữ
liệu ERA5 đã tải xong. Không chạy lại mô hình chỉ để cập nhật checkpoint.

Delta sau bundle07: `20261202_answer_content_audit05/` đã kiểm theo tiêu chí
91 nhận xét AI trên 86 câu trả lời có sẵn của 30 câu hỏi/sáu họ. Bao gồm cả ví
dụ giải thích đúng và lỗi: dùng SSR khác 0 thành không có SSR; thêm cận nhiệt
độ chưa được cấp trong cửa sổ; lẫn UTC/giờ Việt Nam; tự đổi Decision chưa chốt
tưới thành hoãn tưới; bỏ giới hạn loại độ ẩm 70–80% chưa xác định. Đây là review
có mục tiêu, không phải chứng nhận mọi nội dung của 86 câu hoặc accuracy.

Auditor đã sửa parser để đọc cả nhóm citation `[1, 2]`/`[1; 2]`, không chỉ `[1]`.
Đã chạy lại cùng 300 phương án đã khóa: 281 câu có sẵn, 25 dạng marker số được
nhận, không còn dạng marker số chưa parse trong cohort này. Kết quả vẫn là tám
câu candidate có marker thiếu nguồn đối ứng trên cùng 81 cặp, không đổi thành
tuyên bố chất lượng câu trả lời đã cải thiện. Kiểm thử tập trung có 51 tests qua.
Plan mở rộng ở `reports/research_completion/20261202_content_review_plan03.json`;
các criterion chưa xem giữ null. Bundle07 vẫn là checkpoint trước delta này.

`primary_judge06` thêm một normal opinion hợp lệ: tổng 69 style opinions, năm
failures, 66 job chưa attempted; process đã kết thúc. Số liệu tại
`reports/research_completion/20261202_primary_judge_bounded06/`. Không thay model,
retry failures, promote prompt hoặc sửa phục vụ. Chưa đánh giá hết nội dung 100
câu; bước tiếp theo là các họ còn lại và lịch chấm còn thiếu theo quota.

Checkpoint mới hơn: `20261202_answer_content_audit06/` giữ nguyên 91 nhận xét
trước và thêm 48 nhận xét theo tiêu chí, tổng 139 nhận xét trên 128 câu trả lời
của 45 câu hỏi/chín họ đã tiếp xúc. Trong phần thêm có 18 nhận xét hỗ trợ ý
chính hoặc việc giữ giới hạn, 22 nhận xét đáp ứng một phần và tám nhận xét có
lỗi; đây không phải tỷ lệ đúng/sai toàn bộ câu trả lời. Các lỗi gồm gán cửa sổ
hai ngày thành sáu giờ, lẫn UTC với giờ Việt Nam, coi 24 giờ dữ liệu là 24 giờ
đầu và tổng mưa 7,66 mm không khớp các khoảng nguồn. Plan tại
`reports/research_completion/20261202_content_review_plan04.json`.

`answer_confirmation.py` còn xuất `weather_temporal_contexts.jsonl`: các đầu
mút giờ Việt Nam, mốc tức thời, hạn bản tin, tổng riêng của những khoảng mưa
nằm trọn cửa sổ và phần không tách được. Có 100 bản ghi kiểm tra: 65 có cửa
sổ để tính, 35 không có cửa sổ yêu cầu nên giữ trạng thái thiếu, không điền 0.
Ví dụ cửa sổ 16–18/12 có 6,7016699 mm trong bốn khoảng từ 01:00 ngày 16 đến
01:00 ngày 17; chưa có tổng cho toàn bộ 48 giờ. Không chia tỷ lệ khoảng giao
một phần, không nội suy nhiệt độ, không coi mốc cuối hoặc số giờ đủ là độ phủ
liên tục. Đo lại cùng 300 phương án trong
`20261202_temporal_content_comparison01.json` giữ nguyên danh tính câu trả lời,
nguồn và tám lỗi citation; không có tuyên bố cải thiện đáp án. Kiểm thử tập
trung: 54 tests qua, một cảnh báo SQLAlchemy local cũ.

`20261202_primary_judge_bounded08/` ghi nhận 70 lượt chấm văn phong hợp lệ,
sáu lượt lỗi và 64 job chưa chạy trong lịch 140 job. Lượt lỗi mới ở judge07
bị validator loại vì quote không có trong câu trả lời; đã kiểm lại offline,
không sửa hoặc retry lượt đó. Judge08 chỉ chạy một normal job chưa attempted.
Không có process chấm đang chạy; chưa đủ cơ sở promote prompt. Kaggle vẫn
chưa được thực thi: browser access host unavailable và chưa có đường dẫn
`common_view_results.zip` để nhập. Bundle07 vẫn là checkpoint cũ, chưa bao
gồm các delta này. Bước tiếp theo là hoàn tất nội dung các họ còn lại, các
lượt chấm còn thiếu theo quota và nhập kết quả GPU khi có file thật.

Checkpoint nội dung mới nhất: `20261202_answer_content_audit07/`, plan05:
172 nhận xét trên 155 câu trả lời của 55 câu hỏi/11 họ; 139 nhận xét trước
giữ nguyên. Nhóm tuổi cây bổ sung 33 nhận xét: bỏ sót cách phân biệt DAS/DAT/DAC,
chuyển chiều dài thân giống 20 cm thành chiều dài rễ, áp loại độ ẩm chưa rõ
thành ẩm đất và gắn nguồn tỉa định cây vào quyết định thu tiếp. Các criterion
được nguồn hỗ trợ vẫn ghi riêng; đây không phải 172 lỗi hoặc accuracy.

Auditor xuất thêm `targeted_content_pairwise.csv` và
`targeted_content_comparison.csv`: chỉ ghép cùng câu hỏi, criterion và context;
hai prompt còn phải cùng model trả về. ISSUE/PARTIAL/SUPPORTED được mã hóa thứ
bậc 0/1/2; UNDETERMINED hoặc chưa xem giữ thiếu. Có 93 cặp tiêu chí–phương án
chấm được, 158 cặp loại; không phải 93 câu độc lập. So candidate với base về
ý chính: 20 cặp, cao hơn một/bằng 16/thấp hơn ba; về thời gian: 12 cặp, cao
hơn một/bằng sáu/thấp hơn năm. Không gộp tiêu chí, không so các mẫu có mẫu số
khác nhau hoặc coi nhãn AI có chủ đích là đánh giá nông học độc lập. Receipt
`20261202_paired_content_comparison01.json` kiểm cùng 300 phương án, giữ nguyên
danh tính câu/nguồn và 68 cặp tiêu chí đã chấm được từ review trước. 55 kiểm
thử qua, một cảnh báo SQLAlchemy cũ.

Latest judge09 có 71 style opinions hợp lệ, sáu lỗi, 63 job chưa attempted;
51 câu có normal opinion; process đã kết thúc. Kết quả tại
`20261202_primary_judge_bounded09/`. Tập 39 triples/65 opinions vẫn là snapshot
cũ. Checkpoint thống nhất mới tại `20261202_evidence_bundle08/`, cấu hình
`20261202_bundle_config09.json`, gom các delta mới với bằng chứng các phase
trước; các bundle cũ giữ nguyên. Đây là hồ sơ nghiên cứu còn thiếu GPU, nhãn
độc lập, phần chấm còn lại và delayed ERA5, không phải nghiệm thu toàn bộ hệ
thống hoặc promote prompt. Bước tiếp theo: hoàn tất review các họ còn lại,
lịch chấm thật và các phép đo GPU/ERA5 khi đầu vào khả dụng.

Delta sau bundle08: `20261202_answer_content_audit08/` và plan06 đã có ít nhất
một nhận xét AI theo tiêu chí cho mọi đáp án có sẵn: 281 đáp án/100 câu hỏi,
301 nhận xét; 19 lần tạo thất bại vẫn unavailable. Giữ nguyên 172 nhận xét
trước, thêm 129 (55 SUPPORTED, 56 PARTIAL, 18 ISSUE). Không đồng nghĩa đã
kiểm đủ chín tiêu chí nội dung: 224 nhận xét thuộc ý chính câu hỏi, 77 nhận
xét thuộc những tiêu chí nội dung còn lại; các ô chưa xem vẫn null. Phân bố
cụ thể nằm ở `20261202_full_cohort_targeted_comparison01.json`, cùng bằng
chứng 300 phương án không đổi danh tính câu/nguồn hoặc chỉ số citation.

Phát hiện mới có câu yêu cầu một nguồn duy nhất hoặc cấm mọi tổng hợp nhiều
nguồn, trái yêu cầu ghép các kiến thức tương thích; câu biến chưa đủ dữ liệu
thành hoãn tưới/bón; câu báo thiếu tuổi dù đã nhập 15 DAS. Các ví dụ có quote
và context anchors trong `agent_content_findings.jsonl`; chưa dùng chúng làm
expert gold hoặc sửa phương án đang phục vụ. Trên 56 cặp cùng được review về
ý chính, candidate cao hơn base bảy/bằng 44/thấp hơn năm, thuộc 14 họ tương
quan; còn 17 cặp chưa đủ nhãn để so tiêu chí này. Đây là mẫu AI có chủ đích,
không là accuracy hoặc cải thiện trên unseen. Toàn bộ audit có 210 cặp tiêu
chí–phương án chấm được và 182 cặp loại, không phải 210 câu độc lập.

Judge10 chạy thêm đúng ba job chưa attempted, không retry failures: tổng 74
style-only opinions hợp lệ, sáu lỗi, 60 job chưa attempted; 53 câu có normal
opinion. Process đã kết thúc, số liệu tại `20261202_primary_judge_bounded10/`.
Code `answer_confirmation.py` không đổi so với lần 55 tests đã qua; lần này chạy phép đo
thực tế trên plan mới và kiểm lại toàn bộ quote/hash/context bindings. Bundle08
giữ nguyên checkpoint trước delta này; không tuyên bố kiểm hiện trạng README
mới bằng checksum của bundle cũ. Bước tiếp theo tập trung các ô nội dung còn
thiếu, lịch giám khảo còn lại và những phép đo GPU/ERA5 đang chờ đầu vào.

Đối chiếu văn phong mới nhất tại
`reports/research_completion/20261202_answer_partial_analysis05/` dùng
`primary_judge12`: 76 opinions hợp lệ, bảy lỗi và 57 job chưa attempted trong
lịch 140. Job mới nhất trả JSON nhưng quote không có trong đáp án nên bị loại;
giữ nguyên response lỗi, không sửa quote hoặc gọi lại để lấy điểm khác.
Các snapshot trước giữ nguyên. Có 45 câu thuộc 12 họ với đủ ba phương án;
đây là mẫu đã tiếp xúc và tương quan theo cây/họ, không phải 45 câu độc lập.

CLI `answer_confirmation analyze-style` kiểm checksum report, dataset, capture,
generation và từng đáp án, rồi chỉ so trên cùng 45 câu cho cả sáu tiêu chí
(điểm cao hơn tốt hơn). Điểm trung bình mô tả của candidate cao hơn base ở 13
câu, bằng ở 23 và thấp hơn ở chín. Chênh lệch candidate trừ base: tự nhiên
+0,089; dễ hiểu +0,178; đúng ý +0,289; ngắn gọn −0,244; giải thích thực tế
+0,267; mức chắc chắn +0,089 trên thang 0–4. Không dùng trung bình thứ bậc này
để tuyên bố accuracy, ý nghĩa thống kê hoặc lợi ích trên tập chưa tiếp xúc.

`--content-audit` ghép bằng ID và hash toàn bộ đáp án, cùng cohort/context;
trong 13 câu có điểm văn phong trung bình cao hơn, ba câu vẫn có số trích dẫn
không thuộc danh sách nguồn, một trong ba có nhận xét AI về lỗi thời gian.
Các tiêu chí chưa review vẫn được liệt kê; không phát hiện lỗi không có nghĩa
đã đúng. **Chưa chọn prompt ứng viên làm phương án phục vụ.** Có CSV theo tiêu
chí/câu, đối chiếu nội dung, hình đen trắng 300 DPI và ví dụ nguyên văn đủ cả
ba nhóm cao hơn/bằng/thấp hơn. Hình đã kiểm trực quan ở analysis03 và checksum
giống hệt analysis05. Bản evaluator được lưu cùng kết quả; 64 kiểm thử tập trung
đã qua, tại `20261202_matched_style_checks03.xml` (một cảnh báo SQLAlchemy cũ).

```powershell
python -X utf8 -m pipelines.knowledge.answer_confirmation analyze-style --run outputs/answer_confirmation_20261202_run01/dataset_02 --capture outputs/answer_confirmation_20261202_run01/capture --generation outputs/answer_confirmation_20261202_run01/generation04 --report reports/research_completion/20261202_primary_judge_bounded12 --content-audit reports/research_completion/20261202_answer_content_audit08 --output reports/research_completion/NEW_RUN/matched_style
```

`tests/test_answer_confirmation.py` kiểm khóa dữ liệu, thời gian, đầy đủ nguồn,
nhãn còn thiếu và giao thức chấm. Hồ sơ tại
`reports/research_completion/20261202_answer_confirmation_run01/`; nhận xét AI
đã đọc 20 câu ở `agent_review.json` có quote được đối chiếu chính xác. Đây là
triage có chủ đích, không phải accuracy của 100 câu. Workbook tại
`outputs/answer_confirmation_20261202_run01/human_review/answer_human_review.xlsx`
giữ nguyên 100 câu trả lời bằng 495 phần nối lại chính xác; cả ba sheet được
xem, các ô chấm người thật còn trống. Builder `review_workbooks.mjs` hỗ trợ rubric
0–4; export hoàn thành nhưng Node thoát mã 1 không có diagnostic, nên file đã
được kiểm XML/text/panes/validation riêng. Chưa kiểm thao tác trong Excel thật.

```powershell
python -X utf8 -m pipelines.knowledge.answer_confirmation prepare --output outputs/ANSWER_NEW/dataset --clock 2026-12-02T04:42:46Z
python -X utf8 -m pipelines.knowledge.answer_confirmation capture --run outputs/ANSWER_NEW/dataset --output outputs/ANSWER_NEW/capture
python -X utf8 -m pipelines.knowledge.answer_confirmation prepare-requests --run outputs/ANSWER_NEW/dataset --capture outputs/ANSWER_NEW/capture --output outputs/ANSWER_NEW/requests
python -X utf8 -m pipelines.knowledge.answer_confirmation report --run outputs/ANSWER_NEW/dataset --capture outputs/ANSWER_NEW/capture --output reports/research_completion/ANSWER_NEW
```

Capture/scorecard cần môi trường backend SQLAlchemy 2 và psycopg đang có trong
Docker; Python local SQLAlchemy 1.4 không hỗ trợ dialect này. Lệnh `generate`
và `judge` chỉ gọi dịch vụ khi có `--allow-remote` sau khi được phép gửi dữ liệu.
`review-payload` chuẩn bị JSON cho `review_workbooks.mjs` chạy bằng shared Artifact
Tool, không thêm dependency cho backend. Bước tiếp theo là chốt toàn bộ lượt
chấm thực tế, kiểm đủ cặp/ca lỗi và độ ổn định, rồi mới kết luận về prompt.

### Gói benchmark retrieval chạy độc lập trên Kaggle

`pipelines/knowledge/retrieval_experiment.py` đóng gói cache E5 đã đo, tokenizer
đúng SHA256, mã truy xuất và thiết kế thực nghiệm; chạy Qdrant local riêng;
kiểm tra và nhập kết quả trả về. Module dùng lại `canonical_retrieval.py` và
`unified_retrieval.py`, không gọi database phục vụ hoặc tải mô hình ngầm.
`tests/test_retrieval_experiment.py` kiểm nguồn gốc, tách vectơ raw/contextual,
cổng thực thi, giới hạn split và từ chối kết quả tự thêm điểm chất lượng.

Gói chuẩn bị tại `outputs/retrieval_experiment_20261202_run01/` gồm ZIP đầu vào,
notebook `retrieval_kaggle.ipynb`, bản mã/đầu vào khóa trong `bundle/` và manifest.
Đây là transport nghiên cứu, không thêm một canonical corpus. ZIP không chứa
`.env`, thông tin người dùng, trọng số Weather, cấu hình release hoặc bản PDF
đã tải. Các phép A–E dùng chung đoạn `hierarchical_256_32` và cùng truy vấn gốc;
phép chunking dùng 28 section gốc chung của tám cấu hình, với đoạn cha chỉ mở
rộng ngữ cảnh. F/G của luồng canonical thật vẫn cần phép capture SQL/context
riêng; không gọi đối chứng SQLite là tuyến runtime. Grid chỉ chạy development.

```powershell
python -X utf8 -m pipelines.knowledge.retrieval_experiment prepare --worker .runtime/canonical_retrieval/review_complete --tokenizer .runtime/retrieval_experiment_assets/d128750597153bb5987e10b1c3493a34e5a4502a --output outputs/RETRIEVAL_NEW_RUN
python -X utf8 -m pipelines.knowledge.retrieval_experiment verify --bundle outputs/RETRIEVAL_NEW_RUN/bundle
python -X utf8 -m pipelines.knowledge.retrieval_experiment run --bundle outputs/RETRIEVAL_NEW_RUN/bundle --output reports/research_completion/NEW_RUN/algorithm_smoke --group algorithm --cohort development --smoke --allow-execution
python -X utf8 -m pipelines.knowledge.retrieval_experiment import --bundle outputs/RETRIEVAL_NEW_RUN/bundle --archive path/to/retrieval_algorithm_results.zip --output reports/research_completion/NEW_RUN/imported
```

Chạy notebook trên Kaggle GPU cho BGE và grid lớn; mặc định bộ chạy local không
nạp BGE. Tokenizer đã được lấy từ blob cache có sẵn và kiểm theo proof của lượt
E5 gốc, không tải/huấn luyện lại embedding. Lượt local tại
`reports/research_completion/20261202_retrieval_portable_run01/` đo 20 lượt
thuật toán và 45 lượt chunking trên năm câu development; nhập vòng lại ZIP
thuật toán đã qua kiểm tra. Đây là smoke kỹ thuật với query vectors đã cache,
không phải điểm chất lượng retrieval hay thời gian E5 đầu cuối. BGE/GPU chưa
chạy; chưa tuyên bố đã chạy Kaggle. Recall/MRR/nDCG giữ thiếu, không dùng nhãn
AI đã tạo ở lượt khác để điền điểm. Bước tiếp theo là chạy gói đầy đủ, nhập kết
quả, hoàn tất nhãn độc lập và đối chiếu trên cùng cohort trước khi chọn cấu hình.
Đã chạy 174 kiểm thử phần mềm liên quan, không lỗi; kết quả JUnit, bảng độ trễ,
so sánh raw/contextual và hình 300 DPI nằm cùng thư mục lượt portable.
Tiếp theo: hoàn tất pilot nhãn mù, truy vết Decision, xác nhận câu trả lời trên họ
câu hỏi mới và đối sánh TCN IFS với ERA5 khi reference khả dụng. Không tạo nhãn
chuyên gia, Precision/Recall hay kết luận chất lượng vận hành từ số ca chạy được.

`pipelines/knowledge/decision_research.py` truy vết chỉ đọc bộ Decision lịch sử:
kiểm hash 150 case/450 lượt, so sánh cùng snapshot/clock, tách ứng viên đúng cây
khỏi sai cây, giữ từng source gate và chuẩn bị kỳ vọng mù chưa gán nhãn. Không
chạy lại engine hoặc suy độ đúng từ đồng thuận. Kết quả mới ở
`reports/research_completion/20261202_run02/phase4_attempt02`.

Lệnh `layer-b` chạy đúng Decision Engine reference với gói TCN/IFS đã lưu,
giữ weather context được phép hành động ở trạng thái missing và chỉ truyền
quan sát TCN qua adapter chẩn đoán hiện có. Full/weather-only nhận cùng quan
sát; RAG-only nhận none. Các câu cũ có mẫu thời tiết mô phỏng tương đương được
gộp khi thay bằng cùng forecast thật: 150 source case thành 50 đầu vào × ba
chế độ = 150 lượt. `source_case_mapping.csv` giữ ánh xạ đầy đủ. Chưa phải 150
tình huống độc lập mới. Kết quả tại `20261202_decision_tcn_layer_b04`: không lỗi,
full có explanation knowledge ở 45 ca và STAGE_ESTIMATED ở chín ca; weather-only
không có các phần này. Quyết định cả 50 cặp vẫn giống nhau. Chưa có expert
accuracy hoặc bằng chứng để mở cổng canh tác. Lượt 01 thiếu matplotlib khi vẽ;
`layer-b-finalize` đối chiếu raw, code đã chạy, snapshot và clocks rồi hoàn tất
hình trên local, không chạy lại engine hoặc xóa lỗi trước. Luồng sửa dùng
`--capture-only` (raw ở `layer_b03`) rồi host finalize (`layer_b04`) đã chạy sạch;
cùng cohort cũ, không cộng các lần chạy này thành mẫu độc lập mới. Tests kiểm dedup,
đầu vào TCN cùng cặp và kỳ vọng chuyên gia còn trống.

`decision_research prepare-contrasts` bổ sung 76 probe development (15 biến thể
× năm cây, một case thiếu cây), khóa input và software expectations trước output.
Tuổi 7/15/30 chỉ là điểm kiểm thử, không tạo ngưỡng sinh học. Giữ DAS/DAT/DAC,
phương thức trồng, mục đích lá/hạt, hệ canh tác và quan sát thực địa tách khỏi
forecast. `layer-b` thực thi đúng ba chế độ trên gói TCN đã lưu, không tạo weather
hot/cold giả hoặc chèn facts để có positive actions.

Raw tại `20261202_decision_contrast_capture01`: 228 executions, không lỗi.
`contrast-analysis` ở `20261202_decision_contrast_analysis03/` đối chiếu đủ input,
clock và pre-output hashes: 228/228 giữ giá trị explicit (schema có thể thêm null
defaults, timestamp Z và +00:00 cùng instant được chấp nhận). Full có explanation
ở 18/76 và stage estimate ở bảy; weather-only không có, không chọn care action.
75 cặp có decision đều bằng nhau; một case thiếu cây không được tính là agreement
của quyết định đã biết. Có CSV theo nhóm/cặp và toàn bộ 76 full answers để review.
Đây chưa là expert accuracy; conflict/positive-action cases còn thiếu.

Finalize kiểm byte dependency theo SHA đã chạy, có thể đọc archive bằng
`--dependency-archive` khi source evaluator đã thay đổi. Capture mới tự lưu toàn
runtime source; không bỏ qua hash chỉ để vẽ được hình. Contrast lần đầu thiếu
archive của helper evaluator đã bị từ chối; bản byte gốc được phục dựng và chỉ
chấp nhận khi SHA trùng tuyệt đối, giữ riêng trong provenance. Không chạy lại
228 engine executions chỉ để tạo hình. `tests/test_decision_research.py` kiểm
scope input, missing weather, code archive và chuẩn hóa timestamp có giới hạn.

Cùng module có `prepare-source-cautions`, `render-source-cautions` và
`review-source-cautions` để đối chiếu ghi chú nguồn trước khi xây case Decision.
177 dòng view gắn cờ được gộp theo cây/phiên bản/ghi chú thành chín hồ sơ,
liên quan 21 evidence; không coi 177 dòng là 177 mâu thuẫn độc lập. Packet tại
`reports/research_completion/20261202_source_caution_cases01/` giữ nguyên giá trị,
locator, source SHA và nhãn chuyên gia trống. Đây là snapshot review từ canonical,
không thêm corpus hoặc index phục vụ. Bản review `20261202_source_caution_review02/`
đã kiểm văn bản chín hồ sơ bằng 21 quote literal và xem chín trang PDF thuộc sáu
hồ sơ. Nhận xét phân biệt số in khác nhau, ô bỏ trống, đồng hồ sau gieo/sau
chuyển cây và điều kiện control; chưa phân xử khoa học hoặc cấp quyền hành động.
Chín hồ sơ chưa có thử nghiệm SQL với toàn bộ evidence; phần khớp SQL của hai
hồ sơ đã được chạy ba nhánh như mô tả bên dưới. Phép đo bộ lọc/formatter là
thí nghiệm thành phần riêng.

```powershell
python -X utf8 -m pipelines.knowledge.decision_research prepare-source-cautions --source reports/research_completion/20261202_run02/phase2_attempt03 --output reports/research_completion/NEW_RUN/source_cases
python -X utf8 -m pipelines.knowledge.decision_research render-source-cautions --source reports/research_completion/NEW_RUN/source_cases --review-plan reports/research_completion/20261202_source_visual_plan02.json --output reports/research_completion/NEW_RUN/source_pages
python -X utf8 -m pipelines.knowledge.decision_research review-source-cautions --source reports/research_completion/NEW_RUN/source_cases --visual reports/research_completion/NEW_RUN/source_pages --review-plan reports/research_completion/20261202_source_caution_review_plan02.json --output reports/research_completion/NEW_RUN/source_review
```

`source-caution-scope` nối chính xác các member của chín hồ sơ với hai view
canonical gốc rồi gọi bộ lọc `scope_rejection` và bộ diễn đạt `reference_sections`
thực tế. Cùng 177 dòng được kiểm với cây đã ghi và đối chứng sai cây: 354 lượt
lọc, 18 bộ sections (validator còn dựng lại để đối chiếu). Kết quả tại
`reports/research_completion/20261202_source_caution_scope03/`: không dòng nào
được nhận. Với cây gốc: 143 dòng bị chặn bởi CONFLICT_OR_REJECTED, 26 bởi
EXPERIMENT_NOT_GUIDANCE, sáu OTHER_SYSTEM và hai METHOD_OR_STORAGE. Đối chứng
sai cây: 177 CROP. Không lỗi hợp đồng phần mềm; dữ liệu nguồn giữ nguyên,
không tạo bước thực hiện. Đây không phải 177 mâu thuẫn độc lập đã được phân
xử hay accuracy; một số dòng bị loại trước khi xét cờ nguồn.

Phép đo chỉ kiểm thành phần trên pool nguồn đã chỉ định: không chạy BM25,
không đưa dòng canonical vào SQL, không giả Weather/time, không mở quyền
nguồn, không sửa serving hoặc tạo corpus phục vụ mới. Các nhãn chuyên gia
còn trống. Plan giữ kỳ vọng software trước khi gọi thành phần, baseline sai
cây trên cùng dòng, hướng metric và hash đầu vào; raw output, mã thực thi và
các dependency trực tiếp được lưu cùng run. 57 tests tập trung qua, một cảnh
báo SQLAlchemy local cũ. Lượt đầu `source_caution_scope01/` giữ lỗi driver
PostgreSQL local và không được chấp nhận. Lượt 02 dùng adapter SQLite trong
tiến trình riêng chỉ để import lớp dữ liệu, không mở Session/connection. Lượt
03 đo lại sau khi sửa mô tả trách nhiệm module; cùng dữ liệu/câu hỏi cho cùng
kết quả lọc và sections, chỉ độ trễ đo có thể khác.

```powershell
python -X utf8 -c "import os,runpy; os.environ['DATABASE_URL']='sqlite://'; runpy.run_module('pipelines.knowledge.decision_research',run_name='__main__')" source-caution-scope --source reports/research_completion/20261202_source_caution_cases01 --output reports/research_completion/NEW_RUN/source_scope
```

`prepare-source-runtime` dùng alias ID nguồn/phiên bản/evidence và so nguyên
văn (chỉ chuẩn hóa khoảng trắng) để nối hồ sơ canonical với bank SQL đã khóa.
Kết quả `20261202_source_runtime_plan01/`: hai hồ sơ có năm evidence/fact khớp,
trong tổng 21 evidence của chín hồ sơ. Một hồ sơ khớp 3/3, hồ sơ kia khớp 2/9;
bảy hồ sơ chưa có tham khảo SQL khớp nguyên văn. Các phần thiếu giữ trong
`source_runtime_mapping.csv`, không tự chèn vào SQL hoặc coi alias là duyệt
nội dung. Ghi chú canonical vẫn là metadata kiểm tra; engine chỉ đọc payload
SQL hiện có, không được tiêm thêm hoặc sửa trạng thái nguồn.

`layer-b` hỗ trợ `runtime_knowledge_scope` với danh sách ID đã khóa; dùng
Session mới cho từng nhánh trong transaction REPEATABLE READ READ ONLY.
Query criteria giới hạn fact, evidence, version, source và các projection
liên quan, áp dụng cả truy vấn theo khóa chính. Weather-only dùng các tập ID
rỗng, không nhận profile/tri thức; RAG-only không nhận forecast. Bộ kiểm tra
chặn ORM write/flush và phát hiện fact ngoài phạm vi. Case có scope khác nhau
không bị gộp dù câu hỏi giống nhau. Các case cũ không có scope giữ luồng cũ.

Đã chạy sáu lượt SQL AgronomicDecisionEngine trên hai subset với cùng gói TCN
thực, clock đã khóa và cửa sổ 03–04/12 theo giờ Việt Nam. Raw tại
`20261202_source_runtime_capture01/`, phân tích/biểu đồ tại
`20261202_source_runtime_analysis01/`, kiểm phạm vi chi tiết tại
`20261202_source_runtime_verification01.json`. Cả sáu chạy thành công, không
lỗi cấu trúc hoặc fact lọt scope; full/RAG-only đọc lần lượt 3 và 2 fact,
weather-only đọc 0. Hai cặp so weather-only và hai cặp so RAG-only đều cùng
quyết định/câu trả lời. Không chọn hành động, không có yêu cầu môi trường có
cấu trúc để đối chiếu, stage chưa xác nhận; rule chọn
`rain_quality_or_coverage_insufficient` và quyết định MONITOR_FORECAST. Chưa
có cải thiện chất lượng hoặc đánh giá nông học độc lập; đây không phải kiểm
đủ chín hồ sơ hoặc mô phỏng source note đã truyền đầy đủ vào SQL. 60 tests
tập trung qua; source/alias/snapshot/câu chữ sai khác sẽ chặn mapping hoặc run.

```powershell
python -X utf8 -m pipelines.knowledge.decision_research prepare-source-runtime --source reports/research_completion/20261202_source_caution_cases01 --prepared reports/research_completion/20261202_decision_tcn_layer_b04 --forecast-capture outputs/answer_confirmation_20261202_run01/capture --output reports/research_completion/NEW_RUN/source_runtime_plan
# Chạy trong backend research container như Layer B, cần driver PostgreSQL runtime:
python -X utf8 -m pipelines.knowledge.decision_research layer-b --capture-only --cases reports/research_completion/NEW_RUN/source_runtime_plan/decision_source_cases.jsonl --answer-run outputs/answer_confirmation_20261202_run01/dataset_02 --forecast-capture outputs/answer_confirmation_20261202_run01/capture --output reports/research_completion/NEW_RUN/source_runtime_capture
python -X utf8 -m pipelines.knowledge.decision_research layer-b-finalize --source reports/research_completion/NEW_RUN/source_runtime_capture --executed-code reports/research_completion/NEW_RUN/source_runtime_capture/sources/decision_research_executed.py --output reports/research_completion/NEW_RUN/source_runtime_analysis
```

Bước tiếp theo: xử lý có kiểm soát các evidence chưa có trong SQL, các đối
chứng nóng/lạnh và tình huống đủ căn cứ. Không suy chất lượng khuyến nghị từ
số dòng bị chặn hoặc ép ba nhánh phải khác quyết định.

Giám khảo câu trả lời tiếp tục ở `20261202_primary_judge_bounded11/`: thêm hai
job chưa attempted, tổng 76 style-only opinions hợp lệ, sáu lỗi, 58 job chưa
attempted; 54 câu có normal opinion. Process đã kết thúc; không retry các
outcome trước hoặc diễn giải điểm văn phong thành xác nhận nội dung. Các delta
này mới hơn bundle08; bundle08 giữ nguyên checkpoint cũ.

Các plan trên chỉ áp dụng cho snapshot đã khóa; thay source/version phải review
lại locator và quote. Renderer dùng PyMuPDF, không chỉnh tệp nguồn. Nhãn AI,
human-verified và adjudicated được lưu riêng. Kiểm thử gộp ghi chú lặp có trong
`tests/test_decision_research.py`; bộ kiểm tra tập trung lần này có 47 tests qua,
không được diễn giải thành độ chính xác nông học.

```powershell
python -X utf8 -m pipelines.knowledge.decision_research prepare-contrasts --source reports/research_completion/20261202_decision_tcn_layer_b04 --forecast-capture outputs/answer_confirmation_20261202_run01/capture --output reports/research_completion/NEW_RUN/contrast_plan
# Backend research container, SQL read-only, same --answer-run/--forecast-capture as Layer B:
python -X utf8 -m pipelines.knowledge.decision_research layer-b --capture-only --cases reports/research_completion/NEW_RUN/contrast_plan/decision_cases.jsonl --answer-run outputs/answer_confirmation_20261202_run01/dataset_02 --forecast-capture outputs/answer_confirmation_20261202_run01/capture --output reports/research_completion/NEW_RUN/contrast_capture
python -X utf8 -m pipelines.knowledge.decision_research contrast-analysis --source reports/research_completion/NEW_RUN/contrast_capture --prepared reports/research_completion/NEW_RUN/contrast_plan --output reports/research_completion/NEW_RUN/contrast_analysis
```

`pipelines.research_completion runtime-probe` bổ sung snapshot SQL read-only và
quét sự hiện diện vectơ Qdrant thực, không xuất tài khoản/khóa bí mật. Bản mới ở
`reports/research_completion/20261202_runtime_read02`: 309 facts, 14 dòng đã công
bố theo trạng thái DB, 2.982 point và 5.964 vectơ 768 chiều. Mỗi named vector
được đọc; không suy số vectơ từ số point. SQL repeatable-read và scan Qdrant
không phải snapshot nguyên tử xuyên hai kho, cũng không chứng minh chất lượng
ngữ nghĩa. Audit nhận số ở thời điểm probe thay cho nhầm trạng thái Docker với
dữ liệu. Không ghi đè audit cũ lúc các dịch vụ chưa hoạt động.

`retrieval_experiment capture-runtime` gọi class CanonicalReferenceRetriever mặc
định trên 300 câu cũ, top-6 claims, chỉ đọc file canonical. Bản
`reports/research_completion/20261202_retrieval_runtime_f01` có 300/300 lượt chạy,
294 câu có claims, đủ tám intent. Đây là latency component F, không phải HTTP
hoặc end-to-end chat. Các claims F thực sự chọn không trùng fact/evidence/source
version với population A–E của worker CC; không so trực tiếp Precision/Recall
giữa hai tập. Quality metrics vẫn trống khi thiếu qrels độc lập. G chưa được
đo bằng proxy hoặc sao chép đầu ra F; cần model execution theo protocol riêng.

Để giải quyết chênh lệch population trên, `pipelines/knowledge/view_retrieval.py`
đóng gói riêng phép so sánh trên **cùng 2.016 view row hiện hành**, 3.512 đoạn
384/32 token có offset đầy đủ, cùng câu hỏi và cùng bộ lọc cây/phạm vi của F.
A–E xếp hạng đoạn rồi gộp max-score về view row gốc; F giữ nguyên top-6 đã đo.
Đây là snapshot nghiên cứu từ canonical, không phải corpus phục vụ thứ hai.
Top-6 là ngữ cảnh chung để so sánh; không tự điền hạng 7–10 cho F. Thời gian F
đo ở môi trường runtime trước, không đem so tốc độ trực tiếp với worker local.

`retrieval_labels expand-pilot` chọn trước 12 họ đầy đủ, 60 câu (12/cây) thuộc
đủ tám chủ đề, từ các câu cũ đã tiếp xúc. Tại
`reports/research_completion/20261202_retrieval_expanded_pilot01/` có CSV mù
2.020 cặp ứng viên và đủ 120 cặp câu/corpus; độ khó và nhãn còn UNREVIEWED.
Dry-run importer giữ 0 nhãn người, không đổi nhãn trống thành grade 0.

Gói mới tại `outputs/view_retrieval_20261202_run02/` gồm ZIP, notebook GPU,
tokenizer và model proof E5/BGE cố định. Local chỉ chạy A/F trên pilot 60 câu:
120 lượt, không lỗi; mỗi phương pháp trả ngữ cảnh cho 59 câu; sáu câu có cùng
thứ tự top-6 (gồm một câu cùng rỗng). Jaccard trung bình trên 59 cặp không cùng
rỗng là 0,46949, chỉ là độ trùng bản ghi, không phải chất lượng. Kết quả ở
`reports/research_completion/20261202_common_view_AF01/`; ZIP nhập vòng lại ở
`20261202_common_view_AF_import01` đã qua kiểm hash, population và nguồn.
Chưa chạy E5/BGE của gói mới trên Kaggle. Precision/Recall/MRR/nDCG giữ trống.
`tests/test_view_retrieval.py` kiểm offset, phủ hết văn bản, gộp parent, cổng
thực thi và từ chối model/archive sai identity hoặc thoát đường dẫn.

```powershell
python -X utf8 -m pipelines.knowledge.retrieval_labels expand-pilot --packet reports/research_completion/20261202_run02/phase3 --output reports/research_completion/NEW_RUN/expanded_pilot
python -X utf8 -m pipelines.knowledge.view_retrieval prepare --reference-bundle outputs/retrieval_experiment_20261202_run01/bundle --runtime-F reports/research_completion/20261202_retrieval_runtime_f01 --pilot-packet reports/research_completion/NEW_RUN/expanded_pilot --output outputs/VIEW_NEW
# Chạy từ thư mục bundle để dùng đúng mã đã khóa (đặt output là đường dẫn tuyệt đối).
python -X utf8 -m pipelines.knowledge.view_retrieval run --bundle . --methods AF --cohort pilot --allow-execution --output C:/absolute/path/NEW_AF_RUN
python -X utf8 -m pipelines.knowledge.view_retrieval verify --bundle outputs/VIEW_NEW/bundle --result C:/absolute/path/NEW_AF_RUN
python -X utf8 -m pipelines.knowledge.view_retrieval import --bundle outputs/VIEW_NEW/bundle --archive path/to/common_view_results.zip --output reports/research_completion/NEW_RUN/imported
```

Chạy notebook `common_view_kaggle.ipynb` với ZIP riêng tư và GPU cho B–E; tải
`common_view_results.zip` về rồi dùng lệnh import trên. Worker kiểm snapshot
model, không âm thầm dùng CPU cho embedding/reranking hàng loạt, không thay
ranker bằng điểm giả. Bước tiếp theo: chạy GPU thực, chấm ứng viên theo evidence
độc lập rồi mới so chất lượng các thuật toán trên cùng population.

Sửa ô chuẩn bị Kaggle ngày 02/12: bản notebook cũ chỉ tìm ZIP nên dừng ở
`assert len(archives)==1` khi dataset đã được giải nén. `bootstrap_input` trong
`pipelines/knowledge/view_retrieval.py` nhận cả ZIP và thư mục đã giải nén,
chọn đúng manifest đã khóa, kiểm mọi checksum trước khi cài dependency; chạy
lại ô setup chỉ tái sử dụng thư mục khớp hoàn toàn. Nếu Kaggle giải nén tiếp
`input.json.gz`, chỉ khôi phục khi cả nội dung giải nén và byte gzip tái tạo
đều khớp bằng chứng gốc; không bỏ kiểm hash hoặc sửa manifest để chấp nhận.
Bản dùng ngay ở `outputs/view_retrieval_20261202_bootstrap_fix02/`:
`common_view_kaggle.ipynb` hoặc nội dung `KAGGLE_SETUP_CELL.txt` để thay riêng
ô đầu của notebook đang mở. Giữ dataset hiện có và bật GPU/Internet; các ô
benchmark và quần thể 60 câu không đổi. ZIP/bundle run02 gốc được giữ nguyên.
`verification.json` ghi phép kiểm trên cùng gói thật ở cả ba dạng đầu vào,
ba dạng đều phục hồi đúng toàn bộ byte đã khóa; 17 kiểm thử qua tại
`reports/research_completion/20261202_kaggle_bootstrap_checks02.xml`.
Đây là kiểm tra chuẩn bị dữ liệu ở local, chưa phải kết quả chạy GPU Kaggle.
Lượt kiểm thử 01 và notebook fix01 thất bại khi khôi phục gzip được giữ lại;
chỉ sử dụng fix02 đã kiểm đủ ba dạng.

**Cập nhật tiếp cho môi trường Python 3.13 thực tế trên Kaggle:** dùng
`outputs/view_retrieval_20261202_bootstrap_fix03/common_view_kaggle.ipynb`
thay fix02. Log cài đặt cho thấy `qdrant-client==1.14.2` yêu cầu NumPy từ 2.1
trên Python 3.13, xung đột pin 1.26.4 của gói lịch sử. Hàm
`worker_environment_requirements` trong `view_retrieval.py` tạo requirements
riêng ngoài bundle: NumPy 2.2.6 cho Python 3.13, giữ 1.26.4 cho 3.10–3.12;
các pin Qdrant/Transformers/Tokenizers/Safetensors giữ nguyên. Bộ cài chỉ nhận
wheel, không tự biên dịch NumPy từ nguồn. Không sửa manifest hoặc requirements
trong bundle đã khóa. Notebook lưu `worker_environment.json` và requirements
thực dùng vào ZIP kết quả, có checksum trong manifest; ghi rõ chênh lệch môi
trường khi so với các lượt local trước. `KAGGLE_SETUP_CELL.txt` ở thư mục fix03
là bản ô setup mới; notebook đầy đủ còn bổ sung bước xuất bằng chứng môi trường.
22 kiểm thử qua tại `20261202_kaggle_environment_checks01.xml`, gồm ba nhánh
Python và kiểm ZIP nhập vòng giữ nguyên dự đoán kèm bằng chứng môi trường.
`verification.json` ghi phép kiểm local; chưa có xác nhận cài thực tế Python
3.13 hoặc kết quả GPU từ Kaggle, không suy thành benchmark đã hoàn thành.

**Bản chạy hiện tại là fix04**, tại
`outputs/view_retrieval_20261202_bootstrap_fix04/common_view_kaggle.ipynb`.
Log Kaggle tiếp theo dừng khi import `GenerationMixin` trước E5; traceback
chưa chứng minh nguyên nhân cụ thể. Notebook không còn import mô hình trong
kernel vừa chạy pip. `run_worker_process` tạo tiến trình Python mới với
`USE_TORCH=1`, `USE_TF=0`, `USE_FLAX=0`, ghi log đầy đủ và dừng khi lỗi.
`worker_import_probe` kiểm trực tiếp GenerationMixin, AutoTokenizer, AutoModel,
AutoModelForSequenceClassification, hai lớp XLM-R, Qdrant, CUDA và các pin đã
cài trước khi tải mô hình. Tiếp đó mới kiểm một vectơ E5 và một điểm BGE thật
trên GPU trước lượt ABCDEF/pilot nguyên gốc. Không dùng smoke check này làm
nhãn hoặc điểm chất lượng truy xuất. Kết quả và bằng chứng môi trường/log dùng
thư mục có timestamp; các lượt lỗi cũ được giữ nguyên. ZIP kết quả mới có tên
`common_view_results_<timestamp>.zip`, được liên kết ở ô cuối; importer nhận
đường dẫn ZIP thực tế như trước. 25 kiểm thử local qua tại
`20261202_kaggle_fresh_worker_checks01.xml`, gồm module cache mới thật, lỗi con
giữ traceback, mã worker sinh ra và ZIP bằng chứng nhập vòng. Chưa xác nhận
import hoặc smoke GPU thành công trên Kaggle; `verification.json` giữ rõ các
trường đó là false. Dùng toàn bộ notebook fix04 vì các ô chạy/xuất đã thay đổi.

**Đã nhận và kiểm chứng kết quả Kaggle thực tế** từ ZIP người dùng chạy
`common_view_results_20261202T132445402395Z.zip` (SHA256
`9e0b6e00cd1fd54dc5c08396f14bb392cbd351e87d2c522eb22779abbe1a99e1`).
Kết quả nhập bất biến ở `reports/research_completion/20261202_common_view_kaggle_import01/`,
receipt `_import_receipt.json` nằm ngoài thư mục sealed. 360/360 lượt ABCDEF trên
cùng 60 câu/12 họ, không bị loại; mỗi phương pháp có ngữ cảnh ở 59 câu, cùng
rỗng ở RAG-206. Log và môi trường ghi Tesla T4, Python 3.13.16, NumPy 2.2.6,
Transformers 4.57.6, Torch 2.11.0+cu130. E5 mã hóa 7.084 văn bản thành vectơ
768 chiều chuẩn hóa L2, tất cả hữu hạn; thời gian encoder 141,709 giây. BGE
smoke và suy luận reranking có bằng chứng trả về; không còn ghi gói này là
chưa chạy GPU. Các trạng thái chưa chạy trong báo cáo cũ là checkpoint lịch sử.

Phân tích ở `reports/research_completion/20261202_common_view_kaggle_analysis01/`:
`analyze.py` kiểm kết quả và tái lập CSV/hình; `summary.json`,
`pairwise_summary.csv`, `pairwise_per_query.csv` giữ mẫu số; hình đen trắng
300 DPI đã xem; `PHASE_3_GPU_RETRIEVAL_REPORT.md` ghi kết luận và giới hạn.
120 thứ hạng A/F và danh tính nguồn khớp hoàn toàn lượt local trước. B→C đổi
thứ tự top-6 ở 51 câu, D→E ở 54 câu. Đây là thay đổi thứ hạng, **chưa phải
cải thiện chất lượng**; Precision/Recall/MRR/nDCG vẫn null khi chưa có qrels.
Không so trực tiếp độ trễ F lịch sử với A–E; worker chưa đo riêng từng phương pháp.
F là thứ hạng runtime lưu sẵn, không phải tái chạy pipeline F trên GPU.

Đã hợp nhất union top-10 của A–E và tối đa sáu kết quả F thành 544 cặp câu–view
row ở 59 câu, giữ evidence/source/locator/scope. `candidate_pool_blind.jsonl`
ẩn phương pháp và thứ hạng; `candidate_provenance_separate.jsonl` lưu riêng
ánh xạ đó. Nhãn machine/human/adjudicated đều null; không chuyển nhãn AI cũ
sang gold. Bước tiếp theo là chấm relevance/phạm vi trên cùng pool, rồi tính
metric có ghi rõ độ sâu pool và các câu thiếu nhãn. Không dùng kết quả này để
tự bật hybrid, đổi corpus hoặc thay nguồn/mô hình Weather đang phục vụ.

Checkpoint local tiếp theo tại
`reports/research_completion/20261202_run02/CURRENT_PROGRESS.md` đối chiếu đủ
bảy phase và ghi các phần chưa nghiệm thu. `view_retrieval import-machine-review`
nhập nhận xét AI tường minh từ plan, kiểm đúng hash pool, đủ mọi ứng viên của
những họ khai báo, quote nguyên văn, grade 0–3/unknown và trạng thái scope còn
thiếu. Nó chỉ xuất `qrels_machine.csv`, không điền human/adjudicated hoặc
Precision/Recall/MRR/nDCG từ những nhãn này. Bản evaluator chạy được lưu cùng
kết quả; không dùng thứ hạng hoặc điểm mô hình làm gold.

Đợt trước `20261202_common_view_machine_review02/` đã đọc/chấm 118/544 cặp ở
24 câu, đủ pool của năm họ IRRIGATION-01, FERTILIZATION-02, ENVIRONMENT-05,
ENVIRONMENT-06, IPM-04. Gồm 34 hỗ trợ một phần, 53 gián tiếp, 31 không liên
quan/sai mục đích; 426 cặp chưa xem. Đây là mẫu có chủ đích của cùng agent
nghiên cứu, không độc lập; 118 quote khớp và 62 nhận xét cũ giữ nguyên. Các
nhận xét cũ từ pool khác không được tự sao sang pool này. Plan01/02 và các
definitions/additions JSON lưu lý do và ID cụ thể, không gán grade bằng từ khóa.

Lỗi trước xếp hạng được xác nhận ở
`20261202_common_view_routing_failure01.json`: năm câu lá hư hại/chẩn đoán có
benchmark intent IPM nhưng `topics()` thực tế trả CARE, chỉ cho nhóm
`sowing_planting`. Hash mã hiện tại khớp runtime đóng băng. Pool chung đã
loại tài liệu khác trước A–E/F nên reranker chưa thể khắc phục lỗi này. Các
câu đã xem là development regressions; cần sửa nhận diện tác vụ trên nhánh
phát triển và kiểm bằng câu/họ mới, không thay serving/gate nguồn trong phase
nghiên cứu để ép kết quả tốt hơn.

```powershell
python -X utf8 -m pipelines.knowledge.view_retrieval import-machine-review --pool reports/research_completion/20261202_common_view_kaggle_analysis01/candidate_pool_blind.jsonl --plan reports/research_completion/20261202_common_view_review_plan02.json --output reports/research_completion/NEW_RUN/machine_review
```

Đồng thời `primary_judge13` hoàn tất ba job mới chưa attempted, giữ nguyên
83 outcome trước: 79 opinions hợp lệ, bảy lỗi và 54 job chưa gọi. Báo cáo tại
`20261202_primary_judge_bounded13/`; phân tích cùng cohort tại
`20261202_answer_partial_analysis06/` có 47 triples, 13 trung bình văn phong
cao hơn/24 bằng/10 thấp hơn. Ba câu trong nhóm cao hơn vẫn có lỗi marker nguồn;
chưa promote prompt. Không gắn các số 45 triples/76 opinions của checkpoint
trước sang cohort mới. 96 kiểm thử tập trung qua, một cảnh báo SQLAlchemy cũ,
ở `20261202_local_research_checks01.xml`. Quote/hash, nhãn cũ, outcome cũ và
hình đã xem được ghi tại `20261202_local_research_verification01.json`.

**Bản sửa định tuyến đã thực hiện theo yêu cầu người dùng**, tại
`reports/research_completion/20261202_leaf_health_fix01/`. Sửa trong workspace
Git main, không tạo nhánh riêng: `plant_health_question` trong
`backend/app/services/agronomy/canonical_reference.py` nhận mô tả tổn thương/
triệu chứng và định tuyến sang PEST thay vì CARE/gieo trồng; chỉ phân loại
tác vụ, không chẩn đoán sâu bệnh. Bộ diễn đạt trả lời đúng giới hạn xác định
nguyên nhân cây hư hại trước khi dẫn nguồn, không mở đầu bằng chọn thuốc khi
người dùng chưa hỏi. Corpus, source/action gates, Weather/MOS và trọng số giữ
nguyên; không ghi dữ liệu đất vào runtime.

Evaluator `view_retrieval evaluate-topic-fix` tải baseline đã lưu trước sửa và
candidate, xác nhận 2.016 live view rows khớp frozen bundle rồi chạy 120 lượt
reader/formatter thật trên cùng 60 câu. Protocol lưu trước sửa gồm năm
development regressions và 20 câu hợp đồng bổ sung; raw packet/sections,
source bindings, source snapshots và môi trường giữ ở `measurement03/`.
Năm câu sửa: 0/5→5/5 đúng routing; 55 câu khác không đổi topics/ranking/sections;
20 câu bổ sung 10/20→20/20 đạt hợp đồng. Không gọi các tỷ lệ này là accuracy
nông học hoặc unseen test. Hình 300 DPI `routing_contracts.png` lấy từ
`routing_contract_metrics.csv`, tái tạo bằng `render_results.py`, đã xem trực
quan. 199 kiểm thử qua, một cảnh báo SQLAlchemy cũ, `software_checks02.xml`.

Đã áp dụng đúng một tệp vào backend local, restart riêng backend; container
healthy, HTTP `/health` 200, năm câu qua ChatService trong container trả lời
đúng nhóm, không chọn action. `runtime_probe.py` thực hiện phép kiểm chỉ đọc,
lưu đầy đủ `runtime_acceptance.json` và `deployment_receipt.json`; không đăng
nhập/ghi hội thoại hoặc gọi dự báo mới. Không coi nó là kiểm HTTP chat có xác
thực hay kiểm trình duyệt. Image local `agro-weather-backend:latest` cũng đã
được bổ sung đúng một COPY layer từ baseline và kiểm độc lập không mạng,
để lần tạo lại container bằng tag này giữ bản sửa; image cũ được giữ ở
`agro-weather-backend:before-leaf-health-20261202`. `image_update_receipt.json`
là checkpoint sau `deployment_receipt.json`. Không push registry hoặc đổi
dịch vụ khác. Khi build chuẩn từ source sau này, mã repository đã có cùng sửa.

```powershell
$env:DATABASE_URL='sqlite://'
python -X utf8 -m pipelines.knowledge.view_retrieval evaluate-topic-fix --before-source reports/research_completion/20261202_leaf_health_fix01/canonical_reference_before.py --protocol reports/research_completion/20261202_leaf_health_fix01/protocol.json --output reports/research_completion/NEW_RUN/routing_measurement
```

Toàn bộ cách đánh giá được giải thích tại
`reports/research_completion/20261202_run02/EVALUATION_METHODS.md`: ai chấm,
corpus/cohort, model và prompt giám khảo, rubric 0–3/0–4, threshold, đối chứng,
formulas, kiểm mù/đảo thứ tự/chấm lặp, nhãn thiếu, giả định, bằng chứng và
giới hạn của RAG/Decision/Weather/câu trả lời. Tài liệu phân biệt scorer lịch
sử grade>0 với kế hoạch common-view grade≥2, chưa dùng lẫn để tạo metric.
Pool Kaggle 544 cặp, 118 nhãn AI của checkpoint cũ và các đáp án/prompt trước sửa vẫn giữ
revision cũ; không gắn phép đo đó cho candidate mới hoặc xóa kết quả bất lợi.

Review AI trên union top-1 của tám câu/tám chủ đề được lưu riêng tại
`reports/research_completion/20261202_common_view_ai_review02/`: 12 cặp claim,
12 quote khớp nguồn, không có nhãn human/adjudicated. Có trường hợp tỉa cây con
lệch yêu cầu sau thu hoạch và khô hạn lệch câu hỏi ngập do mưa. Đây là nhận xét
phát triển trên mẫu chủ đích; không dùng 12 nhãn agent để tính accuracy độc lập.
Lượt 01 lỗi Unicode đã bị từ chối trước khi nhập nhãn; bản mới ghi UTF-8 trực tiếp.

`pipelines/weather/operational_verification.py` kiểm gói TCN đã phát hành, trọng
số ba member, tám trạng thái IFS, thời điểm khả dụng riêng của point/xác suất,
mốc tức thời và đủ khoảng tích lũy sáu giờ. Ghép ERA5/ERA5T đúng grid/đơn vị/
valid time/QC, dùng một expver được chỉ định cho mỗi run; không trộn bản sơ bộ
với final, không lấp xác suất thiếu bằng zero. Chấm TCN/persistence trên cùng
mask; nhãn chưa tải về giữ metric trống. Chỉ sao chụp trạng thái monitoring gần
nhất, không suy uptime hay tỷ lệ thu thành công khi thiếu toàn bộ ledger.
Output ở `reports/research_completion/20261202_run02/phase6_attempt03`; các bản
trước giữ nguyên để truy vết kiểm tra lineage. Bản mới giải đúng alias thư mục
gói qua generation run ID, trình bày biểu đồ theo thời gian và nêu các QC đã có.
Không huấn luyện/inference/provider call/promote.

ERA5T ngày 25/11/2026 đã về sau audit cũ. Lượt mới
`reports/research_completion/20261202_weather_reference_update02/` khóa clock
06:27:23 UTC ngày 02/12: 16 trạng thái ERA5T thuộc bốn ngày 22–25/11; ghép được
252 cặp **đầu vào** (hai mốc × bảy biến × 18 lưới, một origin). Có CSV từng ô
`ifs_era5_input_pairs.csv`, giữ QC, đơn vị, khoảng tích lũy và hash nguồn.
Đây chưa phải sai số đầu ra TCN: số nhãn dự báo ghép hợp lệ vẫn bằng 0; chưa đủ
tám trạng thái ERA5 cùng origin để chạy ablation đầu vào. `source_distribution_comparison.csv`
có Bias/RMSE khác biệt IFS–ERA5T, không thay cho forecast skill. Bổ sung export
giữ nguyên byte tám phép đo cũ ở cùng clock/cohort; sáu kiểm thử evaluator đạt.
Đối chiếu và hình 300 DPI ở `20261202_weather_input_analysis01/`. Collector vẫn
đợi job của nhà cung cấp; trạng thái job PASS/WAITING không được đếm là tải xong.

`pipelines/research_evidence.py` ghép các hiện vật đã khóa vào bộ bằng chứng gọn:
chín mục Markdown, bảng đối chiếu yêu cầu, hình, cấu hình và manifest. Các con số
được kiểm lại bằng JSON pointer với bản đo nguồn; raw predictions lớn được giữ
ở run gốc và lập chỉ mục path/SHA, không sao chép canonical hoặc dựng số liệu
thiếu. Đây là checkpoint nghiên cứu, không tự chứng nhận hoàn tất hoặc promote.
`tests/test_research_evidence.py` kiểm nguồn thay đổi, khẳng định sai số liệu,
đường dẫn thoát thư mục, thiếu mục, trùng yêu cầu và bảo toàn run cũ.
Assembler còn chặn dấu hiệu mất Unicode trong prose trước khi đóng gói.
Bộ checkpoint tổng hợp mới ở `reports/research_completion/20261202_evidence_bundle06/`
gồm chín mục, 42 dòng đối chiếu yêu cầu và 53 claim checks. Đây là bản tạm khi
primary judge chờ quota (đã dừng), không phải kết luận đã hoàn tất nghiên cứu. Lượt bundle01
mất Unicode đã bị từ chối; bundle02/03 giữ nguyên như checkpoint trước. Các phần
thiếu GPU execution, nhãn độc lập, contrast Decision và reference horizon được
ghi rõ trong `08_REMAINING_BLOCKERS.md`. Không chỉnh DOCX hoặc promote.

```powershell
python -X utf8 -m pipelines.research_evidence build --config path/to/frozen_assembly_config.json --output reports/research_completion/NEW_EVIDENCE_BUNDLE
python -X utf8 -m pipelines.research_evidence verify --output reports/research_completion/NEW_EVIDENCE_BUNDLE
```

`research_evidence thesis-prepare` đọc OOXML Word bằng thư viện chuẩn, giữ text,
OMML math, bảng và block index; bỏ tracked deletion, không chạy nội dung tài liệu,
không sửa DOCX hoặc suy page count đã render từ docProps. `thesis-reconcile`
ràng buộc nhận xét do agent soạn với SHA tài liệu, quote nguyên văn tại block và
hash bằng chứng. Nó không tự chứng nhận mọi đoạn hoặc phê duyệt nông học.

Đã đối chiếu bản người dùng gửi ngày 01/12 và bản hiệu đính giao ngày 02/12:
`20261202_thesis_reconciliation_inputs01/` giữ SHA và các block; tại
`reports/research_completion/20261202_thesis_reconciliation02/` có 30 nhóm nhận
định, 30 quote khớp và 42 tệp bằng chứng: 16 giữ với phạm vi, 10 thêm thí nghiệm
riêng, bốn làm rõ giới hạn. Không sửa Word hoặc thay bảng lịch sử bằng số của
cohort khác. Test kiểm math/bảng/revision visibility, document identity, quote,
path, evidence thiếu và nguồn không bị thay đổi. Đây là content audit có phạm
vi, không phải phê duyệt mới về bố cục hoặc toàn bộ số liệu lịch sử.

```powershell
python -X utf8 -m pipelines.research_evidence thesis-prepare --document path/to/report.docx --output reports/research_completion/NEW_RUN/thesis_inputs
python -X utf8 -m pipelines.research_evidence thesis-reconcile --extracted reports/research_completion/NEW_RUN/thesis_inputs --review-plan path/to/authored_review_plan.json --output reports/research_completion/NEW_RUN/thesis_review
```

```powershell
python -X utf8 -m pipelines.knowledge.decision_research trace --output reports/research_completion/NEW_RUN/phase4
python -X utf8 -m pipelines.knowledge.decision_research layer-b --capture-only --cases agronomy_eval_package/agronomy_eval_cases_v1.jsonl --answer-run outputs/answer_confirmation_20261202_run01/dataset_02 --forecast-capture outputs/answer_confirmation_20261202_run01/capture --output reports/research_completion/NEW_RUN/tcn_capture
python -X utf8 -m pipelines.knowledge.decision_research layer-b-finalize --source reports/research_completion/NEW_RUN/tcn_capture --executed-code reports/research_completion/NEW_RUN/tcn_capture/sources/decision_research_executed.py --output reports/research_completion/NEW_RUN/tcn_complete
python -X utf8 -m pipelines.research_completion runtime-probe --output reports/research_completion/NEW_RUN/runtime
python -X utf8 -m pipelines.knowledge.retrieval_experiment capture-runtime --bundle outputs/retrieval_experiment_20261202_run01/bundle --cohort legacy_all --allow-execution --output reports/research_completion/NEW_RUN/runtime_F
python -X utf8 -m pipelines.weather.operational_verification run --clock 2026-12-02T02:40:23Z --reference-edition 0005 --output reports/research_completion/NEW_RUN/phase6
python -X utf8 -m pytest tests/test_decision_research.py tests/test_operational_verification.py tests/test_research_completion.py -q
```

`layer-b --capture-only`, `runtime-probe` và `capture-runtime` chạy trong môi
trường backend đã nối PostgreSQL/Qdrant, mount repo vào `/workspace` và đặt
`PYTHONPATH=/workspace/backend:/workspace`. Chạy `layer-b-finalize` trên host
có matplotlib để vẽ mà không cài thêm dependency vào backend. Capture-only
lưu code đã thực thi và manifest raw, không báo lỗi vì thiếu thư viện vẽ.

Các phép kiểm mới chỉ chứng minh tính toàn vẹn và truy vết. Bộ Decision cũ full
và weather-only trùng 150/150 câu trả lời/quy tắc; cả 150 chưa xác nhận stage và
không dùng requirement/practice. 4.020 lượt ứng viên đúng cây bị source/approval
gate chặn. Điều này giới hạn benchmark cũ, không chứng minh toàn bộ chat RAG
hiện tại không có ích. Weather có mốc đã trưởng thành nhưng reference local
mới 22–24/11 chưa trùng nên chưa có sai số IFS-input mới. Những phần cần expert
labels, benchmark trên họ câu hỏi mới và gói Kaggle vẫn chưa hoàn tất.

`pipelines/knowledge/retrieval_labels.py` nhập pilot CSV đã được người chấm điền.
Giữ nguyên cột identity/nguồn; điền `human_verified_label` (0–3), `reviewer_id`,
`reviewed_at` có múi giờ, `annotation_reason`, `answerability` và đổi
`annotation_status` thành `HUMAN_VERIFIED` cho dòng thực sự đã chấm. Dòng chưa
biết để trống. Không dùng tên agent/LLM làm reviewer, không tự nâng nhãn máy.
Importer đọc CSV hoặc workbook Excel có sheet `Ung vien`/`Cau hoi`, khóa cả trích
đoạn nguồn/tuổi cây/phạm vi/URL cùng ID, kiểm đủ pool
từng câu/corpus, không gán grade zero cho tài liệu chưa được chấm và giữ nhãn
adjudication riêng. Không chấp nhận cached formula làm nhãn. Xác nhận câu không
trả lời được cần lý do tìm corpus độc lập. Scorer dùng grade >=2 cho nhị phân,
gain `2^grade-1` cho nDCG; recall giới hạn trong pooled judgments. Mọi phương án
trong mỗi corpus dùng cùng tập câu có nhãn đầy đủ cho union top-10. Không trộn
corpus revision; không chọn cấu hình bằng test. Chưa có chứng nhận test mới.

```powershell
python -X utf8 -m pipelines.knowledge.retrieval_labels import --packet reports/research_completion/20261202_run02/phase3 --reviews path/to/human_review.csv --output reports/research_completion/NEW_RUN/labels
python -X utf8 -m pipelines.knowledge.retrieval_labels score --labels-run reports/research_completion/NEW_RUN/labels --rankings reports/rag_benchmark/runs/technical_20261122_v2_no_soil/ranked_results.jsonl --output reports/research_completion/NEW_RUN/retrieval_scores
python -X utf8 -m pytest tests/test_retrieval_labels.py -q
```

Lượt nhập kiểm tra trên CSV chưa chấm ở
`reports/research_completion/20261202_run02/phase3_labels_dry_run02` phải cho 0 nhãn
người và trạng thái BLOCKED, không phải accuracy bằng 0. Các test mới về
importer/Decision/verifier là kiểm phần mềm, không phải số ca nông học đúng.
Các cặp câu/corpus không có ứng viên vẫn được giữ trong mẫu số; template tìm
toàn corpus độc lập nằm ở `question_review_template.csv`. Import CSV này qua
`--question-reviews`, hoặc điền sheet `Cau hoi`. Không suy unanswerable từ danh
sách kết quả rỗng. Dry-run đầu được giữ riêng; bản 02 bổ sung đủ 120 cặp thay
vì chỉ 96 cặp có ứng viên. Lượt đọc workbook mới ở `phase3_labels_workbook_dry_run`
và các bản được chấp nhận `phase3_labels_workbook_checked` / `phase3_scoring_checked`
vẫn phải để điểm chất lượng trống khi chưa có nhãn. Các dry-run trước giữ nguyên
để truy vết việc bổ sung kiểm metadata, không dùng thay cho kết quả mới nhất.
Scorer xuất latency lịch sử, mask/exclusions từng câu, metric và paired deltas;
bootstrap theo family chỉ chạy khi có nhãn và được yêu cầu. Chưa thay các thí
nghiệm E5 raw/context, BGE và canonical F/G còn thiếu bằng các baseline cũ.

`pipelines/knowledge/review_workbooks.mjs` dùng Artifact Tool trong shared Codex
runtime để xuất workbook gán nhãn, không thêm thư viện cho backend. Input là
payload JSON đã khóa nguồn/checksum; output và preview được kiểm tra sau xuất.
Hai file người đánh giá dùng ở `outputs/research_completion_20261202/`:
`annotation_workbook.xlsx` (2.002 cặp ứng viên và 120 cặp câu/corpus),
`decision_expert_review.xlsx` (150 tình huống, không lộ đầu ra hệ thống).
Ô vàng dành cho nhãn/lý do/người chấm; chưa có nhãn chuyên gia được tự điền.
Payload đã lưu cùng manifest để tái tạo, dữ liệu/mã builder nằm ngoài runtime
phục vụ. Pilot cũ mới phủ bốn intent; cần mở rộng sampling trước kết luận toàn
bộ tám nhóm câu hỏi. Gói Kaggle và tập xác nhận mới vẫn đang hoàn thiện.
Post-export QA nằm ở `validation/round03_workbook_verification.json`: mọi ô
nguồn được so khớp, XML/freeze panes/validation và cả năm sheet đã được xem.
Node trả mã 1 sau khi cả hai export promise đã hoàn thành, không có diagnostic;
chưa xác định nguyên nhân kết thúc tiến trình. Các tệp được xác minh độc lập,
không gọi lệnh authoring là clean PASS và chưa tuyên bố đã thử trong Excel thật.

## Monitoring, database và lưu trữ

PostgreSQL giữ tài khoản, phiên, hội thoại, trace, facts đã duyệt và ledger.
Qdrant giữ vector/index; MinIO giữ object/raw snapshots. File GRIB/NetCDF, tài
liệu tải về, generated index/cache/report/backup không commit. Giữ
`data/weather/geography/` và snapshot đã đo; không xóa lịch sử để làm dashboard đẹp.

Prometheus: `localhost:9090`; Alertmanager: `localhost:9093`; Loki: `localhost:3100`.
Grafana/Tempo là profile tùy chọn, không coi đã chạy chỉ vì có config. Alertmanager
hiện giữ cảnh báo local; chưa gửi email/Slack. Không bật gửi ra ngoài nếu chưa được
chỉ định người nhận.

`agro_rag_consistency_ok` đã bỏ giá trị OK cố định. Chỉ nhận summary rõ ràng của
verifier archive-clean trong 24 giờ; chưa kiểm/đã cũ/lỗi worker là NaN + known=0.
Nó không chứng minh chất lượng canonical/hybrid; cảnh báo thiếu verifier chỉ bật
khi legacy là tuyến mặc định. Scorecard cũng có chỉ số thiếu/cũ/thất bại/mã nguồn
chưa đo, tách khỏi trạng thái web/API đang chạy.

Backup phải bao gồm PostgreSQL, Qdrant, MinIO và receipts/config tương ứng, có
checksum và kiểm tra khôi phục cô lập. Backup SQL riêng hoặc `pg_restore --list`
không phải bằng chứng khôi phục toàn hệ thống. Bản backup/restore cũ xem tại
[biên bản bảo tồn V1](docs/agro_rag/RUNTIME_AND_BACKUP_REPORT.md); không coi kết
quả cũ là drill cho dữ liệu hôm nay. Tự động hóa backup + restore drill định kỳ
vẫn là ưu tiên vận hành cần hoàn tất, không tự xóa dữ liệu nóng.

## Bằng chứng và giới hạn hiện tại

- [Rà soát và nâng cấp vận hành 29/11](reports/system_maintenance/20261129_run01/RESULTS.md): lịch đo 08:30 đã chạy thử, 53 kiểm thử qua, 100 lượt RAG + 450 lượt Decision không lỗi kỹ thuật; SQL backup đã restore cô lập. Báo cả độ trễ giảm/tăng, nhãn còn thiếu và phần UI chưa xác minh.
- [Văn phong v20: 16 cặp development](reports/answer_quality/20261128_farmer_scope_delivery/RESULTS.md): tự nhiên +0,500/4, dễ hiểu +0,625/4, gọn +1,625/4. Giải thích thực tế 2,563/4; chưa có test mới hoặc thử với nông dân.
- [Lượt 80 câu v19](reports/answer_quality/20261128_farmer_product_quality_decision.md) vẫn NO-GO về chất lượng; không xóa điểm giảm.
- [Scorecard gần nhất trước nâng cấp vận hành](reports/system_evaluation/20261128_farmer_scope_v1/summary.json): 100 lượt RAG, 450 lượt Decision, không lỗi kỹ thuật; chưa có nhãn đúng nông học.
- [Giới hạn giám khảo](reports/answer_quality/20261128_farmer_scope_judge_limits.md): điểm tuyệt đối phụ thuộc ngữ cảnh so sánh, không tính cải thiện bằng cách ghép hai lượt khác nhau.
- [Tổng hợp khóa luận](THESIS_EVIDENCE_SUMMARY.md) và ZIP là các snapshot có thời điểm, không tự cập nhật theo mọi thay đổi code.
- Báo cáo Word hiệu đính 02/12 (bản cũ đã dọn, được thay bằng bản màu ở đầu README): làm rõ phạm vi dữ liệu, bổ sung hình RAG và ví dụ development có truy vết, giữ nguyên kết quả thực nghiệm. Đây là bản biên tập tài liệu; không huấn luyện, chấm benchmark mới hoặc thay đổi hệ thống phục vụ. Thông tin sinh viên và giảng viên cần được điền trước khi nộp.
- [Hướng dẫn báo cáo Weather](docs/weather/WEATHER_AI_RESEARCH_REPORTING.md) vẫn bắt buộc cho nghiên cứu Weather mới.

Ưu tiên tiếp: nhãn relevance/đáp án độc lập cho RAG và Decision; test mới chưa
dùng để sửa; đối sánh IFS–ERA5 khi nhãn thực sự tải xong; backup và restore drill;
màn quản trị đọc trực tiếp tiến độ thu dữ liệu và scorecard. Không sửa Weather
release chỉ vì monitoring mới chạy hoặc kiểm thử phần mềm đã qua.

## Cây repository và đường dẫn chính

```text
backend/app/       API, dịch vụ Weather/RAG/Decision, schemas, SQL models
backend/migrations/  Lịch sử schema Alembic; không tạo DB thứ hai cho cùng facts
frontend/src/      React, giao diện người trồng và quản trị; dùng chung tokens
pipelines/weather/  Thu IFS/ERA5, gói lưu sẵn, delayed labels và đánh giá Weather
pipelines/knowledge/  Canonical/views, chunk/E5/index, evaluation câu trả lời
pipelines/system_evaluation.py  Scorecard chung + lịch chạy/status/đối chiếu
configs/           Scope cây, contract, release locks và chính sách vận hành
infra/             Docker/nginx, monitoring và Windows task registration
data/weather/geography/  Vùng nghiên cứu và grid bắt buộc giữ
data/weather/learning/  Archive ERA5 append-only, không phải nhãn tự tạo
reports/system_evaluation/  Run đo bất biến, failures, manifests, CSV, comparisons
reports/answer_quality/  Các lượt prompt/văn phong tách riêng và giới hạn
.runtime/weather_ai_operations/  Heartbeat, trạng thái tải và job CDS đã có
.runtime/system_evaluation/  Status/latest-success pointers và log job định kỳ
docs/              Hợp đồng, quy trình, báo cáo nghiên cứu và lịch sử README
tests/             Kiểm thử offline và regression, không thay nhãn khoa học
```

Các module mới/đang tham gia luồng hiện tại:

| File | Trách nhiệm |
| --- | --- |
| `backend/app/services/agronomy/farmer_answer.py` | Nhận diện câu hỏi, so sánh dự báo đúng khoảng; giữ hướng dẫn nguồn cùng điều kiện |
| `backend/app/services/agronomy/lifecycle.py` | Xác định tuổi/giai đoạn đúng mốc sinh học và scope evidence |
| `backend/app/services/agronomy/presentation.py` | Policy và renderer cho nội dung đã được chọn |
| `backend/app/services/agronomy/advisory_document.py` | Xuất nội dung lưu sẵn thành PDF/HTML |
| `backend/app/services/chat/context.py` | Ràng buộc thời gian/vị trí/nguồn đã chọn trước retrieval |
| `backend/app/services/metrics.py` | Chỉ số thấp cardinality, phản ánh thiếu dữ liệu trung thực; không chạy scan trong scrape |
| `pipelines/weather/surface_operations.py` | IFS update, watcher ERA5, archive nhãn, heartbeat; không train/promote |
| `pipelines/weather/surface_training.py` | Coverage ERA5, hàng đợi manual, worker local, ứng viên và đo baseline trên cùng split mới |
| `configs/weather_surface_training.json` | Tham số pilot CPU và policy train/validation/test của ứng viên local |
| `frontend/src/components/admin-weather-learning.tsx` | Ngày dữ liệu, tiến độ thu, readiness và nút huấn luyện local trong admin Weather |
| `infra/weather-training-task.ps1` | Worker chờ yêu cầu local, chạy ẩn dưới user hiện tại khi đăng nhập |
| `tests/test_surface_training.py` | Gaps/purge, readiness, queue, chọn bằng validation và integration tensor tổng hợp; không đo skill dự báo |
| `pipelines/knowledge/answer_quality.py` | Frozen replay, prompt A/B và giám khảo tách phạm vi |
| `pipelines/system_evaluation.py` | Đo chung, so sánh tương thích, scheduled job và status có checksum |
| `infra/weather-surface-tasks.ps1` | Cài/đọc/chạy/tắt các task IFS và ERA5 hiện hành |
| `infra/system-evaluation-task.ps1` | Cài/đọc/chạy/tắt task đo hằng ngày, quyền user hạn chế |
| `tests/test_system_evaluation.py` | Cohort/checksum/metric, lịch chạy, khóa trùng và trạng thái thất bại |
| `tests/test_metrics.py` | Unknown khác success, verifier explicit khác lỗi worker |

Danh mục chi tiết các source file được giữ dưới đây; mô tả luồng hiện tại ở
trên có ưu tiên hơn lệnh vận hành được ghi trong các phase lịch sử.

## Danh mục mã nguồn

| Path | Responsibility |
| --- | --- |
| `backend/app/main.py` | App creation, CORS, liveness/readiness, Prometheus endpoint, HTTP instrumentation, route registration, and optional embedding preload before readiness. |
| `backend/app/api/routes/accounts.py` | Customer registration/login/logout and saved-garden profile endpoints, each backed by a separate HttpOnly user session. |
| `backend/app/api/routes/admin.py` | Authenticated admin overview, customer search/status and experience diagnostics, Weather/RAG status, durable operation submission, and V2 evidence/fact review endpoints. |
| `backend/app/core/config.py` | Environment-only settings and repository paths. |
| `backend/app/core/database.py` | SQLAlchemy engine/session/base. |
| `backend/app/core/runtime_control.py` | Redis JSON cache, cross-replica rate/inflight admission and bounded local fallback. |
| `backend/app/core/observability.py` | Optional OpenTelemetry bootstrap for FastAPI, SQLAlchemy and Redis; excludes health/metrics paths. |
| `backend/app/core/security.py` | Separate customer and admin session-cookie authentication dependencies, explicit admin actor selection for preview chat when both sessions exist, suspended-user rejection and session lifecycle helpers. |
| `backend/app/core/admin_auth.py` | Dependency-free PBKDF2 password hashing and token hashing. |
| `backend/app/cli/admin_auth.py` | Interactive password-hash generator for the initial admin account. |
| `backend/app/services/metrics.py` | Low-cardinality Prometheus metrics and cached Weather/RAG status gauges. |
| `backend/app/models/entities.py` | Persisted weather, job, document, customer account/session/location/status, user-owned conversation, trace, and additive V2 source/evidence/fact entities. |
| `backend/app/repositories/weather.py` | Weather grid/run/value queries. |
| `backend/app/repositories/documents.py` | Internal document lookup, public advisory-ready listing and hash duplicate query. |
| `backend/app/repositories/conversations.py` | Conversation/message persistence operations with owner isolation for customer sessions. |
| `backend/app/repositories/agro_rag_v2.py` | V2-only candidate, evidence/fact review lifecycle, explicit three-scope fact contract, atomic batch fact review and review-dashboard persistence boundary. |
| `backend/app/schemas/admin.py` | Admin operation, customer account management (including saved garden coordinates for preview) and V2 source/evidence/fact review request contracts. |
| `backend/app/schemas/accounts.py` | Customer registration, login, saved-garden location and safe profile-response contracts. |
| `backend/app/schemas/weather.py` | Weather request/response validation. |
| `backend/app/schemas/hourly_weather.py` | Hourly forecast, interval boundaries, insights, exact 6-hour overlap comparisons and temporal-resolution routing contracts. |
| `backend/app/schemas/documents.py` | Document API contracts. |
| `backend/app/schemas/chat.py` | Chat, citation and structured advisory contracts, including explicit V1/V2 mode, bounded dashboard windows, and separate Weather-only, general-reference and evidence-backed-risk decision results. |
| `backend/app/schemas/locations.py` | User-selected location search response contract. |
| `backend/app/schemas/common.py` | Shared schema helpers. |
| `backend/app/api/routes/weather.py` | Backward-compatible `GET /api/weather`, hourly endpoint, and Redis-cached overview that reads MOS/hourly concurrently and returns the non-interpolating resolution route. |
| `backend/app/api/routes/forecasts.py` | Authenticated forecast upload/job submission. |
| `backend/app/api/routes/documents.py` | Authenticated document upload/update, advisory document reads, and the public original-document fallback route used by cited sources without an external URL. |
| `backend/app/api/routes/locations.py` | User-triggered `GET /api/locations/search`; no coordinate input is required in the UI. |
| `backend/app/api/routes/chat.py` | `POST /api/chat`, bound to the signed-in customer’s conversations or an authenticated admin test session. |
| `backend/app/api/routes/conversations.py` | Signed-in customer conversation list/detail reads, filtered by account ownership. |
| `backend/app/services/object_store.py` | MinIO/S3 byte storage boundary. |
| `backend/app/services/locations.py` | Cached, rate-limited, user-triggered Vietnam location lookup with the configured provider. |
| `backend/app/services/weather/context.py` | Area/grid/run selection; keeps instantaneous points in the requested window and accumulated intervals that intersect it, preserving their original intervals. |
| `backend/app/services/weather/resolution.py` | Routes hourly data for near-term timing and MOS for the medium range; compares only exact complete 6-hour overlap blocks without interpolation or blending. |
| `backend/app/services/hourly_weather/{open_meteo,normalizer,insights,service,snapshot}.py` | Provider client for the scheduler, UTC normalizer, deterministic insight calculation, Redis/process cache, and checksum-verified fixed-snapshot serving boundary. |
| `backend/app/services/rag/retrieval.py` | Local process-cached E5 or optional TEI client, E5 query/passage prefix validation, Qdrant retrieval and exclusion of crawler navigation/session chrome. |
| `backend/app/services/agro_rag_v2/retrieval.py` | Fail-closed V2-only retrieval that resolves AGE_SPECIFIC, evidence-established STAGE_SPECIFIC, then labelled CROP_GENERAL facts; it never reads V1. |
| `backend/app/services/agro_rag_v2/risk.py` | Separates cited AGE_SPECIFIC `evidence_backed_risk` from cited CROP_GENERAL `reference_comparison`; the latter reports below/within/above a source range and is never an age-specific stress threshold. |
| `backend/app/services/llm/gemini.py` | Bounded Gemini structured output; reference writes from the engine advice plan, published retains evidence-bound action citations. |
| `backend/app/services/chat/service.py` | Local/dashboard time-window resolution, location/grid trace, canonical Weather/RAG orchestration, interval-safe Open-Meteo rain summary for V2 non-advisory answers, explicit decision basis, source-bound action validation, V2 fail-closed retrieval and trace. |
| `backend/migrations/versions/20261022_01_initial.py` | Initial PostgreSQL schema and indexes. |
| `backend/migrations/versions/20261025_02_admin_operations.py` | Durable admin operation queue/state and audit fields. |
| `backend/migrations/versions/20261025_03_admin_sessions.py` | Durable hashed browser admin sessions and expiry index. |
| `backend/migrations/versions/20261031_04_agro_rag_v2.py` | Additive V2 source, version, evidence, fact and ingest-run tables; it does not alter legacy documents. |
| `backend/migrations/versions/20261111_05_farm_user_accounts.py` | Additive customer account/session tables, saved garden coordinates and owner link for new conversations. |
| `backend/migrations/versions/20261114_07_farm_user_status.py` | Additive suspended-at field for customer accounts; existing customer data remains intact. |
| `frontend/src/app.tsx` | Role-separated route guards: customer login leads to `/weather`; admin login leads to `/admin`. |
| `frontend/src/services/api.ts` | Cookie-credentialed API client for customer account/profile, admin operations and Weather/RAG calls; admin preview chat marks its actor role explicitly. |
| `frontend/src/pages/admin-page.tsx` | Admin route switch for user management, customer diagnostics, detailed monitoring, Weather/RAG/model operations and chat testing. |
| `frontend/src/components/admin-users.tsx` | Paginated customer search, link to a customer's saved-location garden preview, and account lock/unlock UI. |
| `frontend/src/components/admin-home.tsx` | Concise operator home with customer journey links, live API metrics, core service status and recent chat incidents. |
| `frontend/src/components/customer-experience.tsx` | Customer page links, global HTTP 5xx flow summary, and account-scoped chat trace diagnostics. |
| `pipelines/weather/contracts.py` | Reused weather contract accessors. |
| `pipelines/weather/ecmwf_grib.py` | Strict ECMWF GRIB-to-model-row adapter. |
| `pipelines/weather/import_forecast.py` | Separate batch model load, correction and idempotent DB write. |
| `pipelines/weather/open_data.py` | Bounded ECMWF Open Data IFS-control component downloader. |
| `pipelines/weather/operational.py` | PostgreSQL-leased readiness scheduler, Open Data dedupe/raw persistence, immutable-GRIB reuse across model releases, current-run/backfill commands, and idempotent 18-grid Open-Meteo hourly snapshot collection with raw JSON, canonical Parquet, provenance, manifest and fixed latest pointer. |
| `pipelines/weather/mlops.py` | Separate leased delayed-label worker: exports mature stored forecasts, requests exact bounded ERA5T references, persists immutable evidence, aggregates RMSE/MAE/Bias/Brier/CSI/ETS by lead/season/30-90-365-day windows, reports drift and opens only the 90/365-day research gates. It never trains or promotes automatically. |
| `pipelines/weather/model_release.py` | Fail-closed validation of the trusted local model package: release version, required files, checksums, features, targets and lead-time contract. |
| `pipelines/weather/candidate_inference.py` | Fail-closed V12–V14 runtime adapter: verifies signed files, recreates the exact base and 59-column rain-context feature contracts, runs all seven targets/rain heads and preserves physical/provenance guards. |
| `pipelines/weather/candidate_shadow.py` | Read-only RAW/active/candidate shadow runner for parsed forecasts or local GRIB; V14 requires every one of the 18 operational grid cells per issue/lead, and the export preserves direct event heads for ERA5 scoring without writing a forecast/release. |
| `pipelines/weather/validate_model_release.py` | Short command to validate the local model release before activating or registering it. |
| `pipelines/weather/validation.py` | Re-parses a persisted operational GRIB and writes auditable MOS negative-output, feature-compatibility and comparison CSVs without downloading, retraining or changing a release. |
| `pipelines/weather/skill_evaluation.py` | Recomputes leakage-safe historical TIGGE/ERA5 RAW, MOS and constrained-MOS metrics, lead/season/rainfall breakdowns and figures from the immutable test-prediction artifact. |
| `pipelines/weather/open_data_era5_evaluation.py` | Exports a read-only persisted Open Data forecast inventory, validates exact ERA5 GRIB and Google ARCO ERA5/ERA5T joins, reports continuous/amount-threshold/direct-event-head metrics at predeclared thresholds, issue/lead breakdowns and issue-block uncertainty, and computes limited P2-consistent ET0 sensitivity only for complete seven-target identities. |
| `pipelines/weather/agro_weather_evaluation.py` | Recomputes a paired FAO-56 daily ET0 sensitivity and source-bounded event metrics from the immutable TIGGE/ERA5 test predictions; it never trains, changes a release, derives irrigation volume, or treats Open Data IFS as scored. |
| `pipelines/rag_evaluation.py` | Offline, label-aware scorer for read-only Agro-RAG V2 retrieval runs. It computes Recall@k, precision@k, MRR and a separate no-gold unavailable rate; it never calls an LLM or mutates a data store. |
| `pipelines/weather/register_mlflow.py` | Import existing trained artifact into MLflow without retraining. |
| `pipelines/weather/release.py` | Verify/prepare the active artifact, prepare a signed immutable candidate package, and expose manual promote/status/rollback ledger operations; candidate preparation never changes runtime. |
| `pipelines/admin_worker.py` | Executes only allow-listed admin operations from PostgreSQL; never accepts shell text from the API. |
| `pipelines/knowledge/ingest.py` | PDF/DOCX/TXT/HTML extraction, OCR status, substantive chunks and Qdrant upsert; raw source is always retained. |
| `pipelines/knowledge/import_legacy_archive.py` | Deprecated legacy compatibility importer; the approval-aware corpus flow uses `import_crawled_corpus.py`. |
| `pipelines/knowledge/import_crawled_corpus.py` | Approval-aware importer for preserved corpus/archive manifests, raw/clean MinIO objects and isolated retrieval scopes. |
| `pipelines/knowledge/sync_archive_clean.py` | Explicit incremental synchronizer for `data/agri_rag/archive/clean/`; preserves manifest provenance when available, deduplicates by clean-content hash, retires removed files from retrieval and can resume queued embedding work. |
| `pipelines/knowledge/agro_rag_v2.py` | Explicitly confirmed V2 provision, narrow existing-collection payload-index update, source import, staged-evidence fact drafting and approved-fact publisher; validates three-scope contracts and reuses semantically identical stored extraction text before V2 storage writes. |
| `artifacts/weather/inference.py` | Supplied model inference code; never duplicated elsewhere. |
| `frontend/src/main.tsx` | React/Query client bootstrap. |
| `frontend/src/app.tsx` | Browser routes. |
| `frontend/src/services/api.ts` | The only frontend HTTP client; calls FastAPI only. |
| `frontend/src/hooks/use-api.ts` | TanStack Query hooks, including optional admin actor selection for the shared chat view. |
| `frontend/src/types/index.ts` | Backend-facing TypeScript types, including explicit V2 chat scope, dashboard-selected time window and V2 review queues. |
| `frontend/src/lib/utils.ts` | Shared Tailwind class-name utility. |
| `frontend/src/lib/weather-dashboard.ts` | Pure mapping of hourly/MOS records, Asia/Ho_Chi_Minh presentation, six-hour selection, conservative accumulation and daily trend helpers. |
| `frontend/src/components/layout.tsx` | Shared product topbar for customer and admin; admin uses a viewport-edge left menu with an expandable operations group on desktop and a drawer on smaller screens, with separate sessions, customer page link and admin logout. |
| `frontend/src/components/auth-shell.tsx` | Shared bright farm authentication shell used by both customer and administrator entry points. |
| `frontend/src/components/weather-intelligence-dashboard.tsx` | Responsive shared Weather dashboard: selected-coordinate map, crop profile, full-width day/hour forecast and readings, then a full-width role-aware assistant before the always-visible charts. |
| `frontend/src/components/weather-panel.tsx` | Customer-facing weather labels, safe unit presentation, chart/table and availability notices. |
| `frontend/src/components/hourly-weather-panel.tsx` | Separate hourly charts, deterministic event/ET0 insight cards, neutral source-link labels and data-availability notices; API source metadata stays intact. |
| `frontend/src/components/source-list.tsx` | Customer-facing source/citation rendering without internal IDs or retrieval scores; hidden when no source supports advice. |
| `frontend/src/components/location-picker.tsx` | Address/place search, explicit selection and browser current-location control. |
| `frontend/src/components/status.tsx` | Empty/error state components. |
| `frontend/src/components/brand.tsx` | Reusable Nông trại logo/wordmark for customer-facing entry points and the signed-in Weather header. |
| `frontend/src/components/ui/{button,card,input}.tsx` | Reusable action, surface and form primitives sharing the farm visual system, focus states and disabled behavior. |
| `frontend/src/pages/chat-page.tsx` | Crop/location/question workflow and structured advisory cards (summary, weather evidence, conditional actions, limits and sources). |
| `frontend/src/pages/landing-page.tsx` | Public Vietnamese product landing page: four meaningful full-viewport scenes cover the Living Weather Hero, Weather Intelligence, the three-step workflow, and the explicit scope/account entry point before customer access. |
| `frontend/src/components/motion.tsx` | Shared entrance, reveal, scroll-scene and scroll-story behavior; it honors reduced-motion on normal routes and permits the local-only Landing motion diagnostic override. |
| `frontend/src/components/living-weather-background.tsx` | Landing-only Canvas lifecycle: one always-on RAF loop, resize, DPR cap, debug state, cleanup, and the pinned story's current scroll-camera progress. |
| `frontend/src/components/living-weather-scene.ts` | Canvas 2D Living Weather scene: independently moving clouds, leaves, mist and sunlight plus depth-aware camera offsets driven by scroll without coupling them to ambient time. |
| `frontend/src/components/full-page-scroll-experience.tsx` | One RAF-throttled controller derives reversible 0–1 progress for four Landing scenes. Incoming pages open as opaque full-width curtains instead of a parked 50/50 split; reduced-motion desktop uses discrete page replacement and mobile uses document flow. |
| `frontend/src/components/pinned-scroll-experience.tsx` | Compatibility re-export for branches that still reference the former controller path; it delegates to the full-page implementation. |
| `frontend/src/pinned-scroll-experience.css` | Base pinned-stage and scene composition shared by the Landing transition. |
| `frontend/src/full-page-scroll-experience.css` | Scoped 500svh four-page handoff, opaque clip-path page openings, active-scene interaction control, reduced-motion jumps and responsive document-flow fallback. |
| `frontend/scripts/verify-landing-motion.mjs` | Chrome DevTools Protocol check for Landing ambient motion at timed checkpoints, Weather Preview hover, scroll response, mobile overflow and browser errors. |
| `frontend/scripts/verify-living-weather.mjs` | Canvas-specific Chrome DevTools Protocol visual check: pixel-sample changes at 0/5/15/30 seconds, Weather Preview hover, scroll story, mobile overflow, reduced-motion resting frame, and console errors. |
| `frontend/scripts/verify-pinned-scrollytelling.mjs` | CDP visual gate for full pages and in-transition checkpoints, reverse scroll, Canvas continuity, desktop/mobile layout, reduced-motion page replacement, clipping, overflow and browser errors. |
| `frontend/scripts/capture-full-page-scroll.mjs` | CDP screencast helper for recording a real forward four-page scroll and reverse handoff from the running desktop build. |
| `frontend/scripts/verify-unified-product-ui.mjs` | Chrome CDP visual check for customer/admin authentication and protected product shells at desktop and mobile widths without mutating real accounts. |
| `frontend/src/pages/customer-auth-page.tsx` | Customer sign-in and location-first registration: browser current location is the primary option, with address search and a transparent Binh Dinh forecast fallback. |
| `frontend/src/pages/admin-login-page.tsx` | Dedicated administrator sign-in screen; it never accepts a customer account. |
| `frontend/src/pages/weather-page.tsx` | Shared 3/7/15-day Weather and assistant entry: customer mode loads/persists the signed-in garden; admin preview mode reads a selected customer's saved location without modifying that account. |
| `frontend/src/pages/documents-page.tsx` | Customer-facing, advisory-ready source catalogue. |
| `frontend/src/pages/conversations-page.tsx` | Customer-facing conversation history screen. |
| `frontend/src/pages/admin-page.tsx` | Admin control centre, real chat-pipeline test form, answer/trace tabs, status cards and allow-listed operations. |
| `infra/backend.Dockerfile` | CPU-only backend image. |
| `infra/pipeline.Dockerfile` | CPU-only worker image with the pinned inference environment. |
| `infra/mlflow.Dockerfile` | MLflow server image with PostgreSQL-compatible SQLAlchemy/driver pins. |
| `infra/frontend.Dockerfile` | Production Vite build and nginx frontend image. |
| `infra/nginx.conf` | Frontend SPA fallback, same-origin reverse proxy, keepalive, security headers, connection/rate limits and explicit 429 overload response. |
| `infra/nginx-main.conf` | Non-root Nginx process configuration, `/tmp` PID and gzip policy. |
| `infra/k8s/production.yaml` | Production template: migration Job, two API/frontend replicas, HPA/PDB, TLS ingress and singleton leased Weather scheduler. |
| `infra/k8s/secret.example.yaml` | Secret key-name contract with placeholders only; never apply or commit real values. |
| `infra/load/k6-production.js` | Repeatable load/SLO gate for Weather overview and safe Chat admission shedding. |
| `compose.yaml` | Service names, health/dependency topology and environment-only configuration. |
| `.dockerignore` | Keeps secrets, generated data, caches and frontend dependencies out of image context. |
| `frontend/vercel.json` | Vercel SPA rewrite for React Router direct visits. |
| `docs/deploy_vercel.md` | Vercel deployment instructions; no deployment is performed by the repository. |
| `docs/design/MOTION_SYSTEM.md` | Shared rules for selecting, implementing, reducing, and visually verifying ambient, entrance, scroll, interaction, and data motion. |
| `docs/architecture/request_to_response.md` | Báo cáo kiến trúc duy nhất, có sơ đồ dữ liệu chi tiết: Weather/RAG chuẩn bị và một câu hỏi từ input đến output, cùng Docker, MLOps và monitoring. |
| `docs/architecture/assets/*.svg` | Ảnh sơ đồ tĩnh được nhúng vào báo cáo kiến trúc; hiển thị được cả khi trình xem Markdown không hỗ trợ Mermaid. |

`__init__.py` package files only expose the adjacent module. Archived files are not loaded by the active system; see [docs/file_layout.md](docs/file_layout.md) for their move record and intent.
# Checkpoint đánh giá RAG ngày 02/12/2026

Đã đọc đủ pool 544 cặp câu hỏi–view row của benchmark Kaggle ABCDEF; 118
nhận xét AI trước được giữ nguyên. Hồ sơ đọc và quyết định theo từng trích đoạn:
`reports/research_completion/20261202_common_view_review_completion03/`;
nhãn gắn ID, nguồn và quote:
`reports/research_completion/20261202_common_view_machine_review03/`.
Đây là đánh giá phát triển bởi cùng agent, không phải nhãn người thật hoặc
chuyên gia, không thay đổi canonical hoặc công bố nguồn.

`pipelines/knowledge/view_retrieval.py` bổ sung `score-machine-review`: kiểm
checksum, toàn bộ pool được chấm, nguồn/quote và thứ hạng đã lưu trước khi đo
Precision, Recall trong pool, Hit, MRR và nDCG trong pool tại k=1,3,6. Ngưỡng
positive giữ grade>=2; không mặc định unjudged là negative. Recall/Hit/MRR thiếu
khi pool không có positive; độ đúng câu từ chối cần đánh giá riêng. Điểm theo
view row không biến các row dùng cùng evidence thành bằng chứng độc lập.

```powershell
python -X utf8 -m pipelines.knowledge.view_retrieval score-machine-review --bundle outputs/view_retrieval_20261202_run02/bundle --result reports/research_completion/20261202_common_view_kaggle_import01 --pool reports/research_completion/20261202_common_view_kaggle_analysis01/candidate_pool_blind.jsonl --review reports/research_completion/20261202_common_view_machine_review03 --output reports/research_completion/NEW_AI_RETRIEVAL_SCORE
```

Chạy lệnh với thư mục đầu ra mới. Không sửa run cũ, không gắn nhãn độc lập hoặc
promote mô hình từ điểm AI. Đây vẫn là một cấu hình fragments cố định và revision
trước bản sửa định tuyến. Khảo sát chín cấu hình chunk/context đã chạy riêng tại
`reports/research_completion/20261202_chunking_cached_run01/`: 60 câu development,
28 sections chung, 540 lượt, 521 điểm Qdrant local, không tạo embedding mới.
Không chuyển nhãn common-view sang quần thể section/fact khác.

`pipelines/knowledge/answer_confirmation.py` có `judge-queue`: tiếp nối đúng lịch
140 job đã khóa và dữ liệu 100 câu đã được cho phép gửi; chỉ gọi job chưa từng
attempt. Mỗi chu kỳ giữ thư mục kết quả bất biến, xuất báo cáo mới, giữ các lỗi
429/schema cũ. Khi hết quota, chờ ít nhất một giờ và khoảng do provider yêu cầu;
không đổi model, tự nâng gói hoặc retry job thất bại. Dừng khi mọi job đã có trạng
thái cuối hoặc có lỗi khác quota. Đây là tác vụ local cần máy tiếp tục chạy.

```powershell
python -X utf8 -m pipelines.knowledge.answer_confirmation judge-queue --run outputs/answer_confirmation_20261202_run01/dataset_02 --capture outputs/answer_confirmation_20261202_run01/capture --generation outputs/answer_confirmation_20261202_run01/generation04 --continue-from outputs/answer_confirmation_20261202_run01/primary_judge14 --output outputs/answer_confirmation_20261202_run01/NEW_JUDGE_QUEUE --allow-remote
```

Trạng thái sống của hàng đợi nằm ở `<queue>/queue_state.json`; protocol khóa đầu
vào tại `<queue>/queue_protocol.json`. Mỗi chu kỳ có `cycle_NNN/` và `report_NNN/`.
Không xem trạng thái WAITING_PROVIDER_QUOTA là đã chấm xong. Bước tiếp theo là
chốt nhãn độc lập/hiệu quả chuyên môn và ghép dự báo với tham chiếu trưởng thành;
các tác vụ hoàn tất tự động vẫn không promote mô hình hoặc prompt.

Kết quả hiện tại nằm ở
[`reports/research_completion/20261202_completion_checkpoint09/RESULTS.md`](reports/research_completion/20261202_completion_checkpoint09/RESULTS.md).
Bundle09 đã verify 65 tệp, 291 nguồn tham chiếu và 42 yêu cầu theo bằng chứng.
Scorer AI có bảng k=1/3/6, paired regressions và exclusions; chín cấu hình
chunk/context đã chạy 540 lượt; grid chạy 107 cấu hình/6.420 lượt, bỏ qua chín
arm BGE GPU. Các file thực thi gốc nằm trong frozen bundle; không đổi nguồn
để vượt kiểm checksum, không tạo embedding mới.

Scorecard chung mới ở `reports/research_completion/20261202_shared_scorecard09/`:
100 lượt RAG, 450 lượt Decision, 80 measurement rows, không lỗi hợp đồng, không
ghi database. Weather kiểm mới ở `20261202_weather_reference_update04/` có 17
packets nhưng chưa ghép được output reference; kết quả lịch sử được tách riêng.
72 tests tập trung cho scorer/queue qua. Đây là checkpoint nghiên cứu, chưa phải
nghiệm thu chuyên môn hoặc toàn bộ luận văn.

Bản Word cập nhật các kết quả đã đo được lưu riêng tại
`reports/thesis_revision/20261202_measured_results/Bao_cao_KLTN_cap_nhat_ket_qua_dan_trang_20261202.docx`.
Chương 5 bổ sung cách chấm AI và giám khảo LLM; Chương 7 bổ sung chunking,
Top-K, retrieval, Decision, prompt và bảng kết quả còn chờ; phần tóm tắt và
Chương 8 được điều chỉnh theo cùng phạm vi. Số liệu dùng checkpoint09, không
tự thay đổi khi tác vụ nền có kết quả mới. Bản nguồn trong
`outputs/thesis_revision_20261202/` và các run nghiên cứu được giữ nguyên.

Trong thư mục cập nhật Word, `update_thesis.py` đọc `content.json` và CSV đã
khóa để biên tập một bản sao, không ghi đè đầu ra có sẵn. `edit_log.json`
ghi thay đổi và checksum; `figures/` chứa ba biểu đồ từ số đo. `export_word.ps1`
ghi lại phương thức cập nhật trường và chuyển PDF bằng Word; chuyển PDF qua
COM bị treo trong môi trường này, bản QA thực tế xuất bằng Save As PDF trên
Word. `render_native_pdf.py` dùng PDF đó với bộ raster hóa `render_docx.py`
đóng gói sẵn. Đây là các tệp tái lập biên tập tài liệu, không thuộc runtime.
Chạy builder bằng Python của primary runtime, từ bản nguồn có hash đúng và
với đầu ra chưa tồn tại; không chạy lại đè bản Word đã cập nhật trường.

Đã sửa hai trang từ khóa bị tách khỏi tóm tắt, cập nhật trường và dàn lại còn
196 trang. Đã xem toàn bộ bản render ban đầu; bản cuối có 82 trang giống hệt
theo pixel và 114 trang thay đổi đã được xem lại. Kiểm cấu trúc cuối xác nhận
72 bảng, 60 chú thích hình, 66 chú thích bảng và 304 trường PAGEREF có đích;
bảng retrieval và văn phong khớp CSV. Nguồn Word và đầu vào đo giữ nguyên hash.
Xem `qa/structural_checks_final.json`, `qa/review.json` và `artifact_manifest.json`.
`render_native_pdf.py --revised` raster hóa PDF xuất từ Word của bản 196 trang;
không chạy lại builder đè bản cuối. Thông tin sinh viên, giảng viên và nhật ký
công việc vẫn cần tác giả điền. Bước tiếp theo là bổ sung đánh giá còn chờ
vào run mới rồi cập nhật số liệu theo đúng cohort; không tự promote prompt/mô hình.

Lượt tiếp nối ngày 03/12 ở `reports/research_completion/20261203_resume01/`:
`checkpoint.json` khóa trạng thái đã quan sát; `methods_report.md` ghi lệnh,
cohort và phạm vi; `content_criterion_coverage.csv` đếm mức kiểm theo 10 tiêu
chí; `RESULTS.md` ghi kết quả và giới hạn; `artifact_manifest.json` khóa hash.
Bản `Bo_sung_ket_qua_Weather_RAG_20261203.docx` bổ sung ba trang đã render và
xem đủ; bản báo cáo chính 196 trang giữ nguyên mốc checkpoint09.
`20261203_answer_partial_analysis01/` tính lại từ report_002 trên cùng 52
triples: 13 tăng/28 bằng/11 giảm về trung bình văn phong; 93 ý kiến hợp lệ,
10 lỗi và 37 job chưa gọi tại mốc khóa. Không so trung bình khác cohort để
tuyên bố tăng chất lượng. `20261203_weather_reference_update01/` đo lại ở
00:47 giờ Việt Nam ngày 03/12, verify 28 output/137 input; vẫn chưa có cặp
đầu ra ghép ERA5. Hàng đợi và watcher đang hoạt động, không khởi động trùng.
Không có thay đổi code/runtime hoặc active release trong lượt này.

### LLM-as-a-Judge cho nội dung và nhãn chunk/K — 03/12/2026

Theo yêu cầu mới, benchmark tự động dùng `openai/gpt-oss-20b` trên Groq;
không chờ chuyên gia để hoàn tất phép đánh giá bằng LLM. Kết quả được gọi
đúng là điểm/nhãn LLM-as-a-Judge, không đổi thành độ chính xác chuyên gia.
Các câu hỏi đã tiếp xúc vẫn là development.

```text
pipelines/knowledge/llm_evaluation.py       # chuẩn bị payload, gọi/chờ Groq, kiểm quote, chấm và chọn ứng viên dev
tests/test_llm_evaluation.py               # kiểm missing/null, cardinality, quote và toàn vẹn đầu vào
outputs/llm_evaluation_20261203_run05/      # hai plan khóa; worker chờ cũ đã dừng trước khi gọi API
outputs/llm_evaluation_20261203_key1_run01/ # truy xuất chia batch 3, worker dùng GROO_API_KEY1
reports/research_completion/20261203_llm_evaluation01/ # phương pháp, phép đo và bằng chứng chạy
```

Nhánh nội dung chấm lại đồng nhất 100 câu hỏi/281 đáp án thực theo 10 tiêu
chí (2.810 nhận định cần trả về). 301 nhận xét của Codex trước đó giữ riêng,
không trộn thành điểm cùng giám khảo. 19 arm Gemini lỗi vẫn giữ thiếu.
Nhánh truy xuất dùng đúng 60 câu development, 540 + 6.420 traces đã lưu;
4.197 cặp câu hỏi–đoạn sau khi khử trùng văn bản cùng source version/section,
chia 550 batch. Method, thứ hạng và strategy không gửi cho giám khảo.

`prepare-answers`/`prepare-retrieval` khóa hash, cohort, rubric, ánh xạ ID và
source code. `run` có một lease, giữ request/raw response, đối chiếu literal
quote, không chấm bù khi JSON sai. Retry 429 giữ nguyên request và lưu mọi
lần lỗi; lỗi nội dung/schema không tự lấy mẫu lại. `score` tính theo tập câu
đã đủ nhãn, không đổi unjudged thành negative/0; xuất denominator/exclusions.
Khi pool đã chấm đủ mới chọn ứng viên development theo nDCG, tie theo
Precision rồi chi phí context; không tự thay cấu hình chat.

Đã chạy 88 tests tập trung (một cảnh báo SQLAlchemy cũ), gồm 16 tests mới. Probe thật bị Groq 429 TPD: giới hạn 200.000 token/ngày,
196.344 đã dùng, request 13.984 token. Hàng đợi cuối PID 14188 chờ đến ít
nhất 09:55:01 ngày 03/12 giờ Việt Nam, sau đó chờ hàng đợi style cũ kết thúc
để tránh tranh quota. Đây là thời điểm thử, không phải ETA hoàn tất. Toàn bộ
bộ chấm mới chưa có điểm hợp lệ tại mốc khởi động; không coi đã xong benchmark.

Các lệnh run05 dưới đây là hồ sơ lịch sử; không khởi chạy lại song song với key1:

```powershell
python -X utf8 -m outputs.llm_evaluation_20261203_run05.answers.runner_source run --plans outputs/llm_evaluation_20261203_run05/answers outputs/llm_evaluation_20261203_run05/retrieval --output outputs/llm_evaluation_20261203_run05/queue01 --allow-remote --wait-for-style-queue outputs/answer_confirmation_20261202_run01/judge_queue01/queue_state.json
python -X utf8 -m pipelines.knowledge.llm_evaluation score --plans outputs/llm_evaluation_20261203_run05/answers outputs/llm_evaluation_20261203_run05/retrieval --queue outputs/llm_evaluation_20261203_run05/queue01 --output reports/research_completion/NEW_RUN
```

Worker dùng source đã khóa, tự lưu report sau các batch, khi quota dừng và
khi hết lịch. Theo dõi `<queue>/queue_state.json`, `worker.stdout.log`,
`worker.stderr.log`; worker cần máy tiếp tục bật, chưa tự khởi động sau reboot.
Run01 chỉ chuẩn bị; run02 giữ probe 429, chưa có nhãn; run03 được thay trước
khi gọi API; run04 được thay trước khi gọi API; run05 là lịch đang dùng với scorer giữ riêng quần thể hai thí nghiệm.

Weather sáng 03/12: `20261203_weather_reference_update02/` đã nhận ERA5T
ngày 26/11, tổng 20 states/5 ngày, 19 gói và 1.512 cặp đầu vào. Chưa ghép
output vì dự báo hợp lệ sớm nhất cần mốc 28/11; ERA5 hiện mới đến 26/11.
Verify 28 output/153 input qua. Không gán sai số đầu vào thành forecast skill.

#### Lượt truy xuất bằng khóa `GROO_API_KEY1` — 03/12, 09:42 (đã tạm dừng)

Tên biến do người dùng đặt được giữ nguyên trong `.env`. Launcher chỉ ánh xạ
giá trị này sang `GROQ_API_KEY` trong tiến trình worker; không sửa khóa mặc định,
không ghi giá trị khóa vào log/manifest. Probe nhỏ trả HTTP 200 đúng
`openai/gpt-oss-20b`. Giới hạn nhận được là 8.000 token/phút, 1.000 request/ngày.

Worker run05 PID 14188 đã dừng khi vẫn có 0 API call, tránh chấm trùng. Worker
truy xuất riêng PID 2932 dùng plan
`outputs/llm_evaluation_20261203_key1_run01/retrieval/`, queue `queue01/`.
Batch giảm từ tối đa 8 xuống 3 đoạn, thành 1.418 job. Pool 4.197 cặp và toàn bộ
6.960 traces giống từng byte với run05; câu hỏi, rubric, model, cohort và scorer
giữ nguyên. Đây là thay đổi cách đóng gói API, không phải kết quả benchmark mới.
Ước lượng bảo thủ lớn nhất là 4.994 token kể cả schema và ngân sách đầu ra.

Đã đo bước đầu 9 nhãn hợp lệ; một lượt sai quy tắc null/score bị loại, không
chuyển thành điểm 0. Quota TPM vẫn có thể hết khi gửi nhiều batch liên tiếp;
worker lưu HTTP 429 rồi chờ và tiếp tục đúng request. Queue style cũ vẫn dùng
khóa mặc định. Chấm nội dung 281 câu trả lời chưa chạy bằng khóa mới vì một số
context vượt giới hạn mỗi lượt, cần thiết kế đóng gói riêng trước khi tiếp tục.
Không tự thay prompt hoặc cấu hình phục vụ từ các điểm từng phần.

Theo dõi `queue01/queue_state.json`, `worker.stdout.log`, `worker.stderr.log`.
Chỉ khi worker đã dừng và không có lease đang hoạt động mới tiếp nối từ repo root:

```powershell
@'
import os
from pathlib import Path
from pipelines.knowledge.answer_quality import settings_values
os.environ['GROQ_API_KEY'] = settings_values()['GROO_API_KEY1']
from outputs.llm_evaluation_20261203_key1_run01.retrieval.runner_source import run_queue
run_queue([Path('outputs/llm_evaluation_20261203_key1_run01/retrieval')],
          Path('outputs/llm_evaluation_20261203_key1_run01/queue01'), allow_remote=True)
'@ | python -X utf8 -
```

#### Hiện tại: ưu tiên chấm nội dung câu trả lời — 03/12, 10:13

Đã dừng worker truy xuất PID 2932 khi đang chờ; giữ nguyên 186 nhãn truy xuất
và các lỗi đã lưu. Worker nội dung PID 6624 dùng trực tiếp biến `GROO_API_KEY1`,
không đổi khóa của ứng dụng hoặc worker style cũ. Không chạy lại worker truy xuất
cùng khóa khi worker nội dung đang hoạt động.

`prepare-answer-batches` trong `pipelines/knowledge/llm_evaluation.py` chỉ tách
nhóm đáp án/tiêu chí, giữ nguyên toàn bộ câu trả lời và context so với run05.
Không cắt nguồn, tóm tắt bằng LLM hoặc tạo nhãn thay thế để ép vừa request.
Transport chia sẻ cả chuỗi lặp từ 12 ký tự, có kiểm tra khôi phục bằng dữ liệu gốc.
`request_token_estimate` tính cả schema, ngân sách đầu ra và phần dự phòng;
tokenizer/giới hạn thực tế của Groq vẫn có quyền từ chối request.

```text
outputs/llm_evaluation_20261203_answers_priority02/answers/  # plan, 95 job thực thi, blocked_jobs.jsonl
outputs/llm_evaluation_20261203_answers_priority02/queue01/  # worker, request/response, trạng thái, report
reports/research_completion/20261203_answer_content_priority01/ # phương pháp, phép đo và giới hạn
```

Vẫn có 281 đáp án × 10 = 2.810 mục. Lịch hiện tại thực thi được 588 mục; 2.222
mục giữ riêng vì vượt ngưỡng đóng gói bảo thủ 6.800 token, không phải 2.222 lỗi
HTTP đã quan sát và cũng không phải số câu hỏi. Không ghi những mục này là đã
chấm hay tính chúng bằng 0. Chấm hết 95 job vẫn chưa đồng nghĩa xong toàn bộ
benchmark. Một số mục có thể vừa giới hạn thực tế 8.000; context dài hơn giới hạn
cần quota phù hợp để tiếp tục cùng phương pháp đầy đủ bằng chứng.

Phép đo đầu đã có 10 nhận xét hợp lệ, trong đó 6 điểm số và 4 null chưa kiểm
chứng; điểm AI không phải độ chính xác chuyên gia. Giữ nguyên 301 nhận xét Codex
cũ riêng. Các câu đã dùng phát triển vẫn là development, không đổi thành test.
92 kiểm thử liên quan đã qua; JUnit ở
`reports/research_completion/20261203_llm_answer_batches_checks03.xml`.

Lệnh tái lập chuẩn bị vào thư mục MỚI, không ghi đè plan đã khóa:

```powershell
python -X utf8 -m pipelines.knowledge.llm_evaluation prepare-answer-batches --full-plan outputs/llm_evaluation_20261203_run05/answers --output outputs/NEW_ANSWER_BATCH_PLAN --max-request-tokens 6800
```

Chỉ khi PID 6624 đã dừng và không có lease hoạt động, tiếp nối bằng source đã khóa:

```powershell
python -X utf8 -m outputs.llm_evaluation_20261203_answers_priority02.answers.runner_source run --plans outputs/llm_evaluation_20261203_answers_priority02/answers --output outputs/llm_evaluation_20261203_answers_priority02/queue01 --allow-remote --credential-env GROO_API_KEY1
```

Scorer giữ `blocked_criterion_ratings` trong summary và không bao giờ đánh dấu
`complete=true` khi còn mục bị chặn. HTTP 429 được lưu và chờ, lỗi opinion giữ
nguyên để xem xét, không tự lấy mẫu lại cho đến khi có điểm đẹp. Không thay
prompt đang phục vụ, cấu hình retrieval, Weather/MOS hoặc active release.


Quy tắc kiểm tra cuối ở mức tiêu chí: một quote sai chỉ loại tiêu chí đó; vẫn phải
có đúng toàn bộ ID, không chấp nhận duplicate/missing/foreign ID. Lưu riêng mọi
`invalid_criteria` với nguyên nhận xét lỗi; không sửa quote hay gán điểm thay thế.
Bốn raw response từ priority01 được kiểm lại và liên kết checksum ở
`outputs/llm_evaluation_20261203_answers_priority02/adoption_manifest.json`;
không gọi lại API để lấy điểm khác. Measurement03 có 31 nhận xét nội dung hợp lệ
và 19 tiêu chí bị loại tại mốc đầu; điểm mới tiếp tục được lưu trong queue.

#### Chấm nhãn để chọn K — 03/12, 10:29

Đã tiếp tục nhánh nhãn liên quan bằng worker PID 46168 ở
`outputs/llm_evaluation_20261203_retrieval_labels02/queue01/`, dùng khóa gốc
`GROQ_API_KEY` sau khi style queue đã terminal. Khóa `GROO_API_KEY1` vẫn dành
cho nội dung PID 6624. Không chạy hai queue cùng khóa.

Pool, câu hỏi và traces giữ nguyên; đã có 205 nhãn hợp lệ
(kể cả 4 nhãn lấy từ kiểm tra từng tiêu chí của phản hồi cũ, không lấy mẫu lại).
K=6 vẫn là cấu hình khởi đầu, chưa phải kết quả chọn bằng benchmark. Phương pháp,
phạm vi so sánh K=3/6/10, gate nhãn, giới hạn và phép đo ở
`reports/research_completion/20261203_retrieval_labels02/RESULTS.md`.

Source đóng băng ở `outputs/llm_evaluation_20261203_retrieval_labels02/retrieval/runner_source.py`.
Chỉ khi worker đã dừng và không có lease, tiếp nối bằng:

```powershell
python -X utf8 -m outputs.llm_evaluation_20261203_retrieval_labels02.retrieval.runner_source run --plans outputs/llm_evaluation_20261203_retrieval_labels02/retrieval --output outputs/llm_evaluation_20261203_retrieval_labels02/queue01 --allow-remote --credential-env GROQ_API_KEY
```

### Bảy phase: checkpoint có bằng chứng — 03/12/2026

Điểm đọc hiện tại:
`reports/research_completion/20261203_goal_checkpoint01/scorecard/CURRENT_PROGRESS.md`.
CSV cùng thư mục có đủ việc đã làm, số liệu đọc từ JSON, bằng chứng, việc chưa
xong, nguyên nhân, điều kiện nghiệm thu và việc người dùng cần trực tiếp làm.
Không dùng phần trăm tiến độ giả hoặc trạng thái green để thay kết quả nghiên cứu.
Không sửa Word trong lượt này. Mục tiêu bảy phase vẫn chưa hoàn tất.

```text
pipelines/research_completion.py              # audit, historical-code verify, knowledge digest, seven-phase checkpoint
pipelines/knowledge/llm_evaluation.py          # LLM judge + typed numeric/citation/action diagnostic over frozen full answers
pipelines/knowledge/decision_research.py       # ablation traces + enrichment binding and source-anchored AI review import
pipelines/weather/operational_verification.py # exact ERA5 matching + physical/probability support diagnosis
outputs/research_completion_20261203_checkpoint/config.json # seven objective phases, metric selectors, acceptance
outputs/decision_enrichment_ai_20261203/review_plan.json    # Codex AI opinions, quote and exact source anchors
reports/research_completion/20261203_answer_mechanical01/   # 281 answers, 854 typed numerical literals
reports/research_completion/20261203_decision_enrichment01/ # 45 explanation and 9 stage source-binding checks, full packets
reports/research_completion/20261203_decision_enrichment_ai01/ # 54 AI case-aspect judgements, not expert labels
reports/research_completion/20261203_knowledge_digest03/    # 25 crop/topic groups, 39 care groups, literal values and 92 gaps
reports/research_completion/20261203_weather_diagnosis01/   # exact 15 Td>T cells and 17,100 probability abstentions
reports/research_completion/20261203_style_final01/         # style schedule terminal, 67 comparable triples
```

Các số đo đáng chú ý: mechanical matcher tìm 642/854 literal khớp số/đơn vị/làm
tròn; 212 còn phải đọc trong ngữ cảnh (có thể là số nông học hoặc paraphrase,
không tự gọi sai). Khớp số cũng không chứng minh đúng thời gian/biến. Phát hiện
8 đáp án ứng viên có mã dẫn không nằm trong panel; không có ở hai arm còn lại.
Mọi dấu hiệu nguyên nhân được ghi là vị trí quan sát hoặc giả thuyết cần đọc,
không tự đổ lỗi cho Retrieval/Context/Decision/Renderer/Prompt.

Decision: 150 historical cases/450 outputs và 50 actual-TCN cases/150 outputs
đã đối chiếu. 45 trường hợp có bản ghi giải thích khớp nguồn, 40 đổi thân trả
lời, 5 chỉ đổi panel nguồn. Chín stage giữ `SOURCE_OBSERVATION_ONLY`; không có
giai đoạn sinh học đã xác nhận. Agent đọc 24 thân câu trả lời khác nhau theo
text hash, 10 bản ghi giải thích, 5 stage outputs và toàn bộ input tuổi/câu hỏi,
rồi lưu 54 nhận xét gắn source anchors. Đây là `CURRENT_CODEX_AGENT_AI`, exposed,
không phải GPT-OSS-20B/Groq, không mạo nhận chuyên gia hoặc nhãn độc lập. Có
21 phần giải thích chưa diễn đạt nội dung chính của bản ghi được bổ sung;
không suy việc đổi text hay thêm citation là hữu ích. Điểm usefulness là ý kiến
AI trong phạm vi đoạn đã đọc, không phải hiệu quả canh tác thực địa.

Weather: reference cuối 26/11 18:00 UTC; output đầu đủ điều kiện 28/11 00:00 UTC,
nên 23.346 ô đã đến hạn vẫn chưa có reference để chấm output. 15 Td>T cell đã
ghi rõ grid/lead/QC, chênh lớn nhất 0,230865 K; không sửa prediction. 17.100 ô
probability thiếu = 950 packet/lead ở sự kiện >=10mm/6h x18grid; khớp guard
abstention trong đúng tham số hiệu chuẩn SHA256, không phải lỗi điền số0.
Không có abstention bất thường so với parameter support đã lưu. Không đổi
trọng số, active release hay retrain. Watcher ERA5 vẫn được kiểm PID đang sống.

Hàng đợi style đã kết thúc: 115 opinion hợp lệ/140 lượt, 25 lỗi/loại, 0 chưa
thử. Trên 67 complete triples, 16 meanstyle tăng, 38 bằng, 13 giảm; ngắn gọn
giảm ở 22 câu. Giữ prompt candidate NO-GO, không coi hoàn tất lịch là mọi
opinion đều có điểm. Hai worker content/retrieval vẫn riêng khóa, có 61 nhận
xét nội dung và 211 nhãn truy xuất hợp lệ ở snapshot này; quota đang làm chậm.
2.222 mục context lớn và các tiêu chí có quote không hợp lệ vẫn chưa hoàn tất.

Tái lập vào các thư mục MỚI; không ghi đè kết quả đã khóa:

```powershell
python -X utf8 -m pipelines.knowledge.llm_evaluation diagnose-answers --full-plan outputs/llm_evaluation_20261203_run05/answers --output reports/research_completion/NEW_MECHANICAL
python -X utf8 -m pipelines.knowledge.decision_research enrichment-audit --source reports/research_completion/20261202_decision_tcn_layer_b04 --historical reports/research_completion/20261202_run02/phase4_attempt02 --output reports/research_completion/NEW_ENRICHMENT
python -X utf8 -m pipelines.knowledge.decision_research review-enrichment --source reports/research_completion/20261203_decision_enrichment01 --review-plan outputs/decision_enrichment_ai_20261203/review_plan.json --output reports/research_completion/NEW_AI_REVIEW
python -X utf8 -m pipelines.research_completion knowledge-digest --source reports/research_completion/20261202_run02/phase2_attempt03 --output reports/research_completion/NEW_KNOWLEDGE_DIGEST
python -X utf8 -m pipelines.weather.operational_verification diagnose --source reports/research_completion/20261203_weather_reference_update03 --output reports/research_completion/NEW_WEATHER_DIAGNOSIS
python -X utf8 -m pipelines.research_completion checkpoint --config outputs/research_completion_20261203_checkpoint/config.json --output reports/research_completion/NEW_CHECKPOINT
python -X utf8 -m pipelines.research_completion verify --output reports/research_completion/20261202_decision_tcn_layer_b04 --archived-code
```

`--archived-code` chỉ chấp nhận mã Python lịch sử có bản snapshot đã niêm phong
khớp SHA256; dữ liệu thay đổi vẫn bị từ chối. Ghi cả current-code mismatch và
snapshot được dùng, không sửa manifest cũ để hợp thức hóa code mới. Bản export
knowledge_digest01 lỗi import được giữ `failed_run.json`; digest02 giữ văn bản
nguồn dài, digest03 chọn ví dụ ngắn nguyên văn để đọc, CSV vẫn giữ toàn bộ.
131 focused tests đã qua ở `20261203_completion_checks04.xml`; các lần test
lỗi trước đó vẫn giữ. CSV/PNG 300 DPI/source snapshots/manifests nằm theo từng
experiment, không commit raw data hoặc index. Việc còn lại được chỉ rõ trong
scorecard; chưa có căn cứ tuyên bố K=6 tốt nhất hoặc hoàn tất bảy phase.


### Quota miễn phí và gói BGE bổ sung — 03/12/2026

Theo lựa chọn người dùng, tiếp tục Groq miễn phí; không bật thanh toán. Hai
worker nội dung và qrels chạy riêng khóa, giữ retry-after của nhà cung cấp,
không coi hết quota là lỗi chất lượng. Snapshot 04:54 UTC: 67 tiêu chí nội dung
hợp lệ và 217 nhãn passage hợp lệ; đây là LLM-as-a-judge GPT-OSS-20B, không phải
nhãn chuyên gia. 2.222 tiêu chí có context lớn vẫn chưa chấm, không tính đạt.

`pipelines/knowledge/retrieval_experiment.py` bổ sung `bootstrap_frozen`,
notebook fresh-process và `prepare-kaggle`: đóng gói lại **nguyên byte dữ liệu
và mã worker đã khóa**, hỗ trợ ZIP/expanded/gzip-expanded, chặn file ngoài seal,
khôi phục đúng mức nén/flush và kiểm SHA256 trước khi chạy. Các helper kiểm
imports/CUDA và yêu cầu NumPy theo Python được tái sử dụng từ `view_retrieval`.
Không sửa corpus, index phục vụ, TCN, source gate hoặc active release.

Gói giao chạy: `outputs/retrieval_grid_bge_20261203_run03/` gồm
`retrieval_kaggle.ipynb`, `retrieval_experiment_input.zip`, `RUN_VI.md` và receipts.
Input là bundle gốc `outputs/retrieval_experiment_20261202_run01/bundle`, manifest
SHA256 `cf24d34e1a2327f0c5f840ad6183a981907e128402f7e36a18fe52a6301cdf1a`.
Cohort vẫn 60 development queries, 116 cấu hình (9 BGE), 6.960 trace kỳ vọng;
chạy lại 107 cấu hình cũ để verifier gốc kiểm đủ cohort. Không tạo lại E5.
Kaggle Private dataset + GPU T4 + Internet, import notebook rồi Run All; tải
cả ZIP kết quả lẫn ZIP môi trường. GPU **chưa được chạy** cho grid này.

```powershell
python -X utf8 -m pipelines.knowledge.retrieval_experiment prepare-kaggle --bundle outputs/retrieval_experiment_20261202_run01/bundle --output outputs/NEW_KAGGLE_PACKAGE
python -X utf8 -m pipelines.knowledge.retrieval_experiment import --bundle outputs/retrieval_experiment_20261202_run01/bundle --archive <RESULTS_ZIP> --output reports/research_completion/NEW_GRID_IMPORT
```

Evaluator bị ảnh hưởng: bootstrap/provenance của retrieval experiment, không
phải model skill. Baseline là bundle khóa ngày 02/12 và lỗi setup đã gặp.
Tiêu chí chấp nhận: 0 file hash khác, 0 input/query/config thay đổi; nhãn và
nDCG/Recall chấm riêng khi pool đủ, không chọn K từ thời gian chạy.
`reports/research_completion/20261203_kaggle_package01/validation.csv` kiểm cả
ba layout trên **19 file thật**, đều bằng hash gốc; 70 focused tests qua ở
`20261203_kaggle_checks02.xml`. Các bản package run01/02 là bản chuẩn bị trước
kiểm tích hợp, giữ để truy vết; dùng run03 đã xác minh.

Shared scorecard ở `reports/system_evaluation/20261203_kaggle_launcher02`:
100 RAG + 450 Decision executions, 0 lỗi. So với daily cùng cohort ngày03/12
(`20261203_kaggle_comparison01`):47 unchanged,28 unavailable;5 thay đổi còn lại
chỉ là latency (3 thấp hơn,2 cao hơn), không suy ra cải thiện chất lượng do
launcher. Full-engine p95 tăng240,622→247,356ms; rag-only269,429→271,020ms.
Lần local launcher01 thiếu SQL driver đã giữ `failed_run.json`; chạy lại trong
container có sẵn thành công. Môi trường GPU/latency khác phải ghi riêng.


### Lịch chấm bổ sung và khoảng điểm khi thiếu nhãn — 03/12/2026

`pipelines/knowledge/llm_evaluation.py` bổ sung hai trách nhiệm nghiên cứu:
`recover_blocked_answers` chỉ đóng gói lại các tiêu chí **chưa từng được xếp
lịch**, giữ nguyên đầy đủ câu trả lời, context, rubric, nguồn, clock và source
hash; `retrieval_bounds` đo khoảng P@K/RR có thể có từ nhãn AI còn thiếu,
không gán nhãn giả và không chọn K. Không thay phần phục vụ.

Ở `outputs/llm_evaluation_20261203_answers_recovery01/answers`,98 request bổ
sung bao phủ222 tiêu chí với tổng ước lượng tối đa7899 token. Mức6800 cũ là
headroom do bộ chạy đặt; mức7900 mới vẫn gồm schema/output dự phòng/margin,
không phải bằng chứng nhà cung cấp đã nhận. Groq công bố8KTPM cho free; các
lỗi thực vẫn được lưu và có quyền phủ định ước lượng. Tổng lịch khác nhau:
588 cũ +222 mới =810/2810; còn2000 mục thuộc200 đáp án/72 câu. **Không cộng
2222 blocked cũ với2000 blocked mới.** Nguồn/đáp án không bị rút gọn.

Worker kế tiếp PID39384 dùng frozen module trong recovery01, đợi worker
content6624 có trạng thái terminal rồi mới gọi cùng `GROO_API_KEY1`. Không
bật thanh toán. Worker retrieval46168 vẫn tách khóa. Snapshot05:32UTC:76
nhận xét nội dung hợp lệ; các ý kiến Codex cũ tách riêng. Plan/runner cũ vẫn
nguyên vẹn; dùng đúng frozen module khi resume, không chạy module mới trên
plan cũ. `--wait-for-queue` là tên rõ hơn cho alias `--wait-for-style-queue`.

```powershell
python -X utf8 -m pipelines.knowledge.llm_evaluation recover-blocked-answers --parent-plan outputs/llm_evaluation_20261203_answers_priority02/answers --output outputs/NEW_RECOVERY/answers
python -X utf8 -m outputs.llm_evaluation_20261203_answers_recovery01.answers.runner_source run --plans outputs/llm_evaluation_20261203_answers_recovery01/answers --output outputs/llm_evaluation_20261203_answers_recovery01/queue01 --allow-remote --credential-env GROO_API_KEY1 --wait-for-queue outputs/llm_evaluation_20261203_answers_priority02/queue01/queue_state.json
python -X utf8 -m pipelines.knowledge.llm_evaluation retrieval-bounds --plan outputs/llm_evaluation_20261203_retrieval_labels02/retrieval --scored <IMMUTABLE_SCORE_REPORT> --output reports/research_completion/NEW_BOUNDS
```

Không chạy trùng worker đang có lease. Hàng đợi tiếp nối hiện đã chạy,0remote
calls trong lúc chờ. Lỗi không được lấy mẫu lại để làm đẹp điểm. Artifact
`reports/research_completion/20261203_answer_headroom01` ghi CSV từng request,
200 đáp án còn lớn, PNG300DPI và bảo toàn đủ2810 identities, không có overlap.

`reports/research_completion/20261203_retrieval_bounds02` dùng snapshot220
nhãn số +9 NOT_VERIFIABLE trên pool4197,6960 trace/116 cấu hình/60 câu.
P@K lower=known_positive/K; upper=(known_positive+unjudged_returned)/K.
RR lower lấy positive đầu đã biết; RR upper lấy vị trí đầu là positive hoặc
chưa chấm. Slot không trả kết quả không được coi là passage chưa chấm. Kiểm
exhaustive mọi cách điền0..3 cho các fixture để xác nhận bounds luôn chứa
điểm cuối, không sửa nhãn thật. Đây là **khoảng nhận dạng do thiếu nhãn**, không
phải CI thống kê hay độ chính xác chuyên gia.192 selected rankings đầy nhãn
hoặc trả rỗng không đồng nghĩa192 câu được chấm đủ. Recall/nDCG vẫn yêu cầu
pool hoàn chỉnh và giữ nguyên population của từng trace run.

Khoảng P@K của contextual hybrid/candidate20 trong grid còn rất rộng, cùng
chứa0 và chồng lấn: chưa có căn cứ chọn K3/6/10. Snapshot220 nhãn có218 grade0,
2 grade1, chưa có grade>=2; không suy toàn corpus không có bằng chứng từ pool
mới chấm5%. CSV đầy đủ nguồn/phạm vi/triệu chứng được giữ, không gọi trả có
kết quả là truy xuất tốt.96 focused tests qua tại
`reports/research_completion/20261203_headroom_bounds_checks04.xml`.

Checkpoint bảy phase mới: `reports/research_completion/20261203_goal_checkpoint02/`
(gồm CURRENT_PROGRESS.md, CSV30 giá trị thực,38 evidencepaths,PNG300DPI và SHA).
Thêm222 vào lịch chưa phải chấm xong; còn quota,2000context lớn,9BGE GPU,
ERA5 output references và các lỗi/nhận xét chưa xác minh. Giữ goal active,
NO-GO prompt, trọng số TCN, source gate, release và Word.


### Phân tích context không liên quan — 03/12/2026

`pipelines/knowledge/llm_evaluation.py` thêm `verified_retrieval_snapshot`
(xác minh cùng nhãn/corpus/cohort), `passage_structure_flags` (dấu hiệu bố cục,
không gán relevance), `retrieval_failure_analysis` (liên kết câu hỏi,full passage,
nguồn/section/locator,rank,cấu hình và ý kiến AI gốc). Đây là phân tích nghiên
cứu,không phải bộ tự loại dữ liệu hoặc cấu hình mới của hệ thống đang chạy.

Kết quả `reports/research_completion/20261203_retrieval_failure01/`: snapshot234
ý kiến hợp lệ,225 điểm số (223 grade0,2grade1),9unknown. Có24 đơn vị đã chấm
mang dấu hiệu bố cục;17citation-list(15grade0,2unknown),6Referencesheading,
8administrativeheading,có giao nhau.1.522/6.960 trace chứa dấu hiệu. Đây là
queue prefix,không phải mẫu đại diện hay tỷ lệ lỗi corpus. Grade0 đối với một
đoạn không chứng minh cả tài liệu sai hoặc thiếu mọi kiến thức của cây.

Baseline là chính các trace/nguồn/câu hỏi đã khóa và nhãn Groq snapshot
`report_20261203T053315733389Z`. Chỉ đếm association có nguồn,không tối ưu K,
độ chính xác hoặc tự xóa trường hợp chưa chấm. Mọi sửa lọc/chunking sau này
cần đo chất lượng và positive bị mất trên cohort đóng băng; không dùng giảm
contextsize làm bằng chứng chất lượng. Mixed science+References vẫn có thể
hữu ích. Ví dụ đầy đủ nằm `worked_examples.jsonl`,các case ở
`source_bound_review_cases.jsonl`,PNG300DPI và manifests cùng thư mục.

```powershell
python -X utf8 -m pipelines.knowledge.llm_evaluation retrieval-failure-analysis --plan outputs/llm_evaluation_20261203_retrieval_labels02/retrieval --scored outputs/llm_evaluation_20261203_retrieval_labels02/queue01/reports/report_20261203T053315733389Z --output reports/research_completion/NEW_RETRIEVAL_FAILURE
```

28 evaluator tests qua ở `20261203_retrieval_failure_checks01.xml`, gồm giữ
nguyên passage hỗn hợp được chấm tích cực và chặn snapshot bị sửa. Refactor
reader không đổi giá trị:2CSV+summary của bounds bằng SHA256 cũ,ghi ở
`bounds_regression.json`. Prototype lossless transport object/table chỉ giảm
khoảng0–9% ở các mẫu ngữ cảnh,không được đưa vào lịch hay đổi protocol judge;
không coi đây là lời giải đã hoàn tất2.000 mục lớn. Giữ queue/model/Word/TCN.


### Giám khảo ngữ cảnh dài trên Kaggle — 03/12/2026

Luồng phục vụ vẫn Weather + RAG + Farm Context → Decision. Nhánh đánh giá
ngoại tuyến có thêm **GPT-OSS-20B GGUF/llama.cpp**, nguồn nhãn tách khỏi Groq.
Không sửa Word, trọng số TCN, source gates, corpus hoặc active release.

Nguồn mới trong cây repository:
- `pipelines/knowledge/local_judge.py`: đóng gói riêng phần chưa lên lịch,
  kiểm byte/provenance, dựng llama.cpp CUDA từ commit khóa, tải GGUF có SHA,
  chạy API loopback, giữ request/raw/invalid outcomes, nhập ZIP và xuất metrics.
- `tests/test_local_judge.py`: fixtures phần mềm cho dữ liệu không hình chữ
  nhật, ZIP/expanded, context quá lớn, quote lỗi, gián đoạn, request bị sửa,
  nguồn nhãn riêng và chặn CPU fallback; không tạo điểm nghiên cứu từ fixture.

Gói giao: `outputs/local_judge_20261203_run02/` gồm `local_judge_input.zip`,
`local_judge_kaggle.ipynb`, `RUN_VI.md`, receipts/manifests. Chỉ **72 câu cũ,
200 đáp án cũ,2.000 tiêu chí** chưa được lên lịch Groq; không tạo thêm câu.
Đã kiểm với input gốc:0context/answer differences.2.000 mục rời810 mục có lịch
Groq,tổng đủ2.810 identities. Không có mục còn thiếu đường chạy về mặt đóng
 gói; **chưa có điểm GPU**, không gọi là đã chấm đủ2.810.

Model `ggml-org/gpt-oss-20b-GGUF` revision
`41e8a94d15d62070b36cf4553a0250717ecf46b8`, MXFP4,12.109.566.624bytes,SHA256
`27cd6c432c7672cb812a92f611cf3ba7bbc35928262bb1e1253ff4ee6ae35901`;
llama.cpp commit `074f1f3f730c1d17f34645d62c1859c74bedbdd8` (v1.1.0).
Đây là file chuyển đổi có nguồn gốc GPT-OSS-20B, không khẳng định số học giống
backend Groq. Pin model/source,temperature0,seed20261203,reasoning low; CUDA có
thể không hoàn toàn xác định, không lấy mẫu lại để chọn điểm cao.

Bật Kaggle **T4×2 + Internet**, dataset Private, chạy riêng sau BGE. Notebook
tự tải12,1GB model và build CUDA,không dùng Groq key hoặc endpoint trả phí.
Tệp model chỉ nằm `/kaggle/working/local_judge_work/`, không tải vào repo.
Worker kiểm bộ nhớ,CUDA devices,fullGPUoffload,model/binary/commit SHA và JSON
smoke. Đếm token bằng chính tokenizer server trước từng request, không rút
ngữ cảnh; output không hoàn chỉnh hoặc quote giả không được tính. API chỉ
loopback127.0.0.1:8099. Nếu lỗi tạo ZIP chẩn đoán,không âm thầm chạy bulk CPU.
Đường ra `/kaggle/working/local_judge_results.zip`. **GPU chưa được xác minh**
trên Kaggle và chưa có thời gian chạy thực đo; smoke phần mềm không kiểm định
độ đúng giám khảo. Máy local không có credential Kaggle CLI,nên người dùng cần
import notebook/chạy. Không cần gửi API key cho agent.

```powershell
python -X utf8 -m pipelines.knowledge.local_judge prepare --parent-plan outputs/llm_evaluation_20261203_answers_recovery01/answers --output outputs/NEW_LOCAL_JUDGE
python -X utf8 -m pipelines.knowledge.local_judge import --bundle outputs/local_judge_20261203_run02/bundle --archive <LOCAL_JUDGE_RESULTS_ZIP> --output reports/research_completion/NEW_LOCAL_JUDGE_RESULTS
```

Nhãn `LLM_AS_A_JUDGE_GPT_OSS_20B_GGUF_LLAMA_CPP` có ordinal metrics/pairs riêng;
không gộp mean với Groq hoặc dùng backend khác điền ô còn thiếu. Import kiểm
model/input/request/schema/literal quote và nguồn nhãn; receipt không phải
attestation độc lập GPU hay độ chính xác chuyên gia. NULL giữ nguyên.

Evaluator ảnh hưởng: adapter/đóng gói/nhập kết quả nghiên cứu. Frozen baseline
là bộ100 câu/281 đáp án và phần blocked2.000,không đổi weatherclock/reference/
knowledge. Tiêu chí đo:0identityoverlap,0answer/contextdifference,hash bằng
nhau giữa2layout; chất lượng câu trả lời chỉ đo khi có GPU outputs hợp lệ.
`reports/research_completion/20261203_local_judge_package01/` có72row CSV,
layoutcheck,source/proof/config/seed,PNG300DPI và SHA.43 tests qua ở
`20261203_local_judge_checks02.xml`; các fixture không phải kết quả mô hình.
Gói run01 là bản chuẩn bị trước khi thêm outermanifest; dùng bản run02.


Kiểm shared scorecard sau adapter: `reports/system_evaluation/20261203_local_judge_adapter01`
đã chạy100 RAG +450 Decision,0 lỗi. So trước ở
`reports/system_evaluation/20261203_local_judge_compare01`:47 chỉ số không đổi,
28 chưa có nhãn/không đo được,5 chỉ số latency thấp hơn. Không có thay đổi
non-latency; biến động thời gian không được gán là chất lượng tốt hơn hoặc do
adapter GPU (chưa chạyGPU). Checkpoint7phase hiện tại:
`reports/research_completion/20261203_goal_checkpoint03/CURRENT_PROGRESS.md`.


### Audit liên kết bằng chứng của giám khảo — 03/12/2026

`pipelines/knowledge/llm_evaluation.py` có thêm `opinion_anchor_audit` và
`judge_validity_audit`: đọc rawopinions từ frozenqueue,phân biệt quote không
thuộc đúng đáp án,quote chỉ thuộc chính đáp án thay vì nguồn,và quote không
thuộc nhóm contextphù hợp tiêu chí. Đây là audit phụ,không thay validator,
score hoặc nguồn nhãn đã khóa. Domain-path rules ở ANCHOR_PATHS là giả định
kiểm được công khai,không là goldnông học hoặc automaticFAIL.

`reports/research_completion/20261203_judge_validity02/`:141 rawcriterion
opinions,77validtheo validator cũ,64 invalid(40contextliteral/22answerliteral/
2missingquote).42có contextquote chỉ thấy ở chính đáp án,có giao với64lỗi.
1validPASS dùng sourcequote để kết luận decision_consistency;được cờ để xem
outputcontract,không đổi score4.0labelmới/0sửapoint/0providercalls. Ví dụ
CONF-11-rau_muong baseđổi20cm của thân sang rễ:quote/nguồn gốc giữ trong
worked_observations.json. Đây là triệu chứng LLMrewriter,không chứng minh
prompt là nguyên nhân và không suy candidate tốt/xấu từ một ca.

```powershell
python -X utf8 -m pipelines.knowledge.llm_evaluation judge-validity-audit --plan outputs/llm_evaluation_20261203_answers_priority02/answers --queue outputs/llm_evaluation_20261203_answers_priority02/queue01 --output reports/research_completion/NEW_JUDGE_AUDIT
```

Affected evaluator:offlinejudge validity,baseline frozenrawreplies và tiêu chí
đã có. Metricdirection chỉ là fewerunboundverifications sau kiểm ngữ nghĩa;
không dùng tỷ lệ schema/quote hợp lệ làm accuracy.47 tests qua trong
20261203_judge_validity_checks01.xml,gồm kiểm giữ scorevàflagcircularsupport,
phân biệt source_claims/forecast/contract và không đổ lỗi giám khảo lên5khâu
hệ thống. CóCSV,PNG300DPI,source snapshots/checksum. Gói localjudge run02 vẫn
nguyên seal và tách backend; phần GPU chưa chạy,không tuyên bố chấm xong.


Trạng thái chờ ngoài ngày03/12: `reports/research_completion/20261203_external_wait_checkpoint.json`
ghi processOS thực,queue/reference và SHA; bảng7phase/việc người dùng cần chạy
ở `reports/research_completion/20261202_run02/CURRENT_PROGRESS.md`. Chưa nhận
ZIP BGE/localjudge,không có GPUlocal/credentialKaggleCLI; các worker nền giữ
nguyên. Đã nối lại đúng cohort Weather banđầu:17gói không đổi trong19gói,
19044→23274do maturityclock;+72new2=23346;15300+1800=17100probabilitymissing;
đủ15Td>T thuộcgói cũ. Đây là đối chiếu phạmvi,không làforecastskill hoặc
trainingmới. Khi cóZIP/reference/quotaresults mới thì nhập/đo tiếp,không chạy
lặp báo cáo để gọi nghiêncứu hoàn thành.


Theo yêu cầu theo dõi sau mỗi bước, `reports/research_completion/20261202_run02/CURRENT_PROGRESS.md`
có khối CURRENT STEP STATUS ở đầu: đã làm/kết quả/còn vướng/việc tiếp theo,
bảng 7 phần, PID được kiểm từ OS và thời gian thử lại theo giờ Việt Nam.
Khối này được thay thế khi cập nhật, không liên tục chèn bảng lặp; nhật ký cũ
giữ ở phần thu gọn. Mốc retry không phải ETA hoàn tất. Chuẩn bị notebook,
thực thi GPU và ý kiến hợp lệ được phân biệt rõ. Không tự đổi trạng thái
khoa học hoặc tạo score khi chỉ cập nhật thông tin theo dõi.

# Ma trận độ phủ cây trồng, giai đoạn và chỉ tiêu

## Cách đọc

`0` là chưa có bản ghi cấu trúc đã được duyệt và công bố. Dấu `?` là chưa thể xác định giai đoạn từ tuổi cây bằng ánh xạ đã duyệt. Số fact RAG V2 đã công bố không được xem là một ngưỡng môi trường hoặc một giai đoạn canh tác. Số liệu là ảnh chụp PostgreSQL phát triển sau migration và nhập ứng viên ngày 15/11/2026; cần đối chiếu lại sau mỗi lần review/công bố.

| Cây (`crop_id`) | Tên khoa học | Fact V2 công bố | Stage công bố | Stage chờ review | Requirement công bố | Practice công bố | Kết luận theo giai đoạn |
|---|---|---:|---:|---:|---:|---:|---|
| `cai_xanh` | *Brassica juncea* | 4 | 0 | 0 | 0 | 0 | MISSING |
| `ngo` | *Coriandrum sativum* | 0 | 0 | 1 (cửa sổ thu hoạch 35–65 DAS) | 0 | 0 | REVIEW_REQUIRED, chưa dùng runtime |
| `cai_cuc` | *Glebionis coronaria* | 0 | 0 | 1 (cửa sổ thu hoạch 30–40 DAS) | 0 | 0 | REVIEW_REQUIRED, chưa dùng runtime |
| `rau_muong` | *Ipomoea aquatica* | 4 | 0 | 0 | 0 | 0 | MISSING |
| `xa_lach` | *Lactuca sativa* | 6 | 0 | 0 | 0 | 0 | MISSING |

## Ma trận cây × giai đoạn × loại dữ liệu

Các hàng “chưa có stage” là khoảng trống dữ liệu, không phải một giai đoạn sinh học được định nghĩa. Hai hàng `HARVEST_READY` chỉ là ứng viên nguồn Hưng Yên; không suy áp dụng cho mọi giống hoặc vùng Gia Lai. `CONFLICTED` chỉ dùng khi có ít nhất hai nguồn/bản ghi bất đồng đã được phát hiện và ghi nhận; hiện chưa có phép đối chiếu như vậy, nên không tự gán trạng thái này.

| Cây | Giai đoạn/tuổi | Ánh xạ tuổi | Nhiệt độ | RH | Mưa/nước | Bức xạ | Gió | Chăm sóc | Thu hoạch |
|---|---|---|---|---|---|---|---|---|---|
| Cải xanh | Chưa có stage nguồn | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING |
| Xà lách | Chưa có stage nguồn | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING |
| Rau muống cạn | Chưa có stage nguồn | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING |
| Ngò rí | Chưa xác định cho 15 DAS | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING |
| Ngò rí | `HARVEST_READY`, 35–65 DAS ứng viên | REVIEW_REQUIRED | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | REVIEW_REQUIRED |
| Cải cúc | Chưa xác định cho 15 DAS | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING |
| Cải cúc | `HARVEST_READY`, 30–40 DAS ứng viên | REVIEW_REQUIRED | MISSING | MISSING | MISSING | MISSING | MISSING | MISSING | REVIEW_REQUIRED |

## Độ phủ theo đại lượng

Cho **mỗi cây và mỗi giai đoạn**, cần thẩm định riêng nhiệt độ không khí, độ ẩm tương đối, lượng mưa/khoảng tích lũy, bức xạ, gió, điều kiện tưới và điều kiện thu hoạch. Hiện chưa có giai đoạn hoặc yêu cầu môi trường có cấu trúc nào được công bố, nên độ phủ ra quyết định theo giai đoạn cho từng đại lượng trên đều là `0/5 cây`; không được hiểu là giá trị bằng không. Các fact RAG V2 có thể giải thích chủ đề hẹp sau khi kiểm tra phạm vi, nhưng không tự tạo ra ngưỡng hay lịch tưới.

| Đại lượng / tác vụ | Cần biết trước khi so sánh | Trạng thái |
|---|---|---|
| Nhiệt độ | giai đoạn, đơn vị, thống kê giờ/ngày, thời gian phơi nhiễm | Chưa có yêu cầu công bố |
| Độ ẩm không khí | giai đoạn, độ cao đo, thời gian và thống kê | Chưa có yêu cầu công bố |
| Mưa | cửa sổ tích lũy trọn vẹn, ngữ nghĩa dự báo/quan trắc | Có dự báo; chưa có ngưỡng công bố |
| Bức xạ | đại lượng, đơn vị và khoảng tích lũy | Chưa có yêu cầu công bố |
| Gió | đại lượng, độ cao đo, tốc độ/gió giật, khoảng thời gian | Chưa có yêu cầu công bố |
| Tưới | nhu cầu theo cây/giai đoạn và trạng thái nước có căn cứ | Chưa đủ để ra lệnh hoặc định lượng |
| Thu hoạch | tiêu chí cây/giai đoạn và khoảng thời tiết phù hợp | Chưa đủ để kết luận |

Ưu tiên thu thập là xác nhận tên loài, hệ canh tác, giai đoạn, sau đó mới đến giá trị yêu cầu và thực hành. Đặc biệt cần tránh nhầm `ngo` (ngò rí, *Coriandrum sativum*) với ngô (*Zea mays*) và `cai_cuc` (*Glebionis coronaria*) với cây cảnh cùng tên thông dụng.

## Ứng viên đang chuẩn bị, chưa tính vào độ phủ đã duyệt

Ngày 15/11 đã đọc sâu 14 nguồn/17 phiên bản/49 evidence hiện có; [phiếu nguồn → ứng viên](SOURCE_TO_FACT_REVIEW_2026-11-15.md) ghi rõ từng nhóm nguồn và giới hạn. [Manifest trích đoạn bổ sung](../../configs/rag_sources/agro_rag_v2_gap_review_20261115.yaml) mới được soạn, **chưa chạy importer** nên không tăng số evidence/fact PostgreSQL ở bảng trên.

| Cây | Dấu hiệu/mốc ứng viên cần review | Ngữ nghĩa tuổi | Metric/thực hành ứng viên | Điều vẫn `MISSING` |
|---|---|---|---|---|
| Cải xanh | 2–3 và 4–5 lá thật để tỉa theo quy trình Hà Nội | Không có DAS | Tỉa theo quan sát lá | Ánh xạ ngày tuổi đến lá, yêu cầu môi trường theo stage, lịch tưới địa phương |
| Xà lách | 2–3 lá thật để cấy đã có fact văn bản; thu 30–40 ngày sau trồng từ quy trình Đà Nẵng | DAT của thu hoạch; mốc lá không có tuổi | Thu hoạch có điều kiện | DAS của cây 20 ngày, ngưỡng theo stage, thực hành đã công bố |
| Rau muống cạn | 4–5 lá để tỉa đã có fact văn bản; tái sinh thu sau 12–15 ngày từ lần cắt đầu theo nguồn Hà Tĩnh | DAC chỉ cho tái sinh | Chăm sóc sau cắt cần review | Ánh xạ tuổi cây gieo hạt sang lá, yêu cầu stage, kiểm định nguồn tái sinh |
| Ngò rí | 7–10 DAS đi cùng 1–2 lá thật theo nguồn TP.HCM; Hưng Yên ghi bắt đầu mọc 7–10 DAS | DAS, không kéo dài tới 15 DAS | Bối cảnh mưa và che; không lấy lịch bón làm lệnh | **Hình thái và stage tại 15 DAS**, ngưỡng tương thích forecast, care đã duyệt |
| Cải cúc | Tỉa khi 2–3 rồi 4–5 lá thật; nguồn Hưng Yên ghi khoảng hai tuần nếu quá dày | Khoảng thời gian có điều kiện, không khẳng định lá tại 15 DAS | Nhiệt 15–20 °C là bối cảnh chung, chưa rõ thống kê phơi nhiễm | Stage 15 DAS và phép đối chiếu nhiệt định lượng với forecast |

`CANDIDATE` trong bảng này là ý tưởng trích xuất từ bản gốc; chỉ sau exact-source verification mới có `REVIEW_REQUIRED` trong PostgreSQL. Không có hàng mới nào được nâng thành `APPROVED` hoặc `PUBLISHED`, và không gán `CONFLICTED` khi chưa đối chiếu hai nguồn có cùng phạm vi.

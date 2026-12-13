# Hồ sơ ứng viên tri thức nông học cho năm cây

**Ngày lập:** 15/11/2026. **Mục đích:** đưa các trích xuất có nguồn vào quy trình duyệt hiện có. Đây là hồ sơ biên tập, **không phải bản phát hành**. Hai cửa sổ thu hoạch của ngò và cải cúc đã có bản ghi chờ duyệt trong PostgreSQL; các ứng viên trích xuất mới trong hồ sơ này chưa được nhập, duyệt hoặc công bố. Số bản ghi của cơ sở dữ liệu phải đọc ở [ma trận độ phủ](CROP_STAGE_COVERAGE_MATRIX.md), không cộng các dòng của hồ sơ này vào số `PUBLISHED`.

## Số lượng và trạng thái

| Cây | Nguồn / phiên bản / evidence trong DB | Fact `PUBLISHED` / `REVIEW_REQUIRED` / `REJECTED` trong DB | Stage DB chờ duyệt / đã công bố | Ứng viên stage / môi trường / chăm sóc ghi trong hồ sơ này | Thiếu chủ yếu |
|---|---:|---:|---:|---:|---|
| `cai_xanh` | 3 / 5 / 19 | 4 / 7 / 2 | 0 / 0 | 1 / 0 / 1 | Cửa sổ tuổi và yêu cầu thời tiết theo giai đoạn |
| `xa_lach` | 5 / 5 / 14 | 6 / 5 / 1 | 0 / 0 | 2 / 0 / 0 | Chuyển mốc cây giống sang stage tuổi; metric tương thích forecast |
| `rau_muong` | 3 / 4 / 13 | 4 / 6 / 0 | 0 / 0 | 2 / 0 / 1 | Stage lứa đầu và yêu cầu theo môi trường ruộng cạn |
| `ngo` | 2 / 2 / 2 | 0 / 1 / 0 | 1 / 0 | 2 / 0 / 1 | Stage ở 15 DAS, chăm sóc ngò lấy lá tại Hoài Nhơn |
| `cai_cuc` | 1 / 1 / 1 | 0 / 1 / 0 | 1 / 0 | 2 / 1 / 1 | Thống kê nhiệt, stage theo tuổi ngoài thu hoạch |

Số “ứng viên” đếm dòng có mục đích chuẩn hóa trong **tài liệu này**, kể cả hai cửa sổ thu hoạch đã có bản ghi DB chờ duyệt; không phải số bản ghi mới trong DB. NGO-P2 là ví dụ **loại trừ** vì nguồn về ngò lấy hạt, không nằm trong cột chăm sóc. Tổng DB: 14 nguồn, 17 phiên bản, 49 evidence, 37 fact; 0 structured requirement, 0 care practice và 0 stage mapping `PUBLISHED`. Các ứng viên nguồn mới cũng chưa được nhập, nên không cộng vào số nguồn/phiên bản/evidence của DB.

## Quy tắc đọc hồ sơ

- `CANDIDATE`: đã tìm thấy câu hoặc bảng ở nguồn; cần đối chiếu bản gốc và lược đồ trước khi nhập.
- `REVIEW_REQUIRED`: đã có bản ghi chờ duyệt trong PostgreSQL hoặc cần chuyên gia đánh giá phạm vi nông học. Các dòng ứng viên mới ở đây vẫn chỉ là bản nháp tài liệu.
- `MISSING`: chưa tìm được chứng cứ trực tiếp cho trường cần dùng.
- Tuổi cây luôn gắn với mốc `DAS` (ngày sau gieo), `DAT` (ngày sau trồng/cấy) hoặc `DAC` (ngày sau cắt). Số lá, chiều cao và ngày tuổi không được suy đổi qua lại.
- Nhiệt độ “thích hợp” trong quy trình canh tác chưa đủ để so sánh với nhiệt độ giờ, cực đại hay trung bình của forecast nếu nguồn không định nghĩa thống kê và thời gian phơi nhiễm.
- Không chuyển lịch bón phân, tưới hoặc thuốc trong tài liệu thành lệnh tự động. Người duyệt phải kiểm tra bối cảnh ruộng, giống, hệ canh tác và quy định hiện hành.
- Các locator trong PDF Đà Nẵng lấy từ lượt rà soát trước; lần mở trực tiếp ở lượt này trả HTTP 403. Chúng là chỉ mục để người duyệt tìm lại, chưa phải bằng chứng đối chiếu nguyên bản của manifest.

## 1. `ngo` — ngò rí, *Coriandrum sativum*

| Mã ứng viên | Loại và nội dung được nguồn hỗ trợ | Locator | Phạm vi | Cần duyệt |
|---|---|---|---|---|
| NGO-S1 | Dấu mốc cây non: 7–10 DAS, khoảng 1–2 lá thật; chỉ là cặp tuổi–hình thái trong một lịch chăm sóc, chưa là toàn bộ ranh giới `SEEDLING` | [Chi cục TP.HCM](https://chicucttbvtvhcm.gov.vn/chuyen-de-ky-thuat/ky-thuat-trong-ngo-ri-trong-mua-mua-va-bien-phap-phong-tri-benh-thoi-nhun-339.html), mục “Bón phân thúc”, lần 1 | Ngò mùa mưa tại TP.HCM | Kiểm tra giống, phương thức gieo, tính đại diện; **không suy 15 DAS vẫn 1–2 lá** |
| NGO-P1 | `SHADING`/phòng dập lá: nguồn nói mùa mưa có thể giảm số lần tưới và làm giàn che | Cùng bài, cuối mục bón phân thúc | Định tính, mùa mưa | Chỉ xem như phương án có điều kiện sau quan sát tại ruộng; không tự quyết số lần tưới |
| NGO-P2 | Nguồn CTU có lịch tưới theo mốc cao khoảng 6 cm, nhưng nói về canh tác ngò lấy hạt tại ĐBSCL | [Đại học Cần Thơ](https://coa.ctu.edu.vn/khuyen-nong-khct/539-canh-tac-ngo-ri-phan-1-ky-thuat-trong.html), mục “Tưới nước” | Lấy hạt, vùng khác | **Không dùng** cho khuyến nghị ngò lấy lá 15 DAS tại Hoài Nhơn |
| NGO-S2 | Cửa sổ thu hoạch 35–65 DAS đã có fact/stage chờ duyệt; không xác định giai đoạn ngày 15 | [Quy trình Hưng Yên](https://sonnmt.hungyen.gov.vn/ckfinder/userfiles/files/vanban/document.pdf), PDF tr. 418, mục “Thời vụ” | Rau mùi tại Hưng Yên | Bản ghi hiện có giữ `REVIEW_REQUIRED`; kiểm tra mục đích ăn lá, giống và vùng |

**Candidate chuẩn hóa:** `crop_id=ngo`, `cultivation_profile=leafy_open_field` chỉ khi reviewer xác nhận; `stage_code=SEEDLING` cho NGO-S1 là đề xuất biên tập, `age_min=7`, `age_max=10`, `age_basis=DAS`, `morphological_indicators=1–2 lá thật`, `uncertainty=ranh giới giai đoạn chưa rõ`. Không có `stage mapping` 15 DAS được duyệt. `temperature`, `RH`, mưa định lượng, gió, bức xạ và ETc riêng giai đoạn vẫn `MISSING`.

## 2. `cai_cuc` — cải cúc, *Glebionis coronaria*

| Mã ứng viên | Loại và nội dung được nguồn hỗ trợ | Locator | Phạm vi | Cần duyệt |
|---|---|---|---|---|
| CUC-E1 | `CROP_GENERAL` nhiệt độ thích hợp 15–20 °C; nguồn còn nêu dưới 12 °C phát triển chậm và trên 28 °C khó sống | [Quy trình Hưng Yên](https://sonnmt.hungyen.gov.vn/ckfinder/userfiles/files/vanban/document.pdf), PDF tr. 241, “Yêu cầu sinh thái” | Quy trình địa phương | Xác định thống kê nhiệt, thời gian phơi nhiễm, giống; **chưa tương thích trực tiếp với forecast** |
| CUC-S1 | Có mốc 2–3 lá thật trong lịch bón thúc; đây là chỉ dấu hình thái, không phải tuổi tính ngày | Cùng PDF, tr. 242, “Bón phân thúc lần 1” | Gieo hạt trực tiếp | Không suy ra khoảng DAS, không đưa lịch bón thành khuyến nghị tự động |
| CUC-P1 | Tỉa cây khi mọc quá dày, nguồn nêu khoảng hai tuần sau gieo | Cùng PDF, tr. 242, “Tỉa cây” | Phụ thuộc mật độ thực tế | Đối chiếu nguyên bản, điều kiện kích hoạt và mật độ thực tế |
| CUC-S2 | Cửa sổ thu hoạch 30–40 DAS đã có fact/stage chờ duyệt | Cùng PDF, mục “Thu hoạch” | Quy trình Hưng Yên | Bản ghi hiện có giữ `REVIEW_REQUIRED`, không gán cho mọi giống/vụ |

**Candidate chuẩn hóa:** CUC-E1 là `CROP_GENERAL`, đơn vị `°C`, khoảng 15–20, nhưng `statistic`, `temporal_basis` và `exposure` chưa rõ. Vì vậy hồ sơ này **không tạo structured requirement hoàn chỉnh** và không so sánh nhiệt forecast. CUC-S1 chưa có `age_min/max`; CUC-S2 dùng `DAS` nhưng chưa publish. Các yêu cầu riêng giai đoạn khác là `MISSING`.

## 3. `cai_xanh` — cải xanh, *Brassica juncea*

| Mã ứng viên | Loại và nội dung được nguồn hỗ trợ | Locator | Phạm vi | Cần duyệt |
|---|---|---|---|---|
| XANH-S1 | Các mốc 2–3 và 4–5 lá thật được dùng để tỉa cây; không phải hai ranh giới ngày tuổi | [Khuyến nông Hà Nội](https://khuyennonghanoi.gov.vn/vi/bai-viet/quy-trinh-ky-thuat-san-xuat-cai-xanh-huu-co-ban-hanh-kem-theo-quyet-dinh-so-2660-qd-snn-ngay-29-12-2017--), mục chăm sóc/tỉa cây | Sản xuất hữu cơ tại Hà Nội | Kiểm bản gốc từng mốc, giống và phạm vi áp dụng ở Gia Lai |
| XANH-P1 | `WEED_CONTROL`/tỉa thưa có thể chuẩn hóa thành thao tác điều kiện khi quan sát lá và mật độ | Cùng nguồn | Hữu cơ, mật độ cụ thể cần xác nhận | Không ra lệnh theo riêng ngày tuổi |

**Candidate chuẩn hóa:** `age_basis` chưa xác định cho XANH-S1; `morphological_indicators=2–3 hoặc 4–5 lá thật` là hai mốc riêng. `stage_code=SEEDLING` chỉ là nhãn đề xuất, chưa có cửa sổ tuổi. Không có yêu cầu thời tiết riêng stage đủ để đối chiếu forecast.

## 4. `xa_lach` — xà lách, *Lactuca sativa*

| Mã ứng viên | Loại và nội dung được nguồn hỗ trợ | Locator | Phạm vi | Cần duyệt |
|---|---|---|---|---|
| LACH-S1 | Cây giống 2–3 lá thật được nêu trong bước đem trồng; không tự quy thành ngày sau gieo | [Quy trình Đà Nẵng 2025](https://cttdt.danangportal.gov.vn/documents/37638/164901/94.2025.QD.UBND.signed%20-1-.signed.signed.pdf), QTSX05, mục chuẩn bị cây giống/trồng | Trồng ngoài trời theo quy trình Đà Nẵng | Kiểm chỉ tiêu cây giống, giống và điều kiện chuyển sang Gia Lai |
| LACH-S2 | Cửa sổ thu hoạch 30–40 **DAT**, không phải DAS | Cùng PDF, QTSX05, mục thu hoạch | Quy trình địa phương | Kiểm tra nguồn gốc cây giống và định nghĩa ngày trồng |

**Candidate chuẩn hóa:** LACH-S1 có `morphological_indicators=2–3 lá thật`, chưa có khoảng ngày. LACH-S2 có `age_min=30`, `age_max=40`, `age_basis=DAT`, `stage_code=HARVEST_READY` là đề xuất để duyệt, không publish. Không nhập nhiệt độ chung thành ngưỡng theo giai đoạn nếu thiếu định nghĩa thống kê và cửa sổ.

## 5. `rau_muong` — rau muống, *Ipomoea aquatica*

| Mã ứng viên | Loại và nội dung được nguồn hỗ trợ | Locator | Phạm vi | Cần duyệt |
|---|---|---|---|---|
| MUONG-S1 | Mốc 4–5 lá thật dùng để tỉa trong quy trình | [Quy trình Đà Nẵng 2025](https://cttdt.danangportal.gov.vn/documents/37638/164901/94.2025.QD.UBND.signed%20-1-.signed.signed.pdf), QTSX08, mục chăm sóc | Cần xác nhận rau muống cạn/ruộng | Không suy ra ngày sau gieo |
| MUONG-S2 | Thu hoạch tái sinh 12–15 **DAC** sau lần cắt đầu | [Khuyến nông Hà Tĩnh](https://nongthonmoi.hatinh.gov.vn/Quy-trinh-ky-thuat/Ky-thuat-tai-sinh-cac-loai-rau-69046.html), mục “Rau muống (cạn)” | Rau muống cạn, tái sinh, mùa ảnh hưởng tốc độ | `REGROWTH` là nhãn ứng viên; không áp dụng cho thủy canh hoặc lứa đầu |
| MUONG-P1 | Theo dõi gốc/chồi sau cắt và vệ sinh cỏ là thao tác được mô tả trong nguồn | Cùng bài, mục “Rau muống (cạn)” | Sau cắt, ruộng cạn | Đối chiếu điều kiện gốc, bệnh, khả năng tái sinh; không chuyển liều bón thành khuyến nghị |

**Candidate chuẩn hóa:** MUONG-S2 `age_min=12`, `age_max=15`, `age_basis=DAC`, `stage_code=REGROWTH` chỉ khi reviewer đồng ý rằng mốc thu hoạch tái sinh đủ làm chỉ báo giai đoạn. Đây không phải ranh giới khởi đầu `REGROWTH`. Yêu cầu môi trường riêng giai đoạn vẫn `MISSING`.

## Đối chiếu môi trường với Weather

| Đại lượng | Bằng chứng hiện đủ để tạo ngưỡng runtime? | Nguyên nhân |
|---|---|---|
| Nhiệt độ không khí | Chưa | Có mô tả chung ở một số nguồn nhưng thiếu thống kê đo và thời gian phơi nhiễm tương thích với forecast MOS/Open-Meteo |
| RH, bức xạ, gió | Chưa | Thiếu ngưỡng theo cây/giai đoạn có cùng đơn vị, vị trí đo và cửa sổ thời gian |
| Mưa, ngập úng | Chưa | Có hướng dẫn định tính quan sát và che/thoát nước; dự báo mưa không đo nước tại ruộng |
| Kc/ETc | Chưa | Chưa xác nhận hệ canh tác, giai đoạn FAO-Kc và phép ánh xạ sang hình thái cây trong dự án |
| Độ ẩm đất, lượng tưới | Ngoài phạm vi suy luận tự động của ca này | Giữ nguyên chỉ dẫn của người dùng: bỏ qua đất; không suy ẩm vùng rễ hoặc lượng nước cần tưới từ forecast |

## Cổng kiểm duyệt và quyết định đề xuất

| Cổng | Việc kiểm tra | Người/phương thức | Trạng thái hiện tại |
|---|---|---|---|
| 1. Nguồn kỹ thuật | URL, phiên bản, đoạn trích nguyên văn, locator trang/mục, checksum, quyền sử dụng, tên loài | Có thể kiểm tra kỹ thuật và đối chiếu bản gốc | Chưa hoàn tất xác minh importer và checksum |
| 2. Phạm vi nông học | Lá/hạt, giống, gieo/cấy/cắt, vùng, vụ, điều kiện canh tác, mâu thuẫn nguồn | Chuyên gia nông học | Chờ duyệt |
| 3. Bản ghi cấu trúc | Đủ trường bắt buộc, đơn vị, thống kê, tuổi và điều kiện kích hoạt | Kỹ thuật + chuyên gia | Chỉ có ứng viên trong tài liệu; chưa có bản ghi mới trong DB |
| 4. Công bố | Evidence → fact → stage/requirement/practice cùng release | Người có quyền phê duyệt trên admin | Chưa thực hiện |

**Đề xuất:** chấp nhận đưa các dòng NGO-S1, CUC-S1, XANH-S1, LACH-S1, MUONG-S1 vào vòng **review nguồn** vì có locator; giữ các dòng tuổi thu hoạch ở trạng thái **review nông học**; từ chối mọi phép suy 15 DAS của ngò từ cửa sổ thu hoạch, đổi DAT thành DAS, hoặc dùng khoảng nhiệt chung làm ngưỡng giờ. Không thay đổi ba fact đã `REJECTED`.

## Ca tư vấn chuẩn cần chạy sau khi có quyền thực thi

**Ngò rí, 15 DAS, Hoài Nhơn:** kiểm tra stage publish; truy xuất fact đã publish có đúng ngò lấy lá và khu vực; gọi Weather cho ngày mai theo giờ địa phương, giữ MOS và Open-Meteo riêng, tính mưa theo các khoảng tích lũy không trùng và độ phủ; chỉ so sánh metric có requirement tương thích; lấy care practice đã publish; kiểm citation, biểu đồ và trace. Với snapshot đã kiểm toán, `stage mapping`, `environment requirement`, `care practice` đều chưa publish, nên kết luận nông học cụ thể phải báo thiếu chứng cứ. **Chưa chạy ca này trên môi trường hiện tại** vì lệnh thực thi bị giới hạn bởi auto-review.

Bốn ca tương tự cho cải xanh, cải cúc, rau muống, xà lách cũng đang chờ chạy. Không dùng ứng viên trong hồ sơ này làm dữ liệu trả lời nông dân.

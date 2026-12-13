# Phiếu trích xuất nguồn → ứng viên tri thức (15/11/2026)

**Trạng thái:** Chỉ phục vụ kiểm duyệt. Không có bản ghi nào trong phiếu này được tự động công bố hoặc dùng để đưa khuyến nghị cho người trồng.

## Kiểm kê PostgreSQL V2 trước khi bổ sung

Ảnh chụp từ các bảng `agro_sources`, `agro_source_versions`, `agro_evidence`, `agro_facts` ở cơ sở dữ liệu phát triển. Số nguồn được tính theo `source_id`, không tính hai phiên bản của cùng một tài liệu là hai nghiên cứu độc lập. Manifest bổ sung ở `configs/rag_sources/agro_rag_v2_gap_review_20261115.yaml` **chưa được nhập**; vì vậy số liệu dưới đây không bao gồm các đoạn mới.

| Cây | Nguồn | Phiên bản | Evidence | Fact công bố | Fact chờ duyệt | Fact từ chối | Stage chờ duyệt | Stage/requirement/practice công bố |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `cai_xanh` | 3 | 5 | 19 | 4 | 7 | 2 | 0 | 0/0/0 |
| `xa_lach` | 5 | 5 | 14 | 6 | 5 | 1 | 0 | 0/0/0 |
| `rau_muong` | 3 | 4 | 13 | 4 | 6 | 0 | 0 | 0/0/0 |
| `ngo` | 2 | 2 | 2 | 0 | 1 | 0 | 1 | 0/0/0 |
| `cai_cuc` | 1 | 1 | 1 | 0 | 1 | 0 | 1 | 0/0/0 |
| **Tổng** | **14** | **17** | **49** | **14** | **20** | **3** | **2** | **0/0/0** |

### Đọc sâu 14 nguồn đang có trong registry

| Cây | Nguồn V2 hiện có | Evidence / phiên bản | Nội dung thực tế và hướng chuẩn hóa | Việc reviewer phải xác nhận |
|---|---|---:|---|---|
| Cải xanh | PROTA *Brassica juncea* | 15 / 3 | Nảy mầm ở điều kiện nhiệt nêu trong nguồn; 3–4 lá thật trước cấy 20–30 DAS; thu lá ở các cửa sổ DAS/DAT khác nhau; phản ứng ra hoa khi nóng hoặc stress nước. Nhiều evidence lặp cùng văn bản, 2 fact đã bị từ chối. | Gộp trùng, giữ DAS và DAT riêng; không phục hồi fact đã từ chối; không chuyển nhiệt nảy mầm thành ngưỡng stress ngoài ruộng Gia Lai. |
| Cải xanh | Thí nghiệm Thái Nguyên về dịch đậu tương | 3 / 1 | Quan sát trong **thiết kế thí nghiệm** tại 2, 7, 35 DAS; 3 fact đã công bố. | Không suy ra lịch áp dụng chung cho giống/ruộng khác. |
| Cải xanh | Quy trình cải xanh hữu cơ Hà Nội | 1 / 1 | Bối cảnh che vòm mùa mưa đã công bố; bản gốc còn mô tả tỉa theo 2–3 và 4–5 lá thật. | Tách dấu hiệu hình thái khỏi tuổi; xét phạm vi hữu cơ, mùa vụ và quyền tái sử dụng. |
| Xà lách | Quy trình Đà Nẵng | 6 / 1 | 6 fact công bố về nhiệt chung, RH/ẩm, ánh sáng, che mưa, 2–3 lá thật để cấy và chăm sóc sau cấy. | Không biến nhiệt chung thành ngưỡng riêng cho cây 20 DAS; phần ẩm ruộng không phải RH của forecast. |
| Xà lách | North Carolina Extension | 3 / 1 | Cửa sổ thu lá 50–60 DAS và 30–45 DAT; nóng/khô kích hoạt trổ ngồng. | Khác khí hậu, giống; tách DAS/DAT; không tự coi điều kiện 70–80 °F là ngưỡng stress địa phương. |
| Xà lách | FAO Crop Water Needs | 3 / 1 | Bảng thời lượng giai đoạn và Kc trong ví dụ chung. | Không đồng nhất giai đoạn FAO-Kc với hình thái cây; chưa có ET0/ETc theo ruộng và hiệu chỉnh địa phương. |
| Xà lách | Thí nghiệm Colombia trên đất mặn | 1 / 1 | RGR ở DAP 10; fact bị từ chối. | Không đổi DAP sang DAT và không dùng làm điều kiện khuyến nghị. |
| Xà lách | Sổ tay rau ăn lá Tuyên Quang | 1 / 1 | Nhận dạng *Lactuca sativa* chờ duyệt. | Chỉ xác nhận danh tính; không suy ngưỡng/stage. |
| Rau muống | ICAR, Ấn Độ | 5 / 1 | Upland, nhiệt chung, phản ứng mưa/gió và cửa sổ thu DAS/DAT; tất cả chưa duyệt. | Không chuyển bối cảnh Ấn Độ sang Gia Lai, không lấy cây nước làm cây cạn. |
| Rau muống | Chi cục TP.HCM | 4 / 2 | Liếp mùa mưa có một fact công bố và các evidence lặp chờ duyệt. | Kiểm phiên bản lặp, phân biệt biện pháp trước gieo với hành động hằng ngày. |
| Rau muống | Quy trình Đà Nẵng | 4 / 1 | 4–5 lá để tỉa, điều kiện nhiệt chung, mô tả hệ cạn; 3 fact công bố, 1 fact bệnh mùa mưa chờ duyệt. | Dấu hiệu lá không có tuổi; dữ liệu nước không áp dụng cho rau muống cạn. |
| Ngò rí | Đại học Cần Thơ | 1 / 1 | Bối cảnh khí hậu chờ duyệt; bản gốc còn có lịch theo chiều cao và chu kỳ lấy hạt. | Tách mục tiêu lấy hạt khỏi lấy lá; không suy 15 DAS; loại bỏ hướng dẫn thuốc cũ. |
| Ngò rí | Quy trình Hưng Yên | 1 / 1 | Cửa sổ thu 35–65 DAS với fact/stage chờ duyệt. | Không suy ngược thời điểm cây non; xác nhận phạm vi Hưng Yên. |
| Cải cúc | Quy trình Hưng Yên | 1 / 1 | Cửa sổ thu 30–40 DAS với fact/stage chờ duyệt; bản gốc còn có nhiệt chung và tỉa theo lá. | Xác nhận loài đồng danh *Chrysanthemum coronarium*/*Glebionis coronaria*, giống và thời vụ. |

Mỗi hàng trên là một **nhóm nguồn**, không phải một phát biểu đã được chuẩn hóa tự động. `PUBLISHED` ở bảng fact RAG cũng không có nghĩa là stage, requirement hay practice cấu trúc đã được công bố.

| Cây | Nguồn và locator | Phát biểu nguồn cần đối chiếu | Ứng viên có thể tạo | Giới hạn cần kiểm duyệt |
|---|---|---|---|---|
| `ngo` | [Chi cục Trồng trọt và BVTV TP.HCM, mục 3, lần bón thúc 1](https://chicucttbvtvhcm.gov.vn/chuyen-de-ky-thuat/ky-thuat-trong-ngo-ri-trong-mua-mua-va-bien-phap-phong-tri-benh-thoi-nhun-339.html) | 7–10 ngày sau gieo đi cùng quan sát 1–2 lá thật | `SEEDLING`, 7–10 DAS, dấu hiệu 1–2 lá thật; `FERTILIZATION` chỉ là ứng viên xem xét | Không suy ra cây 15 DAS vẫn có 1–2 lá thật; quy trình địa phương và tình trạng bón trước đó chưa biết; bỏ các phần thuốc hóa học. |
| `ngo` | [Quy trình Đà Nẵng, QTSX 12, tr. 61–63](https://cttdt.danangportal.gov.vn/documents/37638/164901/94.2025.QD.UBND.signed%20-1-.signed.signed.pdf) | Nguồn mô tả thời tiết mát, không ưa mưa nhiều; cây 1–2 lá thật ở lần chăm sóc đầu, nhưng lịch ngày và lá cần đọc cùng ngữ cảnh | `CROP_GENERAL` định tính về mưa/nóng; `SEEDLING` và thực hành xem xét riêng | Không có ngưỡng mưa hay nhiệt độ định lượng, không được so với forecast như ngưỡng; tên thông dụng trong PDF có lỗi chính tả “ngô rí”, cần xác nhận bằng tên khoa học *Coriandrum sativum*. |
| `ngo` | [Đại học Cần Thơ, mục Khí hậu, Tưới nước, Thu hoạch](https://coa.ctu.edu.vn/khuyen-nong-khct/539-canh-tac-ngo-ri-phan-1-ky-thuat-trong.html) | Bài phân biệt ngò lấy hạt 80–90 ngày và thu thân lá sau hơn một tháng; lịch tưới theo chiều cao khoảng 6 cm | Bối cảnh định tính có giới hạn; chưa đủ stage 15 DAS | Quy trình chính cho lấy hạt tại ĐBSCL; không chuyển lịch tưới, bón hoặc chu kỳ lấy hạt sang ngò ăn lá Gia Lai. |
| `cai_cuc` | [Quy trình Hưng Yên, tr. 233–234, yêu cầu sinh thái và chăm sóc](https://sonnmt.hungyen.gov.vn/ckfinder/userfiles/files/vanban/document.pdf) | Nguồn nêu khoảng nhiệt chung 15–20 °C; tỉa khi 2–3 và 4–5 lá thật, khoảng hai tuần sau gieo nếu quá dày | `CROP_GENERAL` về nhiệt; `SEEDLING`/`THINNING` chờ duyệt | Không có thống kê nhiệt theo giờ/ngày hoặc thời gian phơi nhiễm; không suy 15 DAS luôn có 2–3 lá. |
| `rau_muong` | [Quy trình Đà Nẵng, QTSX 08, tr. 41–42](https://cttdt.danangportal.gov.vn/documents/37638/164901/94.2025.QD.UBND.signed%20-1-.signed.signed.pdf) | Rau muống gieo hạt tỉa khi có 4–5 lá; sau thu hoạch có chăm sóc tiếp | `SEEDLING` theo lá và `REGROWTH_CARE` chờ duyệt | Không đổi số lá thành tuổi DAS; tách cạn khỏi nước và gieo hạt khỏi giâm cành. |
| `rau_muong` | [Hà Tĩnh, mục Rau muống (cạn)](https://nongthonmoi.hatinh.gov.vn/Quy-trinh-ky-thuat/Ky-thuat-tai-sinh-cac-loai-rau-69046.html) | Nguồn cho khoảng 12–15 ngày từ thu hoạch đầu tới thu hoạch tái sinh | `HARVEST_READY` sau cắt, tuổi tính theo DAC; `REGROWTH_CARE` chờ duyệt | Bài là kinh nghiệm được cổng địa phương đăng lại; xác minh quyền tái sử dụng và khả năng áp dụng tại Gia Lai; không dùng phần thuốc/hoá chất. |
| `cai_xanh` | [Khuyến nông Hà Nội, mục Tưới nước và chăm sóc](https://khuyennonghanoi.gov.vn/vi/bai-viet/quy-trinh-ky-thuat-san-xuat-cai-xanh-huu-co-ban-hanh-kem-theo-quyet-dinh-so-2660-qd-snn-ngay-29-12-2017--) | Tỉa hai đợt khi 2–3 và 4–5 lá thật | `SEEDLING` theo dấu hiệu lá; `THINNING` chờ duyệt | Không có mốc DAS; chỉ áp dụng quy trình cải xanh hữu cơ của Hà Nội, không tự chuyển thành lịch cho Gia Lai. |
| `xa_lach` | [Quy trình Đà Nẵng, QTSX 05, tr. 25–30](https://cttdt.danangportal.gov.vn/documents/37638/164901/94.2025.QD.UBND.signed%20-1-.signed.signed.pdf) | Cây con 2–3 lá thật có thể cấy; thời điểm thu hoạch 30–40 ngày **sau trồng** | `SEEDLING` theo lá; `HARVEST_READY` 30–40 DAT chờ duyệt | Không đổi DAT thành DAS; nhiệt 15–25 °C của quy trình là bối cảnh chung, chưa có thống kê phơi nhiễm tương thích forecast. |

## Cổng review

1. **Xác minh kỹ thuật:** đối chiếu câu chữ với bản gốc, trang/mục, bản lưu và checksum; kiểm tên khoa học, đơn vị và DAS/DAT/DAC.
2. **Thẩm định nông học:** xác nhận giống, mục đích lấy lá/lấy hạt, hệ canh tác, địa phương, điều kiện kích hoạt và các ngoại lệ.
3. **Quyết định phát hành:** chỉ sau khi evidence và fact được duyệt theo release mới xem xét công bố stage, requirement hoặc practice. Các khoảng nhiệt chung không trở thành ngưỡng riêng cho cây 15 ngày.

Các mốc chưa có nguồn trực tiếp, nhất là hình thái ngò **15 DAS**, vẫn là `MISSING`; mốc 7–10 DAS không được kéo dài bằng suy luận. Không có liều thuốc, phân hoặc lượng tưới nào được đưa vào bản ghi runtime từ phiếu này.

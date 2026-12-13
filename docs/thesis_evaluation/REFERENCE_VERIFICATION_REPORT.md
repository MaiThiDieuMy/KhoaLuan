# Rà soát tính chính xác tài liệu tham khảo khóa luận

**Phạm vi:** các DOI/URL ngoài trong `docs/thesis_evaluation/`, cùng hai
trích dẫn sai đã lan sang tài liệu P2. Rà soát này chỉ chỉnh metadata, tên
công trình và giới hạn diễn giải tài liệu; không sửa CSV, số liệu, model,
facts hay kết quả P0–P4.

**Ngày rà soát:** 2026-11-03. `VERIFIED` nghĩa là metadata và nội dung được
dùng đã được đối chiếu với publisher/proceedings/cơ quan ban hành. `UNVERIFIED`
sẽ được giữ nguyên nhãn đó thay vì suy đoán metadata hoặc nội dung.

## Hai lỗi đã xác nhận và cách sửa

| Giá trị cũ | Kết quả đối chiếu | Sửa đã thực hiện | File |
| --- | --- | --- | --- |
| `10.3390/rs12233945` gán cho **Fagundes et al. (2020)**, tên *Remote Sensing for Precision Agriculture* | **VERIFIED:** Massimo Tolomio & Raffaele Casa (2020), *Dynamic Crop Models and Remote Sensing Irrigation Decision Support Systems: A Review of Water Stress Concepts for Improved Estimation of Water Requirements*, *Remote Sensing* 12, 3945. DOI này là một review về mô hình cây trồng động và DSS tưới, không phải Fagundes et al. | Thay tác giả, tên, mô tả và giới hạn áp dụng. Bài chỉ được dùng để hậu thuẫn ranh giới: weather-only không xác lập trạng thái nước ruộng hay lượng tưới. | `docs/agro_weather/P2_related_work.md`; `docs/agro_weather/P2_AGRO_WEATHER_EVALUATION.md`; `docs/thesis_evaluation/RELATED_WORK_COMPARISON.md` |
| `PMC5450097` gán cho **Pôças et al. (2017)**, review quản lý nước cây trồng | **VERIFIED là sai chủ đề:** PMC5450097 là *Comparison of methods to identify long term care nursing home residence with administrative data* (Goodwin et al., 2017), không phải tài liệu nông học. | Gỡ hoàn toàn PMC khỏi lập luận nông học. Thay bằng Calera, Campos, Osann, D’Urso & Menenti (2017), *Remote Sensing for Crop Water Management: From ET Modelling to Services for the End Users*, *Sensors* 17(5), 1104, DOI `10.3390/s17051104`. Chỉ dùng cho giới hạn ET/remote-sensing service ≠ đo lượng tưới thực địa. | `docs/agro_weather/P2_related_work.md`; `docs/thesis_evaluation/RELATED_WORK_COMPARISON.md` |

## Đối chiếu DOI/URL trong `docs/thesis_evaluation/`

| Trích dẫn hiện dùng | URL/DOI đã kiểm tra | Trạng thái | Nội dung được phép suy ra trong khóa luận |
| --- | --- | --- | --- |
| Glahn & Lowry (1972), *The Use of Model Output Statistics (MOS) in Objective Weather Forecasting* | `10.1175/1520-0450(1972)011<1203:TUOMOS>2.0.CO;2` | **VERIFIED** — AMS: tác giả, năm, tiêu đề, trang 1203–1211 khớp. | MOS là quan hệ thống kê giữa predictand và biến dự báo của model; không chứng minh MOS của dự án tốt hơn RAW. |
| Baars & Mass (2005), *Performance of National Weather Service Forecasts Compared to Operational, Consensus, and Weighted MOS* | `10.1175/WAF896.1` | **VERIFIED** — AMS/DOI: tác giả, tiêu đề, dữ liệu 29 địa điểm Hoa Kỳ và giai đoạn nghiên cứu khớp. | Skill MOS phụ thuộc sản phẩm, địa điểm, thời kỳ và mẫu; không chuyển kết quả sang ECMWF Open Data. |
| Gneiting & Raftery (2005), *Weather Forecasting with Ensemble Methods* | `10.1126/science.1115255` | **VERIFIED** — PubMed ghi đúng hai tác giả, *Science* 310(5746):248–249 và DOI. | Cần đánh giá uncertainty/calibration; dự án không đánh giá ensemble calibration. |
| ECMWF, *Forecast evaluation* | `ecmwf.int/en/research/modelling-and-prediction/forecast-evaluation` | **VERIFIED** — trang ECMWF nêu routine verification, nhiều thống kê và phân tích điểm mạnh/yếu. | Không dùng một metric duy nhất để khẳng định utility vận hành. |
| WMO LC-DNV/ECMWF, *Score definitions and requirements* | `confluence.ecmwf.int/.../Score+definitions+and+requirements` | **VERIFIED** — trang thuộc WMO Lead Centre for Deterministic NWP Verification do ECMWF host, có định nghĩa mean error, RMSE và MAE. | Dùng cho định nghĩa continuous metrics; không gọi nhầm là một trang WMO độc lập. |
| NOAA/NWS, *Hydrology and Verification* | `weather.gov/media/owp/oh/rfcdev/docs/dohVerif_edwin.pdf` | **VERIFIED** — tài liệu có contingency table và công thức POD, FAR, CSI. | Dùng cho định nghĩa metrics sự kiện, không làm ngưỡng tác động cây trồng. |
| Allen, Pereira, Raes & Smith (1998), FAO-56 | `fao.org/4/x0490e/x0490e00.htm` | **VERIFIED** — FAO ghi đúng tác giả/năm/tên; mục lục phân biệt ET0, ETc, khí tượng, cây và điều kiện quản lý. | ET0 không phải lượng tưới; ETc/irrigation cần Kc, giai đoạn và cân bằng nước. |
| Tolomio & Casa (2020) | `10.3390/rs12233945` | **VERIFIED** — MDPI ghi đúng hai tác giả, tiêu đề và nội dung review. | DSS tưới cần bối cảnh hệ đất–cây–khí quyển; không suy từ weather-only sang prescription. |
| Calera et al. (2017) | `10.3390/s17051104` | **VERIFIED** — MDPI ghi đúng năm, 5 tác giả, *Sensors* 17(5):1104 và tiêu đề. | Dịch vụ ET/crop-water cần thông tin vận hành tại chỗ; không thay cho field irrigation measurement. |
| Es et al. (2023), *RAGAS: Automated Evaluation of Retrieval Augmented Generation* | `arxiv.org/abs/2309.15217` | **VERIFIED** — arXiv metadata: Shahul Es, Jithin James, Luis Espinosa-Anke, Steven Schockaert. **Preprint**, không gán trạng thái phản biện. | Tách context/retrieval và generation evaluation; không coi auto-evaluation là ground truth nông học. |
| Saad-Falcon et al. (2024), *ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems* | `aclanthology.org/2024.naacl-long.20/` | **VERIFIED** — ACL Anthology: tác giả, NAACL 2024, ba trục context relevance/faithfulness/relevance. | Cần tách các trục đánh giá và có human calibration. |
| Yang et al. (2024), *CRAG – Comprehensive RAG Benchmark* | NeurIPS Datasets and Benchmarks Track page | **VERIFIED** — proceedings ghi tác giả, DOI và benchmark 4.409 câu hỏi. | Missing/noisy knowledge cần test riêng; benchmark không phải kết quả của dự án. |

**Kết quả audit:** 12 URL ngoài trong 11 hàng tài liệu liên quan của
`RELATED_WORK_COMPARISON.md` đã được đối chiếu; không còn DOI/URL nào trong
phạm vi này mang nhãn `UNVERIFIED`. Việc một DOI resolver không hiển thị trực
tiếp trong trình duyệt không bị coi là lỗi khi metadata đã khớp với publisher
hoặc index chính thức (ví dụ PubMed cho bài *Science*).

Trước khi sửa, có năm vị trí sử dụng thực tế cần xử lý: DOI `rs12233945` ở hai
file P2 và một hàng P5; `PMC5450097` ở một hàng P2 và một hàng P5. Sau khi sửa,
hai định danh sai chỉ còn xuất hiện trong tài liệu này và ghi chú truy vết của
bảng P5 để mô tả lỗi lịch sử; chúng không còn là citation đang được dùng để
hỗ trợ bất kỳ kết luận nào.

## Tồn đọng và giới hạn

- `PMC5450097` không còn được dùng làm tham khảo nông học. Nó được ghi trong
  báo cáo này chỉ để truy vết lỗi, không được đưa vào bibliography khóa luận.
- Các nguồn local/procedural cho từng cây nằm trong báo cáo P2, không phải
  DOI/URL của `docs/thesis_evaluation/`; chúng không được tái gán thành bằng
  chứng định lượng về Kc, độ ẩm vùng rễ, lượng tưới hoặc hiệu quả canh tác.
- Status `VERIFIED` chỉ xác nhận định danh tài liệu và sự phù hợp của phần
  diễn giải được dùng. Nó không xác nhận các kết luận thực nghiệm P0–P4, và
  không biến ET0, metrics forecast hay citation-correctness thành hiệu quả
  ngoài đồng.

## Danh sách file đã thay đổi

1. `docs/agro_weather/P2_related_work.md` — sửa hai hàng literature sai.
2. `docs/agro_weather/P2_AGRO_WEATHER_EVALUATION.md` — thay in-text
   attribution sai bằng hai nguồn đúng.
3. `docs/thesis_evaluation/RELATED_WORK_COMPARISON.md` — sửa metadata,
   diễn giải và thêm trạng thái xác minh từng nguồn.
4. `README.md` — thêm đường dẫn audit để người viết khóa luận kiểm tra trước
   khi trích dẫn.
5. Tài liệu này — traceability của lần rà soát.

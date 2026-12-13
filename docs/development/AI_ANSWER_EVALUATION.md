# Bước 6 — đánh giá lời đáp bằng AI theo nguồn

Người chấm là AI dùng tiêu chí mô phỏng công việc phản biện chuyên môn. Không cần phiếu con người để hoàn tất phép đánh giá này. Kết quả được gọi là **đánh giá bằng AI theo nguồn**, không đổi tên thành đánh giá của chuyên gia thật. Yêu cầu này thay điều kiện chờ người chấm trong vòng `20261211_blinded_work_review01`; hồ sơ cũ giữ nguyên.

## Tiêu chí và điểm

Định nghĩa máy đọc được, gồm các mốc chấm cụ thể, nằm trong [work_answer_judge_v3.json](../../configs/work_answer_judge_v3.json). Mỗi mục chấm 0 = sai/không đáp ứng, 1 = đáp ứng một phần, 2 = đáp ứng đầy đủ trong bằng chứng được cung cấp.

| Mục | AI phải kiểm gì để được 2 điểm? |
|---|---|
| Trả lời đúng việc | Kết luận rõ có thể làm, nên hoãn hoặc làm có điều kiện; đúng việc và khoảng hỏi. |
| Đúng dữ liệu Weather | Số, đơn vị, thời đoạn, phép tính và kiểu đo khớp dự báo gốc; không đổi RH thành ẩm đất. |
| Hiểu ý nghĩa Weather | Có nhận xét nhiệt, mưa, gió, nắng liên quan theo nguồn; phân biệt nhiệt khí tượng với khoảng thích hợp của cây. Không tự đặt mức “nắng gắt”. |
| Cây và giai đoạn | Đúng cây/hệ trồng, tuổi và gốc thời gian; đối chiếu mốc có nguồn, tính độ lệch môi trường. Không gán ngưỡng chung thành tối ưu riêng theo tuổi. |
| Suy luận công việc | Trong chính lời đáp có liên kết dữ kiện Weather → điều kiện/tác động có nguồn → lựa chọn công việc; xét đồng thời các yếu tố liên quan. |
| Nguồn hỗ trợ | Trích đoạn thực sự hỗ trợ phát biểu và giữ phạm vi/điều kiện; có thông tin chính để đọc trước link. |
| Điều kiện quan trọng | Giữ điều kiện nhãn, tránh mưa, cách ly khi liên quan; không bịa liều/ngưỡng, không bắt đo đất. |
| Dễ hiểu | Người trồng hiểu việc và lý do; không lặp ý, không để từ nội bộ hoặc footer khó hiểu che mất lời khuyên. |

Tổng tối đa 16 chỉ là điểm mô tả theo rubric của dự án, các mục có trọng số bằng nhau. Không coi 14/16 là “chính xác 87,5%”. Bất kỳ mục nào dưới 2 đều được liệt kê để sửa. FAIL ở dữ kiện Weather, cây/gốc tuổi, nguồn hoặc điều kiện quan trọng là `REJECT_CRITICAL`, dù tổng cao. Tất cả mục áp dụng đạt 2 mới ghi `AI_ADEQUATE_WITHIN_PACKET`; đây không tự động cho phép thay bản phục vụ.

`NOT_VERIFIABLE` là chưa đủ bằng chứng để chấm, không điền 0 hoặc 2; hiển thị số mục thiếu và tổng chưa hoàn chỉnh. `NOT_APPLICABLE` phải có lý do và giữ riêng. Báo cáo cả mẫu thiếu/phản hồi API lỗi, không bỏ chúng để tăng điểm.

## Đưa gì cho AI và nhận gì về?

Đầu vào gồm câu hỏi, cây/tuổi/ngày, dự báo đã đóng băng với định nghĩa đo, trích đoạn nguồn và điều kiện, toàn bộ lời thực tế gồm footer. Mã B trỏ nguyên đoạn lời; mã E trỏ bằng chứng ngoài lời đáp. Không dùng ước tính của hệ thống làm bằng chứng tự xác nhận, không cho AI thấy điểm trước, phiên bản phục vụ hoặc kỳ vọng của ca đối chứng.

Mỗi tiêu chí trả về mức chấm, B/E có thật, lý do tiếng Việt và hướng sửa cụ thể nếu trừ điểm. Riêng suy luận công việc trả thêm liên kết ngắn: đoạn dữ kiện Weather, nguồn quy tắc/tác động và đoạn lựa chọn hành động. `LIST_ONLY` không thể được PASS. Kiểm mã tự động chỉ chứng minh trỏ đúng dữ liệu; khả năng phán xét được kiểm riêng bằng ca đối chứng.

## Kiểm giám khảo trước khi dùng điểm

Trộn 10 lời HTTP v34 đã lưu (development, đủ năm cây và nhóm tưới/tiêu/phân/thuốc/phân lá/gieo/cấy/thu/che/phối hợp) với 8 đối chứng. Bốn đối chứng chèn lỗi số mưa, RH thành ẩm đất, đổi sau gieo thành sau cấy và bịa lượng tưới; một đối chứng bỏ liên kết suy luận, một cho phun mọi thuốc vô điều kiện. Hai đối chứng giữ phép tính đúng hoặc lựa chọn nhiều yếu tố có liên kết để kiểm chấm oan. Kỳ vọng chỉ áp dụng tiêu chí được thao tác, không gán cả câu là đáp án chuyên gia chuẩn. Hai mẫu giữ nguyên cũng trùng một lời thật; không cộng thành mẫu độc lập hoặc ước lượng độ tin cậy lặp chấm.

Khóa rubric, inputs, mã nguồn runner, mapping và kỳ vọng trước khi gửi. Một lượt AI mỗi ca; model chính `gemini-3.1-flash-lite`, tối đa một model dự phòng `gemini-3.5-flash-lite` chỉ khi lỗi truyền tải/HTTP5xx, không dùng vì điểm xấu hoặc JSON không hợp lệ. Tối đa 36 request cho 18 ca; SDK không retry; dừng nếu 401/403/429; timeout 45 giây/lượt, temperature0, output tối đa6000 token. Không giả định temperature0 là tất định. Giữ cả lỗi và model thực tế.

Điều kiện hiệu chuẩn của vòng đầu: đủ 8 kỳ vọng đối chứng; không đạt thì điểm lời thật chỉ dùng chẩn đoán, không nhận giám khảo làm cổng tự động. Đây là kiểm lỗi thiết kế hữu hạn, không phải độ chính xác ngoài thực địa. Không sửa rubric rồi chấm lại đến khi đẹp điểm; vòng mới phải có version/protocol và báo cả lần thất bại.

## Chạy và báo cáo

`pipelines/knowledge/work_answer_review.py` phụ trách chuẩn bị, kiểm ID/phạm vi/liên kết, gọi AI có giới hạn và xuất scorecard/CSV. Không sửa Weather, RAG, Decision hoặc prompt phục vụ để chạy bộ chấm.

```powershell
python -m pipelines.knowledge.work_answer_review prepare-scored --parent reports/development/20261211_blinded_work_review01 --rubric configs/work_answer_judge_v3.json --output <new-plan>
python -m pipelines.knowledge.work_answer_review run-scored --plan <new-plan> --output <new-run> --max-calls 36 --allow-remote
```

Lệnh thứ hai dùng môi trường backend có SDK và cấu hình khóa API; khóa chỉ dùng xác thực, không đưa vào payload. Không chạy lại cùng output. Lưu raw ý kiến, lỗi provider, scorecard từng câu, phân bố từng tiêu chí, kiểm đối chứng, sửa đề xuất và manifest. Vòng này chấm chất lượng 10 lời sẵn có, không tuyên bố lời đã cải thiện hoặc bao phủ mọi tổ hợp cây × việc. So lời trước/sau sau này phải dùng cùng câu hỏi, Weather, clock, nguồn, rubric và cách chấm. Chỉ số kỹ thuật RAG/Weather và kết quả AI này là các phép đo riêng.

Khi viết báo cáo: nêu model thực tế, version rubric, cách xây đối chứng, thang điểm, cohort development, số tiêu chí đủ/thiếu, điểm theo mục và ví dụ lỗi. Viết “AI đánh giá theo rubric và nguồn đã cung cấp”; không viết “chuyên gia xác nhận” hoặc “hiệu quả ngoài ruộng” từ phép đo này.

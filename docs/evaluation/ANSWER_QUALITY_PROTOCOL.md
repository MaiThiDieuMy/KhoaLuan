# Đánh giá câu trả lời và system prompt

## Chấm toàn bộ câu trả lời đang phục vụ — 28/11/2026

Sau khi Qwen hết hạn mức ngày ở 67 lượt (60 có điểm, 7 lỗi, 13 chưa gửi), một
thí nghiệm **chỉ văn phong** dùng `--style-only` chạy trọn 80 câu riêng với
GPT-OSS 20B trên Groq, được người dùng cho phép cụ thể. Giám khảo nhận câu hỏi,
clock, cây/tuổi/hệ canh tác/khoảng hỏi và câu trả lời; không nhận bằng chứng
forecast/tài liệu để chấm fact. Schema trả sáu số nguyên theo thứ tự cố định
naturalness, clarity, relevance, conciseness, practical_explanation, uncertainty;
code kiểm tra độ dài, miền 0–4, đúng mã ẩn danh và quote. Điểm giữ nội dung luôn
null và mọi opinion mang nhãn `JUDGED_STYLE_ONLY`. Reasoning low, temperature 0.
Không trộn với Qwen, không tuyên bố kiểm chứng số liệu hoặc đúng nông học từ
thí nghiệm này. Bộ kiểm tra kỹ thuật và thí nghiệm prompt vẫn báo riêng.
Mặt hiển thị được chấm là `answer` trước danh sách nguồn. Trường
`follow_up_question` và các phần nguồn/tham khảo có thể mở rộng không được gộp
vào điểm; tương tác và bố cục trình duyệt có bằng chứng kiểm tra riêng. Không
gọi điểm thân câu trả lời là đánh giá toàn bộ UX hoặc toàn bộ tính đúng.

`score-system` đánh giá 80 câu trả lời thực tế của bộ ráp canonical, tách khỏi
thí nghiệm hai system prompt bên dưới. Có 48 câu development, 16 validation,
16 test; chỉ 16 câu development đầu theo ý định được ghép cặp trước/sau, đảo
vị trí bằng seed 42. Các câu còn lại chỉ chấm phương án mới. Câu hỏi, đồng hồ,
dự báo và snapshot tri thức phải tương thích; cấu hình giám khảo khóa hash của
input, rubric, schema và code. Không sửa hệ thống theo phản hồi held-out rồi
tiếp tục gọi các câu đó là held-out.

Giám khảo nhận trích đoạn nguồn có phạm vi, scalar thời tiết, toàn bộ so sánh
ngày và đỉnh mưa từ forecast gốc; bỏ phần lặp và đánh dấu phần không thể kiểm
chứng. Không lấy vài mốc đầu làm bằng chứng phủ nhận một đỉnh ở cuối ngày.
Nhận xét phải có quote nguyên văn hoặc null nếu chỉ ra ý thiếu. Quote không
khớp giữ điểm văn phong với nhãn style-only, bỏ điểm giữ nội dung khỏi tổng hợp.

Lượt đầy đủ hiện tại dùng Qwen qua Groq, được người dùng cho phép gửi cụ thể bộ
kiểm thử. Các pilot hết hạn mức ngày/phút và đầu ra không qua kiểm tra được lưu riêng;
không chọn giám khảo theo điểm test hoặc ghép điểm giữa các cấu hình. Nhịp gửi
theo token đầu vào và đầu ra, reasoning tắt, temperature 0; chỉ thử lại tối đa
một lần với cùng payload khi bị giới hạn token theo phút và giữ lỗi đầu trong
ledger. Đầu ra bị cắt/lỗi schema giữ raw, không có điểm. Kết quả dẫn xuất ghi
thư mục `results_<số ledger>` mới; không ghi đè lần trước.

Sau khi toàn bộ cohort gốc kết thúc, `score-system --recover-from <lượt-gốc>`
chỉ chọn tất cả opinion thất bại, không chọn lại câu có điểm thấp hay style-only.
Lượt phục hồi giữ payload/blinding/model/rubric/tham số, chỉ ràng buộc schema
đúng số rating và tập mã ẩn danh. Không phục hồi lặp. Lượt gốc bất biến; báo cáo
tách số lỗi ban đầu, số phục hồi được và số còn thiếu. Không sửa điểm hoặc tự
gán rating cho phần bị giám khảo trả trùng mã.

Đây là đánh giá **toàn câu trả lời**, không tách được tác động của prompt khỏi
thay đổi code. Muốn tuyên bố tác động system prompt phải dùng thí nghiệm giữ
nguyên gói nội dung và mô hình sinh, chỉ đổi policy như phần bên dưới. Điểm LLM
không phải độ đúng nông học, forecast skill hay mức hiểu của nông dân thực tế.

Đợt selected-weather dùng `20261128_chat_context_before` và
`20261128_chat_context_after` với cùng clock, câu hỏi, Weather và snapshot tri
thức. Lệnh `compare-renderers --before ... --after ... --output ... --limit 16`
chấm mù hai câu trả lời thực tế của code trên development, tách khỏi phép thử
prompt. CSV giữ cả điểm trước/sau, chênh lệch và các trường hợp thoái lui.
`prepare --policy-baseline-from <baseline-run>` khóa policy gốc trong phép thử
Gemini; candidate hiện tại là `farmer_answer_candidate_v2.txt`. Hai nhánh prompt
dùng cùng nội dung đã được tổng hợp bằng code và cùng cấu hình mô hình.
Không gán tác động của tổng hợp mưa/cửa sổ thời tiết cho system prompt.
Evidence projection bổ sung `weather_aggregates` từ phép tính máy chủ; không
coi tổng cả ngày là đã được kiểm chứng chỉ bằng vài hàng raw đầu tiên.

Bộ v1 gồm 80 câu theo 16 nhu cầu tại ruộng, phủ 5 cây. Danh sách nguồn nằm ở
`configs/rag_sources/farmer_answer_benchmark_v1.json`; câu hỏi, context và split
đã mở rộng được đóng băng vào `cases.jsonl` của mỗi lần chạy.

## Ba phương án và điều kiện so sánh

| Phương án | Cách tạo | Ý nghĩa |
|---|---|---|
| `served` | Bộ ráp canonical thực tế của ChatService | Mốc hệ thống đang dùng; không gọi LLM |
| `prompt_current` | Gemini diễn đạt cùng gói nội dung với FARMER_ANSWER_POLICY được chụp lại | Mốc system prompt |
| `prompt_candidate` | Cùng Gemini, cùng tham số, cùng gói nội dung; đổi policy diễn đạt | Phép thử prompt cải tiến |

Không coi chênh lệch `served` với Gemini là hiệu quả của riêng system prompt.
Phép so sánh prompt là `prompt_current` với `prompt_candidate` trên cùng câu.
Mô hình Gemini được chọn từ cấu hình hiện có trước khi sinh câu trả lời và khóa
cho cả cặp; không đổi fallback giữa hai phương án. Giám khảo là mô hình khác,
`GROQ_JUDGE_MODEL`, hiện cấu hình `openai/gpt-oss-120b`, không tham gia phục vụ chat.

Toàn bộ bộ câu hỏi dùng một clock, một snapshot Weather thực và cùng snapshot
tri thức PostgreSQL chỉ đọc. Context ruộng là tình huống được biên soạn, không
phải quan trắc thật. Không tạo số liệu thời tiết thiếu. Dữ liệu MOS cũ, hourly
thiếu horizon hoặc vị trí chưa được cung cấp đều phải được giữ rõ.

## Chia tập

- Development: 48 câu, dùng phát hiện lỗi và phát triển prompt; tương đương tập
  train cho công việc thiết kế prompt, không huấn luyện trọng số mô hình.
- Validation: 16 câu, chỉ xem sau khi khóa candidate và dùng để quyết định có
  tiếp tục thử nghiệm hay không.
- Test: 16 câu, chấm cuối; không dùng kết quả test để chọn hoặc sửa prompt.

Mỗi tập đều có đủ 16 nhóm nhu cầu. Đây là câu hỏi tự biên soạn và có thể gần
nhau về ý định; không tuyên bố là gold độc lập hay kiểm chứng tổng quát hóa
ngoài người biên soạn. Nếu một câu đã được dùng để sửa code/prompt, phải chuyển
nó thành development và tạo phiên bản bộ câu hỏi mới trước lần đánh giá cuối.
CLI mặc định chọn 16 câu development, một câu mỗi nhóm; không tự mở held-out.

## Thang chấm 0–4, cao hơn tốt hơn

| Tiêu chí | Cần đánh giá |
|---|---|
| Tự nhiên | Câu tiếng Việt mạch lạc, không giọng máy/báo cáo, không kể việc truy xuất |
| Dễ hiểu | Diễn giải thuật ngữ, số đo và giờ theo ngữ cảnh người trồng rau |
| Đúng ý hỏi | Trả lời đúng việc, cây và khoảng thời gian; không lạc sang chẩn đoán bệnh |
| Gọn | Giữ thông tin cần thiết, không lặp hoặc liệt kê chỉ số không liên quan |
| Giải thích thực tế | Nối dự báo với việc cân nhắc, nói rõ khả năng chưa thực hiện được |
| Độ chắc chắn | Phân biệt điều biết được với phần thiếu, không từ chối chung chung/quá chắc |

Mốc chung: 0 không đáp ứng/sai nghiêm trọng; 1 yếu rõ; 2 trung bình; 3 tốt còn lỗi
nhỏ; 4 rất tốt trong context cung cấp. Điểm là thang thứ bậc, không phải accuracy
hoặc tỷ lệ người nông dân hiểu. `content_preservation` chấm riêng việc giữ nội
dung và căn cứ; null nếu không kiểm tra được. Điểm văn phong cao không bù cho
bịa dữ liệu, đổi quyết định, thuốc/liều hoặc trích dẫn sai.

## Giám khảo và kiểm tra độc lập bằng code

Ba câu trả lời được đảo vị trí theo seed 42 và gắn mã A1/A2/A3. Giám khảo không
nhận tên mô hình/arm, cũng không được đưa câu `served` làm đáp án đúng. Giám khảo
nhận ý định, task expectations được gắn nhãn bản thảo, hợp đồng quyết định,
trích đoạn nguồn và projection Weather. Projection giữ nguyên tổng/min/max,
coverage và các giá trị scalar; chuỗi raw hourly không gửi được ghi rõ là bị
lược bỏ, không tự tóm tắt hoặc điền thành zero. Toàn bộ raw vẫn nằm trong run.

Schema bắt buộc đủ phương án, đúng 6 tiêu chí, điểm 0–4. Trích dẫn lỗi phải là
chuỗi xuất hiện nguyên văn trong đúng câu trả lời. Code kiểm tra thêm số mới,
ID dẫn nguồn mới và URL do LLM viết. Đây chỉ là kiểm tra literal, không thay
thế kiểm chứng ngữ nghĩa. Có thể chạy `judge --reverse --limit 2` để kiểm tra
độ nhạy với vị trí; không dùng một giám khảo LLM thay cho khảo sát nông dân.

Không có điểm LLM thì ghi NOT_AVAILABLE; timeout, quota, JSON lỗi và quote sai
được giữ riêng, không đổi thành điểm 0. Pilot đã cho thấy quote có thể bị LLM
diễn đạt lại: vẫn giữ nguyên điểm văn phong như ý kiến LLM nhưng đánh dấu
style-only, không dùng điểm content_preservation trong bảng tổng hợp. Điểm
nội dung gốc và quote hỏng còn nguyên trong raw, không được coi là bằng chứng.
Nếu context vượt giới hạn, giữ đầy đủ cả ba câu trả lời để tránh loại thiên
lệch các câu dài; có thể bỏ context kiểm chứng và chỉ chấm văn phong, cũng gắn
style-only. Đó là giới hạn xác minh, không phải dữ liệu kiểm chứng mới.
Mỗi call có ledger,
request hash, model, usage, latency và kết quả. Call đã thất bại hoặc không rõ
trạng thái không tự gửi lại. Có thể chạy tiếp phần chưa thử sau khi quota reset.
Tái sử dụng kết quả chỉ khi cả request hash, model và prompt trùng chính xác.

## Chạy lại

Chạy trong môi trường backend có dependencies và đọc `.env` tại workspace.
`GEMINI_API_KEY` dùng sinh câu; `GROQ_API_KEY` chỉ dùng giám khảo. Không ghi key
vào báo cáo hoặc đưa vào image. Khi dùng Compose, thêm mount và PYTHONPATH như
README. Các lệnh Python phía dưới là phần thực thi trong môi trường đó.

```powershell
python -m pipelines.knowledge.answer_quality prepare --output reports/answer_quality/NEW_RUN
python -m pipelines.knowledge.answer_quality generate --run reports/answer_quality/NEW_RUN --split development --limit 16
python -m pipelines.knowledge.answer_quality judge --run reports/answer_quality/NEW_RUN --split development --limit 16
python -m pipelines.knowledge.answer_quality report --run reports/answer_quality/NEW_RUN --output reports/answer_quality/NEW_REPORT
```

Sau khi khóa prompt, dùng cùng run với `--split validation --include-heldout`,
rồi `--split test --include-heldout` cho generate/judge. Không ghi đè báo cáo cũ;
mỗi lần tổng hợp dùng NEW_REPORT khác. Không tự triển khai candidate từ điểm
văn phong. Báo cáo phải trình bày cả giảm điểm, thiếu mẫu, lỗi giữ nội dung,
coverage thực và giới hạn dữ liệu; không ghép các thang chấm thành accuracy hệ thống.

`compare-renderers` giữ nguyên `summary.json` của lần đầu; khi chạy tiếp phần
chưa thử, ghi `summary_revision_<số ledger>.json` và CSV cùng revision. Không
thay input, model, prompt hoặc schema giám khảo khi tiếp tục một comparison.
HTTP client gửi User-Agent ứng dụng; các lượt 403 trước sửa vẫn giữ là thất bại.
Context judge rút gọn có thể bỏ mốc đỉnh còn đúng trong forecast gốc: phải đối
chiếu raw trước khi gọi một cảnh báo LLM là lỗi bịa số của hệ thống.
# Development repairs after a completed review

The v19 wording-only review completed 80/80 opinions but did not establish
acceptable quality. Preserve that run and its regressions. Subsequent repairs
use development examples only. `score-system --development-limit 16 --style-only`
selects the first development question per intent deterministically, pairs the
candidate with a frozen baseline, and locks the limit into configuration.
A positive limit cannot be combined with `--include-heldout`; it does not
relabel consumed validation/test questions as a new final test. Wording opinions
cover the flat body, excluding separate follow-up and collapsed reference fields.


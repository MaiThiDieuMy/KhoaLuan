# Cách đo và quyết định phát triển Weather + Agricultural RAG

G6.5 — đặc tả bộ đo và sửa kết luận công việc. Tài liệu này bổ sung kế hoạch chính;
không đổi kết quả lịch sử, không coi bài tự chấm là chuyên gia hay chứng minh ngoài ruộng.

## Thứ tự thực hiện và điểm dừng

1. **Đang làm: kết luận công việc/lời đáp.** Giữ cùng 24 ca đã lộ (19 work, 5 control),
   clocks, nguồn và Weather; đo tưới, phân, phun, gieo trước. Tiêu/thu/che/cấy báo riêng.
   Lỗi thực: hỏi giờ nhận cách tưới; gieo nhiều ngày chỉ thấy mưa đầu kỳ; dẫn bảng thiếu;
   nguồn đúng nhưng thêm việc không hỏi. Sửa tầng tạo packet/diễn đạt trước.
2. **Truy nguyên thiếu căn cứ.** Nếu nguồn có trong corpus nhưng không lấy được, đo
   retrieval/embedding/reranker. Nếu có trong kết quả nhưng mất trong packet, sửa selection.
   Nếu corpus không có, discovery → relevance → source validation, ưu tiên Việt Nam.
   Không yêu cầu mỗi tài liệu có đủ tuổi, nhiệt độ, độ ẩm và mọi thao tác; liên kết các
   tài liệu qua cây/gốc tuổi/giai đoạn/hệ trồng/đại lượng/phạm vi và kiểm xung đột.
3. **Thử một tầng mỗi lượt.** Khóa baseline/code/model/corpus/query/budget; thay riêng
   chunk hoặc embedding hoặc reranker hoặc generation. Đo cả tầng đó và lời đáp cuối.
   Tốt ở Recall mà lời đáp không khá hơn thì chưa tự thay cấu hình phục vụ.
4. **Kiểm toàn tuyến thực.** Trace xác nhận module nào thực sự chạy; kiểm câu trả lời,
   nguồn đọc thêm, lỗi, độ trễ, chi phí. Scorecard canonical không thay trace Hybrid.
5. **Weather tiếp tục độc lập.** Tái dùng cohort lịch sử và kết quả loss mưa đã đóng;
   không chạy training hoặc test lại chỉ vì đổi cách diễn đạt RAG. Mở thí nghiệm Weather
   mới khi có chẩn đoán validation, một giả thuyết và protocol phù hợp.

## Đo phần nào, bằng gì, trên dữ liệu nào?

| Tầng | Dữ liệu và đối chứng | Chỉ số; hướng tốt | Cách chấm và khi giữ thay đổi |
|---|---|---|---|
| Corpus/nhãn | Snapshot tài liệu, locator, phát biểu gốc; audit dữ liệu trước/sau | Coverage cây × công việc × vai trò, tỷ lệ có nguồn/định vị, mâu thuẫn; lỗi thấp hơn | Kiểm nguồn trực tiếp. Có nhiều trang hơn không tự là chất lượng hơn; thiếu chuẩn giai đoạn ghi thiếu. |
| Chunking | Cùng documents/questions; map evidence span gốc sang chunk của từng cấu hình | Evidence-span recall@budget, tỷ lệ giữ trọn điều kiện/ngoại lệ, token và độ trễ | Một chunk relevant nếu chứa bằng chứng đủ điều kiện của câu hỏi. Không tái dùng chunk-ID gold cũ khi chia lại chunk. |
| Embedding | Cùng chunks/corpus/query, recipe prefix/tokenizer/index params; BM25 và E5 hiện hành làm đối chứng | Recall@1…10, MRR, nDCG; thời gian index/query, RAM; cao về chất lượng/thấp về tài nguyên | Nhãn theo passage, chấm ngữ nghĩa và applicability; cosine lớn không là accuracy. Dùng song ngữ/diễn đạt khác/keyword thiếu làm nhóm phân tích, không tự suy model mới tốt. |
| Hybrid/RRF | BM25, dense, BM25+dense cùng candidate budget | Recall@K, nDCG@K, MRR, source diversity và sai crop/stage; latency | Báo phần tăng recall và nhiễu; thay rank fusion riêng. Không gộp corpus khác nhau thành ablation. |
| Reranking/Top-K | Cùng candidate pool, so trước/sau BGE; K=1…10; cùng token budget thêm một phép so riêng | P@K, Recall@K, nDCG, MRR, token/latency và chất lượng đáp án | Nếu reranker loại mất bằng chứng điều kiện, ghi failure. K loại vì trội kém đồng thời chất lượng/chi phí hoặc không cải thiện cuối, phải ghi lý do. Không mặc định K6 tối ưu. |
| Model sinh/diễn đạt | Cùng packet, prompt/schema theo thí nghiệm; model hiện hành đối chứng; lưu model ID/raw/errors | Rubric dưới đây, paired win/tie/loss, availability, latency p50/p95, tokens/cost nếu provider cung cấp | So cùng model khi đo prompt; thay model là thí nghiệm khác. Không chọn câu hay nhất từ nhiều lần sinh, không tính HTTP503 là lời khuyên sai. |
| Decision | Cùng cây/tuổi/clock/nguồn/Weather, full vs Weather-only vs RAG-only | Kết luận hợp lý có căn cứ, giữ điều kiện, đúng tuổi/time/unit; đổi quyết định dưới counterfactual | Đổi quyết định không tự là cải thiện. Cần expectation theo nguồn và manual review; test phần mềm riêng với tính đúng nông học. |
| Toàn hệ thống | Câu gửi thật qua tuyến định phục vụ; trace stage/model/snapshot; cùng cache policy | Rubric lời đáp, tỷ lệ trả lời hữu ích, lỗi nghiêm trọng, nguồn mở được, availability, p50/p95, cost | Chỉ nhận module đã chạy thật; báo cold/warm và lỗi. Không lấy 100% có citation làm 100% trả lời đúng. |
| Weather điểm | Cùng origin/valid_time/grid/lead/variable/unit/interval và reference; baseline B1/RAW/MOS hoặc baseline training tương thích | MAE, RMSE, signed Bias/abs(Bias), skill=1−loss_model/loss_baseline | Chia theo biến/hạn/mùa khi có. Chọn model trên validation, test sau khóa; reference trễ không biến thành zero error. |
| Weather mưa | Cùng interval và event threshold đã khóa, các ô hits/misses/false alarms/correct negatives | POD, FAR, CSI, ETS và prevalence; accuracy chỉ phụ | Không đổi ngưỡng sau xem test; FAR mẫu số 0 là unavailable. Tổng 6h không là cường độ hoặc giờ tạnh. |
| Weather xác suất | Chỉ khi có probability/quantile thật, cùng event contract | Brier/reliability; pinball/coverage/width; CRPS nếu đủ distribution | Không biến dự báo điểm thành xác suất. Thiếu đầu ra thì NOT_AVAILABLE. ERA5 retrospective khác operational IFS; không suy tương đương vì cùng ECMWF. |

Các tầng RAG tách retrieval và generation vì lỗi có thể ở hai tầng khác nhau,
phù hợp định hướng chẩn đoán của [RAGChecker, NeurIPS 2024](https://proceedings.neurips.cc/paper_files/paper/2024/hash/27245589131d17368cccdfa990cbf16e-Abstract.html).
Rubric ở đây là rubric của dự án, **không tuyên bố đã chạy RAGChecker**.
Cách tách sai số/skill của Weather đối chiếu [ECMWF verification](https://confluence.ecmwf.int/pages/viewpage.action?pageId=333775635).

Công thức khóa trước khi so cấu hình:

- P@K = số passage trực tiếp phù hợp (grade2) trong K hạng / K; trả thiếu K thì
  báo riêng số trả về, không tự đổi mẫu số để tăng điểm. Pool-Recall@K = số passage
  grade2 lấy được / tổng grade2 đã chấm trong pool; pool không exhaustive phải ghi rõ.
- MRR@K = trung bình nghịch đảo hạng passage grade2 đầu tiên (không có trong K là0),
  chỉ trên câu có nhãn dương phù hợp; câu không có bằng chứng đúng tách thành kiểm abstention.
- nDCG@K dùng gain `2^grade−1`, discount `log2(rank+1)` và IDCG từ pool đã chấm.
  IDCG=0 là unavailable, không thay bằng0 hoặc1. Báo số câu eligible cho từng metric.
- MAE = mean(abs(forecast−reference)); RMSE = sqrt(mean(error²)); Bias = mean(error).
  Skill =1−loss_model/loss_baseline, baseline loss0 thì unavailable. Không cộng score
  khác unit, lead hoặc mask. Với mưa: POD=H/(H+M), FAR=F/(H+F), CSI=H/(H+M+F),
  ETS=(H−Hr)/(H+M+F−Hr), Hr=(H+M)(H+F)/N; mẫu số0 là unavailable cùng contingency counts.

## Xây benchmark thế nào?

**Đã có, cần dùng đúng vai trò:** bộ 24 hiện tại là development regression; các bộ
50/55/60/100/300 và Weather có population khác nhau, không cộng cỡ mẫu. Nhãn AI lịch sử
không là expert gold. Kiểm manifest/overlap trước tái sử dụng; protocol mới không làm
nhãn cũ tự tương thích. Bộ 60 chất lượng retrieval có pool chưa chắc exhaustive: báo
pooled recall khi gold chỉ phủ pool; không coi passage chưa chấm là chắc chắn irrelevant.

**Bộ mở rộng đề xuất, CHƯA tạo hoặc chấm:** 200 slot = 4 công việc chính × 5 cây ×
10 nhóm tình huống. Các nhóm gồm hỏi nên làm, hỏi thời điểm, nhiều ngày mưa, nắng/RH,
gió/nhãn khi phù hợp, tuổi/gốc tuổi, gần thu hoạch, diễn đạt thiếu/không dấu, nguồn
mâu thuẫn/thiếu và hai việc phối hợp. Không ép tình huống vô nghĩa cho mọi công việc;
ghi thay thế và lý do trước khóa. Đây là thiết kế cân bằng, không đại diện tần suất thật.
Thiết kế này thay đề xuất 100 câu nghiệm thu *chưa được tạo* trong protocol baseline
04/12 cho vòng tiếp theo; không thay đổi bất kỳ bộ 100 câu lịch sử đã thực thi nào.
Số lượng đề xuất có thể sửa trước khi tạo/niêm phong, không sửa sau khi xem điểm test.

- Dùng câu hỏi từ nhật ký đã ẩn danh nếu có; phần chưa có mới do người biên soạn tạo.
  Ghi `REAL_USER`, `HUMAN_AUTHORED`, `AI_AUTHORED` riêng. Đổi vài từ không tạo mẫu độc lập.
- Mỗi case có crop/age/age_basis/method/clock/timezone/location; snapshot Weather
  provenance/interval/available_at; knowledge/corpus hashes; expected facts, permitted
  conclusions, unknowns, unacceptable inferences, source span/page/link và rationale.
- Gán nhãn passage 0=không phù hợp, 1=bối cảnh hữu ích, 2=bằng chứng trực tiếp giữ điều kiện.
  Phân biệt nguồn thiếu với lấy sai nguồn; relevance và authority/applicability khác nhau.
  Chấm pool BM25+dense+rerank và tìm tay để giảm pool bias; báo mức chưa chấm.
- Đề xuất chia 120 development/80 held-out **theo nhóm kịch bản**, không random các bản
  diễn đạt của cùng câu. Người giữ test niêm phong và chỉ mở sau khóa ứng viên. Hiện
  **chưa có 80 test mới được tạo/niêm phong**; tác giả đã đọc thì không gọi là blind test.
  Đánh giá generalization sang tài liệu mới cần source-held-out riêng, chưa có bằng chứng.
- Hai reviewer chấm độc lập khi có; đảo A/B, giấu phiên bản khi khả thi; ghi model/version,
  prompt/rubric/hash, nhãn từng người và bất đồng. AI-only ghi rõ, không giả chuyên gia.
  Chuyên gia nông học xác nhận source/threshold/safety khi có; người trồng kiểm hiểu và
  usefulness riêng. Chưa có họ tham gia thì kết luận giới hạn đúng phần đã làm.

## Chấm lời đáp cụ thể

`python -m pipelines.answer_benchmark freeze` xuất packet và mẫu chấm từ raw execution
đã khóa. Bảy tiêu chí: đúng yêu cầu, quan hệ Weather–công việc, hỗ trợ nguồn, đúng bối cảnh,
trọng tâm, dễ hiểu và giữ ràng buộc. `rubric.json` ghi anchor 0/1/2 từng tiêu chí.

Mỗi mục phải có `PASS=2`, `PARTIAL=1`, `FAIL=0`, hoặc `NOT_VERIFIABLE`/`NOT_APPLICABLE`
không số; quote nguyên văn, evidence IDs, lý do, reviewer/role/model và packet hash.
`score` kiểm đủ case × tiêu chí, không tự chấm ngữ nghĩa. `compare` từ chối đổi đầu vào,
rubric hoặc đơn vị lời đáp; tách model khác và ca thiếu. Báo số đạt trên mẫu đã chấm **và**
toàn bộ slot, không để thiếu API làm tỷ lệ đẹp lên. Số 0 không thay cho unavailable.
Không cộng bảy tiêu chí thành accuracy hệ thống; không dùng điểm dễ đọc che tư vấn sai.

**Gate phát triển:** baseline trước; cùng cohort; task_answer/weather_reasoning cần
cải thiện có review dẫn chứng, báo win/tie/loss từng họ; không thêm lỗi nghiêm trọng về
source/safety/context. Nếu số ca ít hoặc missing, kết luận exploratory và không khái quát.
Tiến tới serving còn cần kiểm tuyến thật, giải quyết lỗi quan trọng và người dùng xem
preview. Gate này là policy kỹ thuật, không ngưỡng khoa học hoặc bảo đảm năng suất.
Ước lượng uncertainty khi đủ mẫu dùng bootstrap theo nhóm câu/tình huống, Weather theo
origin/block, không iid từng cell/lead. Test cuối không dùng chọn K/model/threshold.

## Mỗi lượt phải lưu

Một report mới: protocol trước sửa/gửi, input/code/model hashes, môi trường/seed hoặc
NOT_AVAILABLE, predictions/raw/provider errors, bảng per-case/per-family, rubric/labels,
baseline/candidate comparison, regressions/missing, GO/NO-GO và dependency tiếp.
Giữ các report cũ bất biến. Weather theo `docs/weather/WEATHER_AI_RESEARCH_REPORTING.md`.
Không thay toàn bộ thành một lượt mới để được một bảng điểm đẹp.

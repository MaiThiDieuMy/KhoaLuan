# P4 — Hạn chế còn lại

1. Không có bộ nhãn do chuyên gia nông học phê duyệt, nhãn field outcome, độ ẩm vùng rễ hoặc lịch sử tưới. Vì vậy không thể chứng minh tính đúng/safety nông học của câu trả lời hay hiệu quả canh tác.
2. 14 facts publish chỉ gồm 3 AGE_SPECIFIC, 3 STAGE_SPECIFIC và 8 CROP_GENERAL. Không đủ evidence để trả lời lượng nước, bón phân, ngưỡng stress theo tuổi, hay tự hoãn tưới vì có mưa forecast.
3. A/B/C Gemini cùng cohort/snapshot chưa hoàn thành. Lỗi fallback Gemini cũ đã được sửa trong default/template, nhưng cần chạy một cohort có lưu đầy đủ ba output sau khi người vận hành xác nhận model/provider quota ổn định. Không suy ra RAG tốt hơn baseline.
4. P4 có hai trả lời Gemini hoàn chỉnh nhưng n=2 không đo được độ ổn định, timeout rate, chi phí hay latency percentile đáng tin cậy. `LLM_TIMEOUT` được kiểm tra bằng regression, chưa được cố tình ép trên provider live sau sửa.
5. MOS live trả `partial` cho cửa sổ đã gọi; đây không phải bằng chứng MOS hoàn chỉnh hay chính xác vận hành. P1/P2 vẫn tách TIGGE–ERA5 historical khỏi ECMWF Open Data vận hành.
6. Browser automation không có surface điều khiển an toàn trong phiên này; chỉ kiểm tra HTTP/SPA shell và build. Cần thực hiện `docs/manual_ui_checklist.md` trên trình duyệt dành riêng để nghiệm thu biểu đồ, loading/stale/error, citation và admin traces.
7. Thông báo về general fact hiện dùng gate xác định theo hợp đồng/chủ đề; đó là guard kỹ thuật, không thay thế review semantic bởi chuyên gia. Mọi mở rộng topic phải có test và evidence đã approve.
8. Khi `.env` có override `GEMINI_FALLBACK_MODELS`, operator phải rà lại giá trị đó. P4 không sửa `.env` hay đổi production setting.

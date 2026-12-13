/** Product wording only; provider IDs, source URLs and API provenance stay intact. */
export function weatherDisplayText(text: string): string {
  return text.replace(/Weather data by Open[-_\s]?Meteo(?:\.com)?/gi, "Dự báo theo giờ")
    .replace(/Open[-_\s]?Meteo(?:\.com)?/gi, "nguồn dự báo theo giờ");
}

/** Display old saved answers with the current vocabulary; source records stay intact. */
export function farmerText(text: string): string {
  const wording: Record<string,string> = {
    "Surface L8_neighbor/M0; trạng thái khởi tạo IFS; tham số xác suất đã khóa": "Bản dự báo xu hướng",
    "Weather AI": "bản dự báo", "Tổng mưa AI": "Tổng mưa dự báo", "điểm lưới AI": "điểm dự báo gần vườn",
    "RH suy từ T/Td": "Độ ẩm không khí", "Tốc độ gió 10 m suy từ u/v": "Tốc độ gió",
    "LLM_TIMEOUT: ": "", "LLM_PROVIDER_UNAVAILABLE: ": "", "Gemini": "Phần trả lời",
    "dữ liệu forecast": "bản dự báo", "mô hình đã hiệu chỉnh dự báo": "dự báo",
    "giữ unavailable": "chưa có ước tính", "cửa sổ": "khoảng thời gian",
  };
  return weatherDisplayText(Object.entries(wording).reduce((value,[from,to])=>value.split(from).join(to),text));
}

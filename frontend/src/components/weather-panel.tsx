import { useState } from "react";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { WeatherContext, WeatherValue } from "../types";
import { Card } from "./ui/card";
import { EmptyState } from "./status";

const formatDate = (value: string) => new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
const formatNumber = (value: number) => new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 }).format(value);

const targetLabels: Record<string, string> = {
  "2t": "Nhiệt độ không khí",
  "2d": "Nhiệt độ điểm sương",
  "10u": "Gió theo trục Đông – Tây",
  "10v": "Gió theo trục Bắc – Nam",
  tp: "Lượng mưa",
  ssr: "Bức xạ mặt trời",
  str: "Bức xạ nhiệt",
};

const statusLabels: Record<WeatherContext["status"], string> = {
  available: "Có dữ liệu",
  partial: "Có một phần dữ liệu",
  missing: "Chưa có dữ liệu",
  outside_service_area: "Ngoài khu vực phục vụ",
  stale: "Dữ liệu cần được cập nhật",
};

const statusNotes: Partial<Record<WeatherContext["status"], string>> = {
  partial: "Một số thông tin thời tiết trong khoảng bạn chọn hiện chưa sẵn sàng.",
  missing: "Chưa có dự báo phù hợp cho khoảng thời gian bạn chọn.",
  outside_service_area: "Vị trí này hiện nằm ngoài khu vực dự báo của hệ thống.",
  stale: "Dữ liệu này đã cũ, chỉ nên dùng để tham khảo.",
};

const coverageLabels: Record<WeatherContext["coverage"], string> = {
  complete: "Đủ cho khoảng đang xét",
  partial: "Có một phần cho khoảng đang xét",
  none: "Không có dữ liệu khớp khoảng đang xét",
};

function displayValue(value: WeatherValue): { number: number; unit: string } {
  if ((value.target === "2t" || value.target === "2d") && value.unit === "K") return { number: value.corrected_value - 273.15, unit: "°C" };
  if (value.target === "tp" && value.unit === "m") return { number: value.corrected_value * 1000, unit: "mm" };
  return { number: value.corrected_value, unit: value.unit };
}

export function WeatherPanel({ weather }: { weather: WeatherContext }) {
  const targets = [...new Set(weather.values.map((value) => value.target))];
  const preferredTarget = targets.includes("2t") ? "2t" : targets[0];
  const [selectedTarget, setSelectedTarget] = useState(preferredTarget);
  const target = targets.includes(selectedTarget) ? selectedTarget : preferredTarget;
  const values = weather.values.filter((value) => value.target === target);
  const data = values.map((value) => ({ time: formatDate(value.valid_time), value: displayValue(value).number }));
  const unit = values[0] ? displayValue(values[0]).unit : "";

  return <Card>
    <div className="flex flex-wrap items-start justify-between gap-2"><div><h2 className="font-semibold">Dự báo MOS nội bộ (mỗi 6 giờ)</h2><p className="text-sm text-slate-600">Trạng thái: {statusLabels[weather.status]} · {coverageLabels[weather.coverage]}</p>{weather.requested_start && weather.requested_end && <p className="mt-1 text-xs text-slate-500">Khoảng forecast đang đối chiếu: {formatDate(weather.requested_start)} – {formatDate(weather.requested_end)} (giờ Việt Nam)</p>}<p className="mt-1 text-xs text-slate-500">MOS không suy ra thời điểm theo giờ giữa hai mốc 6 giờ; forecast giờ được hiển thị riêng bên dưới.</p></div>{weather.run_time && <p className="text-xs text-slate-500">Bản forecast phát hành lúc: {formatDate(weather.run_time)}{weather.distance_km !== undefined ? ` · Điểm dự báo gần nhất cách ${weather.distance_km.toFixed(1)} km` : ""}</p>}</div>
    {statusNotes[weather.status] && <p className="mt-2 text-sm text-amber-800">{statusNotes[weather.status]}</p>}
    {!weather.values.length ? <div className="mt-4"><EmptyState title="Chưa có dự báo để hiển thị" detail="Hệ thống không tự ước đoán khi chưa có dữ liệu phù hợp." /></div> : <>
      <label className="mt-4 block text-sm font-medium">Thông tin thời tiết<select className="mt-1 w-full rounded-md border p-2 sm:max-w-sm" value={target} onChange={(event) => setSelectedTarget(event.target.value)}>{targets.map((item) => <option key={item} value={item}>{targetLabels[item] ?? "Thông tin thời tiết"}</option>)}</select></label>
      <div className="mt-4 h-56"><ResponsiveContainer><LineChart data={data}><XAxis dataKey="time" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} /><Tooltip /><Line dataKey="value" name="Dự báo" stroke="#047857" dot={false} /></LineChart></ResponsiveContainer></div>
      <p className="mt-2 text-xs text-slate-500">Biểu đồ hiển thị {targetLabels[target] ?? "thông tin thời tiết"}{unit ? ` (${unit})` : ""}.</p>
      <div className="mt-4 max-h-64 overflow-auto"><table className="w-full text-left text-sm"><thead className="sticky top-0 bg-white text-slate-500"><tr><th>Thời điểm dự báo</th><th>Thông tin</th><th>Dự báo</th><th>Khoảng tích lũy (nếu có)</th></tr></thead><tbody>{weather.values.map((value, index) => { const displayed = displayValue(value); return <tr key={`${value.target}-${value.valid_time}-${index}`} className="border-t"><td className="py-2">{formatDate(value.valid_time)}</td><td>{targetLabels[value.target] ?? "Thông tin thời tiết"}</td><td>{formatNumber(displayed.number)} {displayed.unit}</td><td className="text-xs text-slate-500">{formatDate(value.interval_start)} – {formatDate(value.interval_end)}</td></tr>; })}</tbody></table></div>
    </>}
  </Card>;
}

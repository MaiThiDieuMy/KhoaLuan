import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { HourlyWeatherContext, HourlyWeatherPoint } from "../types";
import { Card } from "./ui/card";
import { weatherDisplayText } from "../lib/farmer-language";
import { EmptyState } from "./status";

const timeFormat = (value: string) => new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
const number = (value: number | null | undefined, digits = 1) => value === null || value === undefined ? "Không có" : new Intl.NumberFormat("vi-VN", { maximumFractionDigits: digits }).format(value);

type Metric = { key: keyof HourlyWeatherPoint; label: string; unit: string; color: string };
const chartGroups: Array<{ title: string; metrics: Metric[] }> = [
  { title: "Nhiệt độ và độ ẩm", metrics: [{ key: "temperature_c", label: "Nhiệt độ", unit: "°C", color: "#ea580c" }, { key: "relative_humidity_percent", label: "RH", unit: "%", color: "#0284c7" }] },
  { title: "Mưa theo giờ", metrics: [{ key: "precipitation_mm", label: "Tổng mưa", unit: "mm", color: "#2563eb" }] },
  { title: "Gió 10 m", metrics: [{ key: "wind_speed_m_s", label: "Tốc độ gió", unit: "m/s", color: "#0f766e" }, { key: "wind_gust_m_s", label: "Gió giật", unit: "m/s", color: "#7c3aed" }] },
  { title: "Bức xạ, ET0 và VPD", metrics: [{ key: "shortwave_radiation_w_m2", label: "Bức xạ", unit: "W/m²", color: "#ca8a04" }, { key: "et0_mm", label: "ET0", unit: "mm", color: "#16a34a" }, { key: "vapour_pressure_deficit_kpa", label: "VPD", unit: "kPa", color: "#db2777" }] },
];

function MetricChart({ title, metrics, points }: { title: string; metrics: Metric[]; points: HourlyWeatherPoint[] }) {
  const data = points.map((point) => ({ time: timeFormat(point.valid_time), ...Object.fromEntries(metrics.map((metric) => [metric.key, point[metric.key] ?? null])) }));
  return <Card><h3 className="font-semibold">{title}</h3><div className="mt-3 h-52"><ResponsiveContainer><LineChart data={data}><XAxis dataKey="time" tick={{ fontSize: 10 }} minTickGap={36} /><YAxis tick={{ fontSize: 10 }} /><Tooltip /><>{metrics.map((metric) => <Line key={metric.key} type="monotone" dataKey={metric.key} name={`${metric.label} (${metric.unit})`} stroke={metric.color} dot={false} connectNulls={false} />)}</></LineChart></ResponsiveContainer></div></Card>;
}

function insightValue(values: Record<string, string | number | null>, key: string, suffix = "") { const value = values[key]; return typeof value === "number" ? `${number(value)}${suffix}` : value ?? "Không có"; }

export function HourlyWeatherPanel({ hourly }: { hourly: HourlyWeatherContext }) {
  const unavailable = !hourly.points.length;
  return <section className="space-y-4">
    <Card><div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="font-semibold">Dự báo theo giờ</h2><p className="mt-1 text-sm text-slate-600">Nguồn độc lập với MOS nội bộ · {hourly.hours_requested} giờ · múi giờ {hourly.timezone}</p></div><div className="text-right text-xs text-slate-500"><p>Trạng thái: {hourly.status} · cache: {hourly.cache_status}</p>{hourly.fetched_at && <p>Cập nhật: {timeFormat(hourly.fetched_at)}</p>}</div></div>
      {hourly.provider_latitude !== undefined && hourly.provider_longitude !== undefined && <p className="mt-3 text-xs text-slate-500">Điểm lưới nhà cung cấp: {hourly.provider_latitude.toFixed(4)}, {hourly.provider_longitude.toFixed(4)}; có thể khác nhẹ vị trí đã chọn.</p>}
      <p className="mt-2 text-xs text-slate-500"><a className="underline" href={hourly.provider_url} target="_blank" rel="noreferrer">Nguồn dữ liệu dự báo theo giờ</a>. Giá trị là dự báo, không phải quan trắc tại ruộng.</p></Card>
    {unavailable ? <Card><EmptyState title="Chưa có dự báo theo giờ" detail={weatherDisplayText(hourly.limitations.join(" ")) || "Hệ thống không ước đoán khi nguồn giờ không phản hồi."} /></Card> : <><div className="grid gap-4 xl:grid-cols-2">{chartGroups.map((group) => <MetricChart key={group.title} {...group} points={hourly.points} />)}</div>
      <Card><h3 className="font-semibold">Insight xác định từ forecast giờ</h3><p className="mt-1 text-xs text-slate-500">Các insight chỉ mô tả dữ liệu dự báo; không phải phân mức rủi ro theo tuổi cây.</p><div className="mt-3 grid gap-3 lg:grid-cols-2">{hourly.insights.map((insight, index) => <div className="rounded-md border border-slate-200 p-3 text-sm" key={`${insight.kind}-${index}`}><p className="font-medium">{weatherDisplayText(insight.title)}</p>{insight.interval_start && insight.interval_end && <p className="mt-1 text-xs text-slate-500">Ranh giới khoảng: {timeFormat(insight.interval_start)} – {timeFormat(insight.interval_end)}</p>}<p className="mt-1 text-slate-600">{weatherDisplayText(insight.summary)}</p>{insight.kind === "rain_event" && <p className="mt-2">Tổng mưa: {insightValue(insight.values, "total_precipitation_mm", " mm")} · Giờ lớn nhất: {insightValue(insight.values, "maximum_hourly_precipitation_mm", " mm")}</p>}{insight.kind === "temperature_extrema" && <p className="mt-2">Thấp nhất: {insightValue(insight.values, "minimum_c", " °C")} · Cao nhất: {insightValue(insight.values, "maximum_c", " °C")}</p>}{insight.kind === "et0_daily_total" && <p className="mt-2">{insightValue(insight.values, "date")}: {insightValue(insight.values, "et0_mm", " mm")}</p>}</div>)}</div></Card>
      <Card><h3 className="font-semibold">Bảng giờ và quy ước tích lũy</h3><p className="mt-1 text-xs text-slate-500">Mưa và ET0 là tổng của giờ liền trước; bức xạ là trung bình của giờ liền trước. Không cộng tổng mưa với rain/showers.</p><div className="mt-3 max-h-72 overflow-auto"><table className="w-full text-left text-xs"><thead className="sticky top-0 bg-white text-slate-500"><tr><th>Giờ</th><th>Nhiệt độ</th><th>Mưa tổng</th><th>RH / VPD</th><th>Gió / giật</th><th>Bức xạ</th><th>ET0</th></tr></thead><tbody>{hourly.points.map((point) => <tr className="border-t" key={point.valid_time}><td className="py-2">{timeFormat(point.valid_time)}</td><td>{number(point.temperature_c)} °C</td><td>{number(point.precipitation_mm)} mm</td><td>{number(point.relative_humidity_percent)}% / {number(point.vapour_pressure_deficit_kpa)} kPa</td><td>{number(point.wind_speed_m_s)} / {number(point.wind_gust_m_s)} m/s</td><td>{number(point.shortwave_radiation_w_m2)} W/m²</td><td>{number(point.et0_mm)} mm</td></tr>)}</tbody></table></div></Card></>}
    {(hourly.missing_variables.length > 0 || hourly.limitations.length > 0) && <Card><h3 className="font-semibold">Giới hạn nguồn giờ</h3>{hourly.missing_variables.length > 0 && <p className="mt-2 text-sm">Biến chưa có: {hourly.missing_variables.join(", ")}.</p>}<ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-600">{hourly.limitations.map((item) => <li key={item}>{weatherDisplayText(item)}</li>)}</ul></Card>}
  </section>;
}

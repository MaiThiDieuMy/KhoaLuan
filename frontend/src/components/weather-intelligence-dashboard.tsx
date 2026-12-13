import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  AlertTriangle, CalendarDays, ChartNoAxesCombined,
  Cloud, CloudRain, CloudSun, Droplets, Leaf,
  ExternalLink, MapPinned, Sun, ThermometerSun, Umbrella, Wind,
} from "lucide-react";
import {
  Bar, Cell, ComposedChart, ReferenceArea, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

import type { SelectedLocation } from "./location-picker";
import { AgriculturalChat } from "./agricultural-chat";
import { useFarm } from "../hooks/farm-context";
import {
  analyseWindow, dailyTrends, formatDashboardDay, formatDashboardTime, formatDashboardHour,
  hourlyTimeline, hourlyRainSeries, formatWeatherWindow, localDayKey, numberLabel, sixHourWindow, type DailyTrend, type DashboardRange,
} from "../lib/weather-dashboard";
import type { CropId, HourlyWeatherPoint, WeatherOverview } from "../types";

interface Props {
  overview: WeatherOverview;
  location: SelectedLocation;
  crop: CropId;
  cropAge?: number;
  growthStage: string;
  onCropChange: (crop: CropId) => void;
  onCropAgeChange: (age: string) => void;
  onEditLocation: () => void;
  range: DashboardRange;
  onRangeChange: (range: DashboardRange) => void;
  actorMode?: "admin";
}

const cropNames: Record<CropId, string> = {
  cai_xanh: "Cải xanh",
  ngo: "Ngò",
  cai_cuc: "Cải cúc",
  rau_muong: "Rau muống",
  xa_lach: "Xà lách",
};

function FarmCard({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`farm-card ${className}`}>{children}</section>;
}

function displayNumber(value: number | null | undefined, digits = 1): string {
  return numberLabel(value, digits).replace("Chưa có", "—");
}

function withinRequestedWindow(time: string, start?: string, end?: string): boolean {
  const instant = new Date(time).getTime();
  return (!start || instant >= new Date(start).getTime()) && (!end || instant <= new Date(end).getTime());
}

function weatherVisual(point?: HourlyWeatherPoint) {
  const code = point?.weather_code;
  const rain = (point?.precipitation_mm ?? 0) > 0 || (point?.rain_mm ?? 0) > 0 || (point?.showers_mm ?? 0) > 0;
  if (rain || (typeof code === "number" && code >= 51)) return { Icon: CloudRain, title: "Có mưa", className: "bg-sky-100 text-sky-700" };
  if (typeof code === "number" && code >= 3) return { Icon: Cloud, title: "Nhiều mây", className: "bg-slate-100 text-slate-600" };
  if (typeof code === "number" && code > 0) return { Icon: CloudSun, title: "Mây rải rác", className: "bg-amber-50 text-amber-600" };
  return { Icon: Sun, title: "Trời quang", className: "bg-amber-50 text-amber-600" };
}

function FarmMap({ location, onEditLocation }: { location: SelectedLocation; onEditLocation: () => void }) {
  const coordinate = `${location.latitude.toFixed(6)},${location.longitude.toFixed(6)}`;
  const embedUrl = `https://maps.google.com/maps?hl=vi&q=${encodeURIComponent(coordinate)}&z=14&output=embed`;
  const largerMapUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(coordinate)}`;

  return <FarmCard className="farm-map-card overflow-hidden p-0" >
    <div id="vi-tri" className="flex flex-wrap items-start justify-between gap-2 px-4 pt-4">
      <div><p className="farm-eyebrow">Vị trí đang xem</p><h2 className="farm-title">Bản đồ khu vườn</h2></div>
      <div className="flex shrink-0 gap-2"><button type="button" onClick={onEditLocation} className="inline-flex min-h-11 items-center rounded-lg border border-emerald-200 px-3 py-2 text-xs font-bold text-emerald-900 transition-colors hover:bg-emerald-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700">Đổi vị trí</button><a href={largerMapUrl} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-2 text-xs font-bold text-slate-700 transition hover:border-emerald-300 hover:text-emerald-800">Mở lớn <ExternalLink size={13} /></a></div>
    </div>
    <div className="mx-4 mt-3 h-44 overflow-hidden rounded-xl border border-slate-200 bg-slate-100">
      <iframe title={`Google Maps tại ${coordinate}`} src={embedUrl} className="h-full w-full border-0" loading="lazy" referrerPolicy="no-referrer-when-downgrade" />
    </div>
    <div className="flex items-center gap-2 px-4 py-3 text-sm text-slate-600"><MapPinned size={16} className="shrink-0 text-emerald-700" /><span className="truncate font-semibold text-slate-800">{location.label}</span></div>
    <p className="border-t border-slate-100 px-4 py-2 text-xs leading-5 text-slate-500">Tọa độ dự báo: {location.latitude.toFixed(6)}°N, {location.longitude.toFixed(6)}°E.</p>
  </FarmCard>;
}

function GardenSnapshot({ overview, points, crop, cropAge, growthStage, onCropChange, onCropAgeChange }: Pick<Props, "overview" | "crop" | "cropAge" | "growthStage" | "onCropChange" | "onCropAgeChange"> & { points: HourlyWeatherPoint[] }) {
  const hourly = overview.hourly;
  const label = !points.length ? "Ngày này chưa có dự báo theo giờ" : hourly.status === "available" ? "Dữ liệu giờ đã sẵn sàng" : hourly.status === "partial" ? "Dữ liệu giờ có giới hạn" : "Đang chờ dữ liệu dự báo";
  return <FarmCard className="farm-profile-card">
    <p className="farm-eyebrow">Tình trạng khu vườn</p>
    <h2 className="farm-title">Hồ sơ canh tác</h2>
    <p className="mt-2 text-xs leading-5 text-slate-600">Chọn rau và tuổi cây để trợ lý dùng đúng bối cảnh khi trả lời.</p>
    <div className="mt-4 grid gap-3 sm:grid-cols-2">
      <label className="block rounded-xl border border-[#dbe6d9] bg-[#f4f8f1] p-3 focus-within:border-emerald-600 focus-within:ring-2 focus-within:ring-emerald-100">
        <span className="flex items-center gap-2 text-xs font-semibold text-emerald-900"><Leaf size={17} aria-hidden="true" />Chọn rau</span>
        <select aria-label="Chọn rau" value={crop} onChange={(event) => onCropChange(event.target.value as CropId)} className="mt-3 w-full rounded-lg border border-[#b9d0ba] bg-white px-3 py-2 text-sm font-bold text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700">
          {(Object.entries(cropNames) as [CropId, string][]).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
      <label className="block rounded-xl border border-[#dbe6d9] bg-[#f7f7f3] p-3 focus-within:border-emerald-600 focus-within:ring-2 focus-within:ring-emerald-100">
        <span className="flex items-center gap-2 text-xs font-semibold text-slate-800"><CalendarDays size={17} className="text-amber-700" aria-hidden="true" />Tuổi cây (ngày)</span>
        <input aria-label="Tuổi cây (ngày)" type="number" min="0" step="1" inputMode="numeric" value={cropAge ?? ""} onChange={(event) => onCropAgeChange(event.target.value)} placeholder="Chưa rõ" className="mt-3 w-full rounded-lg border border-[#b9d0ba] bg-white px-3 py-2 text-sm font-bold text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700" />
      </label>
    </div>
    {growthStage && <p className="mt-3 text-xs text-slate-600">Giai đoạn đang dùng: <span className="font-semibold text-slate-800">{growthStage}</span></p>}
    <div className="mt-4 flex items-center gap-2 rounded-xl border border-slate-100 bg-slate-50 px-3 py-2.5 text-xs font-semibold text-slate-600"><span className={`size-2 rounded-full ${points.length && hourly.status === "available" ? "bg-emerald-500" : "bg-amber-500"}`} />{label}</div>
  </FarmCard>;
}

function ForecastSummary({ point, day }: { point?: HourlyWeatherPoint; day?: DailyTrend }) {
  if (!point) return <FarmCard className="farm-summary-card">
    <p className="farm-eyebrow">Tóm tắt ngày {day?.label ?? "đang xem"}</p>
    <h2 className="farm-title">{day?.source === "mos" ? "Dự báo MOS theo mốc 6 giờ" : "Chưa có dự báo theo giờ"}</h2>
    <p className="mt-3 text-sm leading-6 text-slate-600">Không có mốc giờ cho ngày này. Các giá trị dưới đây là tổng hợp từ nguồn {day?.source === "mos" ? "MOS" : "đang có"}, không suy ra thời tiết của một giờ cụ thể.</p>
    <div className="mt-5 grid grid-cols-2 gap-4 border-t border-slate-100 pt-4 text-sm text-slate-700">
      <div><span className="block text-xs text-slate-500">Nhiệt độ thấp nhất / cao nhất</span><strong>{displayNumber(day?.minTemperatureC, 0)}° / {displayNumber(day?.maxTemperatureC, 0)}°C</strong></div>
      <div><span className="block text-xs text-slate-500">Lượng mưa</span><strong>{displayNumber(day?.rainMm)} mm</strong></div>
    </div>
  </FarmCard>;
  const visual = weatherVisual(point);
  const { Icon } = visual;
  const wind = point?.wind_speed_m_s;
  const rainProbability = point?.precipitation_probability_percent;
  return <FarmCard className="farm-summary-card">
    <div className="flex items-start justify-between gap-3"><div><p className="farm-eyebrow">Tóm tắt thời tiết</p><h2 className="farm-title">{visual.title}</h2><p className="mt-1 text-xs text-slate-500">{point ? formatDashboardTime(point.valid_time) : "Chưa có mốc giờ để hiển thị"}</p></div><div className={`grid size-12 place-items-center rounded-2xl ${visual.className}`}><Icon size={27} /></div></div>
    <div className="mt-5 flex items-end gap-2"><span className="text-5xl font-bold tracking-[-0.08em] text-slate-900">{displayNumber(point?.temperature_c, 0)}</span><span className="mb-1 text-lg font-bold text-slate-500">°C</span></div>
    <div className="mt-5 grid grid-cols-2 gap-2 border-t border-slate-100 pt-4 text-sm">
      <div className="flex items-center gap-2 text-slate-600"><Droplets size={16} className="text-sky-600" /><span>Ẩm {displayNumber(point?.relative_humidity_percent, 0)}%</span></div>
      <div className="flex items-center gap-2 text-slate-600"><Wind size={16} className="text-slate-500" /><span>Gió {displayNumber(wind)} m/s</span></div>
      <div className="flex items-center gap-2 text-slate-600"><Umbrella size={16} className="text-sky-600" /><span>Mưa {displayNumber(rainProbability, 0)}%</span></div>
    </div>
  </FarmCard>;
}

function HourlyStrip({ points, selectedTime, selectedDay, onSelect }: { points: HourlyWeatherPoint[]; selectedTime?: string; selectedDay?: DailyTrend; onSelect: (point: HourlyWeatherPoint) => void }) {
  const shown = points;
  return <FarmCard className="p-0">
    <div id="du-bao" className="flex items-center justify-between px-5 pt-5"><div><p className="farm-eyebrow">Theo giờ · {selectedDay?.label ?? "Ngày đang xem"}</p><h2 className="farm-title">Diễn biến trong ngày</h2></div><span className="text-xs font-semibold text-slate-500">{shown.length ? `${shown.length} mốc giờ` : "Chưa có dữ liệu giờ"}</span></div>
    <div className="farm-hourly-strip px-5 py-5">
      {shown.map((point) => {
        const visual = weatherVisual(point); const { Icon } = visual; const active = point.valid_time === selectedTime;
        return <button key={point.valid_time} type="button" onClick={() => onSelect(point)} className={`farm-hour ${active ? "farm-hour-active" : ""}`} aria-pressed={active}>
          <span className="text-xs font-bold text-slate-500">{formatDashboardHour(point.valid_time)}</span>
          <span className={`my-3 grid size-9 place-items-center rounded-full ${visual.className}`}><Icon size={19} /></span>
          <strong className="text-base text-slate-900">{displayNumber(point.temperature_c, 0)}°</strong>
          <span className="mt-1 text-[11px] font-medium text-sky-700">{displayNumber(point.precipitation_probability_percent, 0)}% mưa</span>
        </button>;
      })}
       {!shown.length && <p className="py-5 text-sm text-slate-500">Ngày này chưa có dự báo theo giờ. Xem số liệu ngày từ MOS ở lịch thời tiết.</p>}
    </div>
  </FarmCard>;
}

function ForecastCards({ trends, selectedDate, onSelect }: { trends: DailyTrend[]; selectedDate?: string; onSelect: (date: string) => void }) {
  return <FarmCard>
    <div className="flex items-center justify-between"><div><p className="farm-eyebrow">Lịch thời tiết</p><h2 className="farm-title">Chọn ngày để xem</h2></div><CalendarDays className="text-emerald-700" size={21} /></div>
    <div className="mt-5 flex gap-3 overflow-x-auto pb-2" role="group" aria-label="Chọn ngày dự báo">
      {trends.map((day) => <button key={day.date} type="button" onClick={() => onSelect(day.date)} aria-pressed={selectedDate === day.date} className={`min-w-[9.5rem] flex-1 rounded-xl border p-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 focus-visible:ring-offset-2 ${selectedDate === day.date ? "border-emerald-700 bg-emerald-50" : "border-slate-200 bg-[#fcfdfb] hover:border-emerald-300 hover:bg-emerald-50/50"}`}>
        <span className="block text-xs font-bold capitalize text-slate-600">{day.label}</span><span className="mt-3 block text-xs font-semibold text-emerald-800">{day.source === "hourly" ? "Dự báo theo giờ" : "MOS · mốc 6 giờ"}</span>
        <span className="mt-3 block text-sm font-extrabold text-slate-900">{displayNumber(day.maxTemperatureC, 0)}° <span className="font-semibold text-slate-500">/ {displayNumber(day.minTemperatureC, 0)}°</span></span>
        <span className="mt-1 block text-xs font-semibold text-sky-700">{day.rainMm === null ? "Chưa đủ dữ liệu mưa ngày" : `${displayNumber(day.rainMm)} mm mưa · ${day.rainSource === "hourly" ? "theo giờ" : "MOS"}`}</span>
      </button>)}
      {!trends.length && <p className="text-sm text-slate-500">Chưa có chuỗi dự báo ngày.</p>}
    </div>
  </FarmCard>;
}

function GardenReadout({ selected }: { selected?: HourlyWeatherPoint }) {
  const values = [
    [ThermometerSun, "Nhiệt độ", selected?.temperature_c === null || selected?.temperature_c === undefined ? "—" : `${displayNumber(selected.temperature_c, 1)} °C`, "Tại mốc đang chọn", "text-orange-600", "bg-orange-50"],
    [Droplets, "Độ ẩm", selected?.relative_humidity_percent === null || selected?.relative_humidity_percent === undefined ? "—" : `${displayNumber(selected.relative_humidity_percent, 0)} %`, "Tại mốc đang chọn", "text-sky-600", "bg-sky-50"],
    [Wind, "Tốc độ gió", selected?.wind_speed_m_s === null || selected?.wind_speed_m_s === undefined ? "—" : `${displayNumber(selected.wind_speed_m_s, 1)} m/s`, "Tại mốc đang chọn", "text-slate-600", "bg-slate-100"],
    [Umbrella, "Lượng mưa", selected?.precipitation_mm === null || selected?.precipitation_mm === undefined ? "—" : `${displayNumber(selected.precipitation_mm)} mm`, "Theo khoảng giờ", "text-cyan-700", "bg-cyan-50"],
  ] as const;
  return <FarmCard>
    <p className="farm-eyebrow">Chỉ số ở mốc đã chọn</p><h2 className="farm-title">Đọc nhanh điều kiện ngoài vườn</h2>
    {!selected && <p className="mt-2 text-sm text-slate-500">Ngày này không có mốc giờ để đọc các chỉ số tức thời.</p>}
    <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {values.map(([Icon, label, value, note, color, background]) => <div key={label} className="flex items-center gap-3 rounded-xl border border-slate-100 p-3"><span className={`grid size-10 place-items-center rounded-xl ${background} ${color}`}><Icon size={20} /></span><div><p className="text-sm font-extrabold text-slate-900">{value}</p><p className="text-xs font-semibold text-slate-600">{label}</p><p className="mt-0.5 text-[11px] text-slate-400">{note}</p></div></div>)}
    </div>
  </FarmCard>;
}

function Assistant({ overview, location, crop, cropAge, growthStage, selected, selectedDay, actorMode }: Pick<Props, "overview" | "location" | "crop" | "cropAge" | "growthStage" | "actorMode"> & { selected?: HourlyWeatherPoint; selectedDay?: DailyTrend }) {
  const dayStart = selectedDay ? new Date(`${selectedDay.date}T00:00:00+07:00`) : undefined;
  const window = selected ? sixHourWindow(selected.valid_time) : dayStart ? { start: dayStart.toISOString(), end: new Date(dayStart.getTime() + 86400000).toISOString() } : undefined;
  const label = window ? `${formatDashboardTime(window.start)} – ${formatDashboardTime(window.end)}` : undefined;
  return <AgriculturalChat actorMode={actorMode} context={{ weather_mode: "current", crop, crop_age_days: cropAge, growth_stage: growthStage || undefined, location_label: location.label, latitude: location.latitude, longitude: location.longitude }} windowLabel={label}
    dashboardWindow={window ? { ...window, timezone: overview.hourly.timezone, label } : undefined} />;
}

function TechnicalCharts({ overview, points, selectedDate, actorMode }: { overview: WeatherOverview; points: HourlyWeatherPoint[]; selectedDate?: string; actorMode?: "admin" }) {
  const [showAnalysis, setShowAnalysis] = useState(false);
  const farm = useFarm();
  const turns = farm.chats[actorMode ?? "user"].turns;
  const last = turns[turns.length - 1];
  const analysis = last?.response.crop === farm.crop && last.context.latitude === farm.location.latitude && last.context.longitude === farm.location.longitude ? last.response.advisory_analysis : undefined;
  useEffect(() => setShowAnalysis(false), [selectedDate, farm.location.latitude, farm.location.longitude, farm.crop]);
  const timeline = useMemo(() => hourlyTimeline(points), [points]);
  const mosRows = useMemo(() => {
    const rows = new Map<string, { time: string; temperatureC: number | null; rainMm: number | null; rainStart?: string; rainEnd?: string }>();
    for (const value of overview.mos.values) {
      if (localDayKey(value.target === "tp" ? value.interval_start : value.valid_time) !== selectedDate) continue;
      const row = rows.get(value.valid_time) ?? { time: value.valid_time, temperatureC: null, rainMm: null };
      if (value.target === "2t") row.temperatureC = value.unit === "K" ? value.corrected_value - 273.15 : value.unit === "°C" ? value.corrected_value : null;
      if (value.target === "tp") {
        row.rainMm = value.unit === "m" ? value.corrected_value * 1000 : value.unit === "mm" ? value.corrected_value : null;
        row.rainStart = value.interval_start; row.rainEnd = value.interval_end;
      }
      rows.set(value.valid_time, row);
    }
    return [...rows.values()].sort((a, b) => a.time.localeCompare(b.time));
  }, [overview.mos.values, selectedDate]);
  const rows = points.length ? points.map((point) => ({
    time: point.valid_time, temperatureC: point.temperature_c ?? null, rainMm: point.precipitation_mm ?? null,
    rainStart: point.precipitation_interval_start, rainEnd: point.precipitation_interval_end,
  })) : mosRows;
  const source = points.length ? "Dự báo theo giờ · khoảng 1 giờ" : "MOS ECMWF · khoảng gốc của mô hình";
  const dayStart = selectedDate ? new Date(`${selectedDate}T00:00:00+07:00`) : undefined;
  const rainRows = showAnalysis && analysis ? analysis.hourly_intervals.map(p => ({ time: p.start_time, rainStart: p.start_time, rainEnd: p.end_time, rainMm: p.precipitation_mm, probability: p.precipitation_probability, source: p.source }))
    : dayStart && points.length ? hourlyRainSeries(overview.hourly.points, dayStart.toISOString(), new Date(dayStart.getTime() + 86400000).toISOString())
    : mosRows.filter(p => p.rainStart && p.rainEnd).map(p => ({ time: p.rainStart!, rainStart: p.rainStart!, rainEnd: p.rainEnd!, rainMm: p.rainMm, probability: null, source: "MOS ECMWF · khoảng nguồn" }));
  const highlighted = rainRows.filter(p => analysis && new Date(p.rainStart) >= new Date(analysis.weather_window.start) && new Date(p.rainEnd) <= new Date(analysis.weather_window.end));
  const selectedWindow = dayStart && points.length ? analyseWindow(points, dayStart.toISOString(), new Date(dayStart.getTime() + 86400000).toISOString()) : undefined;
  return <section className="weather-technical-charts rounded-2xl border border-slate-200 bg-white p-5" aria-label="Biểu đồ thời tiết trong ngày">
    <div className="flex flex-wrap items-start justify-between gap-2"><div><p className="farm-eyebrow">Diễn biến ngày đang chọn</p><h2 className="farm-title flex items-center gap-2"><ChartNoAxesCombined size={19} className="text-emerald-700" />Nhiệt độ và lượng mưa</h2></div><span className="text-xs text-slate-600">{source}</span></div>
    {rows.length ? <div className="mt-4 grid gap-5 lg:grid-cols-2">
      <div className="min-w-0"><h3 className="text-sm font-bold text-slate-800">Nhiệt độ (°C)</h3><div className="mt-2 h-56"><ResponsiveContainer width="100%" height="100%"><LineChart data={rows}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="time" tickFormatter={(value) => formatDashboardHour(value)} minTickGap={36} tick={{ fontSize: 11 }} /><YAxis unit="°" tick={{ fontSize: 11 }} /><Tooltip labelFormatter={(value) => `${formatDashboardTime(String(value))} · ${source}`} /><Line type="monotone" dataKey="temperatureC" name="Nhiệt độ" stroke="#b45309" strokeWidth={2.5} dot={false} connectNulls={false} /></LineChart></ResponsiveContainer></div></div>
      <div className="min-w-0" data-testid="hourly-rain-chart" data-interval-count={rainRows.length} data-highlight-count={highlighted.length}>
        <h3 className="text-sm font-bold text-slate-800">Lượng mưa và xác suất theo giờ</h3>
        {analysis && <div className="mt-2 text-xs leading-5 text-emerald-900"><p>Trợ lý phân tích: {formatWeatherWindow(analysis.weather_window.start, analysis.weather_window.end)}. Nền xanh đánh dấu khoảng trùng biểu đồ.</p><button type="button" aria-pressed={showAnalysis} onClick={() => setShowAnalysis(v => !v)} className="my-1 min-h-11 rounded-lg border border-emerald-200 px-3 py-2 font-semibold hover:bg-emerald-50 focus-visible:ring-2 focus-visible:ring-emerald-700">{showAnalysis ? "Xem mưa ngày đang chọn" : "Xem mưa khung giờ trợ lý"}</button></div>}
        <p className="mt-2 text-xs text-slate-600">Cột xanh: mm · Đường nâu: %</p>
        <div className="mt-2 h-64"><ResponsiveContainer width="100%" height="100%"><ComposedChart data={rainRows} margin={{ left: 0, right: 0, top: 12, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="time" tickFormatter={formatDashboardHour} minTickGap={28} tick={{ fontSize: 11 }} />
          <YAxis yAxisId="rain" unit=" mm" width={50} domain={[0, 'auto']} tick={{ fontSize: 10 }} /><YAxis yAxisId="probability" orientation="right" unit="%" width={42} domain={[0, 100]} tick={{ fontSize: 10 }} />
          {highlighted.length > 0 && <ReferenceArea yAxisId="rain" x1={highlighted[0].time} x2={highlighted[highlighted.length - 1].time} fill="#d1fae5" fillOpacity={0.55} />}
          <Tooltip content={({ active, payload }) => {
            const row = payload?.[0]?.payload as (typeof rainRows)[number] | undefined;
            return active && row ? <div className="max-w-64 rounded-xl border border-slate-200 bg-white p-3 text-xs leading-6 text-slate-800 shadow-sm" role="status"><strong>{formatWeatherWindow(row.rainStart, row.rainEnd)}</strong><p>Lượng mưa dự báo: {row.rainMm == null ? "Chưa có" : `${displayNumber(row.rainMm, 2)} mm`}</p><p>Xác suất mưa: {row.probability == null ? "Chưa có" : `${displayNumber(row.probability, 0)} %`}</p><p>Nguồn: {row.source}</p></div> : null;
          }} />
          <Bar yAxisId="rain" dataKey="rainMm" name="Lượng mưa dự báo" fill="#0284c7" maxBarSize={26} isAnimationActive={false}>{rainRows.map(row => <Cell key={row.time} fill={highlighted.includes(row) ? "#047857" : "#0284c7"} />)}</Bar>
          <Line yAxisId="probability" dataKey="probability" name="Xác suất mưa" stroke="#a16207" strokeWidth={2} dot={{ r: 2 }} connectNulls={false} isAnimationActive={false} />
        </ComposedChart></ResponsiveContainer></div>
        <details className="mt-2"><summary className="min-h-11 cursor-pointer py-3 text-xs font-semibold text-slate-700">Xem số liệu mưa từng khoảng</summary><div className="overflow-x-auto"><table className="w-full text-left text-xs leading-6" aria-label="Số liệu mưa theo giờ"><thead><tr><th>Khoảng giờ</th><th>mm</th><th>%</th></tr></thead><tbody>{rainRows.map(row => <tr key={row.time} className="border-t border-slate-100"><td>{formatWeatherWindow(row.rainStart, row.rainEnd)}</td><td>{row.rainMm == null ? "Thiếu" : displayNumber(row.rainMm, 2)}</td><td>{row.probability == null ? "Thiếu" : displayNumber(row.probability, 0)}</td></tr>)}</tbody></table></div></details>
      </div>
    </div> : <p className="mt-4 text-sm text-slate-600">Ngày này chưa có mốc dự báo để vẽ biểu đồ.</p>}
    <p className="mt-2 text-xs leading-5 text-slate-500">Cột mưa giữ nguyên khoảng tích lũy của nguồn. Dấu trống là dữ liệu thiếu; dữ liệu dự báo không phải quan trắc tại vườn.</p>
    <div className="mt-4 grid gap-4 border-t border-slate-100 pt-4 lg:grid-cols-3">
      {([ ["Độ ẩm không khí (%)", "humidityPercent", "#0891b2"], ["Bức xạ sóng ngắn (W/m²)", "solarRadiationWm2", "#d97706"], ["Gió ở 10 m (m/s)", "windSpeedMs", "#475569"] ] as const).map(([title, key, color]) => <div key={key} className="min-w-0 rounded-xl border border-slate-100 p-3"><h3 className="text-xs font-bold text-slate-800">{title}</h3><div className="mt-2 h-40">{timeline.length ? <ResponsiveContainer width="100%" height="100%"><LineChart data={timeline}><XAxis dataKey="time" tickFormatter={(value) => formatDashboardHour(value)} minTickGap={30} tick={{ fontSize: 10 }} /><YAxis tick={{ fontSize: 10 }} /><Tooltip labelFormatter={(value) => formatDashboardTime(String(value))} /><Line dataKey={key} stroke={color} dot={false} connectNulls={false} /></LineChart></ResponsiveContainer> : <p className="text-xs text-slate-500">Chưa có dữ liệu dự báo theo giờ cho chỉ số này.</p>}</div></div>)}
      <div className="lg:col-span-3 rounded-xl bg-slate-50 p-3 text-xs text-slate-600">Tổng mưa ngày: {selectedWindow?.rainTotalMm === null || selectedWindow?.rainTotalMm === undefined ? "chưa đủ khoảng giờ" : `${displayNumber(selectedWindow.rainTotalMm)} mm`}. Nguồn MOS có {overview.mos.values.length} giá trị trong khung đang tải.</div>
    </div>
  </section>;
}

export function WeatherIntelligenceDashboard({ overview, location, crop, cropAge, growthStage, onCropChange, onCropAgeChange, onEditLocation, range, onRangeChange, actorMode }: Props) {
  const points = useMemo(() => overview.hourly.points.filter((point) =>
    withinRequestedWindow(point.valid_time, overview.mos.requested_start, overview.mos.requested_end)
  ), [overview.hourly.points, overview.mos.requested_start, overview.mos.requested_end]);
  const mos = useMemo(() => ({ ...overview.mos, values: overview.mos.values.filter((value) =>
    withinRequestedWindow(value.valid_time, overview.mos.requested_start, overview.mos.requested_end)
  ) }), [overview.mos]);
  const trends = useMemo(() => dailyTrends(points, mos), [points, mos]);
  const { selectedDate, setSelectedDate, selectedTime, setSelectedTime } = useFarm();
  const activeDate = selectedDate && trends.some((day) => day.date === selectedDate) ? selectedDate : trends[0]?.date;
  const selectedDay = trends.find((day) => day.date === activeDate);
  const dayPoints = useMemo(() => points.filter((point) => localDayKey(point.valid_time) === activeDate), [points, activeDate]);
  useEffect(() => { if (dayPoints.length) setSelectedTime(current => dayPoints.some(item => item.valid_time === current) ? current : dayPoints[0]?.valid_time); }, [dayPoints]);
  const selected = dayPoints.find((point) => point.valid_time === selectedTime) ?? dayPoints[0];
  const selectDay = (date: string) => { setSelectedDate(date); setSelectedTime(points.find((point) => localDayKey(point.valid_time) === date)?.valid_time); };
  const today = new Intl.DateTimeFormat("vi-VN", { weekday: "long", day: "2-digit", month: "long", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date());
  const todayKey = localDayKey(new Date().toISOString());
  const tomorrowKey = localDayKey(new Date(Date.now() + 86400000).toISOString());
  const dayShortcuts = [{ label: "Hôm nay", date: todayKey }, { label: "Ngày mai", date: tomorrowKey }];

  return <div className="weather-dashboard min-w-0 space-y-5">
    <section className="flex flex-col justify-between gap-4 px-1 sm:flex-row sm:items-end">
      <div><p className="farm-eyebrow">Tổng quan</p><h1 className="page-title">Thời tiết tại khu vườn</h1><p className="mt-2 text-sm text-slate-600">{today} · Chọn ngày, rồi chọn mốc giờ để xem chi tiết</p></div>
      <div className="flex flex-wrap items-center gap-2" aria-label="Điều khiển thời tiết">
        <div className="flex w-full min-w-0 items-center gap-2"><MapPinned size={17} className="shrink-0 text-emerald-800" /><span className="min-w-0 flex-1 truncate text-sm font-semibold text-slate-700">{location.label}</span></div>
        <div className="flex rounded-xl border border-slate-200 bg-white p-1 shadow-sm" role="group" aria-label="Chọn ngày nhanh">{dayShortcuts.map((item) => <button key={item.date} type="button" aria-pressed={activeDate === item.date} disabled={!trends.some((day) => day.date === item.date)} onClick={() => selectDay(item.date)} className={`rounded-lg px-3 py-2 text-xs font-bold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 disabled:cursor-not-allowed disabled:opacity-40 ${activeDate === item.date ? "bg-emerald-800 text-white" : "text-slate-600 hover:bg-slate-50"}`}>{item.label}</button>)}</div>
        <div className="flex rounded-xl border border-slate-200 bg-white p-1 shadow-sm" role="group" aria-label="Khoảng dự báo">{(["3d", "7d", "15d"] as DashboardRange[]).map((item) => <button key={item} type="button" aria-pressed={range === item} onClick={() => onRangeChange(item)} className={`rounded-lg px-3 py-2 text-xs font-extrabold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 ${range === item ? "bg-emerald-800 text-white shadow-sm" : "text-slate-600 hover:bg-slate-50"}`}>{item === "3d" ? "3 ngày" : item === "7d" ? "7 ngày" : "15 ngày"}</button>)}</div>
      </div>
    </section>
    <ForecastCards trends={trends} selectedDate={activeDate} onSelect={selectDay} />
    <div className="farm-overview-grid grid items-stretch gap-5 xl:grid-cols-3"><GardenSnapshot overview={overview} points={dayPoints} crop={crop} cropAge={cropAge} growthStage={growthStage} onCropChange={onCropChange} onCropAgeChange={onCropAgeChange} /><ForecastSummary point={selected} day={selectedDay} /><FarmMap location={location} onEditLocation={onEditLocation} /></div>
    {overview.hourly.status !== "available" && <div className="flex gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950"><AlertTriangle className="mt-0.5 shrink-0" size={17} /><span>Dữ liệu dự báo theo giờ hiện chưa đầy đủ; các ô thiếu dữ liệu được hiển thị bằng dấu gạch ngang.</span></div>}
    <HourlyStrip points={dayPoints} selectedTime={selected?.valid_time} selectedDay={selectedDay} onSelect={(point) => setSelectedTime(point.valid_time)} />
    <GardenReadout selected={selected} />
    <Assistant overview={overview} location={location} crop={crop} cropAge={cropAge} growthStage={growthStage} selected={selected} selectedDay={selectedDay} actorMode={actorMode} />
    <TechnicalCharts overview={overview} points={dayPoints} selectedDate={activeDate} actorMode={actorMode} />
  </div>;
}

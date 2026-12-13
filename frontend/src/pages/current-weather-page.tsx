import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useOutletContext } from "react-router-dom";
import { Cloud, CloudLightning, CloudRain, HelpCircle, MapPin, Moon, RefreshCw, Snowflake, Sun } from "lucide-react";
import { CartesianGrid, ComposedChart, Bar, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { LocationPicker } from "../components/location-picker";
import { Card } from "../components/ui/card";
import { Button } from "../components/ui/button";
import { useFarm } from "../hooks/farm-context";
import { api } from "../services/api";
import { condition, dailySummary, HOUR_MS, hourlyTimeline, localTime, type HourRow } from "../lib/hourly-presentation";
import { SurfaceShadowPage } from "./surface-shadow-page";
import "../current-weather.css";
import { weatherDisplayText } from "../lib/farmer-language";
import { WeatherSelectionBar } from "../components/weather-selection";

const show = (value: number | null | undefined, digits = 1) => value == null ? "—" : new Intl.NumberFormat("vi-VN", { maximumFractionDigits: digits }).format(value);
function WeatherIcon({ code, time, size = 28 }: { code: unknown; time: number; size?: number }) {
  const hour = new Date(time + 7 * HOUR_MS).getUTCHours();
  const weather = condition(code, hour < 6 || hour >= 18);
  const Icon = { sun: Sun, moon: Moon, cloud: Cloud, rain: CloudRain, storm: CloudLightning, snow: Snowflake, unknown: HelpCircle }[weather.icon];
  return <Icon size={size} aria-label={weather.text} role="img" />;
}

const plots: { key: keyof HourRow; title: string; unit: string; color: string; second?: "gust"; description: string; domain?: [number, number] }[] = [
  { key: "temperature", title: "Nhiệt độ", unit: "°C", color: "#a44b26", description: "Nhiệt độ không khí ở độ cao 2 m." },
  { key: "rain", title: "Lượng mưa", unit: "mm/giờ", color: "#286b99", description: "Mỗi cột là lượng mưa trong giờ kết thúc tại mốc ghi trên trục." },
  { key: "humidity", title: "Độ ẩm không khí", unit: "%", color: "#286b99", domain: [0,100], description: "Độ ẩm tương đối ở độ cao 2 m." },
  { key: "wind", title: "Gió và gió giật", unit: "m/s", color: "#127154", second: "gust", description: "Đường liền: tốc độ gió 10 m. Đường đứt: gió giật." },
  { key: "solar", title: "Bức xạ mặt trời", unit: "W/m²", color: "#95631a", description: "Năng lượng nắng chiếu xuống, trung bình trong giờ trước mốc ghi. Không phải nhiệt độ hay phần trăm nắng." },
  { key: "cloud", title: "Mây che phủ", unit: "%", color: "#5c6b78", domain: [0,100], description: "Phần bầu trời dự kiến được mây che phủ." },
];

function HourlyPlot({ rows, plot, onSelect }: { rows: HourRow[]; plot: typeof plots[number]; onSelect: (row: HourRow) => void }) {
  const count = rows.filter(row => typeof row[plot.key] === "number").length;
  return <Card className="current-plot" data-testid={`hourly-chart-${plot.key}`}>
    <header><h3>{plot.title}</h3><span>{plot.unit}</span></header>
    {count ? <div className="current-chart" role="img" aria-label={`${plot.title}, ${plot.unit}. ${count}/${rows.length} mốc giờ có dữ liệu. Khoảng trống là dữ liệu thiếu.`}>
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={rows} margin={{ top: 12, right: 12, bottom: 6, left: -14 }} accessibilityLayer onClick={state => { const row=rows.find(item => item.time===Number(state?.activeLabel)); if(row?.point) onSelect(row); }}>
          <CartesianGrid vertical={false} stroke="#e2e9df" />
          <XAxis dataKey="time" type="number" domain={["dataMin","dataMax"]} ticks={rows.filter((_, index) => index % (rows.length <= 24 ? 6 : rows.length <= 72 ? 24 : 48) === 0 || index === rows.length-1).map(row => row.time)} interval="preserveStartEnd" tickFormatter={time => localTime(time, rows.length > 24)} minTickGap={20} tick={{ fontSize: 12, fill: "#526559" }} axisLine={false} tickLine={false} />
          <YAxis domain={plot.domain ?? ["auto","auto"]} tick={{ fontSize: 12, fill: "#526559" }} axisLine={false} tickLine={false} width={54} />
          <Tooltip labelFormatter={time => localTime(Number(time), true)} formatter={(value: number, name: string) => [show(value), `${name} (${plot.unit})`]} />
          {plot.key === "rain" ? <Bar dataKey="rain" name="Mưa" fill={plot.color} maxBarSize={16} isAnimationActive={false} /> : <Line type="linear" dataKey={plot.key} name={plot.title} stroke={plot.color} strokeWidth={2} dot={false} activeDot={{ r: 4 }} connectNulls={false} isAnimationActive={false} />}
          {plot.second && <Line type="linear" dataKey={plot.second} name="Gió giật" stroke={plot.color} strokeDasharray="4 4" dot={false} connectNulls={false} isAnimationActive={false} />}
        </ComposedChart>
      </ResponsiveContainer>
    </div> : <div className="current-chart current-empty">Chưa có số liệu {plot.title.toLocaleLowerCase("vi")} trong khoảng này.</div>}
    <p>{plot.description}</p><small>{count}/{rows.length} mốc giờ · nối thẳng các điểm có dữ liệu</small>
  </Card>;
}

export function CurrentWeatherPage() {
  const farm = useFarm();
  const queryClient = useQueryClient();
  const locationPickerRequest = useOutletContext<{ locationPickerRequest: number } | undefined>()?.locationPickerRequest ?? 0;
  const [editing, setEditing] = useState(false);
  const [savingLocation, setSavingLocation] = useState(false);
  const [locationError, setLocationError] = useState("");
  const locationPanel = useRef<HTMLElement>(null);
  useEffect(() => { if (locationPickerRequest > 0) setEditing(true); }, [locationPickerRequest]);
  useEffect(() => { if (editing) { locationPanel.current?.scrollIntoView({ block: "start" }); locationPanel.current?.querySelector("input")?.focus({ preventScroll: true }); } }, [editing]);
  async function saveLocation(location: typeof farm.location) {
    setSavingLocation(true); setLocationError("");
    try { const profile = await api.userUpdateProfile({ location }); queryClient.setQueryData(["user-me"],profile); farm.setLocation(location); setEditing(false); }
    catch (failure) { setLocationError(failure instanceof Error ? failure.message : "Chưa lưu được vị trí."); }
    finally { setSavingLocation(false); }
  }
  const [range, setRange] = useState(72);
  const hourly = useQuery({
    queryKey: ["garden-hourly", farm.location.latitude, farm.location.longitude],
    queryFn: ({ signal }) => api.weatherHourly(farm.location.latitude, farm.location.longitude, 168, signal),
    staleTime: 300_000, refetchInterval: 300_000, retry: 1,
  });
  const payload = hourly.data;
  // Bind the display clock to this fetched snapshot, not the browser's moving render clock.
  const fetched = hourly.dataUpdatedAt;
  const start = Math.floor(fetched / HOUR_MS) * HOUR_MS;
  const allRows = payload ? hourlyTimeline(payload.points, start, 168) : [];
  const rows = allRows.slice(0, range);
  const nearest = rows[0];
  const days = dailySummary(allRows);
  const stale = payload?.status === "stale" || (!!payload?.expires_at && Date.parse(payload.expires_at) < Date.now());
  const canSelect = !!payload?.fetched_at && !stale && ["available","partial"].includes(payload.status);
  function selectHour(row: HourRow) {
    if (!canSelect || !row.point) return;
    const begin = row.time-HOUR_MS;
    farm.setWeatherSelection({ mode:"open_meteo", latitude:farm.location.latitude, longitude:farm.location.longitude, snapshotAt:payload!.fetched_at,
      window:{ start:new Date(begin).toISOString(),end:new Date(row.time).toISOString(),label:`${localTime(begin,true)} – ${localTime(row.time,true)}`,timezone:"Asia/Ho_Chi_Minh" } });
  }
  function selectDay(date: string) {
    if (!canSelect) return;
    const begin=Date.parse(`${date}T00:00:00+07:00`);
    farm.setWeatherSelection({ mode:"open_meteo", latitude:farm.location.latitude,longitude:farm.location.longitude,snapshotAt:payload!.fetched_at,
      window:{start:new Date(begin).toISOString(),end:new Date(begin+24*HOUR_MS).toISOString(),label:`Ngày ${date.split("-").reverse().join("/")}`,timezone:"Asia/Ho_Chi_Minh"} });
  }
  const overview = <div className="current-weather" data-testid="hourly-dashboard">
    <div className="current-location"><div><MapPin size={18} aria-hidden="true" /><strong>{farm.location.label}</strong><span>{farm.location.latitude.toFixed(4)}°B, {farm.location.longitude.toFixed(4)}°Đ</span></div>
      <Button variant="outline" onClick={() => setEditing(!editing)} aria-expanded={editing}>{editing ? "Đóng vị trí" : "Đổi vị trí"}</Button></div>
    {editing && <section ref={locationPanel} className="current-location-panel"><Card className="motion-panel" aria-busy={savingLocation}><fieldset disabled={savingLocation}><LocationPicker onChange={location => { if (location) void saveLocation(location); }} /></fieldset>{savingLocation && <p role="status">Đang lưu vị trí vườn…</p>}{locationError && <p role="alert">{locationError}</p>}</Card></section>}
    <div className="current-source"><div><strong>Dự báo từng giờ</strong><p>Giờ Việt Nam (UTC+7) · Tối đa 168 giờ từ dữ liệu nguồn. Đây là dự báo, không phải số đo tại ruộng.</p>{payload?.fetched_at && <p>Nhận dữ liệu lúc {localTime(payload.fetched_at,true)} · {stale ? "Quá hạn cập nhật" : "Bản dữ liệu đang có"}</p>}</div>
      <Button variant="outline" disabled={hourly.isFetching} onClick={() => void hourly.refetch()}><RefreshCw size={16} aria-hidden="true" />{hourly.isFetching ? "Đang cập nhật…" : "Cập nhật"}</Button></div>
    {hourly.isPending && <Card role="status" className="current-empty">Đang lấy dự báo từng giờ cho vị trí đã chọn…</Card>}
    {hourly.isError && <Card role="alert">{hourly.error.message} <Button variant="outline" onClick={() => void hourly.refetch()}>Thử tải lại</Button></Card>}
    {payload && <>
      {(stale || payload.status !== "available") && <p className="current-alert" role="status">{stale ? "Bản dự báo giờ đã quá hạn cập nhật. Kiểm tra mốc thời gian trước khi sử dụng." : "Dữ liệu giờ chưa đầy đủ. Mục thiếu được giữ trống."}</p>}
      <div className="current-top-grid">
        <Card className="current-now"><div className="current-now-label"><span>Dự báo lúc {localTime(start, true)}</span><WeatherIcon code={nearest?.point?.weather_code} time={start} size={40} /></div>
          <div className="current-temperature">{show(nearest?.temperature)}<span>°C</span></div>
          <p>{condition(nearest?.point?.weather_code, new Date(start + 7 * HOUR_MS).getUTCHours() < 6 || new Date(start + 7 * HOUR_MS).getUTCHours() >= 18).text}</p>
          <dl className="current-metrics"><div><dt>Độ ẩm</dt><dd>{show(nearest?.humidity,0)} %</dd></div><div><dt>Gió 10 m</dt><dd>{show(nearest?.wind)} m/s</dd></div><div><dt>Mây che</dt><dd>{show(nearest?.cloud,0)} %</dd></div><div><dt>Xác suất mưa</dt><dd>{show(nearest?.probability,0)} %</dd></div></dl>
          <p className="current-caption">Mưa giờ {localTime(start - HOUR_MS)}–{localTime(start)}: <strong>{show(nearest?.rain)} mm</strong>. Xác suất mưa khác với lượng mưa.</p>
        </Card>
        <Card className="current-hours"><h2>24 giờ dự báo kế tiếp</h2><p>Cuộn ngang để xem từng giờ. Mưa và bức xạ tính cho giờ kết thúc tại mốc hiển thị.</p>
          <div className="current-hour-scroll" tabIndex={0} aria-label="Dự báo 24 giờ, cuộn ngang"><div className="current-hour-strip">{allRows.slice(0,24).map(row => <button type="button" key={row.time} disabled={!canSelect || !row.point} onClick={()=>selectHour(row)} aria-label={`Hỏi về giờ kết thúc lúc ${localTime(row.time,true)}, dự báo từng giờ`} aria-pressed={farm.weatherSelection?.mode==="open_meteo" && farm.weatherSelection.window.end===new Date(row.time).toISOString()}><time dateTime={new Date(row.time).toISOString()}>{localTime(row.time)}</time><WeatherIcon code={row.point?.weather_code} time={row.time} /><strong>{show(row.temperature)}°</strong><span>{show(row.rain)} mm</span><small>{show(row.probability,0)}% mưa</small></button>)}</div></div>
        </Card>
      </div>
      <Card className="current-days"><h2>Dự báo theo ngày</h2><p>Chọn ngày để hỏi về thời tiết và chăm sóc rau. Khoảng thấp–cao và tổng mưa chỉ tính từ các giờ thực có; ngày thiếu giờ có số đếm bên dưới.</p><div className="current-day-grid">{days.map(day => <button type="button" key={day.date} disabled={!canSelect} onClick={()=>selectDay(day.date)} aria-label={`Hỏi về ngày ${day.date}, dự báo từng giờ`}><h3>{new Intl.DateTimeFormat("vi-VN", { timeZone:"Asia/Ho_Chi_Minh", weekday:"short", day:"2-digit", month:"2-digit" }).format(new Date(`${day.date}T12:00:00+07:00`))}</h3><strong>{show(day.low)}° <span>–</span> {show(day.high)}°</strong><p>{show(day.rain)} mm mưa</p><small>Nhiệt: {day.temperatureCount}/24 giờ<br />Mưa: {day.rainCount}/24 giờ</small></button>)}</div></Card>
      <section id="du-bao" aria-labelledby="hourly-plots-heading"><div className="current-section-heading"><div><h2 id="hourly-plots-heading">Diễn biến thời tiết từng giờ</h2><p>Chạm vào một mốc để hỏi về thời tiết và chăm sóc rau. Khoảng trống trên biểu đồ là phần chưa có dữ liệu.</p></div><label>Khoảng hiển thị<select value={range} onChange={event => setRange(Number(event.target.value))}><option value={24}>24 giờ</option><option value={72}>72 giờ</option><option value={168}>168 giờ</option></select></label></div>
        <label className="mb-4 block text-sm font-semibold">Chọn giờ để hỏi (hoặc chạm vào biểu đồ)<select className="ml-2 min-h-11 max-w-full rounded-xl border bg-white px-3" aria-label="Chọn giờ dự báo để hỏi" disabled={!canSelect} value={farm.weatherSelection?.mode==="open_meteo" && allRows.some(row=>new Date(row.time).toISOString()===farm.weatherSelection?.window.end && farm.weatherSelection.window.start===new Date(row.time-HOUR_MS).toISOString()) ? farm.weatherSelection.window.end : ""} onChange={event=>{const row=allRows.find(item=>new Date(item.time).toISOString()===event.target.value);if(row)selectHour(row);}}><option value="">Chọn mốc giờ</option>{allRows.map(row=><option key={row.time} value={new Date(row.time).toISOString()} disabled={!row.point}>{localTime(row.time,true)}</option>)}</select></label>
        <WeatherSelectionBar showChatLink />
        <div className="current-plots mt-4">{plots.map(plot => <HourlyPlot key={plot.key} rows={rows} plot={plot} onSelect={selectHour} />)}</div>
      </section>
      <details className="current-data-table"><summary>Bảng số liệu từng giờ và thông tin nguồn</summary><p>Dự báo theo giờ · Nhận dữ liệu: {payload.fetched_at ? localTime(payload.fetched_at,true) : "chưa có mốc"}. Hết hạn: {payload.expires_at ? localTime(payload.expires_at,true) : "chưa có mốc"}.</p><p>Điểm nguồn: {payload.provider_latitude ?? "—"}°B, {payload.provider_longitude ?? "—"}°Đ. {weatherDisplayText(payload.limitations.join(" "))}</p>
        <div className="current-table-scroll" tabIndex={0}><table><caption>Dự báo theo giờ · UTC+7 · dấu — là giá trị thiếu</caption><thead><tr><th>Thời gian</th><th>Nhiệt °C</th><th>Mưa mm/giờ</th><th>Khả năng mưa %</th><th>Ẩm %</th><th>Gió m/s</th><th>Nắng W/m²</th><th>Mây %</th></tr></thead><tbody>{rows.map(row => <tr key={row.time}><th>{localTime(row.time,true)}</th>{[row.temperature,row.rain,row.probability,row.humidity,row.wind,row.solar,row.cloud].map((v,i) => <td key={i}>{show(v)}</td>)}</tr>)}</tbody></table></div><a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Nguồn dữ liệu dự báo theo giờ</a>
      </details>
    </>}
  </div>;
  return <SurfaceShadowPage current embedded gardenLocation={farm.location} overview={overview} selectionNotice={farm.weatherSelection?.mode === "ai_experimental" ? <WeatherSelectionBar showChatLink /> : undefined} onSelectAiWindow={selection=>farm.setWeatherSelection({mode:"ai_experimental",latitude:farm.location.latitude,longitude:farm.location.longitude,runId:selection.runId,window:selection.window})} />;
}

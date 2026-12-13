import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Card } from "../components/ui/card";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { AdvisoryAnswer } from "../components/advisory-answer";
import { api } from "../services/api";
import type { ChatResponse, CropId, DashboardTimeWindow } from "../types";
import "../surface-shadow.css";
import { GRIDS, TARGETS, TARGET_INFO, formatUtc, number, queryParams, segments, series, validateResponse,
  type Query, type SeriesRow, type ShadowResponse, type Target } from "../lib/surface-shadow";
import { localTime, nearestAiGrid } from "../lib/hourly-presentation";

function ForecastChart({ rows, target, compact = false, unit = TARGET_INFO[target].unit, onSelect }: { rows: SeriesRow[]; target: Target; compact?: boolean; unit?: string; onSelect?: (row: SeriesRow) => void }) {
  const container = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(540);
  const values = rows.flatMap((r) => [r.value, ...(r.quantiles ?? [])]).filter((v): v is number => v !== null);
  const hasValues = values.length > 0;
  useEffect(() => {
    if (!compact || !container.current || !hasValues) return;
    const node = container.current;
    const update = () => setWidth(Math.max(240, node.getBoundingClientRect().width));
    update(); const observer = new ResizeObserver(update); observer.observe(node);
    return () => observer.disconnect();
  }, [compact, hasValues]);
  const chartWidth = compact ? width : 920;
  if (!values.length) return <p className="shadow-empty">Biến này chưa có giá trị hợp lệ hoặc khoảng bất định để vẽ.</p>;
  const min = Math.min(...values); const max = Math.max(...values); const pad = (max - min) * .1 || 1;
  const lo = min - pad; const hi = max + pad;
  const right = compact ? chartWidth - 34 : 886;
  const x = (lead: number) => 68 + (lead - 6) / 354 * (right - 68);
  const y = (value: number) => 230 - (value - lo) / (hi - lo) * 194;
  const path = (rs: SeriesRow[], value: (r: SeriesRow) => number) => rs.map((r, i) => `${i ? "L" : "M"}${x(r.lead)},${y(value(r))}`).join(" ");
  return <div ref={container} className="shadow-chart" data-testid="forecast-chart">
    <svg viewBox={`0 0 ${chartWidth} 284`} role="img" aria-label={`${TARGET_INFO[target].name}, 60 bước sáu giờ; khoảng trống là dữ liệu thiếu. Đơn vị ${unit}`}>
      {[0, 1, 2, 3, 4].map((i) => { const v = lo + (hi - lo) * i / 4; return <g key={i}>
        <line x1="68" x2={right} y1={y(v)} y2={y(v)} stroke="#d8e1d7" />
        <text x="60" y={y(v) + 4} textAnchor="end">{new Intl.NumberFormat("vi-VN", { notation: "compact", maximumFractionDigits: 1 }).format(v)}</text>
      </g>; })}
      {segments(rows, (r) => r.quantiles !== null).map((rs, i) => <path key={`band${i}`} data-band="P10-P90"
        d={`${path(rs, (r) => r.quantiles![0])} ${rs.slice().reverse().map((r) => `L${x(r.lead)},${y(r.quantiles![2])}`).join(" ")} Z`}
        fill="#d8eadd" stroke="none" />)}
      {segments(rows, (r) => r.value !== null).map((rs, i) => <path key={`point${i}`} data-series="point" d={path(rs, (r) => r.value!)} fill="none" stroke="#127154" strokeWidth="2.4" />)}
      {segments(rows, (r) => r.quantiles !== null).map((rs, i) => <path key={`median${i}`} d={path(rs, (r) => r.quantiles![1])} fill="none" stroke="#526e91" strokeWidth="1.6" strokeDasharray="5 4" />)}
      {rows.filter((r) => r.value !== null).map((r) => <g key={r.lead}>{onSelect && <circle cx={x(r.lead)} cy={y(r.value!)} r="12" fill="transparent" className="cursor-pointer" onClick={()=>onSelect(r)}><title>Chọn khoảng 6 giờ kết thúc tại {localTime(r.validTime,true)}</title></circle>}<circle cx={x(r.lead)} cy={y(r.value!)} r="2" fill="#127154" pointerEvents={onSelect ? "none" : undefined}><title>{formatUtc(r.validTime)}: {number(r.value)} {unit}</title></circle></g>)}
      {(compact ? width < 420 ? [6,180,360] : [6,96,192,288,360] : [6,72,144,216,288,360]).map((lead) => <text key={lead} x={x(lead)} y="253" textAnchor="middle">+{lead} h</text>)}
      <text x="68" y="20">{unit}{["tp", "ssr", "str"].includes(target) ? " / khoảng 6 giờ" : ""}</text>
      <text x={compact ? chartWidth/2 : 478} y="278" textAnchor="middle">{compact ? "Số giờ từ lúc phát hành" : "Thời hạn từ giờ khởi tạo UTC (giờ)"}</text>
    </svg>
  </div>;
}

export function SurfaceShadowPage({ current = false, embedded = false, gardenLocation, overview, selectionNotice, onSelectAiWindow }: { current?: boolean; embedded?: boolean; gardenLocation?: { latitude: number; longitude: number }; overview?: ReactNode; selectionNotice?: ReactNode; onSelectAiWindow?: (selection: {runId:string;window:DashboardTimeWindow})=>void }) {
  const Main = embedded ? "div" : "main";
  const [query, setQuery] = useState<Query>({ runId: "", origin: "", grid: GRIDS[0].key });
  const [target, setTarget] = useState<Target>("2t");
  const [data, setData] = useState<ShadowResponse | null>(null);
  const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const [question,setQuestion] = useState(""); const [crop,setCrop] = useState<CropId>("cai_xanh");
  const [age,setAge] = useState(""); const [ageBasis,setAgeBasis] = useState("DAS");
  const [advice,setAdvice] = useState<ChatResponse | null>(null);
  const [conversation,setConversation] = useState<string>();
  const [runs,setRuns] = useState<{name:string;run:string;origin:string}[]>([]);
  const [adviceError,setAdviceError] = useState(""); const [adviceBusy,setAdviceBusy] = useState(false);
  const [loadedQuery,setLoadedQuery] = useState<Query | null>(null);
  const request = useRef<AbortController | null>(null);
  const results = useRef<HTMLHeadingElement | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    const controller=new AbortController();
    request.current?.abort(); setData(null); setLoadedQuery(null); setError(""); setBusy(false); setAdvice(null);
    const gardenGrid = gardenLocation ? nearestAiGrid(gardenLocation.latitude, gardenLocation.longitude) : '14,109';
    if (current && !gardenGrid) { setError("Vị trí này nằm ngoài phạm vi lưới Weather AI Bình Định cũ. Dự báo giờ phía trên vẫn dùng đúng vị trí đã chọn."); return () => controller.abort(); }
    void fetch(current ? '/api/weather/ai/current' : '/api/research/weather/surface15d/runs',{credentials:'include',signal:controller.signal,cache:'no-store'})
      .then(async response=>{const body=await response.json();if(!response.ok)throw new Error(typeof body.detail==='string' ? body.detail : 'Chưa đọc được danh sách Weather AI.');return body;})
      .then((catalog:{roles:Record<string,{last_run:string;last_issue:string}>})=>{
        if (controller.signal.aborted) return;
        const choices=Object.entries(catalog.roles).map(([name,r])=>({name,run:r.last_run,origin:r.last_issue}));
        setRuns(choices);
        if(choices.length){
          const choice=choices[choices.length-1];
          const next={runId:choice.run,origin:choice.origin,grid:current ? gardenGrid! : '14,109'};
          setQuery(next);
          if(current)void readQuery(next);
        }
      }).catch(error=>{if(!controller.signal.aborted)setError(error instanceof Error?error.message:'Chưa đọc được danh sách Weather AI.');});
    return ()=>controller.abort();
  },[current,gardenLocation?.latitude,gardenLocation?.longitude]);
  async function load(event: FormEvent) {
    event.preventDefault(); await readQuery(query, true);
  }
  async function readQuery(selected: Query, focusResults = !current) {
    request.current?.abort(); const controller = new AbortController(); request.current = controller;
    setError(""); setData(null); setLoadedQuery(null); setAdvice(null); setConversation(undefined); setAdviceError(""); setBusy(true);
    try {
      const endpoint=current ? '/api/weather/ai/forecast' : '/api/research/weather/surface15d';
      const response = await fetch(`${endpoint}?${queryParams(selected)}`, { signal: controller.signal, credentials: "include", cache: "no-store" });
      if (!response.ok) { const body=await response.json().catch(()=>({})); throw new Error(typeof body.detail==='string' ? body.detail : `Không đọc được forecast (HTTP ${response.status}). Không tự thay nguồn.`); }
      const next = validateResponse(await response.json(), selected);
      if (controller.signal.aborted) return;
      setData(next); if (focusResults) setTimeout(() => results.current?.focus({ preventScroll: true }), 0);
      setLoadedQuery({...selected});
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "Không đọc được forecast. Kiểm tra kết nối shadow API.");
    } finally { if (!controller.signal.aborted) setBusy(false); }
  }
  const rows = data ? series(data, target) : [];
  function selectAiWindow(row: SeriesRow) {
    if (!loadedQuery || !onSelectAiWindow) return;
    if (gardenLocation && loadedQuery.grid!==nearestAiGrid(gardenLocation.latitude,gardenLocation.longitude)) return;
    const start=new Date(Date.parse(row.validTime)-6*3_600_000).toISOString();
    onSelectAiWindow({runId:loadedQuery.runId,window:{start,end:row.validTime,label:`${localTime(start,true)} – ${localTime(row.validTime,true)}`,timezone:"Asia/Ho_Chi_Minh"}});
  }
  async function askReference(event:FormEvent) {
    event.preventDefault();setAdviceBusy(true);setAdviceError("");setAdvice(null);
    try {
      if(!loadedQuery) throw new Error("Cần đọc forecast trước khi hỏi tham khảo.");
      const parameters=queryParams(loadedQuery);
      const result=await api.chat({question,crop,rag_version:"v2",advisory_usage_mode:"reference",production_system:"upland",
        age_basis:ageBasis,crop_age_days:age===""?undefined:Number(age),weather_mode:current ? "ai_experimental" : "ai_retrospective",weather_run_id:loadedQuery.runId,
        latitude:Number(parameters.get('latitude')),longitude:Number(parameters.get('longitude')),
        dashboard_window:current ? undefined : {start:parameters.get('start')!,end:parameters.get('end')!,label:'Khoảng hồi cứu Weather AI đã chọn'},conversation_id:conversation});
      if(result.research_weather?.agronomic_use_allowed!==false)throw new Error("Phản hồi vượt gate nghiên cứu.");
      setAdvice(result);setConversation(result.conversation_id);
    } catch(e) {setAdviceError(e instanceof Error?e.message:"Không kết nối được nguồn kiến thức.");}
    finally {setAdviceBusy(false);}
  }
  const quantilesAvailable = rows.filter((r) => r.quantiles !== null).length;
  return <div className="shadow-page">
    <a className="shadow-skip" href="#shadow-main">Đến nội dung</a>
    {!embedded && <header className="shadow-topbar"><div><span className="shadow-brand">Nông trại</span><span className="shadow-environment">Weather AI nghiên cứu</span></div>
      <a href="/chat" className="inline-flex min-h-11 items-center text-sm font-semibold text-emerald-800 underline">Trở về hỏi đáp</a>
      <span className="shadow-status">{data?.mode === "retrospective" ? "Historical replay" : "Shadow"} · chỉ đọc</span></header>}
    <Main id="shadow-main" className={embedded ? "shadow-main" : "app-page shadow-main"}>
      <header className="shadow-heading"><h1 className="page-title">{current ? 'Dự báo thời tiết cho vườn' : 'Dự báo ERA5 hồi cứu 15 ngày'}</h1>
        <p>{current ? 'Xem diễn biến từng giờ, theo dõi những ngày sắp tới và hỏi về việc chăm sóc rau ngay từ khoảng thời gian bạn chọn.' : 'Surface L8_neighbor → M0 identity → bộ tham số xác suất đã khóa. 60 bước sáu giờ, 7 biến trên 18 điểm lưới Bình Định cũ.'}</p></header>
      {overview}
      {current && <header className="current-ai-heading"><h2>Xu hướng những ngày tới</h2><p>Mỗi mốc cách nhau 6 giờ, giúp bạn theo dõi đến 15 ngày từ lần cập nhật dự báo. Đây là bản dự báo riêng với phần từng giờ phía trên.</p><p>Bản dự báo này còn thử nghiệm. Hãy đối chiếu tình hình tại vườn trước khi quyết định chăm sóc cây.</p></header>}
      <div className="shadow-notice" role="note"><strong>{current ? 'Dùng bản dự báo gần nhất còn dữ liệu.' : 'Dữ liệu quá khứ · không phải dự báo cho hôm nay.'}</strong>
        {current ? 'Khi dữ liệu mới về chậm, hệ thống tiếp tục dùng bản trước trong phần thời gian còn bao phủ. Mốc phát hành luôn được giữ nguyên.' : 'Đọc trực tiếp forecast ERA5 đã nghiệm thu; không đổi thời gian quá khứ thành hiện tại.'}
        <p>Dự báo có thể sai lệch, đặc biệt với mưa lớn. Đối chiếu tình hình thực tế trước khi chăm sóc cây.</p>
        {!current && <a href="/weather" className="inline-flex min-h-11 items-center font-semibold underline">Về trang thời tiết</a>}
      </div>
      {!current && <Card aria-labelledby="query-heading" className="shadow-query-card">
        <details open={current ? undefined : true}>
        {current && <summary className="min-h-11 cursor-pointer py-3 font-semibold">Thông tin và lựa chọn bản Weather AI</summary>}
        <h2 id="query-heading">Chọn forecast đã lưu</h2>
        <label className="mt-4 block text-sm font-semibold">{current ? 'Forecast AI đã phát hành' : 'Run cuối của từng nhóm hồi cứu'}
          <select className="mt-2 min-h-11 w-full rounded-xl border border-emerald-200 bg-white px-3" value={runs.some(r=>r.run===query.runId)?query.runId:''} onChange={event=>{
            const choice=runs.find(r=>r.run===event.target.value);if(choice)setQuery(q=>({...q,runId:choice.run,origin:choice.origin}));
          }}><option value="">Chọn một run đã lưu</option>{runs.map(r=><option key={r.run} value={r.run}>{r.name} · {formatUtc(r.origin)}</option>)}</select>
        </label>
        <form onSubmit={load} className="shadow-query" aria-busy={busy}>
          <label>Mã forecast<Input required name="run_id" value={query.runId} onChange={(e) => setQuery({ ...query, runId: e.target.value })} autoComplete="off" spellCheck={false} /></label>
          <label>Giờ khởi tạo UTC<Input required name="origin" value={query.origin} onChange={(e) => setQuery({ ...query, origin: e.target.value })} placeholder="YYYY-MM-DDTHH:mm:ssZ" autoComplete="off" spellCheck={false} aria-describedby="utc-help" /></label>
          <label>Điểm lưới<select name="grid" value={query.grid} onChange={(e) => setQuery({ ...query, grid: e.target.value })}>
            {GRIDS.map((g) => <option key={g.key} value={g.key}>{g.lat}°B, {g.lon}°Đ</option>)}</select></label>
          <Button type="submit" disabled={busy} className="shadow-load">{busy ? "Đang đọc forecast…" : "Đọc forecast"}</Button>
        </form>
        <p id="utc-help" className="shadow-help">Dùng giờ UTC 00, 06, 12 hoặc 18; hệ thống đọc đủ 360 giờ từ origin. Thay lựa chọn rồi bấm Đọc forecast.</p>
        </details>
        <p role={error ? "alert" : "status"} className={error ? "shadow-error" : "shadow-help"}>{error || (busy ? "Đang kiểm tra dữ liệu và provenance…" : "")}</p>
      </Card>}
      {current && (busy || error) && <p role={error ? "alert" : "status"} className={error ? "shadow-error" : "shadow-help"}>{busy ? "Đang cập nhật bản dự báo…" : "Chưa đọc được dự báo cho vị trí này. Bạn có thể xem phần từng giờ phía trên và thử cập nhật lại sau."}</p>}
      {!data && !busy && !error && <div className="shadow-empty"><h2>{current ? 'Chưa có bản dự báo cho khoảng này' : 'Chưa chọn forecast'}</h2><p>{current ? 'Bạn có thể xem dự báo từng giờ phía trên và thử cập nhật lại sau.' : 'Nhập mã forecast và giờ khởi tạo đã lưu trong shadow ledger. Giá trị thời tiết và bất định chỉ hiện sau khi đọc được dữ liệu hợp lệ.'}</p></div>}
      {data && <>
        <section className="shadow-result-header" aria-labelledby="result-heading">
          <h2 id="result-heading" ref={results} tabIndex={-1}>{current ? 'Thời tiết tại điểm đã chọn' : `Forecast ${data.display_context.forecast_run_id}`}</h2>
          <p>{!current && `${data.display_context.source} / ${data.display_context.model_version} · `}Điểm dự báo {data.display_context.grid_latitude}°B, {data.display_context.grid_longitude}°Đ{current && " · Lưới gần vị trí vườn, không phải số đo tại ruộng."}</p>
          <dl className="shadow-metadata">
            <div><dt>{current ? "Phát hành (giờ Việt Nam)" : "Khởi tạo UTC"}</dt><dd>{current ? localTime(data.forecast_metadata.issue_time,true) : formatUtc(data.forecast_metadata.issue_time)}</dd></div>
            <div><dt>Nhận bản dự báo lúc</dt><dd>{current && data.forecast_metadata.available_at ? localTime(data.forecast_metadata.available_at,true) : formatUtc(data.forecast_metadata.available_at)}</dd></div>
            {current && <div><dt>Dự báo đến (giờ Việt Nam)</dt><dd>{localTime(new Date(Date.parse(data.forecast_metadata.issue_time)+360*3_600_000).toISOString(),true)}</dd></div>}
            {!current && <div><dt>Giá trị hợp lệ tại điểm này</dt><dd>{data.forecast_metadata.display_values}/420; loại QC: {data.forecast_metadata.excluded_qc_values}</dd></div>}
          </dl>
        </section>
        {current && onSelectAiWindow && <div className="space-y-3"><label className="text-sm font-semibold">Chọn khoảng thời gian để hỏi<select className="ml-2 min-h-11 max-w-full rounded-xl border bg-white px-3" aria-label="Chọn khoảng dự báo nhiều ngày để hỏi" defaultValue="" onChange={event=>{const row=series(data,"2t").find(r=>r.lead===Number(event.target.value));if(row)selectAiWindow(row);}}><option value="">Chọn khoảng 6 giờ</option>{series(data,"2t").map(row=><option key={row.lead} value={row.lead}>Đến {localTime(row.validTime,true)}</option>)}</select></label>{selectionNotice}</div>}
        {current ? <div className="current-ai-plots" aria-label="Biểu đồ xu hướng những ngày tới">{TARGETS.map(t => {
          const offset = t === "2t" || t === "2d" ? 273.15 : 0;
          const divisor = t === "ssr" || t === "str" ? 1_000_000 : 1;
          const presented = series(data,t).map(row => ({ ...row, value: row.value === null ? null : (row.value-offset)/divisor, quantiles: row.quantiles?.map(v => (v-offset)/divisor) as [number,number,number] | undefined ?? null }));
          const unit = offset ? "°C" : divisor > 1 ? "MJ/m²" : t === "10u" || t === "10v" ? "m/s" : TARGET_INFO[t].unit;
          return <Card key={t} className="shadow-forecast-card" data-testid={`ai-chart-${t}`}><h3 className="text-lg font-bold">{TARGET_INFO[t].name}</h3><ForecastChart rows={presented} target={t} compact unit={unit} onSelect={onSelectAiWindow ? selectAiWindow : undefined} /><p className="shadow-help">{t === "ssr" || t === "str" ? "Năng lượng bức xạ thuần tích lũy trong 6 giờ, khác đại lượng W/m² của dự báo giờ." : t === "10u" || t === "10v" ? "Thành phần gió có dấu chỉ hướng; không phải tổng tốc độ gió." : t === "tp" ? "Lượng mưa trên từng khoảng 6 giờ, không chia đều thành mưa giờ." : "Giá trị tại từng mốc 6 giờ."} Đường xanh là dự báo, dải nhạt là khoảng dao động tham khảo khi có; đường đứt là giá trị ở giữa khoảng dự báo. Thực tế vẫn có thể nằm ngoài dải này.</p></Card>;
        })}</div> : <Card className="shadow-forecast-card" aria-labelledby="chart-heading">
          <div className="shadow-targets" aria-label="Chọn biến khí tượng">{TARGETS.map((t) => <Button key={t} variant={target === t ? "primary" : "outline"} aria-pressed={target === t} onClick={() => setTarget(t)}>{t}</Button>)}</div>
          <div className="shadow-chart-heading"><h2 id="chart-heading">{TARGET_INFO[target].name}</h2><span>{rows.filter((r) => r.value !== null).length}/60 giá trị point hợp lệ</span></div>
          <div className="shadow-legend"><span><i className="shadow-legend-point" />Point forecast</span><span><i className="shadow-legend-band" />P10–P90: {quantilesAvailable ? `${quantilesAvailable}/60 khoảng` : "chưa có"}</span><span><i className="shadow-legend-median" />P50: {quantilesAvailable ? "đường đứt" : "chưa có"}</span></div>
          <ForecastChart rows={rows} target={target} />
          <p className="shadow-help">Khoảng trống là dữ liệu thiếu hoặc bị loại QC. Tích lũy giữ nguyên khoảng 6 giờ; STR có dấu. P10–P90 chưa phải khoảng đã được xác nhận độ bao phủ.</p>
          <details className="shadow-details"><summary>Xem bảng đủ 60 bước</summary><div className="shadow-table-scroll" tabIndex={0} aria-label="Bảng giá trị 60 leads, cuộn ngang nếu cần">
            <table><caption>{TARGET_INFO[target].name} · {TARGET_INFO[target].unit} · tất cả mốc UTC</caption><thead><tr><th scope="col">Hạn (h)</th><th scope="col">Valid time / interval</th><th scope="col">Point</th><th scope="col">P10</th><th scope="col">P50</th><th scope="col">P90</th></tr></thead>
              <tbody>{rows.map((r) => <tr key={r.lead}><th scope="row">+{r.lead}</th><td>{r.intervalStart !== r.validTime && <small>({formatUtc(r.intervalStart)},</small>}{formatUtc(r.validTime)}{r.intervalStart !== r.validTime ? "]" : ""}</td><td>{number(r.value)}</td>{[0, 1, 2].map((i) => <td key={i}>{number(r.quantiles?.[i] ?? null)}</td>)}</tr>)}</tbody></table></div></details>
        </Card>}
        <Card aria-labelledby="uncertainty-heading"><h2 id="uncertainty-heading">Khả năng có mưa</h2>
          <p className="shadow-help">{current ? 'Các khoảng dự báo và xác suất là ước tính; chỗ trống là phần chưa có dữ liệu, không có nghĩa là bằng không.' : data.uncertainty.values ? `Model bất định: ${data.uncertainty.model_version}. Mọi sản phẩm vẫn là nghiên cứu.` : "NOT_AVAILABLE — chưa có artifact xác suất/quantile gắn với forecast này."}</p>
          {data.uncertainty.values && <details className="shadow-details"><summary>Xem xác suất mưa 60 bước</summary><div className="shadow-table-scroll" tabIndex={0} aria-label="Bảng xác suất mưa"><table>
            <caption>Xác suất mưa trên mỗi khoảng 6 giờ, đơn vị %. Lượng dương có điều kiện: mm/6h.</caption><thead><tr><th scope="col">Hạn (h)</th><th scope="col">Có mưa</th>{[.1, 1, 5, 10].map((q) => <th scope="col" key={q}>Mưa từ {q} mm</th>)}<th scope="col">Mưa trung bình khi có mưa</th></tr></thead>
            <tbody>{rows.map((r) => <tr key={r.lead}><th scope="row">+{r.lead}</th><td>{number(r.rain?.rain_occurrence_gt0 == null ? null : r.rain.rain_occurrence_gt0 * 100)}</td>{[0, 1, 2, 3].map((i) => <td key={i}>{number(r.rain?.rain_exceedance[i] == null ? null : r.rain.rain_exceedance[i]! * 100)}</td>)}<td>{number(r.rain?.conditional_positive_mean ?? null)}</td></tr>)}</tbody></table></div></details>}
          <p className="shadow-help">Khả năng có mưa khác với lượng mưa. Các mức mưa trong bảng giúp bạn theo dõi dự báo; không dùng riêng chúng để quyết định tưới.</p>
        </Card>
        {data.derived && <Card><h2>Mưa, độ ẩm và gió</h2><p>Lượng mưa trong đúng các khoảng đầy đủ: {number(data.derived.rain_total_mm)} mm. Không phân bổ mưa từ một phần khoảng 6 giờ.</p>
          <p>{current ? 'Chưa tính được nhu cầu nước của cây. Có thể tham khảo nhiệt độ, độ ẩm, gió và mưa cùng tình hình thực tế tại vườn trước khi tưới.' : 'ET0: chưa có forcing được nghiệm thu. ETc: chưa có ET0 và Kc theo cây/giai đoạn đã xác minh. Không yêu cầu dữ liệu đất.'}</p>
          <details className="shadow-details"><summary>Độ ẩm và tốc độ gió theo thời gian</summary><div className="shadow-table-scroll"><table><thead><tr><th>Hạn (h)</th><th>Độ ẩm (%)</th><th>Gió 10 m (m/s)</th></tr></thead><tbody>{data.derived.values.map(r=><tr key={r.lead_hours}><td>+{r.lead_hours}</td><td>{number(r.relative_humidity_percent)}</td><td>{number(r.wind_speed_10m_m_s)}</td></tr>)}</tbody></table></div></details>
          <p className="shadow-help">Các giá trị giúp tham khảo diễn biến tại khu vực dự báo, không thay thế quan sát ở vườn.</p></Card>}
        <Card><h2>Tham khảo chăm sóc cây</h2><p>{current ? "Hỏi về cây và khoảng thời tiết đang xem." : "Hỏi theo cây trồng và thời tiết đang xem."} Hệ thống chỉ đưa thông tin chăm sóc có căn cứ; phần còn thiếu sẽ được nói rõ.</p>
          <form onSubmit={askReference} className="shadow-query shadow-care-form" aria-busy={adviceBusy}><label>Cây trồng<select name="crop" value={crop} onChange={e=>setCrop(e.target.value as CropId)}>{[["cai_xanh","Cải xanh"],["ngo","Ngò"],["cai_cuc","Cải cúc"],["rau_muong","Rau muống"],["xa_lach","Xà lách"]].map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
          <label>Tuổi cây đã biết<Input name="crop_age_days" type="number" min="0" max="3650" step="1" value={age} onChange={e=>setAge(e.target.value)} /></label>
          <label>Cách tính tuổi<select name="age_basis" value={ageBasis} onChange={e=>setAgeBasis(e.target.value)}><option value="DAS">Ngày sau gieo (DAS)</option><option value="DAT">Ngày sau trồng (DAT)</option><option value="DAC">Ngày sau cắt (DAC)</option></select></label>
          <label className="shadow-care-question">Câu hỏi<Input name="question" required value={question} onChange={e=>setQuestion(e.target.value)} /></label><Button type="submit" disabled={adviceBusy}>{adviceBusy?"Đang đọc…":"Đọc tham khảo"}</Button></form>
          <p className="shadow-help">Dành cho rau trồng cạn. Để trống tuổi khi chưa biết; hệ thống không tự đoán giai đoạn hoặc bổ sung tri thức còn thiếu.</p>
          {adviceError && <p role="alert">{adviceError}</p>}{advice && <div data-testid="research-advice"><AdvisoryAnswer result={advice} /><a className="mt-3 inline-block min-h-11 font-semibold text-emerald-800 underline" href="/conversations">Xem hội thoại đã lưu</a></div>}</Card>
        {!current && <details className="shadow-details shadow-provenance"><summary>Nguồn, calibration và giới hạn sử dụng</summary>
          <dl><dt>Contract</dt><dd>{data.contract}</dd><dt>Forecast SHA256</dt><dd>{data.forecast_metadata.forecast_sha256}</dd><dt>Thời điểm phục vụ</dt><dd>{formatUtc(data.forecast_metadata.served_cutoff)}</dd></dl>
          {data.uncertainty.calibration && Object.entries(data.uncertainty.calibration).map(([product, c]) => <p key={product}><strong>{product}</strong>: {c.method}, role {c.role}, {c.status}; model {c.source_model_version}.<br /><small>Parameters SHA256: {c.parameters_sha256}</small></p>)}
          <ul>{data.display_context.limitations.map((s) => <li key={s}>{s}</li>)}</ul>
        </details>}
      </>}
    </Main>
    {!embedded && <footer className="shadow-footer">Weather AI · chỉ đọc forecast đã lưu · không chuyển release production</footer>}
  </div>;
}

import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Clipboard, ExternalLink, RefreshCw } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../services/api";
import type { AdminDashboard as AdminDashboardData, DashboardChart, DashboardLogEntry, DashboardWindow, MlopsSummary, StorageSummary } from "../types";
import { AdminTabs, AdminTabPanel, AdminNotice, EmptyPanel, ErrorPanel, LoadingPanel, MetricTile, PageHeader, SectionHeading, StatusBadge, displayValue, formatAdminDate } from "./admin-ui";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { ResourceSummary, InfrastructurePanel, WorkersPanel, AITelemetry } from "./admin-observability";

const windows: { value: DashboardWindow; label: string }[] = [
  { value: "15m", label: "15 phút" }, { value: "1h", label: "1 giờ" },
  { value: "6h", label: "6 giờ" }, { value: "24h", label: "24 giờ" },
];
const chartColours = ["#167456", "#2c72aa", "#c18824", "#be5269", "#54798a"];
const seriesNames: Record<string,string> = { candidates:"Ứng viên", selected:"Bằng chứng chọn", "Windows CPU":"CPU Windows", "Windows RAM":"RAM Windows", "Disk read":"Đọc ổ đĩa", "Disk write":"Ghi ổ đĩa", timeout:"Hết thời gian chờ", rate_limit:"Giới hạn lượt gọi", provider:"Lỗi provider", Application:"Người dùng", Monitoring:"Quản trị và kiểm tra", "API CPU":"CPU API", "API RAM":"RAM API", weather:"Đọc Weather", hourly_weather:"Dự báo theo giờ", retrieval:"Truy xuất RAG", llm:"Diễn đạt bằng AI" };
const toolLabels: Record<string, string> = {
  grafana: "Grafana", prometheus: "Prometheus", logs: "Logs", alertmanager: "Alertmanager",
  minio: "MinIO Console", mlflow: "MLflow",
};

function formatNumber(value: number | null | undefined, digits = 0): string {
  return value === null || value === undefined || !Number.isFinite(value)
    ? "Chưa có dữ liệu"
    : value.toLocaleString("vi-VN", { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

function chartRows(chart: DashboardChart): { at: string; time: string; [series: string]: string | number | null }[] {
  const rows = new Map<string, { at: string; [series: string]: string | number | null }>();
  for (const series of chart.series) {
    for (const point of series.points) {
      const row = rows.get(point.at) ?? { at: point.at };
      row[series.name] = point.value;
      rows.set(point.at, row);
    }
  }
  return [...rows.values()].sort((left, right) => new Date(left.at).valueOf() - new Date(right.at).valueOf()).map((row) => ({
    ...row,
    time: new Date(String(row.at)).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" }),
  }));
}

const chartInfo: Record<DashboardChart["key"], { title: string; detail: string; unit: string }> = {
  host_cpu: {title:'CPU toàn máy Windows',detail:'Tỷ lệ bận trên toàn bộ CPU logic của máy; lấy từ agent chạy trên Windows.',unit:'%'},
  host_memory: {title:'RAM toàn máy Windows',detail:'Tỷ lệ RAM đã dùng tính từ bộ nhớ còn khả dụng, không phải RSS của API.',unit:'%'},
  host_network: {title:'Lưu lượng mạng của máy',detail:'Nhận và gửi theo từng giao diện, gồm cả mạng ảo nếu hệ điều hành có bộ đếm.',unit:'B/s'},
  host_disk: {title:'Đọc và ghi ổ đĩa',detail:'Tổng tốc độ I/O từ bộ đếm ổ đĩa vật lý của hệ điều hành.',unit:'B/s'},
  container_cpu: {title:'CPU từng dịch vụ Docker',detail:'CPU theo Docker CLI; có thể vượt 100% khi dùng nhiều lõi. Chọn dịch vụ để xem.',unit:'%'},
  container_memory: {title:'RAM từng dịch vụ Docker',detail:'Bộ nhớ Docker CLI Linux đã trừ cache; khác cách tính RSS của tiến trình API.',unit:'MiB'},
  rag_candidates: {title:'Ứng viên và bằng chứng RAG được chọn',detail:'Trung bình mỗi lượt đã quan sát, trước và sau chọn. Không đo mức liên quan hay độ đúng.',unit:'mục/lượt'},
  provider_errors: {title:'Lỗi Gemini theo nguyên nhân',detail:'Tốc độ lỗi provider đã ghi nhận; timeout và giới hạn lượt gọi được tách riêng.',unit:'lỗi/s'},
  provider_latency: {title:'Thời gian gọi Gemini p95',detail:'Ước lượng theo từng lần gọi provider, gồm lần thử lại; không là thời gian toàn câu hỏi.',unit:'s'},
  throughput: { title: "Lưu lượng yêu cầu", detail: "Tách yêu cầu sử dụng khỏi quản trị, kiểm tra dịch vụ và thu metric.", unit: "req/s" },
  latency: { title: "Độ trễ API", detail: "p50 và p95 ước lượng cho API người dùng; loại lượt giám sát.", unit: "s" },
  http_status: { title: "Mã phản hồi HTTP", detail: "Phản hồi của API người dùng theo nhóm mã HTTP.", unit: "req/s" },
  cpu: { title: "CPU của API", detail: "Số lõi CPU tiến trình API đang dùng; không phải CPU toàn máy.", unit: "lõi" },
  memory: { title: "RAM của API", detail: "Bộ nhớ thực RSS của tiến trình API, gồm mô hình được nạp.", unit: "MiB" },
  stage: { title: "Thời gian các bước hỏi đáp", detail: "Trung bình từng bước đã ghi nhận; không cộng thành thời gian một câu cụ thể.", unit: "s" },
};

function MetricChart({ chart }: { chart: DashboardChart }) {
  const [selected,setSelected]=useState('');
  const groupKey=chart.key==='host_network'?'interface':chart.key.startsWith('container_')?'service':null;
  const groups=groupKey?[...new Set(chart.series.map(s=>s.labels[groupKey]).filter(Boolean))].sort((a,b)=>{
    if(a==='backend')return -1;if(b==='backend')return 1;
    const total=(name:string)=>chart.series.filter(s=>s.labels[groupKey]===name).reduce((sum,s)=>sum+s.points.reduce((m,p)=>Math.max(m,p.value??0),0),0);
    return total(b)-total(a);
  }):[];
  const effective=selected==='*'?'*':groups.includes(selected)?selected:groups[0];
  const displayed=useMemo(()=>({...chart,series:groupKey&&effective!=='*'?chart.series.filter(s=>s.labels[groupKey]===effective):chart.series}),[chart,groupKey,effective]);
  const rows = useMemo(() => chartRows(displayed), [displayed]);
  const info = chartInfo[chart.key];
  const hasMeasurements=displayed.series.some(series=>series.points.some(point=>typeof point.value==='number'&&Number.isFinite(point.value)));
  return <Card className="monitor-chart min-h-[20rem] p-4 sm:p-5" data-chart={chart.key}>
    <SectionHeading title={info.title} detail={info.detail} />
    {groups.length>0&&<label className="obs-chart-group">{groupKey==='interface'?'Giao diện mạng':'Dịch vụ'}<select value={effective??''} onChange={event=>setSelected(event.target.value)} aria-label={`${info.title} — chọn nhóm`}>{groups.map(name=><option key={name} value={name}>{name}</option>)}<option value="*">Tất cả nhóm</option></select></label>}
    {!hasMeasurements ? <div className="mt-4"><EmptyPanel title="Chưa có mẫu đo trong khoảng này" detail="Không có metric phù hợp trong khoảng đã chọn; hệ thống không thay bằng số 0." /></div> : <div className="mt-4 h-60" aria-label={info.title}>
      <ResponsiveContainer width="100%" height="100%"><LineChart data={rows} margin={{ top: 10, right: 14, bottom: 0, left: 0 }}>
        <CartesianGrid stroke="#d9e5d6" strokeDasharray="3 3" />
        <XAxis dataKey="time" minTickGap={28} tick={{ fill: "#5b7065", fontSize: 11 }} />
        <YAxis domain={[0,"auto"]} width={52} tickFormatter={value=>Math.abs(value)>=1000000?`${(value/1000000).toFixed(1)}M`:Math.abs(value)>=1000?`${(value/1000).toFixed(1)}k`:String(value)} tick={{ fill: "#5b7065", fontSize: 11 }} />
        <Tooltip formatter={(value: number) => [`${formatNumber(value, 3)} ${info.unit}`, ""]} labelFormatter={(_, payload) => payload?.[0]?.payload?.at ? formatAdminDate(String(payload[0].payload.at)) : ""} />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        {displayed.series.map((series, index) => <Line key={series.name} type="linear" dataKey={series.name} name={seriesNames[series.name]??series.name} stroke={chartColours[index % chartColours.length]} strokeWidth={2} dot={series.points.filter(p=>p.value!=null).length===1?{r:3}:false} connectNulls={false} isAnimationActive={false} />)}
      </LineChart></ResponsiveContainer>
    </div>}
  </Card>;
}

const primaryServices = ["frontend", "backend", "postgres", "prometheus", "loki"];
const serviceNames: Record<string, string> = {
  frontend: "Trang web", backend: "API", postgres: "Cơ sở dữ liệu", prometheus: "Chỉ số Prometheus", loki: "Nhật ký Loki",
  qdrant: "Kho tìm kiếm Qdrant", minio: "Lưu trữ MinIO", mlflow: "MLflow", grafana: "Grafana", alertmanager: "Cảnh báo Alertmanager",
  "weather-scheduler": "Lịch cập nhật thời tiết", "admin-worker": "Bộ xử lý tác vụ", promtail: "Bộ thu thập log",
};

function ServiceLine({ service }: { service: AdminDashboardData["services"][number] }) {
  const healthy = ["ready", "reachable", "healthy"].includes(service.status);
  const label = healthy ? "Đang chạy" : service.status === "unavailable" ? "Không phản hồi" : service.status === "not_monitored" ? "Chưa có heartbeat" : service.status === 'stopped'?'Đã dừng':service.status==='degraded'?'Cần kiểm tra':service.status;
  return <details className="monitor-service" data-state={healthy?"healthy":service.status}><summary><span><strong>{serviceNames[service.id]??service.id}</strong><small>Kiểm tra {formatAdminDate(service.checked_at)}</small></span><span className={healthy?"text-emerald-800":service.status==="unavailable"?"text-rose-800":"text-amber-800"}>{label}</span></summary><p>{service.detail}</p></details>;
}

function Services({ services }: { services: AdminDashboardData["services"] }) {
  if (!services.length) return <EmptyPanel title="Chưa có kết quả kiểm tra dịch vụ" detail="Backend chưa trả về một snapshot dịch vụ cho lần làm mới này." />;
  const primary = primaryServices.map((id) => services.find((service) => service.id === id)).filter((service): service is AdminDashboardData["services"][number] => Boolean(service));
  const others = services.filter((service) => !primaryServices.includes(service.id));
  return <div><div>{primary.map((service) => <ServiceLine key={service.id} service={service} />)}</div>{others.length > 0 && <details className="mt-3 border-t border-[#e4ebe1] pt-3"><summary className="cursor-pointer text-sm font-semibold text-emerald-800">Dịch vụ và worker khác ({others.length})</summary><div className="mt-2">{others.map((service) => <ServiceLine key={service.id} service={service} />)}</div></details>}</div>;
}

function RecentOperations({ items }: { items: AdminDashboardData["recent_operations"] }) {
  if (!items.length) return <EmptyPanel title="Chưa có tác vụ được ghi nhận" detail="Tác vụ chỉ xuất hiện sau khi backend tạo và lưu operation thật." />;
  return <div className="overflow-auto rounded-lg border border-slate-200"><table className="admin-table min-w-[38rem]"><thead><tr><th>Tác vụ</th><th>Trạng thái</th><th>Thời điểm</th></tr></thead><tbody>{items.slice(0, 6).map((item) => <tr key={item.operation_id}><td><p className="font-medium text-slate-800">{item.operation_type}</p><p className="mt-1 font-mono text-xs text-slate-500">{item.operation_id}</p>{item.error_message && <p className="mt-1 text-xs text-rose-700">{item.error_message}</p>}</td><td><StatusBadge value={item.status} /></td><td>{formatAdminDate(item.created_at)}</td></tr>)}</tbody></table></div>;
}

function ForecastAndRag({ dashboard }: { dashboard: AdminDashboardData }) {
  const latest = dashboard.weather.latest_run ?? {};
  const consistency = dashboard.rag.consistency;
  return <section className="grid gap-4 xl:grid-cols-2">
    <Card className="p-4 sm:p-5"><SectionHeading title="Forecast mới nhất" detail="Thông tin từ PostgreSQL; không suy ra forecast đang phù hợp mọi yêu cầu hỏi đáp." />
      {Object.keys(latest).length === 0 ? <div className="mt-4"><EmptyPanel title="Chưa có forecast ready" detail="PostgreSQL chưa ghi nhận forecast có thể hiển thị trong snapshot này." /></div> : <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2"><div><dt>Run / phát hành</dt><dd>{formatAdminDate(typeof latest.run_time === "string" ? latest.run_time : undefined)}</dd></div><div><dt>Tuổi forecast</dt><dd>{dashboard.weather.freshness_hours == null ? "Chưa xác định" : `${formatNumber(dashboard.weather.freshness_hours, 1)} giờ`}</dd></div><div><dt>Nguồn</dt><dd>{displayValue(latest.source, "Chưa ghi nhận")}</dd></div><div><dt>Targets</dt><dd>{Array.isArray(latest.targets) ? latest.targets.join(", ") : "Chưa ghi nhận"}</dd></div></dl>}
    </Card>
    <Card className="p-4 sm:p-5"><SectionHeading title="Kho tri thức RAG" detail="Vector count chỉ dùng kết quả verifier đã lưu, không quét lại Qdrant khi giao diện polling." />
      <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2"><div><dt>Document ready</dt><dd>{formatNumber(dashboard.rag.documents_by_status.ready)}</dd></div><div><dt>archive_clean</dt><dd>{formatNumber(dashboard.rag.documents_by_scope.archive_clean)}</dd></div><div><dt>Consistency</dt><dd><StatusBadge value={consistency.status} /></dd></div><div><dt>Lần kiểm tra</dt><dd>{formatAdminDate(typeof consistency.checked_at === "string" ? consistency.checked_at : undefined)}</dd></div></dl>
    </Card>
  </section>;
}

export function StorageAndMLOps({ storage, mlops }: { storage?: StorageSummary; mlops?: MlopsSummary }) {
  return <section className="grid gap-4 xl:grid-cols-2">
    <Card className="p-4 sm:p-5"><SectionHeading title="Dữ liệu lưu trong MinIO" detail="Bảng dùng key được PostgreSQL tham chiếu và con trỏ hourly latest cố định; không quét bucket mỗi lần polling." action={storage?.console_url ? <a className="inline-flex min-h-9 items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-semibold text-slate-700 transition-colors hover:border-teal-600 hover:bg-teal-50 hover:text-teal-800" href={storage.console_url} target="_blank" rel="noreferrer">Mở MinIO Console<ExternalLink size={14} /></a> : undefined} />
      {!storage ? <div className="mt-4"><EmptyPanel title="Backend chưa trả inventory MinIO" detail="Hãy cập nhật cả backend và frontend cùng phiên bản; giao diện không tự đoán dữ liệu bucket." /></div> : <><dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2"><div><dt>Bucket cấu hình</dt><dd className="mt-1 break-all font-medium text-slate-900">{storage.bucket}</dd></div><div><dt>Khả năng truy cập</dt><dd className="mt-1"><StatusBadge value={storage.status} /></dd></div></dl><p className="mt-3 text-sm leading-5 text-slate-600">{storage.detail ?? "Chưa có chi tiết từ backend."}</p>{storage.references.length === 0 ? <div className="mt-4"><EmptyPanel title="Chưa có object được tham chiếu" detail="Không suy ra bucket rỗng: chỉ chưa có key nào được PostgreSQL trả về trong snapshot này." /></div> : <div className="mt-4 overflow-auto rounded-lg border border-slate-200"><table className="admin-table min-w-[38rem]"><thead><tr><th>Loại dữ liệu</th><th>Key tham chiếu</th><th>Key mới nhất</th></tr></thead><tbody>{storage.references.map((item) => <tr key={item.kind}><td className="font-medium text-slate-800">{item.kind}</td><td>{formatNumber(item.count)}</td><td className="max-w-[19rem] break-all font-mono text-xs text-slate-600">{item.latest_path ?? "Chưa ghi nhận"}</td></tr>)}</tbody></table></div>}<details className="mt-4 rounded-lg border border-slate-200 p-3 text-sm"><summary className="cursor-pointer font-medium text-slate-700">Cách mở và đọc dữ liệu</summary><p className="mt-2 leading-5 text-slate-600">Nút MinIO Console mở giao diện object storage trên cổng cấu hình. Đăng nhập bằng tài khoản MinIO trong file .env của máy, không phải thông tin được gửi vào frontend. Forecast raw/model input và file nguồn RAG là object; metadata, trạng thái và đường dẫn của chúng nằm ở PostgreSQL.</p></details></>}
    </Card>
    <Card className="p-4 sm:p-5"><SectionHeading title="Huấn luyện và quản lý model" detail="Chọn khoảng dữ liệu, xem số mẫu và đo ứng viên trước khi áp dụng." action={<Link to="/admin/model" className="inline-flex min-h-11 items-center gap-2 rounded-xl bg-emerald-800 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-emerald-900">Mở trang huấn luyện</Link>} />
      <p className="mt-4 text-sm leading-6 text-slate-600">Trang huấn luyện hiển thị dữ liệu đã tải, tập học, tập chọn model và tập kiểm tra. Bạn xác nhận để chạy; kết quả tốt hơn phải qua kiểm tra phát hành trước khi thay model.</p>
      <details className="mt-4"><summary className="cursor-pointer py-2 text-sm font-medium text-slate-600">Theo dõi kỹ thuật với MLflow</summary>
      {mlops?.mlflow_url && <a className="mt-3 inline-flex min-h-11 items-center gap-2 text-sm font-semibold text-emerald-800 hover:underline" href={mlops.mlflow_url} target="_blank" rel="noreferrer">Mở MLflow<ExternalLink size={14} /></a>}
      {!mlops ? <div className="mt-4"><EmptyPanel title="Backend chưa trả trạng thái MLOps" detail="Cần cập nhật backend cùng bản giao diện để phân biệt tracking, registry và artifact runtime." /></div> : <><dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2"><div><dt>MLflow tracking</dt><dd className="mt-1"><StatusBadge value={mlops.status} /></dd></div><div><dt>Release cấu hình</dt><dd className="mt-1 break-words font-medium text-slate-900">{displayValue(mlops.configured_release)}</dd></div><div><dt>Artifact runtime</dt><dd className="mt-1 break-words">{displayValue(mlops.runtime_source)}</dd></div><div><dt>Registry</dt><dd className="mt-1 break-words">{displayValue(mlops.registry_mode)}</dd></div></dl><p className="mt-3 text-sm leading-5 text-slate-600">{mlops.detail ?? "Chưa có chi tiết health từ backend."}</p><div className="mt-4 rounded-lg bg-slate-50 p-3 text-sm"><p className="font-medium text-slate-800">Quy trình hiện có</p><p className="mt-1 leading-5 text-slate-600">Verify kiểm tra artifact/contract và smoke inference; prepare/register/promote/rollback được ghi thành admin operation. Promote ledger không tự thay artifact mà ForecastImportPipeline đang nạp.</p>{mlops.last_release_operation && <p className="mt-2 text-xs text-slate-500">Tác vụ release gần nhất: {mlops.last_release_operation.operation_type} · {mlops.last_release_operation.status} · {formatAdminDate(mlops.last_release_operation.created_at)}</p>}</div></>}
      </details>
    </Card>
  </section>;
}

function Logs({ dashboard, enabled }: { dashboard: AdminDashboardData; enabled: boolean }) {
  const [level, setLevel] = useState<"error" | "all">("error");
  const [params] = useSearchParams();
  const traceId = params.get("trace_id")?.trim() || undefined;
  const query = useQuery({ queryKey: ["admin-dashboard-logs", dashboard.window.key, level, traceId], queryFn: () => api.adminLogs({ window: dashboard.window.key, level: traceId ? "all" : level, traceId }), enabled, retry: 1, staleTime: 8_000 });
  const items: DashboardLogEntry[] = query.data?.items ?? [];
  const copy = async (message: string) => { if (navigator.clipboard) await navigator.clipboard.writeText(message); };
  return <Card id="nhat-ky" className="scroll-mt-28 p-4 sm:p-5"><SectionHeading title="Nhật ký gần đây" detail={traceId ? `Đang lọc theo trace ${traceId}. Chỉ những dòng log có ID này mới xuất hiện.` : "Đọc từ Loki; mặc định chỉ xem log lỗi để tránh nhiễu bởi các request bình thường."} action={traceId ? <Link to="/admin/monitoring" className="text-sm font-semibold text-emerald-800 underline underline-offset-2">Bỏ lọc trace</Link> : <div className="flex rounded-lg bg-[#edf4e9] p-1" role="group" aria-label="Lọc nhật ký"><button type="button" onClick={() => setLevel("error")} aria-pressed={level === "error"} className={`rounded-md px-3 py-1.5 text-sm font-semibold ${level === "error" ? "bg-white text-emerald-900 shadow-sm" : "text-[#607369]"}`}>Lỗi</button><button type="button" onClick={() => setLevel("all")} aria-pressed={level === "all"} className={`rounded-md px-3 py-1.5 text-sm font-semibold ${level === "all" ? "bg-white text-emerald-900 shadow-sm" : "text-[#607369]"}`}>Tất cả</button></div>} />
    {query.isLoading ? <div className="mt-4"><LoadingPanel rows={2} /></div> : query.data?.status === "unavailable" ? <div className="mt-4"><EmptyPanel title="Không kết nối được nguồn log" detail={query.data.detail ?? "Loki chưa sẵn sàng hoặc chưa được cấu hình."} /></div> : !items.length ? <div className="mt-4"><EmptyPanel title={traceId ? "Không tìm thấy log cho trace" : level === "error" ? "Chưa ghi nhận log lỗi" : "Chưa có log phù hợp"} detail="Không có dòng log trong khoảng thời gian đang xem." /></div> : <div className="relative mt-4 max-h-80 overflow-auto rounded-lg border border-slate-200"><table className="admin-table min-w-[48rem]"><thead><tr><th>Thời gian</th><th>Dịch vụ</th><th>Nội dung</th><th><span className="sr-only">Sao chép</span></th></tr></thead><tbody>{items.map((item, index) => <tr key={`${item.timestamp_ns}-${index}`}><td className="whitespace-nowrap">{formatAdminDate(item.at)}</td><td>{item.service}</td><td className="max-w-[38rem] whitespace-pre-wrap break-words font-mono text-xs">{item.message}</td><td><button type="button" className="rounded p-1.5 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-600" title="Sao chép dòng log" aria-label="Sao chép dòng log" onClick={() => void copy(item.message)}><Clipboard size={15} /></button></td></tr>)}</tbody></table></div>}
  </Card>;
}

const alertDescriptions: Record<string,[string,string]> = {
  HostAgentDown:['Không đọc được agent máy','Kiểm tra tiến trình giám sát trên Windows và kết nối từ Prometheus.'],
  HostAgentStale:['Agent còn mở cổng nhưng số liệu đã cũ','Kiểm tra vòng lấy mẫu CPU/Docker và thời điểm cập nhật.'],
  DockerCollectionFailed:['Agent không đọc được Docker','Kiểm tra Docker Desktop và quyền đọc của agent.'],
  HostCpuHigh:['CPU Windows đang cao kéo dài','Đối chiếu CPU toàn máy với từng container và các tiến trình trên host.'],
  HostMemoryHigh:['RAM Windows gần đầy','Đối chiếu bộ nhớ khả dụng và RAM từng dịch vụ.'],
  HostDiskSpaceLow:['Ổ đĩa máy gần đầy','Kiểm tra dung lượng trống; trang giám sát không tự xóa dữ liệu.'],
  ContainerUnhealthy:['Container báo healthcheck lỗi','Mở bảng container và nhật ký dịch vụ để kiểm tra.'],
  ContainerRestartingFrequently:['Container khởi động lại nhiều lần','Đối chiếu số lần khởi động lại và nhật ký trong khoảng chọn.'],
  WorkerHeartbeatStale:['Worker đã mất heartbeat','Tiến trình từng hoạt động nhưng chưa gửi dấu hoạt động mới. Kiểm tra trước khi chạy lại.'],
  GeminiProviderTimeouts:['Có lượt gọi Gemini hết thời gian chờ','Xem thời gian provider, lỗi timeout và các lần hủy trong RAG/AI.'],
  RagEmptyRetrievals:['Nhiều lượt RAG không chọn được bằng chứng','Xem nguyên nhân truy xuất rỗng; đây không phải điểm độ đúng lời đáp.'],
  SurfaceAIForecastUnavailable:['Dự báo AI thiếu hoặc đã cũ','Bản dự báo có thể thiếu, không hợp lệ hoặc quá hạn theo cấu hình. Xem luồng Weather và thời điểm phát hành.'],
  SurfaceAIMaintenanceFailed:['Lượt xử lý Weather gặp lỗi','Kiểm tra bước IFS/ERA5 và lỗi đã ghi trong luồng Weather.'],
  SurfaceAIMaintenanceNotRunning:['Lượt cập nhật Weather đã lâu chưa chạy','Đối chiếu lần chạy gần nhất và lịch tác vụ trên máy vận hành.'],
  SurfaceERA5RequestWaiting:['Dữ liệu ERA5 đang chờ nguồn lâu','Kiểm tra yêu cầu đang chờ; tránh tạo yêu cầu tải trùng.'],
  BackendMetricsDown:['Mất kết nối chỉ số API','Prometheus không đọc được endpoint metric của backend.'],
  ApiServerErrors:['API xuất hiện nhiều lỗi máy chủ','Xem mã phản hồi và nhật ký trong khoảng đang chọn.'],
  ApiLatencyHigh:['Thời gian xử lý API đang cao','Đối chiếu biểu đồ thời gian, từng endpoint và các bước hỏi đáp.'],
  ForecastStale:['Dự báo đã vượt tuổi cho phép','Kiểm tra lịch nhập và thời điểm phát hành trong Dữ liệu thời tiết.'],
  WeatherImportFailed:['Có lượt nhập dự báo lỗi','Mở lịch sử nhập để đọc lỗi của từng lượt.'],
  WeatherImportStuck:['Lượt nhập dự báo đang kéo dài','Xem tiến độ và thời gian bắt đầu trước khi chạy lại.'],
  RagDocumentsProcessing:['Có tài liệu RAG đang xử lý lâu','Mở kho tri thức để kiểm tra tác vụ nhập hiện có.'],
  RagConsistencyFailed:['Đối chiếu kho RAG chưa đạt','Xem kết quả đối chiếu cơ sở dữ liệu và chỉ mục.'],
  RagConsistencyNotVerified:['Chưa có kết quả đối chiếu kho gần đây','Mở kho tri thức để xem thời điểm kiểm tra.'],
  SystemEvaluationFailed:['Lượt kiểm tra hệ thống chưa đạt','Mở báo cáo kiểm tra gần nhất để xem thành phần gặp lỗi.'],
  SystemEvaluationMissingOrStale:['Báo cáo kiểm tra hệ thống đã cũ hoặc còn thiếu','Kiểm tra lịch chạy và kết quả lần đo gần nhất.'],
  SystemEvaluationCodeChanged:['Mã hiện tại khác phiên bản đã đo','Cần đối chiếu bằng chứng kiểm tra với phiên bản đang chạy.'],
};

function EndpointTable({dashboard}:{dashboard:AdminDashboardData}) {
  const entries=dashboard.endpoints??[];
  const value=(v:number|null|undefined,digits=0)=>v==null?'—':formatNumber(v,digits);
  return <Card><SectionHeading title="API đang được sử dụng" detail="12 endpoint có nhiều yêu cầu nhất trong khoảng đang chọn; không gồm quản trị và kiểm tra dịch vụ."/>{!entries.length?<div className="mt-4"><EmptyPanel title="Chưa có mẫu yêu cầu người dùng" detail="Hãy chọn khoảng dài hơn hoặc xem lại sau khi có lượt sử dụng."/></div>:<div className="mt-4 overflow-x-auto"><table className="admin-table monitor-endpoints"><thead><tr><th>Endpoint</th><th>Yêu cầu</th><th>Trung bình (giây)</th><th>p95 (giây)</th><th>Lỗi 5xx</th></tr></thead><tbody>{entries.map(row=><tr key={row.method+row.route}><td><span className="monitor-method">{row.method}</span><code>{row.route}</code></td><td>{value(row.count)}</td><td>{value(row.mean_seconds,3)}</td><td>{value(row.p95_seconds,3)}</td><td>{value(row.errors)}</td></tr>)}</tbody></table></div>}</Card>;
}

function WeatherPipeline({dashboard}:{dashboard:AdminDashboardData}) {
  const surface=dashboard.surface;
  const forecast=surface?.forecast;
  const names:Record<string,string>={ifs:'Nhập IFS và tạo dự báo AI',era5:'Tải tham chiếu ERA5', 'era5-final':'Cập nhật ERA5 chính thức'};
  return <Card><SectionHeading title="Luồng Weather đang ghi nhận" detail="Trạng thái từ các lần chạy trên máy vận hành; không kích hoạt tác vụ khi làm mới." action={<Link to="/admin/weather" className="monitor-link">Mở Weather</Link>}/>
    {!surface||surface.status!=='available'?<div className="mt-4"><EmptyPanel title="Chưa đọc được trạng thái luồng AI" detail="Kho trạng thái chưa được cấu hình hoặc chưa truy cập được."/></div>:<>
      <div className="mt-4"><AdminNotice tone={forecast?.status==='FRESH'?'success':'warning'} title={forecast?.status==='FRESH'?'Đã có bản dự báo AI trong thời hạn':forecast?.status==='OLDER_FORECAST'?'Đang lưu một bản dự báo AI cũ':'Chưa đọc được bản dự báo AI hợp lệ'}><p>{forecast?.issue_time?`Phát hành ${formatAdminDate(forecast.issue_time)} · tuổi ${formatNumber(forecast.age_hours,1)} giờ.`:'Chưa đọc được thời điểm phát hành của bản hợp lệ.'} Lượt nhập hoàn tất và bản dự báo sử dụng được là hai trạng thái riêng.</p></AdminNotice></div>
      <div className="monitor-pipeline">{(surface.jobs??[]).map(job=>{
        const waiting=job.work_state==='WAITING',failed=job.status==='FAILED'||job.status==='TIMEOUT';
        const label=waiting?'Đang chờ nguồn':failed?'Có lỗi':job.status==='RUNNING'?'Đang xử lý':job.status==='PASS'?'Đã xong lượt xử lý':'Chưa có lượt chạy';
        return <article key={job.job} className="monitor-job" data-state={waiting?'waiting':failed?'failed':job.status==='PASS'?'done':'unknown'}><h3>{names[job.job]??job.job}</h3><p className="monitor-job-state">{label}</p><dl><div><dt>Bắt đầu</dt><dd>{formatAdminDate(job.started_at)}</dd></div><div><dt>Kết thúc</dt><dd>{formatAdminDate(job.finished_at)}</dd></div><div><dt>Thời gian lượt chạy</dt><dd>{job.seconds==null?'—':`${formatNumber(job.seconds,1)} giây`}</dd></div></dl><details><summary>Chi tiết trạng thái</summary><p>{job.result_status??job.status??'Chưa ghi nhận'}{job.error_type?` · ${job.error_type}`:''}{job.reason?` · ${job.reason}`:''}</p></details></article>;
      })}</div><p className="monitor-footnote">ERA5 đã lưu: {formatNumber(surface.era5_days)} ngày · ngày mới nhất: {surface.era5_latest_day??'—'}. Dấu hoạt động của bộ theo dõi: {formatAdminDate(surface.watcher?.heartbeat_at)}.</p>
    </>}
  </Card>;
}

function DashboardSkeleton() { return <div className="space-y-5"><LoadingPanel rows={3} /><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">{Array.from({ length: 5 }, (_, index) => <LoadingPanel key={index} rows={2} />)}</div></div>; }

export function AdminDashboard() {
  const [params] = useSearchParams();
  const traceId = params.get("trace_id");
  const [view,setView]=useState(traceId?"logs":"charts");
  useEffect(()=>{if(traceId)setView("logs");},[traceId]);
  const [windowKey, setWindowKey] = useState<DashboardWindow>(traceId ? "24h" : "1h");
  useEffect(() => { if (traceId) setWindowKey("24h"); }, [traceId]);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [refreshError,setRefreshError]=useState('');
  const [visible, setVisible] = useState(() => typeof document === "undefined" || document.visibilityState === "visible");
  const client = useQueryClient();
  useEffect(() => { const update = () => setVisible(document.visibilityState === "visible"); document.addEventListener("visibilitychange", update); return () => document.removeEventListener("visibilitychange", update); }, []);
  const query = useQuery({ queryKey: ["admin-dashboard", windowKey], queryFn: () => api.adminDashboard(windowKey), refetchInterval: (state) => autoRefresh && visible ? Math.min(60_000, 30_000 * (2 ** Math.min(state.state.fetchFailureCount, 2))) : false, refetchIntervalInBackground: false, staleTime: 8_000, retry: 1 });
  const refresh = async () => {
    try { const next=await api.adminDashboard(windowKey,true);client.setQueryData(["admin-dashboard",windowKey],next);setRefreshError(''); }
    catch { setRefreshError('Không kết nối được lần làm mới. Đang giữ thời điểm và số liệu của lần trước.'); }
  };
  if (query.isLoading && !query.data) return <DashboardSkeleton />;
  if (!query.data) return <div className="space-y-5"><PageHeader title="Giám sát hệ thống" description="Theo dõi chỉ số, dịch vụ, cảnh báo và nhật ký vận hành." /><ErrorPanel error={query.error} retry={() => void query.refetch()} /></div>;
  const dashboard = query.data;
  const summary = dashboard.summary;
  const selectedWindow = windows.find((item) => item.value === windowKey)?.label.toLowerCase() ?? windowKey;
  const chart = (key: DashboardChart["key"]) => dashboard.charts.find(item=>item.key===key)??{key,series:[]};
  return <div className="monitor-workspace space-y-5 pb-8">
    <PageHeader title="Giám sát hệ thống" description="Máy, container, worker, Weather và RAG/AI trong cùng một nơi." updatedAt={dashboard.generated_at} actions={<><div className="monitor-window" role="group" aria-label="Khoảng thời gian">{windows.map(item=><button key={item.value} type="button" onClick={()=>setWindowKey(item.value)} aria-pressed={windowKey===item.value}>{item.label}</button>)}</div><Button variant="outline" onClick={()=>setAutoRefresh(value=>!value)} aria-pressed={autoRefresh}>{autoRefresh?"Tự làm mới: bật":"Tự làm mới: tắt"}</Button><Button onClick={()=>void refresh()} disabled={query.isFetching}><RefreshCw size={16} className={query.isFetching?"animate-spin":""}/>Làm mới</Button></>}/>
    {(query.error||refreshError)&&<AdminNotice tone="warning" title="Đang hiển thị lần đo trước"><p>{refreshError||'Cập nhật mới thất bại. Kiểm tra thời điểm đo trước khi đọc số liệu.'}</p></AdminNotice>}
    {traceId&&<AdminNotice title="Đang kiểm tra một lượt hỏi đáp"><p>Mã {traceId} trong 24 giờ. <a href="#nhat-ky" onClick={()=>setView('logs')} className="underline">Đến nhật ký</a></p></AdminNotice>}
    {dashboard.prometheus.status!=='connected'&&<AdminNotice tone="warning" title="Chưa đọc được nguồn chỉ số"><p>{dashboard.prometheus.detail??'Prometheus chưa kết nối. Các chỉ số thiếu được để trống.'}</p></AdminNotice>}
    {Boolean(dashboard.prometheus.query_errors?.length)&&<AdminNotice tone="warning" title="Một số nhóm chỉ số chưa đọc được">Các nhóm còn lại vẫn hiển thị theo nguồn đã đọc. <details><summary>Nhóm truy vấn gặp lỗi</summary><p>{dashboard.prometheus.query_errors?.join(', ')}</p></details></AdminNotice>}
    <section className="monitor-kpis">
      <MetricTile label="Yêu cầu người dùng" value={formatNumber(summary.requests)} note={`Trong ${selectedWindow}; không gồm quản trị/kiểm tra.`}/>
      <MetricTile label="Tốc độ yêu cầu" value={summary.request_rate_per_second==null?'—':`${formatNumber(summary.request_rate_per_second,3)} /giây`} note={summary.active_requests==null?'Chưa đo số yêu cầu đang xử lý.':`${formatNumber(summary.active_requests)} yêu cầu đang xử lý.`}/>
      <MetricTile label="Thời gian xử lý p95" value={summary.p95_seconds==null?'—':`${formatNumber(summary.p95_seconds,3)} giây`} note={summary.p50_seconds==null?'Chưa có mẫu thời gian gần đây.':`p50: ${formatNumber(summary.p50_seconds,3)} giây`}/>
      <MetricTile label="Lỗi máy chủ 5xx" value={formatNumber(summary.errors_5xx)} note={summary.error_rate_5xx==null?'Chưa xác định tỷ lệ lỗi.':`${formatNumber(summary.error_rate_5xx*100,2)}% yêu cầu người dùng.`} tone={summary.errors_5xx&&summary.errors_5xx>0?'danger':'default'}/>
      <MetricTile label="CPU API" value={summary.api_cpu_cores==null?'—':`${formatNumber(summary.api_cpu_cores,3)} lõi`} note="Tài nguyên của tiến trình API."/>
      <MetricTile label="RAM API" value={summary.api_memory_mib==null?'—':`${formatNumber(summary.api_memory_mib,0)} MiB`} note={summary.api_uptime_seconds==null?'Bộ nhớ thực RSS.':`API đã chạy ${formatNumber(summary.api_uptime_seconds/3600,1)} giờ.`}/>
    </section>
    <AdminTabs id="monitoring" label="Nội dung giám sát" value={view} onChange={setView} tabs={[{id:'charts',label:'Tổng quan'},{id:'infrastructure',label:'Máy và container'},{id:'workers',label:'Worker và hàng đợi'},{id:'flows',label:'Weather'},{id:'ai',label:'RAG và AI'},{id:'services',label:'Dịch vụ và cảnh báo',count:dashboard.alerts.length},{id:'logs',label:'Nhật ký'},{id:'data',label:'Dữ liệu và model'}]}/>
    <AdminTabPanel id="monitoring" value="infrastructure" active={view}><InfrastructurePanel source={dashboard.infrastructure} charts={<section className="monitor-charts">{(['host_cpu','host_memory','host_network','host_disk','container_cpu','container_memory'] as const).map(key=><MetricChart key={key} chart={chart(key)}/>)}</section>}/></AdminTabPanel>
    <AdminTabPanel id="monitoring" value="workers" active={view}><WorkersPanel dashboard={dashboard}/></AdminTabPanel>
    <AdminTabPanel id="monitoring" value="ai" active={view}><AITelemetry dashboard={dashboard} charts={<section className="monitor-charts">{(['stage','rag_candidates','provider_errors','provider_latency'] as const).map(key=><MetricChart key={key} chart={chart(key)}/>)}</section>}/></AdminTabPanel>
    <AdminTabPanel id="monitoring" value="charts" active={view}>
      <ResourceSummary source={dashboard.infrastructure} onOpen={setView}/>
      <section className="monitor-charts">{(['throughput','latency','cpu','memory']as const).map(key=><MetricChart key={key} chart={chart(key)}/>)}</section>
      <p className="monitor-footnote">Số liệu từ Prometheus · {formatAdminDate(dashboard.window.start)} – {formatAdminDate(dashboard.window.end)} · mỗi điểm {dashboard.window.step_seconds} giây. Tổng yêu cầu đến backend, kể cả quản trị/kiểm tra: {formatNumber(summary.all_requests)}. p95 được ước lượng từ các nhóm thời gian đo, không phải thời gian của mọi lượt.</p>
      <EndpointTable dashboard={dashboard}/>
    </AdminTabPanel>
    <AdminTabPanel id="monitoring" value="flows" active={view}>
      <section className="ops-summary-grid"><MetricTile label="Lượt gửi hỏi đáp" value={formatNumber(summary.chat_requests)} note={`POST hỏi đáp trong ${selectedWindow}.`}/><MetricTile label="Yêu cầu Weather" value={formatNumber(summary.weather_requests)} note="Lượt đọc API thời tiết; không là số lần chạy mô hình."/><MetricTile label="Truy xuất RAG đã ghi nhận" value={formatNumber(summary.rag_queries)} note={summary.rag_empty==null?'Chưa có thống kê kết quả rỗng.':`${formatNumber(summary.rag_empty)} lượt không chọn được bằng chứng.`}/></section>
      <WeatherPipeline dashboard={dashboard}/>
      <section className="monitor-charts"><MetricChart chart={chart('stage')}/><MetricChart chart={chart('http_status')}/></section>
      <Card><SectionHeading title="Tác vụ nhập dự báo đã ghi nhận" detail="Số từ bảng nhập dự báo; không xác nhận worker đang chạy."/><dl className="ops-info-grid"><div><dt>Đang chờ / xử lý</dt><dd>{summary.jobs_active}</dd></div><div><dt>Lượt lỗi trong dữ liệu đã đọc</dt><dd>{summary.jobs_failed}</dd></div></dl><Link to="/admin/weather" className="monitor-link">Mở dữ liệu thời tiết</Link></Card>
    </AdminTabPanel>
    <AdminTabPanel id="monitoring" value="services" active={view}>
      <section className="monitor-services-grid"><Card><SectionHeading title="Kết nối dịch vụ" detail="Kết quả kiểm tra endpoint; mở chi tiết để xem nguyên nhân."/><div className="mt-4"><Services services={dashboard.services}/></div></Card><Card><SectionHeading title="Cảnh báo cần xử lý" detail="Cảnh báo đang có hiệu lực từ Prometheus."/><div className="mt-4">{(dashboard.prometheus.status!=='connected'||dashboard.prometheus.query_errors?.includes('alerts'))?<EmptyPanel title="Chưa đọc được cảnh báo" detail={dashboard.prometheus.detail??'Prometheus chưa kết nối.'}/>:!dashboard.alerts.length?<AdminNotice tone="success" title="Không có cảnh báo đang có hiệu lực"/>:<div className="space-y-3">{dashboard.alerts.map(alert=><div key={`${alert.name}-${alert.severity}`} className="monitor-alert" data-severity={alert.severity}><StatusBadge value={alert.severity}/><h3>{alertDescriptions[alert.name]?.[0]??alert.name}</h3><p>{alertDescriptions[alert.name]?.[1]??'Mở Prometheus để xem điều kiện và dữ liệu của cảnh báo này.'}</p><details><summary>Mã cảnh báo</summary><code>{alert.name}</code></details></div>)}</div>}</div><details className="admin-fold mt-4"><summary>Công cụ giám sát chuyên sâu</summary><div className="flex flex-wrap gap-2">{Object.entries(dashboard.links).filter(([,url])=>Boolean(url)).map(([name,url])=><a key={name} className="monitor-link" href={url} target="_blank" rel="noreferrer">{toolLabels[name]??name}<ExternalLink size={14}/></a>)}</div></details></Card></section>
    </AdminTabPanel>
    <AdminTabPanel id="monitoring" value="logs" active={view}><Logs dashboard={dashboard} enabled={visible&&view==='logs'}/></AdminTabPanel>
    <AdminTabPanel id="monitoring" value="data" active={view}><ForecastAndRag dashboard={dashboard}/><StorageAndMLOps storage={dashboard.storage} mlops={dashboard.mlops}/><Card><SectionHeading title="Tác vụ gần đây"/><div className="mt-4"><RecentOperations items={dashboard.recent_operations}/></div></Card></AdminTabPanel>
  </div>;
}

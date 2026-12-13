import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { Clipboard, RefreshCw, CloudSun, Download, Layers3, Database, ShieldCheck, Settings2, Search } from "lucide-react";
import { api } from "../services/api";
import type { AdminOperation, AdminOperationType, AdminTrace, ChatResponse, CropId } from "../types";
import { AdminDashboard } from "../components/admin-dashboard";
import { AdminHome } from "../components/admin-home";
import { AdminTabs, AdminTabPanel, AdminNotice, AdminStatusCounts, displayValue, EmptyPanel, ErrorPanel, formatAdminDate, LoadingPanel, MetricTile, PageHeader, SectionHeading, StatusBadge } from "../components/admin-ui";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { LocationPicker, type SelectedLocation } from "../components/location-picker";
import { AdviceResult } from "./chat-page";
import { useChat } from "../hooks/use-api";
import { AdminUsers } from "../components/admin-users";
import { AdminAgronomyReview } from "../components/admin-agronomy-review";
import { AdminAgronomyTestScreen } from "../components/admin-agronomy-test";
import { AdminAgronomyEditor } from "../components/admin-agronomy-editor";
import { AdminCuratedReview } from "../components/admin-curated-review";
import { CustomerExperienceScreen } from "../components/customer-experience";
import { AdminWeatherLearning } from "../components/admin-weather-learning";

const crops: [CropId, string][] = [
  ["cai_xanh", "Cải xanh"], ["ngo", "Ngò"], ["cai_cuc", "Cải cúc"], ["rau_muong", "Rau muống"], ["xa_lach", "Xà lách"],
];
const validSections = new Set(["overview", "users", "customer-experience", "chat-test", "weather", "rag", "rag-v2", "model", "operations", "monitoring"]);
const operationLabels: Record<string, string> = {
  user_status: "Thay đổi trạng thái người dùng",
  weather_update: "Nhập dự báo mới", weather_reprocess: "Xử lý lại dự báo",
  rag_sync: "Đồng bộ tài liệu", rag_verify: "Kiểm tra kho tri thức",
  model_verify: "Kiểm tra model", model_register: "Đăng ký model vào MLflow",
  model_prepare: "Chuẩn bị bản phát hành", model_promote: "Áp dụng bản phát hành", model_rollback: "Quay lui bản phát hành",
  technical_source_rollback: "Khôi phục bản nguồn", agronomy_normalization: "Chuẩn hóa tri thức cây",
  agronomy_data_quality: "Kiểm tra chất lượng tri thức", curated_rights_inspection: "Kiểm tra quyền sử dụng nguồn",
  published_chain_repair: "Sửa liên kết tri thức đã xuất bản", review_metadata_correction: "Sửa thông tin duyệt",
  agronomy_draft: "Tạo bản nháp tri thức",
};
const mutating = new Set<AdminOperationType>(["weather_update", "weather_reprocess", "rag_sync", "model_register", "model_prepare", "model_promote", "model_rollback"]);

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" ? value as Record<string, unknown> : {};
}

function CopyValue({ value, label }: { value?: string; label: string }) {
  if (!value) return null;
  const copy = async () => { if (navigator.clipboard) await navigator.clipboard.writeText(value); };
  return <button type="button" onClick={() => void copy()} aria-label={label} title={label} className="rounded p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-900"><Clipboard size={14} /></button>;
}

function OperationAction({ type, description, disabledReason }: { type: AdminOperationType; description: string; disabledReason?: string }) {
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => api.createAdminOperation(type, undefined, {}, mutating.has(type)),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["admin-operations"] });
      void client.invalidateQueries({ queryKey: ["admin-overview"] });
      void client.invalidateQueries({ queryKey: ["admin-weather"] });
      void client.invalidateQueries({ queryKey: ["admin-rag"] });
    },
  });
  const live = useQuery({
    queryKey: ["admin-operation", mutation.data?.operation_id],
    queryFn: () => api.adminOperation(mutation.data!.operation_id),
    enabled: Boolean(mutation.data?.operation_id),
    refetchInterval: (query) => ["queued", "running", "processing"].includes(query.state.data?.status ?? "") ? 2000 : false,
    refetchIntervalInBackground: false,
  });
  const job = live.data ?? mutation.data;
  const run = () => {
    if (mutating.has(type) && !window.confirm(`${operationLabels[type]} có thể tác động dữ liệu hoặc release.\n\nXác nhận tiếp tục?`)) return;
    mutation.mutate();
  };
  return <Card className="ops-action-card" data-blocked={Boolean(disabledReason)}>
    <div><span className="ops-action-icon" aria-hidden="true">{disabledReason ? <ShieldCheck size={20}/> : <RefreshCw size={20}/>}</span><p className="mt-3 font-semibold text-slate-900">{operationLabels[type]}</p><p className="mt-2 text-sm leading-5 text-slate-600">{description}</p></div>
    <div className="mt-4">
      {disabledReason ? <><Button disabled title={disabledReason}>Chưa thể thực hiện</Button><p className="mt-2 text-xs leading-5 text-slate-500">{disabledReason}</p></> : <Button onClick={run} disabled={mutation.isPending}>{mutation.isPending ? "Đang gửi…" : operationLabels[type]}</Button>}
      {mutation.error && <p role="alert" className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-2 text-sm text-rose-800">{mutation.error.message}</p>}
      {job && <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm"><div className="flex items-center justify-between gap-2"><strong>{job.status === "queued" ? "Đã xếp hàng" : "Trạng thái tác vụ"}</strong><StatusBadge value={job.status} /></div><p className="mt-1 break-all text-xs text-slate-600">Job ID: {job.operation_id}<CopyValue value={job.operation_id} label="Sao chép job ID" /></p>{job.error_message && <p className="mt-2 text-rose-800">{job.error_message}</p>}<Link className="mt-2 inline-flex text-sm font-semibold text-teal-700 hover:text-teal-900" to="/admin/operations">Xem tiến độ →</Link></div>}
      {live.error && <p className="mt-2 text-sm text-rose-800">Không đọc lại được tiến độ: {live.error.message}</p>}
    </div>
  </Card>;
}

function OperationTable({ items, empty }: { items: AdminOperation[]; empty: string }) {
  if (!items.length) return <EmptyPanel title="Không có tác vụ" detail={empty} />;
  const title = (item: AdminOperation) => operationLabels[item.operation_type] ?? item.operation_type;
  const details = (item: AdminOperation) => <details className="ops-record-detail"><summary>Chi tiết tác vụ</summary><dl><div><dt>Mã tác vụ</dt><dd>{item.operation_id}<CopyValue value={item.operation_id} label="Sao chép mã tác vụ"/></dd></div><div><dt>Tiến độ / lỗi</dt><dd className={item.error_message ? "text-rose-800" : ""}>{item.error_message ?? displayValue(item.progress.phase, "Chưa có tiến độ")}</dd></div></dl></details>;
  return <><div className="ops-mobile-records">{items.map(item=><article key={item.operation_id} className="ops-record" data-status={item.status}><div className="flex flex-wrap items-start justify-between gap-2"><h3>{title(item)}</h3><StatusBadge value={item.status}/></div><p className="mt-2 text-xs text-slate-600">{formatAdminDate(item.created_at)}</p>{details(item)}</article>)}</div>
    <div className="ops-desktop-table overflow-x-auto rounded-lg border border-slate-200"><table className="admin-table"><thead><tr><th>Tác vụ</th><th>Trạng thái</th><th>Thời điểm</th><th>Chi tiết</th></tr></thead><tbody>{items.map(item=><tr key={item.operation_id} data-status={item.status}><td><p className="font-semibold text-slate-900">{title(item)}</p><details className="mt-1 text-xs text-slate-500"><summary className="cursor-pointer py-1">Mã tác vụ</summary><p className="mt-1 break-all">{item.operation_id}<CopyValue value={item.operation_id} label="Sao chép mã tác vụ"/></p></details></td><td><StatusBadge value={item.status}/></td><td className="whitespace-nowrap">{formatAdminDate(item.created_at)}</td><td><details className="ops-record-detail"><summary>{item.error_message ? "Xem lỗi" : "Xem tiến độ"}</summary><p className={item.error_message ? "text-rose-800" : "text-slate-600"}>{item.error_message ?? displayValue(item.progress.phase, "Chưa có tiến độ")}</p></details></td></tr>)}</tbody></table></div></>;
}

function OverviewScreen() { return <AdminHome />; }


function WeatherScreen() {
  const [view,setView]=useState("forecast");
  const query = useQuery({ queryKey: ["admin-weather"], queryFn: () => api.adminWeather(), refetchInterval: 15000, refetchIntervalInBackground: false });
  if (query.isLoading) return <div className="space-y-5"><PageHeader title="Dữ liệu thời tiết" description="Dự báo đã lưu và các lượt nhập dữ liệu." /><LoadingPanel /></div>;
  if (!query.data) return <div className="space-y-5"><PageHeader title="Dữ liệu thời tiết" description="Dự báo đã lưu và các lượt nhập dữ liệu." /><ErrorPanel error={query.error} retry={() => void query.refetch()} /></div>;
  const latest = asRecord(query.data.latest_run);
  const failed = query.data.jobs.filter(job=>['failed','error'].includes(String(job.status).toLowerCase())).length;
  return <div className="ops-workspace space-y-5"><PageHeader title="Dữ liệu thời tiết" description="Theo dõi dự báo đã lưu, các lượt nhập và dữ liệu học model." actions={<Button variant="outline" onClick={() => void query.refetch()}><RefreshCw size={16} />Đọc lại</Button>} />
    <AdminTabs id="weather" label="Quản lý thời tiết" value={view} onChange={setView} tabs={[{id:'forecast',label:'Dự báo đã lưu',icon:<CloudSun/>},{id:'update',label:'Nhập dữ liệu',icon:<Download/>},{id:'training',label:'Dữ liệu học model',icon:<Layers3/>}]}/>
    <AdminTabPanel id="weather" value="forecast" active={view}>
      <div className="ops-summary-grid"><MetricTile label="Bản ghi dự báo gần nhất" value={displayValue(latest.value_count,'—')} note="Số bản ghi do API quản trị cung cấp."/><MetricTile label="Cách thời điểm phát hành" value={query.data.freshness_hours == null ? 'Chưa xác định' : `${query.data.freshness_hours.toFixed(1)} giờ`} note="Tuổi của lượt dự báo, không phải sai số mô hình."/><MetricTile label="Lượt nhập có lỗi" value={failed} tone={failed>0?'danger':'default'} note={`Trong ${query.data.jobs.length} lượt API đang trả về.`}/></div>
      {failed>0&&<AdminNotice tone="warning" title={`${failed} lượt nhập cần kiểm tra`}><p>Mở lỗi trong danh sách bên dưới để xem nguyên nhân. Lượt nhập lỗi không tự xác nhận dự báo gần nhất đã hỏng.</p></AdminNotice>}
      <Card><SectionHeading title="Lượt dự báo gần nhất" detail="Thời điểm và nguồn của dữ liệu đang lưu."/>{Object.keys(latest).length===0?<div className="mt-4"><EmptyPanel title="Chưa có dự báo sẵn sàng" detail="Kho chưa có lượt dự báo phù hợp để hiển thị."/></div>:<><dl className="ops-info-grid"><div><dt>Phát hành</dt><dd>{formatAdminDate(typeof latest.run_time==='string'?latest.run_time:undefined)}</dd></div><div><dt>Nguồn dự báo</dt><dd title={String(latest.source??'')}>{latest.source==='ecmwf_open_data_ifs_control'?'Dự báo IFS':displayValue(latest.source)}</dd></div></dl><details className="ops-record-detail"><summary>Mã và nguồn của lượt dự báo</summary><p className="break-all text-xs">Nguồn: {displayValue(latest.source)}<br/>Mã: {displayValue(latest.run_id)}<CopyValue value={typeof latest.run_id==='string'?latest.run_id:undefined} label="Sao chép mã lượt dự báo"/></p></details></>}</Card>
      <Card><SectionHeading title="Lịch sử nhập dự báo" detail={`${query.data.jobs.length} lượt hiện có. Mở từng lượt để xem mã và lỗi.`}/><div className="mt-4"><ForecastJobs jobs={query.data.jobs}/></div></Card>
    </AdminTabPanel>
    <AdminTabPanel id="weather" value="update" active={view}><div className="ops-two-columns"><OperationAction type="weather_update" description="Tải dự báo mới và xử lý theo quy trình hiện có. Hệ thống yêu cầu xác nhận trước khi tạo tác vụ."/><AdminNotice title="Theo dõi sau khi nhập"><p>Tác vụ có thể cập nhật dữ liệu vận hành. Sau khi gửi, xem tiến độ tại đây hoặc trong trang Tác vụ; đọc lại danh sách dự báo để kiểm tra kết quả.</p></AdminNotice></div></AdminTabPanel>
    <AdminTabPanel id="weather" value="training" active={view}><AdminWeatherLearning/></AdminTabPanel>
  </div>;
}

function ForecastJobs({ jobs }: { jobs: Record<string, unknown>[] }) {
  const [page,setPage]=useState(0);
  if(!jobs.length)return <EmptyPanel title="Chưa có lượt nhập" detail="Các lượt nhập dự báo sẽ xuất hiện tại đây."/>;
  const pages=Math.ceil(jobs.length/6), current=Math.min(page,pages-1);
  return <><div className="ops-job-list">{jobs.slice(current*6,current*6+6).map(job=><article className="ops-record" data-status={String(job.status).toLowerCase()} key={displayValue(job.job_id)}><div className="flex flex-wrap items-start justify-between gap-3"><div><h3>{job.source==='ecmwf_open_data_ifs_control'?'Dự báo IFS':displayValue(job.source,'Dự báo thời tiết')}</h3><p className="mt-1 text-xs text-slate-600">{formatAdminDate(typeof job.run_time==='string'?job.run_time:undefined)}</p></div><StatusBadge value={job.status}/></div><details className="ops-record-detail"><summary>{job.error_message?'Thông tin lượt nhập và lỗi':'Thông tin lượt nhập'}</summary><p className="break-all text-xs">Mã: {displayValue(job.job_id)}<br/>Nguồn: {displayValue(job.source)}</p>{Boolean(job.error_message)&&<p className="mt-2 text-sm text-rose-800">{String(job.error_message)}</p>}</details></article>)}</div><div className="ops-pagination" aria-label="Phân trang lượt nhập"><Button variant="outline" disabled={current===0} onClick={()=>setPage(current-1)}>Trước</Button><span>Trang {current+1} / {pages} · {jobs.length} lượt đã tải</span><Button variant="outline" disabled={current+1>=pages} onClick={()=>setPage(current+1)}>Sau</Button></div></>;
}

function RagScreen() {
  const [view,setView]=useState("inventory");
  const query = useQuery({ queryKey: ["admin-rag"], queryFn: () => api.adminRag(), refetchInterval: 15000, refetchIntervalInBackground: false });
  if(query.isLoading)return <div className="space-y-5"><PageHeader title="Kho tri thức RAG" description="Tài liệu, chỉ mục truy xuất và kết quả kiểm tra."/><LoadingPanel/></div>;
  if(!query.data)return <div className="space-y-5"><PageHeader title="Kho tri thức RAG" description="Tài liệu, chỉ mục truy xuất và kết quả kiểm tra."/><ErrorPanel error={query.error} retry={()=>void query.refetch()}/></div>;
  const data=query.data;
  const total=Object.values(data.documents_by_status).reduce((a,b)=>a+b,0);
  return <div className="ops-workspace space-y-5"><PageHeader title="Kho tri thức RAG" description="Quản lý tài liệu và kiểm tra kho phục vụ truy xuất." actions={<Button variant="outline" onClick={()=>void query.refetch()}><RefreshCw size={16}/>Đọc lại</Button>}/>
    <div className="ops-summary-grid"><MetricTile label="Tài liệu trong kho" value={total} note="Tổng theo các trạng thái API trả về."/><MetricTile label="Vector đang hoạt động" value={data.active_vectors??'—'} note="Số lượng trong chỉ mục; không phải điểm truy xuất."/><MetricTile label="Trạng thái đối chiếu" value={<StatusBadge value={data.consistency.status}/>} note="Theo kết quả kiểm tra đã lưu."/></div>
    <AdminTabs id="rag" label="Quản lý kho tri thức" value={view} onChange={setView} tabs={[{id:'inventory',label:'Tài liệu trong kho',icon:<Database/>},{id:'actions',label:'Kiểm tra và đồng bộ',icon:<ShieldCheck/>}]}/>
    <AdminTabPanel id="rag" value="inventory" active={view}><div className="ops-two-columns"><Card><SectionHeading title="Trạng thái tài liệu"/>{Object.keys(data.documents_by_status).length?<AdminStatusCounts values={data.documents_by_status}/>:<div className="mt-4"><EmptyPanel title="Chưa có tài liệu" detail="Kho chưa trả về trạng thái tài liệu."/></div>}</Card><Card><SectionHeading title="Phạm vi tài liệu"/>{Object.keys(data.documents_by_scope).length?<dl className="ops-status-counts">{Object.entries(data.documents_by_scope).map(([name,count])=><div key={name}><dt className="text-sm font-medium break-words">{name}</dt><dd>{count.toLocaleString('vi-VN')}</dd></div>)}</dl>:<div className="mt-4"><EmptyPanel title="Chưa có phạm vi" detail="Chưa có nhóm tài liệu được ghi nhận."/></div>}</Card></div>
      <Card><SectionHeading title="Kiểm tra kho gần nhất" action={<Button variant="outline" onClick={()=>setView('actions')}>Mở thao tác kiểm tra</Button>}/><div className="mt-4">{data.latest_sync?<><div className="ops-check-result"><StatusBadge value={data.latest_sync.status}/><p className="text-sm leading-6">{displayValue(data.consistency.message,displayValue(data.consistency.status))}</p></div><details className="ops-record-detail"><summary>Mã tác vụ kiểm tra</summary><p className="break-all">{data.latest_sync.operation_id}<CopyValue value={data.latest_sync.operation_id} label="Sao chép mã tác vụ"/></p></details></>:<EmptyPanel title="Chưa có kết quả kiểm tra" detail="Mở tab Kiểm tra và đồng bộ để xem các thao tác hiện có."/>}</div></Card>
    </AdminTabPanel>
    <AdminTabPanel id="rag" value="actions" active={view}><AdminNotice tone="warning" title="Đồng bộ kho này đang khóa"><p>Kho hiện tại chỉ cho kiểm tra. Nguồn mới được xử lý qua luồng duyệt tri thức; khóa đồng bộ không ngăn việc đọc kho hiện có.</p></AdminNotice><div className="ops-two-columns"><OperationAction type="rag_verify" description="Đối chiếu metadata và vector. Thao tác này không nhập thêm hoặc xóa tài liệu."/><OperationAction type="rag_sync" description="Đồng bộ tài liệu, đoạn nội dung và vector từ bộ dữ liệu cấu hình." disabledReason="Kho V1 đang khóa sau kiểm tra sao lưu/khôi phục. Dùng luồng duyệt tri thức cho nguồn mới; quản trị viên chỉ mở lại bằng cấu hình có chủ đích."/></div></AdminTabPanel>
  </div>;
}

function RagV2Screen() {
  const [view,setView]=useState("catalog");
  const [reviewView,setReviewView]=useState("project");
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["admin-rag-v2"], queryFn: () => api.adminRagV2(), refetchInterval: 15000, refetchIntervalInBackground: false });
  const agronomy = useQuery({ queryKey: ["admin-agronomy"], queryFn: () => api.adminAgronomy(), refetchInterval: 30000, refetchIntervalInBackground: false });
  if (query.isLoading) return <div className="space-y-5"><PageHeader title="Tri thức cây trồng" description="Tra cứu hồ sơ và duyệt nội dung trước khi sử dụng." /><LoadingPanel /></div>;
  if (!query.data) return <div className="space-y-5"><PageHeader title="Tri thức cây trồng" description="Tra cứu hồ sơ và duyệt nội dung trước khi sử dụng." /><ErrorPanel error={query.error} retry={() => void query.refetch()} /></div>;
  const data = query.data;
  const counters = (values: Record<string, number>, title: string) => <Card><SectionHeading title={title}/>{Object.keys(values).length?<AdminStatusCounts values={values}/>:<div className="mt-4"><EmptyPanel title="Chưa có dữ liệu" detail="Chưa có trạng thái được ghi nhận cho nhóm này."/></div>}</Card>;
  return <div className="space-y-5"><PageHeader title="Tri thức cây trồng" description="Tra cứu năm loại rau và duyệt tri thức trước khi sử dụng." actions={<Button variant="outline" onClick={() => void query.refetch()}><RefreshCw size={16} />Đọc lại</Button>} />
    <AdminTabs id="knowledge" label="Quản lý tri thức cây trồng" value={view} onChange={setView} tabs={[{id:'catalog',label:'Hồ sơ cây',icon:<Layers3/>},{id:'review',label:'Duyệt tri thức',icon:<ShieldCheck/>},{id:'technical',label:'Cấu hình và biên tập',icon:<Settings2/>}]}/>
    <AdminTabPanel id="knowledge" value="catalog" active={view}>    <div className="grid gap-4 lg:grid-cols-3">{counters(data.sources_by_status, "Trạng thái nguồn")}{counters(data.evidence_by_status, "Trạng thái bằng chứng")}{counters(data.facts_by_status, "Tri thức hiện tại")}</div>
    <Card><SectionHeading title="Hồ sơ và dữ liệu theo cây" detail="Năm cây nằm trong catalog. Giai đoạn, ngưỡng và thực hành chỉ có giá trị đánh giá khi được duyệt và xuất bản cho đúng release." />
      {agronomy.isLoading ? <div className="mt-4"><LoadingPanel rows={2} /></div> : agronomy.error ? <div className="mt-4"><ErrorPanel error={agronomy.error} retry={() => void agronomy.refetch()} /></div> : <div className="mt-4 grid gap-3 lg:grid-cols-2">{agronomy.data?.crops.map((crop) => <details key={crop.crop_id} className="ops-crop-card"><summary className="cursor-pointer text-sm font-bold text-slate-900">{crop.name_vi} <span className="font-normal italic text-slate-500">{crop.scientific_name}</span><span className="mt-1 block text-xs font-normal text-slate-600">{crop.stages.filter((row) => row.review_status === "PUBLISHED").length} giai đoạn · {crop.requirements.filter((row) => row.review_status === "PUBLISHED").length} điều kiện · {crop.practices.filter((row) => row.review_status === "PUBLISHED").length} thực hành đã xuất bản</span></summary>
        <div className="mt-4 space-y-3 text-xs text-slate-700"><p>Canh tác: {crop.cultivation_systems.join(", ") || "chưa cấu hình"}. Nhóm giống: {crop.varieties.join(", ") || "chưa phân nhóm"}.</p>
          <div><h4 className="font-bold text-slate-900">Giai đoạn và mốc tham khảo</h4>{crop.stages.length ? crop.stages.map((row) => <p key={row.stage_id} className="mt-1">{row.record_kind === "HARVEST_WINDOW" ? "Cửa sổ thu hoạch tham khảo" : row.stage_name_vi} · {row.age_basis ?? "thiếu mốc tuổi"} {row.age_min_day ?? "?"}–{row.age_max_day ?? "?"} · {row.review_status}{row.record_kind === "HARVEST_WINDOW" ? " · Không dùng để xác định giai đoạn cây" : ""}</p>) : <p className="mt-1 text-amber-800">Chưa có ánh xạ tuổi–giai đoạn có nguồn.</p>}</div>
          <div><h4 className="font-bold text-slate-900">Điều kiện môi trường</h4>{crop.requirements.length ? crop.requirements.map((row) => <p key={row.requirement_id} className="mt-1">{row.metric} · {row.value_min ?? "?"}–{row.value_max ?? "?"} {row.unit} · {row.statistic}/{row.temporal_basis} · {row.review_status}</p>) : <p className="mt-1 text-amber-800">Chưa có ngưỡng có thể so sánh định lượng.</p>}</div>
          <div><h4 className="font-bold text-slate-900">Thực hành chăm sóc</h4>{crop.practices.length ? crop.practices.map((row) => <p key={row.practice_id} className="mt-1">{row.practice_type} · {row.recommended_action} · {row.review_status}</p>) : <p className="mt-1 text-amber-800">Chưa có thực hành theo giai đoạn đã xác minh.</p>}</div>
        </div></details>)}</div>}
    </Card>
</AdminTabPanel>
    <AdminTabPanel id="knowledge" value="review" active={view}>
      <AdminNotice title="Chọn đúng công việc duyệt"><p>Chốt cho dự án dùng để duyệt nguồn và nội dung tuyển chọn. Bản ghi nông học dùng để đối chiếu và duyệt giai đoạn, điều kiện, hành động chăm sóc. Phê duyệt không tự kích hoạt bản phát hành.</p></AdminNotice>
      <AdminTabs id="review-work" label="Nhóm công việc duyệt" value={reviewView} onChange={setReviewView} tabs={[{id:'project',label:'Chốt cho dự án',icon:<ShieldCheck/>},{id:'records',label:'Bản ghi nông học',icon:<Layers3/>}]}/>
      <AdminTabPanel id="review-work" value="project" active={reviewView}><AdminCuratedReview/></AdminTabPanel>
      <AdminTabPanel id="review-work" value="records" active={reviewView}>{agronomy.isLoading?<LoadingPanel/>:agronomy.error?<ErrorPanel error={agronomy.error} retry={()=>void agronomy.refetch()}/>:agronomy.data?<AdminAgronomyReview inventory={agronomy.data}/>:null}</AdminTabPanel>
    </AdminTabPanel>
    <AdminTabPanel id="knowledge" value="technical" active={view}>    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"><MetricTile label="Luồng tri thức" value={<StatusBadge value={data.enabled ? "enabled" : "disabled"} />} note={data.enabled ? "Bật theo cấu hình; kiểm tra release trước khi dùng." : "Mặc định tắt cho người dùng."} /><MetricTile label="Collection" value={<span className="break-all text-sm">{data.collection}</span>} note={`Release: ${data.release_id}`} /><MetricTile label="Storage prefix" value={<span className="break-all text-sm">{data.storage_prefix}</span>} note="Namespace V2 riêng." /><MetricTile label="Cây được phép" value={data.allowed_crops.length} note={data.allowed_crops.join(", ")} /></div>
    {agronomy.data && <><details className="rounded-xl border border-[#d5e2d3] bg-white p-4"><summary className="cursor-pointer text-sm font-semibold">Biên tập chuyên sâu: tạo thêm ứng viên từ evidence đã duyệt</summary><div className="mt-4"><AdminAgronomyEditor inventory={agronomy.data} /></div></details></>}
</AdminTabPanel>
  </div>;
}

function ModelScreen() {
  const overview = useQuery({ queryKey: ["admin-overview"], queryFn: () => api.adminOverview(), refetchInterval: 15000, refetchIntervalInBackground: false });
  const operations = useQuery({ queryKey: ["admin-operations"], queryFn: () => api.adminOperations(), refetchInterval: 15000, refetchIntervalInBackground: false });
  if (overview.isLoading) return <div className="space-y-5"><PageHeader title="Model và huấn luyện" description="Chọn dữ liệu và theo dõi ứng viên dự báo." /><LoadingPanel /></div>;
  if (!overview.data) return <div className="space-y-5"><PageHeader title="Model và huấn luyện" description="Chọn dữ liệu và theo dõi ứng viên dự báo." /><ErrorPanel error={overview.error} retry={() => void overview.refetch()} /></div>;
  const model = asRecord(overview.data.model);
  const history = (operations.data ?? []).filter((item) => item.operation_type.startsWith("model_"));
  const runtime = typeof model.runtime_source === "string" ? model.runtime_source : undefined;
  return <div className="space-y-5"><PageHeader title="Model và huấn luyện" description="Chọn dữ liệu, huấn luyện và đối chiếu kết quả." actions={<Button variant="outline" onClick={() => { void overview.refetch(); void operations.refetch(); }}><RefreshCw size={16} />Đọc lại</Button>} />
    <AdminWeatherLearning />
    <details className="admin-fold"><summary>Thông tin kỹ thuật và lịch sử phát hành hiện có</summary><p className="mt-3 text-sm leading-6 text-slate-600">Các thông tin đăng ký dưới đây là luồng phát hành hiện có; không phải nút áp dụng ứng viên TCN vừa huấn luyện.</p><div className="mt-4 space-y-5">
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"><MetricTile label="Release cấu hình" value={<span className="text-lg leading-6">{displayValue(model.configured_release)}</span>} note="Giá trị từ cấu hình." /><MetricTile label="Manifest" value={<StatusBadge value={model.status} />} note={displayValue(model.manifest_version, "Không đọc được manifest")} /><MetricTile label="Runtime evidence" value={runtime ? "Nguồn cấu hình" : "Chưa có bằng chứng"} note={runtime ? "Không tự chứng minh process đang dùng model này." : "API chưa công bố bằng chứng runtime."} tone={runtime ? "warning" : "default"} /><MetricTile label="Đánh giá offline" value={model.offline_metrics_source ? "Có báo cáo" : "Chưa có báo cáo"} note="Kết quả offline, không phải chỉ số sau deploy." /></div>
    <Card><SectionHeading title="Chi tiết artifact" detail="Chỉ hiện field backend thực sự công bố." /><details className="mt-4 rounded-lg border border-slate-200 p-3"><summary className="cursor-pointer font-semibold text-slate-800">Mở metadata model</summary><dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2"><div><dt className="text-slate-500">Model version</dt><dd className="mt-1 break-all font-medium">{displayValue(model.manifest_version)}</dd></div><div><dt className="text-slate-500">scikit-learn</dt><dd className="mt-1 font-medium">{displayValue(model.sklearn_version)}</dd></div><div><dt className="text-slate-500">Runtime path/source</dt><dd className="mt-1 break-all font-medium">{displayValue(model.runtime_source)}</dd></div><div><dt className="text-slate-500">Checksum</dt><dd className="mt-1">API admin chưa công bố checksum.</dd></div><div className="sm:col-span-2"><dt className="text-slate-500">Báo cáo đánh giá offline</dt><dd className="mt-1 break-all">{displayValue(model.offline_metrics_source, "Chưa có báo cáo")}</dd></div><div className="sm:col-span-2"><dt className="text-slate-500">Required files</dt><dd className="mt-1 break-words">{Array.isArray(model.required_files) ? model.required_files.join(", ") : "Chưa có dữ liệu"}</dd></div></dl></details></Card>
    <Card><SectionHeading title="Lịch sử release" detail="Dữ liệu từ ledger tác vụ; không dựng lịch sử giả." /><div className="mt-4">{operations.isLoading ? <LoadingPanel rows={2} /> : <OperationTable items={history} empty="Chưa có verify, prepare, promote hoặc rollback được ghi nhận." />}</div></Card>
    <div><SectionHeading title="Quy trình release" detail="Điều kiện verify/promote vẫn do backend quyết định." /><div className="mt-4 grid gap-4 lg:grid-cols-2 xl:grid-cols-4"><OperationAction type="model_verify" description="Kiểm tra artifact, checksum, feature schema và dependency; không đổi model runtime." /><OperationAction type="model_prepare" description="Chuẩn bị gói release staging theo pipeline hiện có; chưa áp dụng vào runtime." /><OperationAction type="model_promote" description="Promote release đã verify." disabledReason="Cần release version và registry version đã xác thực. UI không tự suy đoán các giá trị này." /><OperationAction type="model_rollback" description="Ghi yêu cầu quay lui vào release ledger. Cần xác nhận vì có tác động đến ledger." /></div></div>
    </div></details>
  </div>;
}

function OperationsScreen() {
  const [filter,setFilter]=useState('all');
  const [search,setSearch]=useState('');
  const [page,setPage]=useState(0);
  const query = useQuery({ queryKey: ["admin-operations"], queryFn: () => api.adminOperations(), refetchInterval: 5000, refetchIntervalInBackground: false });
  const items=query.data??[];
  const groups=[{id:'all',label:'Tất cả',match:()=>true},{id:'active',label:'Đang xử lý',match:(item:AdminOperation)=>['queued','running','processing'].includes(item.status)},{id:'failed',label:'Cần kiểm tra',match:(item:AdminOperation)=>['failed','error'].includes(item.status)},{id:'done',label:'Hoàn tất',match:(item:AdminOperation)=>['completed','succeeded','recorded'].includes(item.status)}];
  const selected=groups.find(group=>group.id===filter)!;
  const needle=search.trim().toLocaleLowerCase('vi');
  const shown=items.filter(selected.match).filter(item=>!needle||`${operationLabels[item.operation_type]??item.operation_type} ${item.operation_id} ${item.error_message??''}`.toLocaleLowerCase('vi').includes(needle));
  const pages=Math.max(1,Math.ceil(shown.length/12)), current=Math.min(page,pages-1);
  const visible=shown.slice(current*12,current*12+12);
  return <div className="ops-workspace space-y-5"><PageHeader title="Tác vụ và nhật ký" description="Theo dõi việc đang chạy và kiểm tra các lượt gặp lỗi." actions={<Button variant="outline" onClick={()=>void query.refetch()}><RefreshCw size={16}/>Đọc lại</Button>}/>
    <div className="ops-summary-grid">{groups.slice(1).map((group,index)=><MetricTile key={group.id} label={group.label} value={query.data?items.filter(group.match).length:'—'} tone={index===1&&items.some(group.match)?'danger':index===2?'success':'default'} note={index===0?'Đang chờ hoặc đang thực hiện.':index===1?'Mở chi tiết để xem lỗi.':'Đã hoàn thành hoặc ghi nhận.'}/>)}</div>
    <Card><SectionHeading title="Danh sách tác vụ" detail="Lọc theo trạng thái hoặc tìm bằng tên, mã tác vụ và nội dung lỗi."/><div className="ops-toolbar"><div className="admin-filter-row" role="group" aria-label="Lọc tác vụ">{groups.map(group=><button key={group.id} type="button" aria-pressed={filter===group.id} onClick={()=>{setFilter(group.id);setPage(0);}}>{group.label}<span className="ml-2 opacity-70">{query.data?items.filter(group.match).length:'—'}</span></button>)}</div><label className="ops-search"><Search size={17} aria-hidden="true"/><span className="sr-only">Tìm tác vụ</span><Input type="search" value={search} onChange={e=>{setSearch(e.target.value);setPage(0);}} placeholder="Tìm tên hoặc mã tác vụ"/></label></div><p className="ops-list-count" role="status">{shown.length} / {items.length} tác vụ khớp bộ lọc · mỗi trang tối đa 12 tác vụ.</p><div className="mt-3">{query.isLoading?<LoadingPanel/>:query.error?<ErrorPanel error={query.error} retry={()=>void query.refetch()}/>:<OperationTable items={visible} empty="Không có tác vụ khớp bộ lọc. Đổi trạng thái hoặc xóa từ tìm kiếm."/>}</div><div className="ops-pagination" aria-label="Phân trang tác vụ"><Button variant="outline" disabled={current===0} onClick={()=>setPage(current-1)}>Trước</Button><span>Trang {current+1} / {pages}</span><Button variant="outline" disabled={current+1>=pages} onClick={()=>setPage(current+1)}>Sau</Button></div></Card>
  </div>;
}

function MonitoringScreen() { return <AdminDashboard />; }

export function AdminPage() {
  const section = useParams().section ?? "overview";
  const screen = validSections.has(section) ? section : "overview";
  if (screen === "users") return <AdminUsers />;
  if (screen === "customer-experience") return <CustomerExperienceScreen />;
  if (screen === "chat-test") return <AdminAgronomyTestScreen />;
  if (screen === "weather") return <WeatherScreen />;
  if (screen === "rag") return <RagScreen />;
  if (screen === "rag-v2") return <RagV2Screen />;
  if (screen === "model") return <ModelScreen />;
  if (screen === "operations") return <OperationsScreen />;
  if (screen === "monitoring") return <MonitoringScreen />;
  return <OverviewScreen />;
}

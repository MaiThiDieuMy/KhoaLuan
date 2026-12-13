import { useState } from "react";
import { BookOpen, Droplets, Info, ShieldAlert } from "lucide-react";
import { Card } from "./ui/card";

type Data = Record<string, unknown>;
const record = (value: unknown): Data => value !== null && typeof value === "object" && !Array.isArray(value) ? value as Data : {};
const list = (value: unknown): unknown[] => Array.isArray(value) ? value : [];
const text = (value: unknown, fallback = "Chưa ghi nhận"): string => typeof value === "string" && value.trim() ? value : typeof value === "number" && Number.isFinite(value) ? String(value) : fallback;
const number = (value: unknown, unit = ""): string => typeof value === "number" && Number.isFinite(value) ? `${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 }).format(value)}${unit ? ` ${unit}` : ""}` : "Chưa đủ dữ liệu";
const strings = (value: unknown): string[] => list(value).filter((item): item is string => typeof item === "string" && Boolean(item.trim()));
const previewLabels = ["RESEARCH PREVIEW", "NOT AGRONOMICALLY VALIDATED", "NOT FOR FIELD APPLICATION"];

function time(value: unknown): string {
  if (typeof value !== "string" || Number.isNaN(new Date(value).valueOf())) return "Chưa xác định";
  return new Intl.DateTimeFormat("vi-VN", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
}

function safeHref(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  try { const url = new URL(value); return ["http:", "https:"].includes(url.protocol) ? url.href : undefined; } catch { return undefined; }
}

function json(value: unknown): string {
  try { return JSON.stringify(value, null, 2); } catch { return "Không thể hiển thị bản ghi này."; }
}

const cropNames: Record<string, string> = { cai_xanh: "Cải xanh", xa_lach: "Xà lách", rau_muong: "Rau muống cạn", ngo: "Ngò rí ăn lá", cai_cuc: "Cải cúc ăn lá" };
const decisions: Record<string, { label: string; tone: string }> = {
  IRRIGATION_FAVORED: { label: "Giữ cửa sổ để cân nhắc tưới", tone: "border-emerald-300 bg-emerald-50 text-emerald-950" },
  DEFER_IRRIGATION_FAVORED: { label: "Ưu tiên xem xét hoãn lịch tưới", tone: "border-amber-300 bg-amber-50 text-amber-950" },
  NO_ADDITIONAL_IRRIGATION_PLANNED: { label: "Tạm chưa lên lịch tưới bổ sung", tone: "border-sky-200 bg-sky-50 text-sky-950" },
  MONITOR_FORECAST: { label: "Theo dõi dự báo trước khi chốt lịch", tone: "border-slate-300 bg-slate-50 text-slate-800" },
};
const stageNames: Record<string, string> = {
  GERMINATION: "Nảy mầm", SEEDLING: "Cây con", VEGETATIVE_GROWTH: "Phát triển thân lá", VEGETATIVE: "Phát triển thân lá",
  RAPID_GROWTH: "Sinh trưởng nhanh", HARVEST_APPROACHING: "Gần thời điểm thu hoạch", HARVEST_READY: "Mốc thu hoạch tham khảo", REGROWTH: "Tái sinh sau cắt",
};
const stageStatuses: Record<string, string> = { STAGE_ESTIMATED: "Giai đoạn ước tính", STAGE_CONFIRMED: "Giai đoạn đã đối chiếu hình thái", STAGE_UNCONFIRMED: "Chưa xác định giai đoạn" };
const actionClasses: Record<string, string> = { PREVENTIVE_ACTION: "Phòng ngừa", FORECAST_PLANNING: "Lập kế hoạch theo dự báo", OBSERVATION_DEPENDENT_ACTION: "Phụ thuộc quan sát thực tế" };
const scenarioLabels: Record<string, string> = {
  dry_forecast: "Cửa sổ dự báo khô", rain_forecast: "Có tín hiệu mưa", rain_after_window: "Mưa sau cửa sổ đang xét",
  heavy_rain_forecast: "Tín hiệu mưa nhiều", heat_forecast: "Tín hiệu nhiệt độ cao", persistent_heat_forecast: "Nhiệt độ cao kéo dài trong dự báo",
  strong_wind_forecast: "Tín hiệu gió mạnh", persistent_humidity_forecast: "Độ ẩm cao kéo dài trong dự báo",
  storm_forecast: "Tín hiệu thời tiết giông/gió mưa", favorable_weather_window: "Cửa sổ thuận lợi để xem xét công việc", forecast_degraded: "Dự báo thiếu hoặc giảm chất lượng",
};

function Locator({ value }: { value: unknown }) {
  const locator = record(value);
  if (!Object.keys(locator).length) return <p className="mt-1 text-xs text-slate-500">Chưa có vị trí trích dẫn trong phản hồi.</p>;
  const names: Record<string, string> = { section: "Mục", printed_page: "Trang in", printed_pages: "Trang in", page: "Trang", pdf_page_zero_based: "Trang PDF (đếm từ 0)", pdf_pages_zero_based: "Trang PDF (đếm từ 0)", paragraph: "Đoạn", cultivar_group: "Nhóm giống" };
  return <dl className="mt-2 space-y-1 text-xs leading-5 text-slate-600">{Object.entries(locator).map(([key, value]) => <div key={key} className="break-words"><dt className="inline font-medium">{names[key] ?? key}: </dt><dd className="inline">{Array.isArray(value) ? value.map((item) => text(item, "")).join(", ") : typeof value === "object" ? json(value) : text(value)}</dd></div>)}</dl>;
}

function Evidence({ items, admin }: { items: Data[]; admin: boolean }) {
  if (!items.length) return <p className="text-sm text-slate-600">Phản hồi chưa có trích dẫn đủ điều kiện cho mục này.</p>;
  return <ol className="space-y-3">{items.map((source, index) => {
    const href = safeHref(source.source_url);
    return <li key={`${text(source.evidence_id, "source")}-${index}`} className="break-words border-l-2 border-emerald-200 pl-3">
      <p className="text-sm font-semibold text-slate-900">{text(source.title, text(source.source_title, "Nguồn bằng chứng"))}</p>
      {href && <a href={href} target="_blank" rel="noopener noreferrer" className="mt-1 inline-flex min-h-11 items-center gap-1 text-sm font-medium text-emerald-800 underline decoration-emerald-300 underline-offset-4 focus-visible:rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700"><BookOpen size={14} aria-hidden="true" />Mở tài liệu nguồn</a>}
      <Locator value={source.locator} />
      {admin && <><p className="mt-1 break-all text-xs text-slate-500">Evidence: {text(source.evidence_id)} · {text(source.review_status, "Trạng thái chưa trả về")}</p>{source.statement != null && <details className="mt-2"><summary className="min-h-11 cursor-pointer py-2 text-xs font-semibold text-slate-700 focus-visible:rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700">Bằng chứng gốc và phạm vi</summary><p className="whitespace-pre-wrap text-sm leading-6 text-slate-700">{text(source.statement)}</p><p className="mt-2 text-xs leading-5 text-slate-600">{text(source.applicability, "Phạm vi áp dụng chưa được trả về.")}</p>{source.limitations != null && <p className="mt-1 text-xs leading-5 text-amber-900">{text(source.limitations)}</p>}</details>}</>}
    </li>;
  })}</ol>;
}

function ForecastPeriod({ title, value }: { title: string; value: unknown }) {
  const period = record(value), rain = record(period.rain), temperature = record(period.temperature), humidity = record(period.relative_humidity), wind = record(period.wind), radiation = record(period.radiation), et0 = record(period.et0);
  return <div className="min-w-0 rounded-xl border border-slate-200 bg-slate-50/60 p-4">
    <h4 className="font-semibold text-slate-900">{title}</h4>
    <p className="mt-1 text-xs leading-5 text-slate-500">{time(period.start)} – {time(period.end)}</p>
    <p className="mt-3 text-lg font-bold tabular-nums text-emerald-900">{number(rain.total, "mm")}<span className="ml-1 text-xs font-normal text-slate-600">mưa dự báo</span></p>
    <p className="mt-1 text-xs text-slate-600">Độ phủ mưa: {rain.coverage === "complete" ? "đủ cả khoảng" : rain.coverage === "partial" ? "chỉ một phần" : "chưa có"}{rain.probability_max_percent != null ? ` · Xác suất cao nhất ${number(rain.probability_max_percent, "%")}` : ""}</p>
    <dl className="mt-3 space-y-2 text-xs text-slate-700">
      <div><dt className="text-slate-500">Nhiệt độ theo mẫu</dt><dd className="mt-0.5">{temperature.min != null && temperature.max != null ? `${number(temperature.min)}–${number(temperature.max, "°C")}` : "Chưa có mẫu hourly"}</dd></div>
      <div className="grid grid-cols-2 gap-2"><div><dt className="text-slate-500">RH cao nhất</dt><dd className="mt-0.5">{number(humidity.max, "%")}</dd></div><div><dt className="text-slate-500">Gió cao nhất</dt><dd className="mt-0.5">{number(wind.max, "m/s")}</dd></div></div>
      <div><dt className="text-slate-500">ET0 tham chiếu</dt><dd className="mt-0.5">{number(et0.total, "mm")}</dd></div>
      <div><dt className="text-slate-500">Bức xạ tích phân đúng khoảng</dt><dd className="mt-0.5">{typeof radiation.energy_j_m2 === "number" ? number(radiation.energy_j_m2 / 1_000_000, "MJ/m²") : "Chưa đủ dữ liệu"}</dd></div>
    </dl>
  </div>;
}

export interface AgronomicAdvisoryPanelProps { advisory: unknown; admin?: boolean; preview?: boolean }

function LifecycleReview({ value, trace }: { value: unknown; trace: unknown }) {
  const profile = record(value), graph = record(profile.lifecycle_graph);
  const nodes = list(graph.nodes).map(record), decisions = list(record(trace).selection_trace).map(record);
  const [filter, setFilter] = useState("all");
  const filtered = decisions.filter(row => filter === "all" || (filter === "included" ? row.included === true : row.included !== true));
  if (!nodes.length) return null;
  return <Card><h2 className="text-lg font-bold text-[#173f31]">Vòng đời và căn cứ lựa chọn</h2>
    <p className="mt-2 text-sm leading-6 text-slate-600">Trình tự sinh trưởng được đọc cùng bằng chứng. Mốc chăm sóc, khoảng thu hoạch và pha Kc được lưu riêng; các nút thiếu nguồn được đánh dấu rõ.</p>
    <ol aria-label="Vòng đời cây theo bằng chứng" className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{nodes.map((node, index) => <li key={text(node.node_id)} className={`min-w-0 rounded-xl border p-3 ${node.review_status === "EVIDENCE_GAP" ? "border-dashed border-slate-300 bg-slate-50" : "border-emerald-200 bg-emerald-50/50"}`}><details><summary className="min-h-11 cursor-pointer text-sm font-semibold text-emerald-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700">{index + 1}. {text(node.label)}</summary><p className="mt-2 text-xs leading-5 text-slate-600">{node.review_status === "EVIDENCE_GAP" ? "Chưa có bằng chứng phù hợp cho nút này." : `${list(node.evidence_ids).length} bằng chứng liên quan; xem trạng thái duyệt của nguồn.`}</p>{list(node.definitions).map((item, i) => { const definition = record(item); return <div key={i} className="mt-2 break-words text-xs leading-5"><p>{text(definition.description_vi, text(definition.description, text(definition.definition)))}</p><p className="mt-1 text-slate-500">{text(definition.source_title)} · {text(definition.review_status)}</p><Locator value={definition.locator} /></div>; })}</details></li>)}</ol>
    <p className="mt-3 text-xs leading-5 text-slate-500">{text(graph.note)}</p>
    <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4 text-sm sm:grid-cols-4">{[["Quan sát tuổi", "age_observations"], ["Khoảng giai đoạn", "source_supported_stage_intervals"], ["Mốc công việc", "management_milestones"], ["Pha sử dụng nước", "water_use_phases"]].map(([label, key]) => <div key={key}><dt className="text-xs text-slate-500">{label}</dt><dd className="mt-1 font-semibold tabular-nums">{list(profile[key]).length}</dd></div>)}</dl>
    <details className="mt-4 border-t border-slate-100 pt-3"><summary className="min-h-11 cursor-pointer py-2 font-semibold text-emerald-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700">Lý do chọn hoặc loại hành động ({decisions.length})</summary>
      <label className="mt-3 block text-sm font-medium text-slate-700">Lọc kết quả<select value={filter} onChange={event => setFilter(event.target.value)} className="ml-3 min-h-11 max-w-full rounded-lg border border-slate-300 bg-white px-3 focus-visible:ring-2 focus-visible:ring-emerald-700"><option value="all">Tất cả</option><option value="included">Được chọn</option><option value="excluded">Bị loại</option></select></label>
      <ol className="mt-3 max-h-[30rem] space-y-3 overflow-y-auto">{filtered.map(row => <li key={text(row.candidate_id)} className="min-w-0 rounded-lg border border-slate-200 p-3 text-xs leading-5"><p className="font-semibold text-slate-900">{row.included === true ? "Được chọn" : "Bị loại"}: {text(row.reason)}</p><p className="mt-1 break-all text-slate-500">Practice {text(row.candidate_id)}</p><p className="mt-1">Duyệt: {text(record(row.source_approval).review_status)} · Cây: {cropNames[text(record(row.crop_identity).expected, "")] ?? text(record(row.crop_identity).expected)} · Mốc tuổi: {text(record(row.age_stage).age_basis)}</p><details className="mt-2"><summary className="min-h-11 cursor-pointer py-2 font-semibold text-emerald-900">Chuỗi nguồn, điều kiện và quy tắc</summary><pre className="max-h-60 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-50 p-3">{json(row)}</pre></details></li>)}</ol>
    </details>
  </Card>;
}

export function AgronomicAdvisoryPanel({ advisory, admin = false, preview = false }: AgronomicAdvisoryPanelProps) {
  const [showAllActions, setShowAllActions] = useState(false);
  const data = record(advisory);
  if (!Object.keys(data).length) return null;
  const plan = record(data.irrigation_planning);
  const isPreview = preview || data.mode === "preview" || data.mode === "RESEARCH_PREVIEW" || plan.mode === "preview";
  if (isPreview && !admin) return <Card><p className="text-sm text-amber-900">Kết quả nghiên cứu đang chờ duyệt; phần xem thử chỉ dành cho quản trị viên.</p></Card>;
  const stage = record(data.growth_stage ?? plan.stage_estimate), age = record(plan.age), profile = record(data.crop_profile);
  const summary = record(plan.weather_summary ?? data.weather_summary), confidence = record(plan.rain_forecast_confidence ?? summary.rain_forecast_confidence);
  const decision = decisions[text(plan.decision, "")] ?? { label: "Chưa có quyết định lập lịch", tone: "border-slate-200 bg-slate-50 text-slate-800" };
  const window = record(plan.recommended_window), policy = record(record(plan.reasoning_trace).policy);
  const allEvidence = list(data.evidence ?? plan.evidence).map(record);
  const evidence = allEvidence.filter((item) => isPreview || item.review_status === "PUBLISHED");
  const actions = list(data.care_recommendations ?? data.actions).map(record).filter((item) => isPreview || item.review_status === "PUBLISHED");
  const uncertainty = [...new Set([...strings(plan.uncertainty), ...strings(data.limitations)])];
  const scenarios = strings(data.weather_scenarios);
  const crop = text(profile.name_vi, cropNames[text(plan.crop, "")] ?? "Cây đang xét");
  const stageCode = text(stage.stage_name_vi, stageNames[text(stage.stage_code, "")] ?? "Chưa có ánh xạ phù hợp");
  return <div className="min-w-0 space-y-4" data-testid="agronomic-advisory" data-advisory-mode={isPreview ? "preview" : "published"}>
    {isPreview && <div role="note" className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-950"><div className="flex items-start gap-2"><ShieldAlert size={19} className="mt-0.5 shrink-0" aria-hidden="true" /><div><p className="font-bold">Bản xem thử phục vụ nghiên cứu</p><p className="mt-1 text-sm leading-6">Candidate chưa được thẩm định nông học. Không dùng kết quả này để áp dụng ngoài ruộng.</p></div></div><ul className="mt-3 flex flex-wrap gap-2">{previewLabels.map((label) => <li key={label} className="rounded-md border border-amber-300 bg-white/70 px-2 py-1 text-[0.68rem] font-bold">{label}</li>)}</ul></div>}
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="text-lg font-bold text-[#173f31]">Kế hoạch chăm sóc theo dự báo</h2><p className="mt-1 text-sm text-slate-600">{crop}{age.days != null ? ` · ${text(age.days)} ngày ${text(age.basis, "chưa có mốc tuổi")}` : ""}</p></div><span className={`rounded-full px-3 py-1.5 text-xs font-semibold ${isPreview ? "bg-amber-100 text-amber-950" : "bg-emerald-100 text-emerald-950"}`}>{isPreview ? "Dữ liệu candidate" : "Luồng đã xuất bản"}</span></div>
      <div className="mt-4 border-t border-slate-100 pt-4"><p className="text-xs font-semibold text-slate-500">{stageStatuses[text(stage.resolution_status, "")] ?? "Trạng thái giai đoạn"}</p><p className="mt-1 font-semibold text-slate-900">{stageCode}</p>{stage.age_interval != null && <p className="mt-1 text-xs text-slate-600">Khoảng nguồn: {text(record(stage.age_interval).min)}–{text(record(stage.age_interval).max)} {text(record(stage.age_interval).basis)}</p>}<p className="mt-1 text-sm leading-6 text-slate-600">{text(stage.note, "Kế hoạch thời tiết có thể chạy khi chưa xác định chắc giai đoạn.")}</p></div>
      {Object.keys(plan).length > 0 && <section className={`mt-4 rounded-xl border p-4 ${decision.tone}`}><h3 className="flex items-center gap-2 font-bold"><Droplets size={18} aria-hidden="true" />{decision.label}</h3><p className="mt-2 text-sm leading-6">{text(plan.next_action, "Theo dõi dự báo mới trước khi chốt lịch.")}</p><p className="mt-2 text-xs leading-5">Cửa sổ đang xét: {time(window.start)} – {time(window.end)} (giờ Việt Nam)</p><p className="mt-3 border-t border-current/10 pt-3 text-xs leading-5">Chính sách lập lịch dự báo {text(record(plan.reasoning_trace).rule_version, "chưa có phiên bản")}; đây là heuristic, không phải ngưỡng sinh lý của cây. Không xác định nhu cầu nước thực tế, lượng hoặc thời gian tưới.</p></section>}
      <section className="mt-5"><h3 className="font-semibold text-slate-900">Độ tin cậy và nguồn dự báo</h3><p className="mt-2 text-sm leading-6 text-slate-700">Mưa: {confidence.level === "MODERATE" ? "mức vừa; chưa hiệu chuẩn cục bộ" : confidence.level === "LOW" ? "mức thấp" : "chưa đủ dữ liệu đáng tin"}. Hourly: {text(record(summary.hourly_source).status)}. MOS: {text(record(summary.mos).status)}.</p><p className="mt-1 text-xs leading-5 text-slate-600">Mưa MOS có kỹ năng cục bộ còn hạn chế; không dùng riêng để kết luận chắc chắn có mưa hoặc trời khô. Giá trị thiếu được giữ là thiếu.</p>{confidence.source_disagreement === true && <p className="mt-2 text-sm font-semibold text-amber-900">Các nguồn khác nhau về tín hiệu mưa; cần xem bản tin mới trước khi chốt lịch.</p>}
        {summary.during != null && <div className="mt-3 grid gap-3 lg:grid-cols-3"><ForecastPeriod title="Trước cửa sổ" value={summary.before} /><ForecastPeriod title="Trong cửa sổ" value={summary.during} /><ForecastPeriod title="Sau cửa sổ" value={summary.after} /></div>}
        {scenarios.length > 0 && <div className="mt-3 flex flex-wrap gap-2">{scenarios.map((value) => <span key={value} className="rounded-lg bg-slate-100 px-2.5 py-1.5 text-xs text-slate-700">{scenarioLabels[value] ?? value}</span>)}</div>}
      </section>
    </Card>
    {admin && <LifecycleReview value={data.lifecycle_profile} trace={data.reasoning_trace} />}
    <Card><h2 className="text-lg font-bold text-[#173f31]">{isPreview ? "Hành động để xem xét và kiểm chứng" : "Hành động chăm sóc có nguồn"}</h2>{actions.length ? <div className="mt-4 divide-y divide-slate-200">{(showAllActions ? actions : actions.slice(0, 4)).map((action, index) => {
      const ids = strings(action.evidence_ids);
      const ownEvidence = list(action.evidence).map(record).filter((item) => isPreview || item.review_status === "PUBLISHED");
      const references = ownEvidence.length ? ownEvidence : evidence.filter((item) => ids.includes(text(item.evidence_id, "")));
      return <article key={`${text(action.practice_id, "action")}-${index}`} className="py-4 first:pt-0 last:pb-0"><span className="inline-flex rounded-md bg-emerald-50 px-2 py-1 text-xs font-semibold text-emerald-900">{actionClasses[text(action.classification ?? action.action_class, "")] ?? "Hành động có điều kiện"}</span><h3 className="mt-2 text-sm font-semibold leading-6 text-slate-900">{text(action.title_vi, "Kiểm tra điều kiện nguồn trước khi thực hiện.")}</h3><p className="mt-1 text-sm leading-6 text-slate-600">{text(action.reason, "Đối chiếu điều kiện áp dụng và dự báo trong cửa sổ yêu cầu.")}</p>{list(action.unverified_conditions).length > 0 && <div className="mt-3 rounded-lg bg-amber-50 p-3 text-xs leading-5 text-amber-950"><p className="font-semibold">Điều kiện nguồn chưa được xác minh</p><ul className="mt-1 space-y-1">{list(action.unverified_conditions).map((condition, itemIndex) => <li key={itemIndex}>{text(record(condition).condition)}: {text(record(condition).expected, json(record(condition).expected))}</li>)}</ul></div>}
        <details className="mt-2"><summary className="min-h-11 cursor-pointer py-2 text-sm font-semibold text-emerald-900 focus-visible:rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700">Nguồn và vị trí trích dẫn ({references.length})</summary><div className="mt-2"><Evidence items={references} admin={admin} /></div>{admin && action.source_action != null && <p className="mt-3 whitespace-pre-wrap text-xs leading-5 text-slate-600">Nội dung practice nguồn: {text(action.source_action)}</p>}</details></article>;
    })}{actions.length > 4 && <button type="button" className="mt-3 min-h-11 text-sm font-semibold text-emerald-900 underline" aria-expanded={showAllActions} onClick={() => setShowAllActions(value => !value)}>{showAllActions ? "Thu gọn hành động" : `Xem thêm ${actions.length - 4} hành động có điều kiện`}</button>}</div> : <p className="mt-3 rounded-xl bg-slate-50 p-4 text-sm leading-6 text-slate-600">Chưa có thực hành đủ điều kiện cho ngữ cảnh này. Phần kế hoạch thời tiết và các giới hạn vẫn được hiển thị để theo dõi.</p>}</Card>
    {uncertainty.length > 0 && <Card><h2 className="flex items-center gap-2 font-bold text-[#173f31]"><Info size={18} aria-hidden="true" />Giới hạn và bước tiếp theo</h2><ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-6 text-slate-700">{uncertainty.slice(0, 3).map((value) => <li key={value}>{value}</li>)}</ul>{uncertainty.length > 3 && <details className="mt-2"><summary className="min-h-11 cursor-pointer py-2 text-sm font-semibold text-slate-700 focus-visible:rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700">Xem thêm {uncertainty.length - 3} giới hạn</summary><ul className="mt-2 list-disc space-y-2 pl-5 text-sm leading-6 text-slate-700">{uncertainty.slice(3).map((value) => <li key={value}>{value}</li>)}</ul></details>}</Card>}
    <Card><details><summary className="min-h-11 cursor-pointer py-2 font-semibold text-[#173f31] focus-visible:rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700">Bằng chứng liên quan ({evidence.length})</summary><div className="mt-3"><Evidence items={evidence} admin={admin} /></div></details>{Object.keys(policy).length > 0 && <details className="mt-2 border-t border-slate-100 pt-2"><summary className="min-h-11 cursor-pointer py-2 text-sm font-semibold text-slate-700 focus-visible:rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700">Chính sách lập lịch dự báo</summary><p className="mt-2 text-sm leading-6 text-slate-600">{text(policy.explanation_vi, "Các mốc phục vụ lập lịch, không phải ngưỡng sinh lý cây.")}</p><dl className="mt-3 grid gap-3 text-xs text-slate-700 sm:grid-cols-2"><div><dt className="text-slate-500">Phân loại cửa sổ khô</dt><dd className="mt-1">≤ {number(policy.dry_window_max_mm, "mm")} trong từng cửa sổ đã phủ đủ</dd></div><div><dt className="text-slate-500">Xem xét hoãn theo mưa dự báo</dt><dd className="mt-1">≥ {number(policy.defer_rain_min_mm, "mm")}</dd></div><div><dt className="text-slate-500">Chưa lập lịch bổ sung theo mưa dự báo</dt><dd className="mt-1">≥ {number(policy.no_additional_planned_rain_min_mm, "mm")}</dd></div><div><dt className="text-slate-500">Ngữ cảnh trước / sau</dt><dd className="mt-1">{number(policy.before_hours, "giờ")} / {number(policy.after_hours, "giờ")}</dd></div></dl></details>}{admin && <details className="mt-2 border-t border-slate-100 pt-2"><summary className="min-h-11 cursor-pointer py-2 text-sm font-semibold text-slate-700 focus-visible:rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700">Decision trace và điều kiện chọn hành động</summary><pre className="mt-3 max-h-[32rem] overflow-auto rounded-xl bg-slate-950 p-4 text-xs leading-6 text-slate-100">{json(data.reasoning_trace ?? plan.reasoning_trace)}</pre></details>}</Card>
  </div>;
}

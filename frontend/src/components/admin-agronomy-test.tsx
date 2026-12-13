import { useState, type FormEvent } from "react";
import { Play, ShieldCheck, ShieldAlert } from "lucide-react";
import { api } from "../services/api";
import type { ChatRequest, CropId } from "../types";
import { AgronomicAdvisoryPanel } from "./agronomic-advisory";
import { EmptyPanel, PageHeader, SectionHeading } from "./admin-ui";
import { LocationPicker, type SelectedLocation } from "./location-picker";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Input } from "./ui/input";

type Mode = "preview" | "published";
type Basis = "DAS" | "DAT" | "DAC";
type Method = "direct_sowing" | "transplant" | "cutting";
type TestRequest = ChatRequest & { crop_start_date?: string; planting_method?: Method };
type TestResponse = { mode?: string; labels?: string[]; request_normalized?: Record<string, unknown>; agronomic_advisory?: unknown; answer?: string; trace_id?: string; llm_status?: string; knowledge_release_id?: string; time_start?: string; time_end?: string };
const crops: [CropId, string][] = [["cai_xanh", "Cải xanh"], ["xa_lach", "Xà lách"], ["rau_muong", "Rau muống cạn"], ["ngo", "Ngò rí ăn lá"], ["cai_cuc", "Cải cúc ăn lá"]];
const selectClass = "mt-1 min-h-11 w-full rounded-xl border border-[#cbdac8] bg-white px-3 py-2 text-sm text-slate-900 shadow-sm focus:border-emerald-700 focus:outline-none focus:ring-4 focus:ring-emerald-100";
const presets: { label: string; crop: CropId; age: number; basis: Basis; question: string; method?: Method }[] = [
  { label: "1. Cải xanh 12 DAS · tưới sáng mai", crop: "cai_xanh", age: 12, basis: "DAS", question: "Sáng mai có nên tưới cải xanh 12 ngày sau gieo không?" },
  { label: "2. Xà lách 20 DAS · nắng nóng", crop: "xa_lach", age: 20, basis: "DAS", question: "Xà lách 20 ngày sau gieo, nếu ngày mai dự báo nắng nóng thì cần chăm sóc thế nào?" },
  { label: "3. Rau muống cạn 18 DAS · mưa và tưới", crop: "rau_muong", age: 18, basis: "DAS", question: "Rau muống cạn 18 ngày sau gieo, ngày mai dự báo mưa thì có nên tưới không?" },
  { label: "4. Ngò rí 15 DAS · mưa lớn", crop: "ngo", age: 15, basis: "DAS", question: "Ngò rí 15 ngày sau gieo, nếu ngày mai dự báo mưa lớn thì cần làm gì?" },
  { label: "5. Cải cúc 15 DAS · tưới và chăm sóc", crop: "cai_cuc", age: 15, basis: "DAS", question: "Sáng mai có nên tưới cải cúc 15 ngày sau gieo và cần chú ý gì?" },
  { label: "6. Rau muống 5 DAC · chăm sóc sau cắt", crop: "rau_muong", age: 5, basis: "DAC", question: "Rau muống cạn 5 ngày sau cắt, nếu dự báo trời nóng thì chăm sóc tái sinh thế nào?" },
  { label: "7. Rau muống 13 DAC · kiểm tra thu hoạch", crop: "rau_muong", age: 13, basis: "DAC", question: "Rau muống cạn 13 ngày sau cắt: kiểm tra khả năng thu hoạch tái sinh và thời tiết ngày mai." },
  { label: "8. Cải xanh · gió mạnh và vòm che", crop: "cai_xanh", age: 12, basis: "DAS", question: "Cải xanh 12 ngày sau gieo đang dùng vòm che thấp; nếu ngày mai dự báo gió mạnh thì cần chú ý gì?" },
  { label: "9. Xà lách · mưa trước lịch bón thúc", crop: "xa_lach", age: 20, basis: "DAS", question: "Xà lách 20 ngày sau gieo, nếu ngày mai dự báo mưa trước lịch bón thúc thì nên điều chỉnh kế hoạch thế nào?" },
  { label: "10. Ngò rí · RH cao, không triệu chứng", crop: "ngo", age: 15, basis: "DAS", question: "Ngò rí 15 ngày sau gieo chưa có triệu chứng bệnh; nếu ngày mai dự báo ẩm cao thì cần theo dõi gì?" },
];

async function previewRequest(payload: TestRequest): Promise<TestResponse> {
  const baseUrl = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api").replace(/\/$/, "");
  let response: Response;
  try { response = await fetch(`${baseUrl}/admin/rag-v2/agronomy/preview`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }); }
  catch { throw new Error("Không kết nối được backend. Kiểm tra kết nối và chạy lại."); }
  if (!response.ok) {
    let detail = "";
    try { const body = await response.json() as { detail?: unknown }; if (typeof body.detail === "string") detail = body.detail; } catch { /* proxy may return no JSON */ }
    if (response.status === 401 || response.status === 403) throw new Error("Phiên quản trị không hợp lệ hoặc không có quyền xem thử. Đăng nhập lại trước khi chạy.");
    throw new Error(detail || `Không chạy được bản xem thử (HTTP ${response.status}). Kiểm tra đầu vào và thử lại.`);
  }
  return response.json() as Promise<TestResponse>;
}

function today(): string { return new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date()); }
const localIso = (value: string) => new Date(`${value}:00+07:00`).toISOString();

export function AdminAgronomyTestScreen() {
  const [mode, setMode] = useState<Mode>("preview");
  const [crop, setCrop] = useState<CropId>("cai_xanh");
  const [age, setAge] = useState("12");
  const [basis, setBasis] = useState<Basis>("DAS");
  const [startDate, setStartDate] = useState("");
  const [method, setMethod] = useState<Method | "">("");
  const [question, setQuestion] = useState(presets[0].question);
  const [selectedPreset, setSelectedPreset] = useState("0");
  const [location, setLocation] = useState<SelectedLocation>();
  const [windowStart, setWindowStart] = useState("");
  const [windowEnd, setWindowEnd] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<{ response: TestResponse; mode: Mode }>();
  const choosePreset = (value: string) => {
    setSelectedPreset(value);
    const preset = presets[Number(value)];
    if (!preset) return;
    setCrop(preset.crop); setAge(String(preset.age)); setBasis(preset.basis); setQuestion(preset.question); setMethod(preset.method ?? ""); setStartDate(""); setError("");
  };
  const changeMode = (next: Mode) => { setMode(next); setError(""); };
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setError("");
    if (!location) { setError("Chọn vị trí để hệ thống lấy đúng dự báo."); return; }
    if (!startDate && (!age.trim() || !Number.isInteger(Number(age)) || Number(age) < 0 || Number(age) > 3650)) { setError("Nhập tuổi cây từ 0 đến 3650 ngày hoặc chọn ngày bắt đầu."); return; }
    if (Boolean(windowStart) !== Boolean(windowEnd)) { setError("Chọn cả thời điểm bắt đầu và kết thúc của cửa sổ kiểm thử."); return; }
    if (windowStart && windowEnd && (windowStart >= windowEnd || new Date(localIso(windowEnd)).valueOf() - new Date(localIso(windowStart)).valueOf() > 15 * 86400000)) { setError("Cửa sổ phải có giờ kết thúc sau giờ bắt đầu và không dài quá 15 ngày."); return; }
    const payload: TestRequest = { question: question.trim(), crop, age_basis: basis, production_system: "upland", rag_version: "v2", advisory_usage_mode: "published",
      ...(startDate ? { crop_start_date: startDate } : { crop_age_days: Number(age) }),
      ...(method ? { planting_method: method } : {}),
      location_label: location.label, latitude: location.latitude, longitude: location.longitude,
      ...(windowStart && windowEnd ? { dashboard_window: { start: localIso(windowStart), end: localIso(windowEnd), label: "Cửa sổ kiểm thử được chọn", timezone: "Asia/Ho_Chi_Minh" } } : {}) };
    setLoading(true);
    try { const response = mode === "preview" ? await previewRequest(payload) : await api.chat(payload, "admin"); setResult({ response, mode }); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Không chạy được kiểm thử. Thử lại sau."); }
    finally { setLoading(false); }
  };
  const response = result?.response;
  return <div className="min-w-0 space-y-5">
    <PageHeader title="Kiểm thử tư vấn nông học" description="Chọn tình huống, nhập bối cảnh và xem câu trả lời." />
    <div className="ops-test-workspace"><Card><SectionHeading title="Chuẩn bị câu hỏi" detail="Chọn chế độ, bối cảnh cây và vị trí trước khi chạy."/><div className="mt-4 grid gap-3 sm:grid-cols-2" aria-label="Chế độ dữ liệu kiểm thử">{([ ["preview", "Xem thử nghiên cứu", "Thử nội dung có nguồn; chưa được thẩm định nông học."], ["published", "Luồng đã xuất bản", "Chỉ dùng hồ sơ đã duyệt, đủ điều kiện cho luồng đang dùng."] ] as const).map(([value, label, description]) => <button key={value} type="button" aria-pressed={mode === value} disabled={loading} onClick={() => changeMode(value)} className={`ops-test-mode min-h-24 rounded-xl border p-4 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 focus-visible:ring-offset-2 disabled:cursor-wait ${mode === value ? "border-emerald-700 bg-emerald-50 text-emerald-950" : "border-slate-200 bg-white text-slate-700 hover:border-emerald-300"}`}><span className="flex items-center gap-2 text-sm font-bold">{value === "preview" ? <ShieldAlert size={17} aria-hidden="true" /> : <ShieldCheck size={17} aria-hidden="true" />}{label}</span><span className="mt-1 block text-xs leading-5">{description}</span></button>)}</div>
      {mode === "preview" && <div role="note" className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs leading-6 text-amber-950"><p className="font-bold">Bản nghiên cứu — chưa thẩm định nông học, không áp dụng trực tiếp ngoài ruộng</p><p>Chế độ nghiên cứu không thay đổi trạng thái duyệt của dữ liệu.</p></div>}
      <form onSubmit={submit} className="ops-test-form mt-5 space-y-4" aria-busy={loading}>
        <div className="admin-form-block"><h3 className="admin-block-title">Tình huống mẫu</h3>        <label className="text-sm font-semibold text-slate-700 md:col-span-2">Câu hỏi kiểm thử mẫu<select className={selectClass} value={selectedPreset} onChange={(event) => choosePreset(event.target.value)} disabled={loading}>{presets.map((preset, index) => <option key={preset.label} value={index}>{preset.label}</option>)}</select><span className="mt-1 block text-xs font-normal leading-5 text-slate-500">Mẫu chỉ điền câu hỏi và bối cảnh cây. Thời tiết được đọc từ dịch vụ dự báo, không thay bằng tình huống giả lập.</span></label>
</div>
        <div className="admin-form-block"><h3 className="admin-block-title">Bối cảnh cây trồng</h3><div className="grid gap-4 md:grid-cols-2">        <label className="text-sm font-semibold text-slate-700">Cây trồng<select value={crop} onChange={(event) => setCrop(event.target.value as CropId)} className={selectClass} disabled={loading}>{crops.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select></label>
        <label className="text-sm font-semibold text-slate-700">Mốc tính tuổi<select value={basis} onChange={(event) => setBasis(event.target.value as Basis)} className={selectClass} disabled={loading}><option value="DAS">DAS — ngày sau gieo</option><option value="DAT">DAT — ngày sau trồng/cấy</option><option value="DAC">DAC — ngày sau cắt</option></select></label>
        <label className="text-sm font-semibold text-slate-700">Tuổi cây (ngày)<Input className="mt-1" type="number" min={0} max={3650} step={1} value={age} onChange={(event) => { setAge(event.target.value); if (event.target.value) setStartDate(""); }} required={!startDate} disabled={loading} placeholder="Nhập tuổi hoặc chọn ngày bắt đầu" /></label>
        <label className="text-sm font-semibold text-slate-700">Ngày {basis === "DAS" ? "gieo" : basis === "DAT" ? "trồng/cấy" : "cắt"} (tùy chọn)<Input className="mt-1" type="date" max={today()} value={startDate} onChange={(event) => { setStartDate(event.target.value); if (event.target.value) setAge(""); }} disabled={loading} /><span className="mt-1 block text-xs font-normal text-slate-500">Hệ thống tính tuổi từ ngày này theo giờ Việt Nam.</span></label>
        <label className="text-sm font-semibold text-slate-700 md:col-span-2">Phương pháp trồng (nếu đã biết)<select value={method} onChange={(event) => setMethod(event.target.value as Method | "")} className={selectClass} disabled={loading}><option value="">Chưa cung cấp</option><option value="direct_sowing">Gieo trực tiếp</option><option value="transplant">Trồng/cấy cây con</option><option value="cutting">Trồng bằng hom/cành</option></select></label>
</div></div>
        <div className="admin-form-block"><h3 className="admin-block-title">Vị trí và câu hỏi</h3><div className="grid gap-4 md:grid-cols-2">        <LocationPicker value={location} onChange={(next) => { setLocation(next); setError(""); }} />
        <label className="text-sm font-semibold text-slate-700 md:col-span-2">Câu hỏi<textarea className={`${selectClass} min-h-28 resize-y leading-6`} maxLength={4000} value={question} onChange={(event) => setQuestion(event.target.value)} required disabled={loading} /></label>
        <details className="rounded-xl border border-slate-200 px-4 md:col-span-2"><summary className="min-h-11 cursor-pointer py-3 text-sm font-semibold text-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700">Chọn cửa sổ dự báo cụ thể (tùy chọn)</summary><p className="mb-3 text-xs leading-5 text-slate-500">Để trống để hệ thống lấy thời gian trong câu hỏi. Mốc bên dưới dùng giờ Việt Nam.</p><div className="mb-4 grid gap-3 sm:grid-cols-2"><label className="text-sm text-slate-700">Từ thời điểm<Input className="mt-1" type="datetime-local" value={windowStart} onChange={(event) => setWindowStart(event.target.value)} disabled={loading} /></label><label className="text-sm text-slate-700">Đến thời điểm<Input className="mt-1" type="datetime-local" value={windowEnd} onChange={(event) => setWindowEnd(event.target.value)} disabled={loading} /></label></div>{(windowStart || windowEnd) && <Button className="mb-4 min-h-11" variant="ghost" onClick={() => { setWindowStart(""); setWindowEnd(""); }} disabled={loading}>Dùng thời gian trong câu hỏi</Button>}</details>
</div></div>
        {error && <p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm leading-6 text-rose-900 md:col-span-2">{error}</p>}
        <div className="ops-test-actions flex flex-col gap-3"><Button type="submit" disabled={loading || !question.trim()} className="min-h-11 w-full sm:w-auto"><Play size={16} aria-hidden="true" />{loading ? "Đang đọc bằng chứng và dự báo…" : mode === "preview" ? "Chạy bản xem thử nghiên cứu" : "Chạy luồng đã xuất bản"}</Button><p role="status" aria-live="polite" className="text-xs leading-5 text-slate-500">{loading ? "Đang xử lý yêu cầu. Kết quả sẽ giữ rõ chế độ dữ liệu của lần chạy." : "Không thay đổi dữ liệu duyệt hoặc kích hoạt bản phát hành."}</p></div>
      </form>
    </Card>
    <aside className="ops-test-results"><Card><SectionHeading title="Tình huống đang nhập"/><dl className="ops-info-grid"><div><dt>Cây và tuổi</dt><dd>{crops.find(([id])=>id===crop)?.[1]} · {startDate ? `Từ ${startDate}` : `${age||'—'} ngày`} ({basis})</dd></div><div><dt>Vị trí</dt><dd>{location?.label??'Chưa chọn vị trí'}</dd></div><div><dt>Chế độ</dt><dd>{mode==='preview'?'Xem thử nghiên cứu':'Luồng đã xuất bản'}</dd></div></dl></Card>
    {response ? <section aria-label="Kết quả kiểm thử" className="min-w-0 space-y-4"><Card><h2 className="font-bold text-[#173f31]">Kết quả lần chạy gần nhất</h2><p className="mt-2 text-sm leading-6 text-slate-600">Chế độ: <span className="font-semibold">{result.mode === "preview" ? "Xem thử nghiên cứu" : "Luồng đã xuất bản"}</span>{response.llm_status ? ` · Diễn đạt: ${response.llm_status}` : ""}</p>{result.mode !== mode && <p className="mt-2 text-sm text-amber-900">Bạn đã đổi chế độ đầu vào. Kết quả bên dưới vẫn thuộc lần chạy trước; chạy lại để kiểm tra chế độ mới.</p>}{response.answer && <details className="mt-3"><summary className="cursor-pointer text-sm font-semibold">Xem toàn văn câu trả lời</summary><p className="mt-3 whitespace-pre-wrap text-sm leading-7 text-slate-800">{response.answer}</p></details>}{response.trace_id && <p className="mt-3 break-all text-xs text-slate-500">Trace ID: {response.trace_id}</p>}</Card><AgronomicAdvisoryPanel advisory={response.agronomic_advisory} admin preview={result.mode === "preview"} /></section> : <EmptyPanel title="Chưa có kết quả kiểm thử" detail="Chọn vị trí, xác nhận cây và mốc tuổi, rồi chạy một câu hỏi mẫu hoặc câu hỏi của bạn." />}
    </aside></div>
  </div>;
}

import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../services/api";
import type { CuratedFactReview, CuratedSourceReview } from "../types";
import { EmptyPanel, ErrorPanel, formatAdminDate, LoadingPanel, SectionHeading, MetricTile } from "./admin-ui";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Input } from "./ui/input";

const field = "w-full rounded-lg border border-[#c7d9c7] bg-white px-3 py-2 text-sm text-[#173f31] focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-700";
const label = "block text-xs font-semibold text-[#365b48]";

export function SourceReview({ source }: { source: CuratedSourceReview }) {
  const client = useQueryClient();
  const [decision, setDecision] = useState<"RIGHTS_VERIFIED" | "NEEDS_REVIEW" | "RESTRICTED">("NEEDS_REVIEW");
  const [reason, setReason] = useState("");
  const [proof, setProof] = useState("");
  const [permissions, setPermissions] = useState({ snapshot_allowed: false, quote_allowed: false, embedding_allowed: false, excerpt_publication_allowed: false });
  const mutation = useMutation({ mutationFn: () => api.reviewCuratedSource(source.source_id, { decision, reason: reason.trim(), proof_reference: proof.trim() || undefined, ...permissions }),
    onSuccess: () => { setReason(""); void client.invalidateQueries({ queryKey: ["curated-review"] }); void client.invalidateQueries({ queryKey: ["admin-agronomy"] }); } });
  const submit = (event: FormEvent) => { event.preventDefault(); mutation.mutate(); };
  const permissionLabels: [keyof typeof permissions, string][] = [
    ["snapshot_allowed", "Lưu bản gốc nội bộ"], ["quote_allowed", "Trích dẫn có nguồn"],
    ["embedding_allowed", "Tạo embedding"], ["excerpt_publication_allowed", "Hiển thị đoạn trích cho người dùng"],
  ];
  return <details className="ops-source-card" data-rights={source.rights_verified} data-testid={`source-${source.source_id}`}>
    <summary className="cursor-pointer list-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-700">
      <span className="flex flex-wrap items-center justify-between gap-2"><span className="font-semibold text-[#173f31]">{source.title}</span><span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${source.rights_verified ? "bg-emerald-100 text-emerald-900" : "bg-amber-100 text-amber-900"}`}>{source.rights_verified ? "Quyền đã xác minh" : "Quyền chưa xác minh"}</span></span>
      <span className="mt-1 block text-xs text-slate-600">{source.organization || "Cơ quan phát hành chưa ghi rõ"} · {source.fact_count} fact · {source.crop_id}</span>
    </summary>
    <div className="mt-4 border-t border-[#e1e9df] pt-4 text-sm text-slate-700">
      <a className="break-all font-medium text-emerald-800 underline" href={source.url} target="_blank" rel="noreferrer">Mở nguyên bản nguồn</a>
      <p className="mt-2">Ghi chú metadata nguồn: {source.license_notes || "Chưa có điều khoản tái sử dụng được ghi nhận."}</p>
      {source.rights_inspection && <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm"><strong>Kiểm tra kỹ thuật:</strong> {source.rights_inspection.observation} <a className="text-emerald-800 underline" href={source.rights_inspection.proof_url} target="_blank" rel="noreferrer">Xem căn cứ</a>. Trạng thái: {source.rights_inspection.status}.</p>}
      <p className="mt-1 text-amber-800">Việc tài liệu công khai không tự chứng minh quyền lưu bản sao, embedding hoặc phát hành lại đoạn trích.</p>
      {source.rights_review && <p className="mt-3 rounded-lg bg-[#f2f6f0] p-3 text-xs">Lần duyệt gần nhất: {source.rights_review.decision} · {source.rights_review.reviewer} · {formatAdminDate(source.rights_review.timestamp)}<br />{source.rights_review.reason}{source.rights_review.proof_reference ? ` · Căn cứ: ${source.rights_review.proof_reference}` : ""}</p>}
      <form className="mt-4 grid gap-3" onSubmit={submit}>
        <label className={label}>Quyết định về quyền<select className={`${field} mt-1`} value={decision} onChange={(event) => setDecision(event.target.value as typeof decision)}><option value="NEEDS_REVIEW">Cần kiểm tra thêm</option><option value="RIGHTS_VERIFIED">Đã có căn cứ cho cả bốn quyền</option><option value="RESTRICTED">Không đủ quyền sử dụng</option></select></label>
        <div className="grid gap-2 sm:grid-cols-2">{permissionLabels.map(([key, title]) => <label key={key} className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1 accent-emerald-800" checked={permissions[key]} onChange={(event) => setPermissions((current) => ({ ...current, [key]: event.target.checked }))} />{title}</label>)}</div>
        <label className={label}>Căn cứ quyền sử dụng<input className={`${field} mt-1`} value={proof} onChange={(event) => setProof(event.target.value)} placeholder="URL điều khoản, giấy phép hoặc mã văn bản chấp thuận" /></label>
        <label className={label}>Lý do quyết định<textarea className={`${field} mt-1 min-h-20`} value={reason} onChange={(event) => setReason(event.target.value)} minLength={8} maxLength={4000} required placeholder="Ghi rõ điều khoản đã đọc và phạm vi quyền; nếu chưa rõ, nêu phần còn thiếu." /></label>
        <div className="flex items-center gap-3"><Button type="submit" size="sm" disabled={mutation.isPending || (decision === "RIGHTS_VERIFIED" && (!proof.trim() || !Object.values(permissions).every(Boolean)))}>{mutation.isPending ? "Đang lưu…" : "Lưu duyệt nguồn"}</Button>{mutation.error && <span role="alert" className="text-xs text-rose-800">{mutation.error.message}</span>}</div>
      </form>
    </div>
  </details>;
}

function FactReview({ fact, hidden }: { fact: CuratedFactReview; hidden?: boolean }) {
  const client = useQueryClient();
  const [decision, setDecision] = useState<"ACCEPT_FOR_PROJECT" | "NEEDS_REVIEW" | "REJECT_FOR_PROJECT">("NEEDS_REVIEW");
  const [applicability, setApplicability] = useState("");
  const [reason, setReason] = useState("");
  const mutation = useMutation({ mutationFn: () => api.reviewCuratedFact(fact.fact_id, { decision, applicability: applicability.trim(), reason: reason.trim() }),
    onSuccess: () => { setReason(""); void client.invalidateQueries({ queryKey: ["curated-review"] }); } });
  const submit = (event: FormEvent) => { event.preventDefault(); mutation.mutate(); };
  const age = fact.age_basis && fact.age_min_days != null && fact.age_max_days != null ? `${fact.age_basis} ${fact.age_min_days}–${fact.age_max_days}` : "Không có khoảng tuổi được xác lập";
  return <details hidden={hidden} className="ops-fact-row border-b border-[#e2e9e0] last:border-b-0" data-testid={`fact-${fact.fact_id}`}>
    <summary className="grid cursor-pointer list-none gap-2 px-4 py-4 hover:bg-[#f7faf6] focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-700 md:grid-cols-[9rem_minmax(0,2fr)_minmax(0,1fr)_9rem] md:items-start md:gap-4">
      <span className="font-semibold text-[#173f31]">{fact.crop_name}</span>
      <span className="text-sm text-slate-900">{fact.main_content}</span>
      <span className="text-xs text-slate-600">{fact.source_title}<span className="mt-1 block">{fact.production_system} · {age}</span></span>
      <span className={`w-fit rounded-full px-2 py-1 text-xs font-semibold ${fact.release_eligible ? "bg-emerald-100 text-emerald-900" : fact.project_review?.decision === "REJECT_FOR_PROJECT" ? "bg-rose-100 text-rose-900" : "bg-amber-100 text-amber-900"}`}>{fact.release_eligible ? "Đủ điều kiện" : fact.project_review?.decision === "ACCEPT_FOR_PROJECT" ? "Chờ quyền/nguồn" : fact.project_review?.decision === "REJECT_FOR_PROJECT" ? "Không đưa vào" : "Chờ duyệt"}</span>
    </summary>
    <div className="grid gap-5 border-t border-[#e2e9e0] bg-[#f9fbf8] px-4 py-5 lg:grid-cols-2">
      <div className="space-y-3 text-sm text-slate-700"><div><p className={label}>Nguyên văn evidence</p><p className="mt-1 whitespace-pre-wrap">{fact.statement}</p></div><p><span className="font-semibold">Phạm vi:</span> {fact.applicability}</p><p><span className="font-semibold">Giới hạn:</span> {fact.limitations}</p><p><span className="font-semibold">Lý do chọn:</span> {fact.selection_reason}</p><p className="break-all text-xs"><span className="font-semibold">Locator:</span> {JSON.stringify(fact.locator)}</p><a className="inline-block font-medium text-emerald-800 underline" href={fact.source_url} target="_blank" rel="noreferrer">Đọc nguồn gốc</a><p className="break-all text-xs text-slate-500">Fact {fact.fact_id} · evidence {fact.evidence_id}</p></div>
      <div>{fact.project_review && <p className="mb-3 rounded-lg bg-white p-3 text-xs text-slate-700">Lần duyệt gần nhất: {fact.project_review.decision} · {fact.project_review.reviewer} · {formatAdminDate(fact.project_review.timestamp)}<br />{fact.project_review.reason}<br />Phạm vi đã duyệt: {fact.project_review.applicability}</p>}
        <form className="grid gap-3" onSubmit={submit}><label className={label}>Quyết định cho dự án<select className={`${field} mt-1`} value={decision} onChange={(event) => setDecision(event.target.value as typeof decision)}><option value="NEEDS_REVIEW">Cần xem xét thêm</option><option value="ACCEPT_FOR_PROJECT">Chấp nhận trong phạm vi dự án</option><option value="REJECT_FOR_PROJECT">Không dùng cho dự án</option></select></label><label className={label}>Phạm vi áp dụng đã kiểm tra<textarea className={`${field} mt-1 min-h-16`} value={applicability} onChange={(event) => setApplicability(event.target.value)} minLength={8} maxLength={2000} required placeholder="Ví dụ: rau ăn lá, trồng cạn ngoài trời; chỉ tham khảo định tính tại Gia Lai." /></label><label className={label}>Lý do<textarea className={`${field} mt-1 min-h-16`} value={reason} onChange={(event) => setReason(event.target.value)} minLength={8} maxLength={4000} required placeholder="Nêu bằng chứng, giới hạn và lý do chấp nhận hoặc giữ lại." /></label><div className="flex items-center gap-3"><Button type="submit" size="sm" disabled={mutation.isPending}>{mutation.isPending ? "Đang lưu…" : "Lưu duyệt fact"}</Button>{mutation.error && <span role="alert" className="text-xs text-rose-800">{mutation.error.message}</span>}</div></form>
      </div>
    </div>
  </details>;
}

export function AdminCuratedReview() {
  const [search,setSearch]=useState("");
  const [crop,setCrop]=useState("");
  const [status,setStatus]=useState("all");
  const query = useQuery({ queryKey: ["curated-review"], queryFn: api.curatedReview });
  if (query.isLoading) return <Card><SectionHeading title="Chốt tri thức cho dự án" /><div className="mt-4"><LoadingPanel rows={3} /></div></Card>;
  if (!query.data) return <Card><SectionHeading title="Chốt tri thức cho dự án" /><div className="mt-4"><ErrorPanel error={query.error} retry={() => void query.refetch()} /></div></Card>;
  const data = query.data;
  const visible = data.facts.filter(fact=>(!crop||fact.crop_id===crop)&&(!search.trim()||`${fact.main_content} ${fact.source_title} ${fact.statement}`.toLocaleLowerCase('vi').includes(search.trim().toLocaleLowerCase('vi')))&&(status==='all'||(status==='ready'?fact.release_eligible:status==='rejected'?fact.project_review?.decision==='REJECT_FOR_PROJECT':!fact.release_eligible&&fact.project_review?.decision!=='REJECT_FOR_PROJECT')));
  const visibleIds=new Set(visible.map(fact=>fact.fact_id));
  const cropOptions=[...new Map(data.facts.map(fact=>[fact.crop_id,fact.crop_name])).entries()];
  return <div className="space-y-4"><div className="ops-summary-grid"><MetricTile label="Nội dung tuyển chọn" value={data.facts.length}/><MetricTile label="Đủ điều kiện cho bản dự thảo" value={data.ready_fact_count} note="Quyền nguồn và quyết định cho dự án; chưa tự áp dụng release." tone="success"/><MetricTile label="Nguồn chưa xác minh quyền" value={data.sources.filter(source=>!source.rights_verified).length} tone={data.sources.some(source=>!source.rights_verified)?'warning':'default'}/></div><Card><SectionHeading title="Chốt tri thức cho dự án" detail={`Bản dự thảo ${data.release_id}. ${data.ready_fact_count}/${data.facts.length} fact đủ quyền nguồn và được chấp nhận cho dự án. Chat hiện đọc ${data.active_release_id}.`} />
    <div className="mt-3"><Button size="sm" variant="outline" onClick={() => void query.refetch()} disabled={query.isFetching}>{query.isFetching ? "Đang đối chiếu…" : "Đối chiếu lại nguồn"}</Button></div>
    <p className="mt-3 text-sm text-slate-700">Mỗi quyết định được ghi cùng tài khoản quản trị, thời điểm, lý do, phạm vi và ID nguồn/fact. Chấp nhận cho dự án chưa phải kiểm định nông học; không tự kích hoạt release.</p>
    <details className="admin-fold mt-4"><summary>Quyền sử dụng của {data.sources.length} nguồn</summary><p className="mb-3 text-xs leading-6 text-slate-600">Duyệt từng nguồn; nguồn thiếu quyền không chặn nội dung từ nguồn khác.</p><div className="grid gap-3">{data.sources.map(source=><SourceReview key={source.source_id} source={source}/>)}</div></details>
  </Card>
  <Card><SectionHeading title="Danh sách nội dung cần đối chiếu" detail="Mở từng hàng để xem nguyên văn, locator, phạm vi và lưu quyết định. Hàng này lấy trực tiếp từ PostgreSQL và snapshot nguồn." />
    <div className="ops-review-filters"><label>Tìm nội dung hoặc nguồn<Input type="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Từ khóa trong nội dung, tên nguồn"/></label><label>Cây trồng<select className={field} value={crop} onChange={e=>setCrop(e.target.value)}><option value="">Tất cả cây</option>{cropOptions.map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label><label>Trạng thái quyết định<select className={field} value={status} onChange={e=>setStatus(e.target.value)}><option value="all">Tất cả</option><option value="pending">Cần xử lý</option><option value="ready">Đủ điều kiện</option><option value="rejected">Không đưa vào</option></select></label></div><p className="ops-list-count" role="status">Hiển thị {visible.length} / {data.facts.length} nội dung. Bộ lọc chỉ thay đổi phần hiển thị.</p>
    {data.facts.length>0&&!visible.length&&<EmptyPanel title="Không có nội dung khớp" detail="Đổi cây, trạng thái hoặc từ tìm kiếm để xem lại danh sách."/>}
    {data.facts.length ? <div className="mt-4 overflow-hidden rounded-xl border border-[#d5e2d3]"><div className="hidden bg-[#eff5ed] px-4 py-2 text-xs font-semibold text-[#365b48] md:grid md:grid-cols-[9rem_minmax(0,2fr)_minmax(0,1fr)_9rem] md:gap-4"><span>Cây</span><span>Nội dung fact</span><span>Nguồn và phạm vi</span><span>Trạng thái</span></div>{data.facts.map((fact) => <FactReview key={fact.fact_id} fact={fact} hidden={!visibleIds.has(fact.fact_id)} />)}</div> : <div className="mt-4"><EmptyPanel title="Chưa có fact phù hợp" detail="Kiểm tra nguồn đã công bố và trạng thái technical verification." /></div>}
  </Card></div>;
}

import { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { AdminAgronomyInventory, CuratedSourceReview } from "../types";
import { api } from "../services/api";
import { SourceReview } from "./admin-curated-review";
import { SectionHeading, StatusBadge, formatAdminDate } from "./admin-ui";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Input } from "./ui/input";

type Kind = "evidence" | "facts" | "stages" | "requirements" | "practices";
type Row = Record<string, unknown>;
type Item = { id: string; kind: Kind; crop: string; row: Row; title: string; status: string };
const obj = (v: unknown): Row => v && typeof v === "object" && !Array.isArray(v) ? v as Row : {};
const txt = (v: unknown): string => v == null || v === "" ? "Chưa ghi nhận" : typeof v === "string" ? v : JSON.stringify(v);
const arr = (v: unknown): Row[] => Array.isArray(v) ? v.map(obj) : [];
const selectClass = "h-10 w-full rounded-lg border border-[#c7d9c7] bg-white px-3 text-sm text-[#173f31]";
const names: Record<Kind, string> = { evidence: "Bằng chứng gốc", facts: "Phát biểu tri thức", stages: "Giai đoạn / mốc thu hoạch", requirements: "Tham chiếu môi trường", practices: "Hành động chăm sóc" };

export function AdminAgronomyReview({ inventory }: { inventory: AdminAgronomyInventory }) {
  const client = useQueryClient();
  const [kind, setKind] = useState<Kind>("practices");
  const [crop, setCrop] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [decision, setDecision] = useState<"APPROVED" | "PUBLISHED" | "REJECTED">("REJECTED");
  const [reason, setReason] = useState("");
  const [applicability, setApplicability] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [message, setMessage] = useState("");
  const raw = inventory as unknown as Row;
  const all = useMemo<Item[]>(() => {
    const evidence = arr(raw.evidence);
    const facts = arr(raw.facts).length ? arr(raw.facts) : evidence.flatMap(row => arr(row.facts));
    const rows: Item[] = [];
    const add = (k: Kind, row: Row, cropName?: string) => {
      const id = txt(row[{ evidence: "evidence_id", facts: "fact_id", stages: "stage_id", requirements: "requirement_id", practices: "practice_id" }[k]]);
      const title = k === "evidence" ? txt(row.statement) : k === "facts" ? txt(row.main_content ?? obj(row.fact_payload).impact ?? obj(row.fact_payload).evidence_statement ?? row.evidence_statement) : k === "practices" ? txt(row.recommended_action) : k === "stages" ? `${txt(row.record_kind)} · ${txt(row.stage_name_vi)} · ${txt(row.age_basis)} ${txt(row.age_min_day)}–${txt(row.age_max_day)}` : `${txt(row.metric)} · ${row.value_min ?? "?"}–${row.value_max ?? "?"} ${txt(row.unit)} · ${txt(row.statistic)}/${txt(row.temporal_basis)}`;
      rows.push({ id, kind: k, crop: cropName ?? txt(row.crop_id), title, status: txt(row.review_status), row });
    };
    evidence.forEach(row => add("evidence", row)); facts.forEach(row => add("facts", row));
    arr(raw.crops).forEach(c => (["stages", "requirements", "practices"] as Kind[]).forEach(k => arr(c[k]).forEach(row => add(k, row, txt(c.name_vi)))));
    return rows;
  }, [inventory]);
  const filtered = all.filter(item => item.kind === kind && (!crop || item.row.crop_id === crop) && `${item.title} ${txt(item.row.source_title)}`.toLocaleLowerCase("vi").includes(query.toLocaleLowerCase("vi")));
  const visible = filtered.slice(page * 12, page * 12 + 12);
  const chosen = all.filter(row => row.kind === kind && selected.includes(row.id));
  const can = (item: Item) => {
    if (!["REVIEW_REQUIRED", "APPROVED"].includes(item.status)) return false;
    if (decision === "REJECTED") return true;
    if (decision === "APPROVED") return ["evidence", "facts"].includes(item.kind);
    return item.kind !== "evidence" && item.row.rights_verified === true && (item.kind !== "facts" || item.status === "APPROVED");
  };
  const sources = new Map<string, CuratedSourceReview>();
  all.filter(row => !crop || row.row.crop_id === crop).forEach(({ row }) => {
    if (typeof row.source_id !== "string" || sources.has(row.source_id)) return;
    sources.set(row.source_id, { source_id: row.source_id, title: txt(row.source_title), url: txt(row.source_url),
      organization: typeof row.source_organization === "string" ? row.source_organization : null,
      crop_id: txt(row.crop_id), license_notes: typeof row.license_notes === "string" ? row.license_notes : null,
      rights_verified: row.rights_verified === true, rights_review: row.rights_review as CuratedSourceReview["rights_review"] ?? null,
      fact_count: all.filter(item => item.kind === "facts" && item.row.source_id === row.source_id).length });
  });
  const mutation = useMutation({ mutationFn: () => api.reviewAgronomyBatch({ items: chosen.map(item => ({ kind: item.kind, record_id: item.id, decision })), reason: reason.trim(), applicability: applicability.trim() }),
    onSuccess: result => { setMessage(`Đã ghi ${result.items.length} quyết định bởi ${result.reviewer} lúc ${formatAdminDate(result.timestamp)}.`); setSelected([]); setConfirmed(false);
      ["admin-agronomy", "admin-rag-v2", "admin-operations", "curated-review"].forEach(key => void client.invalidateQueries({ queryKey: [key] })); } });
  const reset = () => { setPage(0); setSelected([]); setConfirmed(false); };
  return <div className="space-y-5" data-testid="agronomy-review">
    <Card><SectionHeading title="Duyệt tri thức theo nội dung" detail="Đọc nguồn và phạm vi trước khi chọn. Thứ tự: duyệt evidence → duyệt fact → xuất bản fact → xuất bản bản ghi cấu trúc. Mỗi thao tác được lưu bằng tài khoản đang đăng nhập." />
      <div className="ops-review-grid"><div className="min-w-0"><div className="ops-review-filters"><label className="text-xs font-semibold">Loại bản ghi<select className={`${selectClass} mt-1`} value={kind} onChange={e => { setKind(e.target.value as Kind); reset(); }}>{Object.entries(names).map(([key, name]) => <option value={key} key={key}>{name}</option>)}</select></label><label className="text-xs font-semibold">Cây<select className={`${selectClass} mt-1`} value={crop} onChange={e => { setCrop(e.target.value); reset(); }}><option value="">Tất cả cây</option>{inventory.crops.map(c => <option value={c.crop_id} key={c.crop_id}>{c.name_vi}</option>)}</select></label><label className="text-xs font-semibold">Tìm nội dung hoặc nguồn<Input className="mt-1" value={query} onChange={e => { setQuery(e.target.value); reset(); }} /></label></div>
      <p className="mt-3 text-xs text-slate-600">{filtered.length} bản ghi · {selected.length} đã chọn. Candidate chưa duyệt không xuất hiện trong tư vấn chính thức.</p><a className="ops-review-jump" href="#agronomy-batch-decision">Đến phần quyết định ({selected.length} đã chọn)</a>
      <div className="mt-4 divide-y divide-[#dce8d9]">{visible.map(item => <div key={item.id} className="ops-review-row flex gap-3 min-w-0"><input className="mt-1 h-4 w-4 shrink-0 accent-emerald-800" aria-label={`Chọn ${item.title}`} type="checkbox" disabled={!["REVIEW_REQUIRED", "APPROVED"].includes(item.status)} checked={selected.includes(item.id)} onChange={e => { setSelected(current => e.target.checked ? [...current, item.id] : current.filter(id => id !== item.id)); setConfirmed(false); }} /><details className="min-w-0 flex-1"><summary className="cursor-pointer"><span className="flex flex-wrap gap-2 items-center"><strong className="text-sm text-[#173f31]">{item.crop}</strong><StatusBadge value={item.status} /></span><span className="mt-2 block whitespace-pre-wrap break-words text-sm">{item.title}</span><span className="mt-1 block text-xs text-slate-600">{txt(item.row.source_title)} · {item.row.rights_verified ? "Quyền đã xác minh" : "Quyền chưa xác minh"}</span></summary><div className="mt-3 space-y-3 rounded-lg bg-[#f4f8f1] p-3 text-sm"><a href={typeof item.row.source_url === "string" ? item.row.source_url : undefined} target="_blank" rel="noreferrer" className="text-emerald-800 underline">Đọc nguyên bản nguồn</a><p className="whitespace-pre-wrap"><strong>Evidence nguyên văn:</strong> {txt(item.row.evidence_statement ?? item.row.statement)}</p><p><strong>Locator:</strong> {txt(item.row.locator)}</p><p><strong>Phạm vi:</strong> {txt(item.row.applicability ?? obj(item.row.fact_payload).applicability ?? item.row.cultivation_system ?? item.row.production_system)}</p><p><strong>Điều kiện / thời điểm:</strong> {txt(item.row.trigger_conditions)} · {txt(item.row.timing)}</p><p><strong>Điều kiện trước khi dùng:</strong> {txt(item.row.preconditions)}</p><p><strong>Giới hạn:</strong> {txt(item.row.limitations ?? item.row.contraindications ?? item.row.review_limits)}</p>{item.row.review != null && <p><strong>Quyết định trước:</strong> {txt(item.row.review)}</p>}<details><summary className="cursor-pointer text-xs">Đối chiếu toàn bộ cấu trúc và mã nguồn</summary><pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(item.row, null, 2)}</pre></details></div></details></div>)}</div>
      <div className="mt-3 flex items-center justify-between gap-2"><Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage(p => p - 1)}>Trước</Button><span className="text-xs">Trang {page + 1} / {Math.max(1, Math.ceil(filtered.length / 12))}</span><Button variant="outline" size="sm" disabled={(page + 1) * 12 >= filtered.length} onClick={() => setPage(p => p + 1)}>Sau</Button></div>
      </div><form id="agronomy-batch-decision" className="ops-review-decision" onSubmit={e => { e.preventDefault(); mutation.mutate(); }}><label className="text-xs font-semibold">Quyết định cho {chosen.length} bản ghi<select className={`${selectClass} mt-1`} value={decision} onChange={e => { setDecision(e.target.value as typeof decision); setConfirmed(false); }}><option value="REJECTED">Từ chối</option>{["evidence", "facts"].includes(kind) && <option value="APPROVED">Phê duyệt nội dung (chưa xuất bản)</option>}{kind !== "evidence" && <option value="PUBLISHED">Xuất bản qua các cổng kiểm tra hiện có</option>}</select></label><label className="text-xs font-semibold">Phạm vi áp dụng đã kiểm tra<textarea className={`${selectClass} mt-1 h-20 py-2`} required minLength={8} value={applicability} onChange={e => setApplicability(e.target.value)} /></label><label className="text-xs font-semibold">Lý do và căn cứ quyết định<textarea className={`${selectClass} mt-1 h-20 py-2`} required minLength={8} value={reason} onChange={e => setReason(e.target.value)} /></label><label className="flex gap-2 text-sm"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} className="accent-emerald-800" />Tôi đã đọc các bản ghi được chọn và xác nhận quyết định trong phạm vi nêu trên; đây chưa phải kiểm định nông học.</label>{chosen.some(item => !can(item)) && <p role="status" className="text-sm text-amber-900">Có bản ghi chưa đủ trạng thái hoặc quyền cho quyết định này. Duyệt evidence/fact và quyền nguồn theo đúng thứ tự.</p>}<Button className="w-fit" type="submit" disabled={!confirmed || !chosen.length || chosen.length > 100 || chosen.some(item => !can(item)) || reason.trim().length < 8 || applicability.trim().length < 8 || mutation.isPending}>{mutation.isPending ? "Đang ghi quyết định…" : "Ghi quyết định đã xác nhận"}</Button></form></div>
      {mutation.error && <p className="mt-3 text-sm text-rose-900" role="alert">{mutation.error.message}</p>}{message && <p className="mt-3 text-sm text-emerald-900" role="status">{message}</p>}
    </Card>
    <Card><SectionHeading title="Quyền sử dụng từng nguồn" detail="Xác nhận riêng cho từng nguồn và các hash phiên bản hiện có. Một nguồn thiếu quyền không xác nhận thay cho nguồn khác." /><details className="mt-4"><summary className="cursor-pointer text-sm font-semibold">Mở {sources.size} hồ sơ nguồn trong phạm vi đang chọn</summary><div className="mt-4 space-y-3">{[...sources.values()].map(source => <SourceReview source={source} key={source.source_id} />)}</div></details></Card>
  </div>;
}

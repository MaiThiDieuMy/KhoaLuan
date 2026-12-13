import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../services/api";
import type { AdminAgronomyInventory } from "../types";
import { EmptyPanel, SectionHeading, StatusBadge, formatAdminDate } from "./admin-ui";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Input } from "./ui/input";

type Kind = "stages" | "requirements" | "practices";
type Evidence = AdminAgronomyInventory["evidence"][number];
const stageCodes = ["GERMINATION", "SEEDLING", "VEGETATIVE", "RAPID_GROWTH", "HARVEST_READY", "REGROWTH", "HEAD_FORMATION", "BOLTING", "FLOWERING", "SEED_MATURITY"];
const metrics = ["AIR_TEMPERATURE", "RELATIVE_HUMIDITY", "RAINFALL", "WIND_SPEED", "WIND_GUST", "SHORTWAVE_RADIATION", "PAR", "VPD", "ET0", "ETC"];
const practiceTypes = ["WATERING", "WATERING_CHECK", "THINNING", "TRANSPLANTING", "FERTILIZATION", "SHADING", "RAIN_PROTECTION", "DRAINAGE", "FLOOD_RECOVERY", "PEST_DISEASE_MONITORING", "IPM", "HARVEST", "POST_HARVEST", "REGROWTH_CARE"];
const labelClass = "block text-xs font-semibold text-[#365b48]";

function Field({ label, value, onChange, type = "text", required = false, placeholder }: { label: string; value: string; onChange: (value: string) => void; type?: string; required?: boolean; placeholder?: string }) {
  return <label className={labelClass}>{label}<Input className="mt-1.5" type={type} value={value} required={required} placeholder={placeholder} onChange={(event) => onChange(event.target.value)} /></label>;
}

function SelectField({ label, value, options, onChange }: { label: string; value: string; options: string[]; onChange: (value: string) => void }) {
  return <label className={labelClass}>{label}<select className="mt-1.5 h-10 w-full rounded-lg border border-[#c7d9c7] bg-white px-3 text-sm text-[#173f31] focus-visible:outline focus-visible:outline-2 focus-visible:outline-emerald-700" value={value} onChange={(event) => onChange(event.target.value)}>{options.map((option) => <option key={option} value={option}>{option}</option>)}</select></label>;
}

function candidateFromForm(kind: Kind, cropId: string, evidence: Evidence, fields: Record<string, string>, stages: AdminAgronomyInventory["crops"][number]["stages"]) {
  const common = { crop_id: cropId, evidence_id: evidence.evidence_id, cultivation_system: evidence.production_system, variety: null };
  const stage_id = fields.stage_id || null;
  if (kind === "stages") {
    if (!fields.stage_name_vi.trim() || !fields.age_min_day || !fields.age_max_day) throw new Error("Nhập tên giai đoạn và hai mốc ngày từ nguồn.");
    const min = Number(fields.age_min_day), max = Number(fields.age_max_day);
    if (!Number.isInteger(min) || !Number.isInteger(max) || min < 0 || max < min) throw new Error("Khoảng ngày tuổi chưa hợp lệ.");
    const payload = { ...common, stage_code: fields.stage_code, stage_name_vi: fields.stage_name_vi.trim(), description_vi: fields.description_vi || null,
      age_basis: fields.age_basis, age_min_day: min, age_max_day: max, morphological_indicators: [], expected_changes: [], uncertainty: null };
    return { payload, assertion: { stage_code: payload.stage_code, age_basis: payload.age_basis, age_min_day: min, age_max_day: max, cultivation_system: payload.cultivation_system, variety: null }, factType: `structured_stage_${fields.stage_code.toLowerCase()}`, key: "structured_stage" };
  }
  if (stage_id && !stages.some((row) => row.stage_id === stage_id)) throw new Error("Giai đoạn không thuộc cây đã chọn.");
  if (kind === "requirements") {
    if (!fields.unit.trim() || !fields.temporal_basis.trim() || (!fields.value_min && !fields.value_max)) throw new Error("Nhập đơn vị, cơ sở thời gian và ít nhất một giới hạn từ nguồn.");
    const value_min = fields.value_min === "" ? null : Number(fields.value_min), value_max = fields.value_max === "" ? null : Number(fields.value_max);
    if ((value_min !== null && !Number.isFinite(value_min)) || (value_max !== null && !Number.isFinite(value_max)) || (value_min !== null && value_max !== null && value_min > value_max)) throw new Error("Giới hạn định lượng chưa hợp lệ.");
    const payload = { ...common, stage_id, metric: fields.metric, value_min, value_max, unit: fields.unit.trim(), statistic: fields.statistic,
      temporal_basis: fields.temporal_basis.trim(), exposure_duration_hours: null, measurement_height_m: null, reference_kind: fields.reference_kind,
      applicability_conditions: {}, evidence_kind: null };
    const assertion = { metric: payload.metric, value_min, value_max, unit: payload.unit, statistic: payload.statistic, temporal_basis: payload.temporal_basis,
      exposure_duration_hours: null, measurement_height_m: null, reference_kind: payload.reference_kind, cultivation_system: payload.cultivation_system, variety: null,
      stage_id, applicability_conditions: payload.applicability_conditions };
    return { payload, assertion, factType: `structured_requirement_${fields.metric.toLowerCase()}_${stage_id ?? "general"}`, key: "structured_requirement" };
  }
  if (!fields.recommended_action.trim()) throw new Error("Nhập hành động đúng theo nguồn.");
  const payload = { ...common, stage_id, practice_type: fields.practice_type, trigger_type: fields.trigger_type, trigger_conditions: {},
    recommended_action: fields.recommended_action.trim(), application_method: fields.application_method || null, timing: fields.timing || null,
    frequency: null, dosage_if_verified: null, contraindications: [], preconditions: [], priority: 0, risk_level: null };
  const assertion = { practice_type: payload.practice_type, trigger_type: payload.trigger_type, trigger_conditions: {}, recommended_action: payload.recommended_action,
    cultivation_system: payload.cultivation_system, variety: null, stage_id, preconditions: payload.preconditions,
    contraindications: payload.contraindications, dosage_if_verified: null, timing: payload.timing,
    frequency: null, application_method: payload.application_method };
  return { payload, assertion, factType: `structured_practice_${fields.practice_type.toLowerCase()}_${stage_id ?? "general"}`, key: "structured_practice" };
}

export function AdminAgronomyEditor({ inventory }: { inventory: AdminAgronomyInventory }) {
  const client = useQueryClient();
  const [cropId, setCropId] = useState(inventory.crops[0]?.crop_id ?? "");
  const [kind, setKind] = useState<Kind>("stages");
  const [evidenceId, setEvidenceId] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({ stage_code: "SEEDLING", age_basis: "DAS", metric: "AIR_TEMPERATURE", statistic: "MEAN", reference_kind: "OPTIMAL", practice_type: "WATERING", trigger_type: "OBSERVATION" });
  const [message, setMessage] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const crop = inventory.crops.find((row) => row.crop_id === cropId);
  const availableEvidence = inventory.evidence.filter((row) => row.crop_id === cropId && ["APPROVED", "PUBLISHED"].includes(row.review_status));
  const evidence = availableEvidence.find((row) => row.evidence_id === evidenceId);
  const update = (key: string) => (value: string) => setFields((current) => ({ ...current, [key]: value }));
  const operations = useQuery({ queryKey: ["admin-operations"], queryFn: () => api.adminOperations(), refetchInterval: 30000 });
  const create = useMutation({ mutationFn: async () => {
    if (!evidence) throw new Error("Chọn evidence đã được duyệt.");
    if (!fields.applicability?.trim() || !fields.limitations?.trim()) throw new Error("Nhập phạm vi áp dụng và giới hạn của phát biểu trước khi tạo fact.");
    const candidate = candidateFromForm(kind, cropId, evidence, fields, crop?.stages ?? []);
    const fact = await api.createRagV2Fact(evidence.evidence_id, inventory.release_id, candidate.factType, {
      claim_type: candidate.key, applicability: fields.applicability.trim(), limitations: fields.limitations.trim(),
      [candidate.key]: candidate.assertion,
    });
    const draft = await api.createAgronomyDraft(kind, candidate.payload);
    return { fact, draft };
  }, onSuccess: ({ fact, draft }) => { setError(""); setMessage(`Đã tạo fact ${fact.fact_id} và nháp ${draft.record_id}. Cả hai còn chờ review; không có dữ liệu nào được xuất bản.`);
    void client.invalidateQueries({ queryKey: ["admin-agronomy"] }); void client.invalidateQueries({ queryKey: ["admin-rag-v2"] }); void client.invalidateQueries({ queryKey: ["admin-operations"] });
  }, onError: (cause) => { setMessage(""); setError(cause instanceof Error ? cause.message : "Không tạo được nháp."); } });
  const review = useMutation({ mutationFn: ({ reviewKind, id, status }: { reviewKind: Kind; id: string; status: "PUBLISHED" | "REJECTED" }) => api.reviewAgronomyDraft(reviewKind, id, status, note.trim()),
    onSuccess: (result) => { setError(""); setMessage(`Đã ghi quyết định ${result.review_status} cho ${result.record_id}.`); setNote("");
      void client.invalidateQueries({ queryKey: ["admin-agronomy"] }); void client.invalidateQueries({ queryKey: ["admin-operations"] }); },
    onError: (cause) => { setMessage(""); setError(cause instanceof Error ? cause.message : "Không ghi được quyết định review."); } });
  const records = inventory.crops.flatMap((item) => [
    ...item.stages.map((row) => ({ id: row.stage_id, kind: "stages" as Kind, crop: item.name_vi, title: `${row.stage_name_vi} · ${row.age_basis ?? "?"} ${row.age_min_day ?? "?"}–${row.age_max_day ?? "?"}`, status: row.review_status, evidenceId: row.evidence_id })),
    ...item.requirements.map((row) => ({ id: row.requirement_id, kind: "requirements" as Kind, crop: item.name_vi, title: `${row.metric} · ${row.value_min ?? "?"}–${row.value_max ?? "?"} ${row.unit}`, status: row.review_status, evidenceId: row.evidence_id })),
    ...item.practices.map((row) => ({ id: row.practice_id, kind: "practices" as Kind, crop: item.name_vi, title: `${row.practice_type} · ${row.recommended_action}`, status: row.review_status, evidenceId: row.evidence_id })),
  ]);
  return <div className="space-y-5">
    <Card><SectionHeading title="Tạo ứng viên tri thức" detail="Chỉ trích từ evidence đã duyệt. Fact và bản ghi cấu trúc đều vào hàng chờ; quản trị viên phải duyệt fact, publish fact rồi mới duyệt bản ghi." />
      <form className="admin-form-block mt-4 space-y-4" onSubmit={(event: FormEvent) => { event.preventDefault(); setError(""); create.mutate(); }}>
        <div className="grid gap-3 sm:grid-cols-3"><SelectField label="Cây" value={cropId} options={inventory.crops.map((item) => item.crop_id)} onChange={(value) => { setCropId(value); setEvidenceId(""); }} /><SelectField label="Loại tri thức" value={kind} options={["stages", "requirements", "practices"]} onChange={(value) => setKind(value as Kind)} />
          <label className={labelClass}>Evidence đã duyệt<select className="mt-1.5 h-10 w-full rounded-lg border border-[#c7d9c7] bg-white px-3 text-sm" value={evidenceId} onChange={(event) => setEvidenceId(event.target.value)}><option value="">Chọn bằng chứng</option>{availableEvidence.map((item) => <option key={item.evidence_id} value={item.evidence_id}>{item.source_title} · {item.evidence_id.slice(0, 8)}</option>)}</select></label></div>
        {evidence ? <div className="rounded-lg border border-[#c7d9c7] bg-[#f4f8f1] p-3 text-sm"><a className="font-semibold text-emerald-800 underline" href={evidence.source_url} target="_blank" rel="noreferrer">Mở nguồn gốc: {evidence.source_title}</a><p className="mt-2">{evidence.statement}</p><p className="mt-1 break-all text-xs text-[#607369]">Locator: {JSON.stringify(evidence.locator)}</p><p className="mt-1 text-xs">Phạm vi: {evidence.production_system}; phiên bản {evidence.source_version_id}</p></div> : <EmptyPanel title="Chưa chọn evidence" detail="Cần review evidence trước khi tạo ứng viên. Nguồn đang chờ duyệt sẽ không xuất hiện ở đây." />}
        <div className="grid gap-3 sm:grid-cols-2"><Field label="Phạm vi áp dụng theo nguồn" value={fields.applicability ?? ""} onChange={update("applicability")} required /><Field label="Giới hạn và điều chưa xác nhận" value={fields.limitations ?? ""} onChange={update("limitations")} required /></div>
        {kind === "stages" && <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><SelectField label="Mã giai đoạn" value={fields.stage_code} options={stageCodes} onChange={update("stage_code")} /><Field label="Tên giai đoạn" value={fields.stage_name_vi ?? ""} onChange={update("stage_name_vi")} required /><SelectField label="Mốc tuổi" value={fields.age_basis} options={["DAS", "DAT", "DAC"]} onChange={update("age_basis")} /><Field label="Mô tả nhận biết" value={fields.description_vi ?? ""} onChange={update("description_vi")} /><Field label="Từ ngày" type="number" value={fields.age_min_day ?? ""} onChange={update("age_min_day")} required /><Field label="Đến ngày" type="number" value={fields.age_max_day ?? ""} onChange={update("age_max_day")} required /></div>}
        {kind !== "stages" && <label className={labelClass}>Giai đoạn áp dụng<select className="mt-1.5 h-10 w-full rounded-lg border border-[#c7d9c7] bg-white px-3 text-sm" value={fields.stage_id ?? ""} onChange={(event) => update("stage_id")(event.target.value)}><option value="">Điều kiện chung của cây</option>{crop?.stages.map((row) => <option key={row.stage_id} value={row.stage_id}>{row.stage_name_vi} ({row.review_status})</option>)}</select></label>}
        {kind === "requirements" && <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><SelectField label="Đại lượng" value={fields.metric} options={metrics} onChange={update("metric")} /><Field label="Giới hạn dưới" type="number" value={fields.value_min ?? ""} onChange={update("value_min")} /><Field label="Giới hạn trên" type="number" value={fields.value_max ?? ""} onChange={update("value_max")} /><Field label="Đơn vị từ nguồn" value={fields.unit ?? ""} onChange={update("unit")} required /><SelectField label="Thống kê" value={fields.statistic} options={["INSTANT", "MEAN", "MIN", "MAX", "SUM"]} onChange={update("statistic")} /><Field label="Cửa sổ thời gian" value={fields.temporal_basis ?? ""} onChange={update("temporal_basis")} placeholder="Ví dụ: daily" required /><SelectField label="Loại tham chiếu" value={fields.reference_kind} options={["OPTIMAL", "STRESS"]} onChange={update("reference_kind")} /></div>}
        {kind === "practices" && <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><SelectField label="Thực hành" value={fields.practice_type} options={practiceTypes} onChange={update("practice_type")} /><SelectField label="Điều kiện kích hoạt" value={fields.trigger_type} options={["WEATHER_COMPARISON", "OBSERVATION", "MANUAL"]} onChange={update("trigger_type")} /><Field label="Hành động theo nguồn" value={fields.recommended_action ?? ""} onChange={update("recommended_action")} required /><Field label="Thời điểm" value={fields.timing ?? ""} onChange={update("timing")} /><Field label="Cách thực hiện" value={fields.application_method ?? ""} onChange={update("application_method")} /></div>}
        <Button type="submit" disabled={!evidence || create.isPending}>{create.isPending ? "Đang tạo..." : "Tạo fact và bản nháp"}</Button>
      </form></Card>
    <Card><SectionHeading title="Bản ghi cấu trúc chờ duyệt" detail="Chỉ xuất bản khi evidence và fact cùng release đã được duyệt, fact khớp mọi trường và giai đoạn tham chiếu đã xuất bản." />
      {records.length ? <><label className={`${labelClass} mt-4 max-w-xl`}>Lý do review<Input className="mt-1.5" value={note} onChange={(event) => setNote(event.target.value)} placeholder="Ghi căn cứ đối chiếu nguồn và phạm vi áp dụng (ít nhất 8 ký tự)" /></label><div className="mt-4 overflow-x-auto"><table className="admin-table min-w-[48rem]"><thead><tr><th>Cây</th><th>Loại / nội dung</th><th>Nguồn và fact</th><th>Trạng thái</th><th>Quyết định</th></tr></thead><tbody>{records.map((row) => { const cited = inventory.evidence.find((item) => item.evidence_id === row.evidenceId); const publishedFact = cited?.facts.some((fact) => fact.review_status === "PUBLISHED"); return <tr key={row.id}><td>{row.crop}</td><td className="max-w-[18rem] break-words">{row.kind} · {row.title}</td><td className="max-w-[18rem]"><a className="text-emerald-800 underline" href={cited?.source_url} target="_blank" rel="noreferrer">{cited?.source_title ?? "Nguồn chưa rõ"}</a><p className="mt-1 text-xs">{cited?.review_status ?? "MISSING"} evidence · {cited?.facts.length ?? 0} fact · {publishedFact ? "có fact published" : "chưa có fact published"}</p></td><td><StatusBadge value={row.status} /></td><td>{row.status === "REVIEW_REQUIRED" ? <div className="flex gap-2"><Button size="sm" disabled={note.trim().length < 8 || !publishedFact || review.isPending} onClick={() => review.mutate({ reviewKind: row.kind, id: row.id, status: "PUBLISHED" })}>Xuất bản</Button><Button size="sm" variant="outline" disabled={note.trim().length < 8 || review.isPending} onClick={() => review.mutate({ reviewKind: row.kind, id: row.id, status: "REJECTED" })}>Từ chối</Button></div> : "—"}</td></tr>; })}</tbody></table></div></> : <div className="mt-4"><EmptyPanel title="Chưa có bản nháp" detail="Chọn evidence đã duyệt và tạo bản nháp ở biểu mẫu phía trên." /></div>}</Card>
    <Card><SectionHeading title="Lịch sử nhập và duyệt" detail="Bản ghi từ admin_operations; thời điểm và người thực hiện được lưu trên máy chủ." />{operations.data?.filter((item) => item.operation_type.startsWith("agronomy_")).length ? <div className="mt-4 space-y-2">{operations.data.filter((item) => item.operation_type.startsWith("agronomy_")).map((item) => <div key={item.operation_id} className="flex flex-wrap justify-between gap-2 border-b border-[#dce8d9] py-2 text-sm"><span>{item.operation_type} · {item.actor} · {String(item.payload?.record_id ?? "")}</span><span className="text-[#607369]">{formatAdminDate(item.completed_at ?? item.created_at)}</span></div>)}</div> : <div className="mt-4"><EmptyPanel title="Chưa có thao tác" detail="Lịch sử sẽ hiện khi tạo bản nháp hoặc ghi quyết định review." /></div>}</Card>
    {(error || message) && <p role={error ? "alert" : "status"} className={`rounded-lg p-3 text-sm ${error ? "bg-rose-50 text-rose-900" : "bg-emerald-50 text-emerald-900"}`}>{error || message}</p>}
  </div>;
}

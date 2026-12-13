import { useRef, type ReactNode } from "react";
import { AlertCircle, CheckCircle2, Clock3, Info, RefreshCw } from "lucide-react";
import { Button } from "./ui/button";
import { Card } from "./ui/card";

export function formatAdminDate(value?: string | null): string {
  if (!value) return "Chưa ghi nhận";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? value : date.toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "medium" });
}

export function displayValue(value: unknown, fallback = "Chưa có dữ liệu"): string {
  return value === undefined || value === null || value === "" ? fallback : String(value);
}

export function statusTone(status?: unknown): string {
  const value = String(status ?? "unknown").toLowerCase();
  if (["healthy", "ready", "reachable", "connected", "completed", "succeeded", "recorded", "approved", "published", "rights_verified"].includes(value)) return "bg-emerald-100 text-emerald-900 ring-emerald-300";
  if (["queued", "running", "processing", "degraded", "warning", "not_checked", "not_monitored", "review_required", "needs_review", "restricted"].includes(value)) return "bg-amber-100 text-amber-950 ring-amber-300";
  if (["failed", "error", "unavailable", "critical", "firing", "rejected"].includes(value)) return "bg-rose-100 text-rose-950 ring-rose-300";
  return "bg-slate-200 text-slate-800 ring-slate-300";
}

export function StatusBadge({ value }: { value?: unknown }) {
  return <span title={String(value ?? "unknown")} className={`admin-status inline-flex items-center rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ring-inset ${statusTone(value)}`}>{adminStatusLabel(value)}</span>;
}

export function adminStatusLabel(value: unknown): string {
  const labels: Record<string, string> = { queued: "Đang chờ", running: "Đang chạy", processing: "Đang xử lý", completed: "Hoàn tất", succeeded: "Thành công", recorded: "Đã ghi nhận", failed: "Thất bại", error: "Có lỗi", ready: "Sẵn sàng", healthy: "Hoạt động", reachable: "Kết nối được", connected: "Đã kết nối", unavailable: "Không khả dụng", warning: "Cần chú ý", degraded: "Suy giảm", not_checked: "Chưa kiểm tra", not_monitored: "Chưa giám sát", review_required: "Chờ duyệt", needs_review: "Cần xem xét", approved: "Đã duyệt", published: "Đã xuất bản", rejected: "Đã từ chối", restricted: "Hạn chế sử dụng", rights_verified: "Quyền đã xác minh", enabled: "Đang bật", disabled: "Đang tắt" };
  return labels[String(value ?? "").toLowerCase()] ?? displayValue(value, "Chưa xác định");
}

export function AdminNotice({ title, children, tone = "info" }: { title: string; children?: ReactNode; tone?: "info" | "warning" | "danger" | "success" }) {
  const Icon = tone === "warning" || tone === "danger" ? AlertCircle : tone === "success" ? CheckCircle2 : Info;
  return <div className="ops-notice" data-tone={tone}><Icon size={19} aria-hidden="true" /><div><p className="font-semibold">{title}</p>{children && <div className="mt-1 text-xs leading-6">{children}</div>}</div></div>;
}

export function AdminStatusCounts({ values }: { values: Record<string, number> }) {
  return <dl className="ops-status-counts">{Object.entries(values).map(([status, count]) => <div key={status} data-status={status.toLowerCase()}><dt><StatusBadge value={status} /></dt><dd>{count.toLocaleString("vi-VN")}</dd></div>)}</dl>;
}

export function PageHeader({ title, description, eyebrow = "Quản trị hệ thống", updatedAt, actions }: { title: string; description: string; eyebrow?: string; updatedAt?: string; actions?: ReactNode }) {
  return <header className="admin-page-heading"><div className="min-w-0"><span className="sr-only">{eyebrow}</span><h1>{title}</h1><p className="admin-page-description">{description}</p>{updatedAt && <p className="admin-updated"><Clock3 size={14} />{formatAdminDate(updatedAt)}</p>}</div>{actions && <div className="admin-page-actions">{actions}</div>}</header>;
}

export function SectionHeading({ title, detail, action }: { title: string; detail?: string; action?: ReactNode }) {
  return <div className="admin-section-heading"><div className="min-w-0"><h2>{title}</h2>{detail && <p>{detail}</p>}</div>{action}</div>;
}

export function AdminTabs<T extends string>({ id, label, tabs, value, onChange }: { id: string; label: string; tabs: readonly { id: T; label: string; icon?: ReactNode; count?: number }[]; value: T; onChange: (value: T) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  return <div ref={ref} role="tablist" aria-label={label} className="admin-tabs" onKeyDown={event => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const current = tabs.findIndex(tab => tab.id === value);
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (current + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    onChange(tabs[next].id); ref.current?.querySelectorAll<HTMLButtonElement>('[role=tab]')[next]?.focus();
  }}>{tabs.map(tab => <button key={tab.id} id={`${id}-tab-${tab.id}`} type="button" role="tab" aria-selected={value === tab.id} aria-controls={`${id}-panel-${tab.id}`} tabIndex={value === tab.id ? 0 : -1} onClick={() => onChange(tab.id)}>{tab.icon}<span>{tab.label}</span>{tab.count !== undefined && <span className="admin-tab-count">{tab.count.toLocaleString('vi-VN')}</span>}</button>)}</div>;
}

export function AdminTabPanel({ id, value, active, children }: { id: string; value: string; active: string; children: ReactNode }) {
  return <section id={`${id}-panel-${value}`} role="tabpanel" aria-labelledby={`${id}-tab-${value}`} hidden={active !== value} className="admin-tab-panel">{children}</section>;
}

export function MetricTile({ label, value, note, tone = "default" }: { label: string; value: ReactNode; note?: string; tone?: "default" | "success" | "warning" | "danger" }) {
  const border = { default: "border-t-[#8eb99a]", success: "border-t-emerald-500", warning: "border-t-amber-400", danger: "border-t-rose-400" }[tone];
  return <Card data-tone={tone} className={`admin-metric min-w-0 border-t-[3px] p-4 ${border}`}><p className="admin-label">{label}</p><div className="mt-2 min-w-0 break-words text-xl font-bold leading-7 tracking-tight text-[#173f31] sm:text-2xl">{value}</div>{note && <p className="mt-1 break-words text-xs leading-5 text-[#687a70]">{note}</p>}</Card>;
}

export function LoadingPanel({ rows = 3 }: { rows?: number }) {
  return <Card aria-label="Đang tải dữ liệu"><div className="space-y-3">{Array.from({ length: rows }, (_, index) => <div key={index} className="h-5 animate-pulse rounded bg-slate-100" style={{ width: `${78 - index * 13}%` }} />)}</div></Card>;
}

export function EmptyPanel({ title, detail }: { title: string; detail: string }) {
  return <div className="rounded-xl border border-dashed border-[#b8ccb8] bg-[#f4f8f1] px-4 py-5 text-sm"><p className="font-bold text-[#254a39]">{title}</p><p className="mt-1 leading-5 text-[#64766c]">{detail}</p></div>;
}

export function ErrorPanel({ error, retry }: { error: unknown; retry?: () => void }) {
  const message = error instanceof Error ? error.message : "Không đọc được dữ liệu từ backend.";
  return <Card className="admin-error"><div className="flex gap-3"><AlertCircle className="mt-0.5 shrink-0 text-rose-700" size={20} /><div><p className="font-semibold text-rose-900">Không thể tải khu vực này</p><p className="mt-1 text-sm leading-5 text-slate-700">{message}</p>{retry && <Button className="mt-3" variant="outline" onClick={retry}><RefreshCw size={16} />Thử lại</Button>}</div></div></Card>;
}

export function SuccessNote({ children }: { children: ReactNode }) {
  return <div className="flex gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900"><CheckCircle2 className="mt-0.5 shrink-0" size={17} /><p>{children}</p></div>;
}

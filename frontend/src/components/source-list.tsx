import { BookOpen, ExternalLink } from "lucide-react";
import type { AdvisorySource } from "../types";
import { Card } from "./ui/card";
import { weatherDisplayText } from "../lib/farmer-language";

export function originalSourceHref(value: string | null | undefined): string | undefined {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) ? url.href : undefined;
  } catch { return undefined; }
}

export function sourceLocator(source: AdvisorySource): string {
  const locator = source.locator ?? {};
  const parts: string[] = [];
  const printable = (value: unknown): string => typeof value === "string" || typeof value === "number" ? String(value) : Array.isArray(value) ? value.filter(item => typeof item === "string" || typeof item === "number").join(", ") : "";
  if (locator.printed_page != null || locator.printed_pages != null) parts.push(`Trang in ${printable(locator.printed_page ?? locator.printed_pages)}`);
  if (typeof locator.pdf_page_zero_based === "number") parts.push(`Trang PDF ${locator.pdf_page_zero_based + 1}`);
  else if (Array.isArray(locator.pdf_pages_zero_based)) parts.push(`Trang PDF ${locator.pdf_pages_zero_based.filter((value): value is number => typeof value === "number").map(value => value + 1).join(", ")}`);
  if (locator.page != null && locator.printed_page == null) parts.push(`Trang ${printable(locator.page)}`);
  if (locator.section != null) parts.push(`Mục ${printable(locator.section)}`);
  if (locator.paragraph != null) parts.push(`Đoạn ${printable(locator.paragraph)}`);
  return parts.filter(Boolean).join(" · ") || source.page_or_section || "Chưa có trang hoặc mục trích dẫn trong phản hồi.";
}

function verificationLabel(source: AdvisorySource): string {
  const status = source.verification_status ?? source.review_status;
  const labels: Record<string, string> = {
    CANONICAL_SOURCE_BOUND_REFERENCE: "Tham khảo từ tài liệu đã lưu; chưa thẩm định riêng tại địa phương",
    PUBLISHED: "Đã duyệt nội dung nguồn", APPROVED: "Đã duyệt nội dung",
    REVIEW_REQUIRED: "Có bằng chứng liên kết; đang chờ thẩm định",
    TECHNICALLY_VERIFIED: "Đã kiểm tra liên kết nguồn và bằng chứng",
    TECHNICALLY_VERIFIED_REFERENCE: "Đã kiểm tra kỹ thuật; chưa thẩm định địa phương",
    EXACT_SNAPSHOT_VERIFIED: "Đã đối chiếu bản lưu và bằng chứng; chưa thẩm định địa phương",
    EVIDENCE_LINKED: "Đã kiểm tra liên kết nguồn và bằng chứng",
    SOURCE_VERIFIED: "Đã kiểm tra nguồn tài liệu", REFERENCE_ELIGIBLE: "Đủ điều kiện tham khảo; chưa thẩm định địa phương",
  };
  if (status && labels[status]) return labels[status];
  if (status && !/^[A-Z][A-Z0-9_]+$/.test(status)) return status;
  return "Mức kiểm chứng chưa được xác nhận trong phản hồi.";
}

export function SourceList({ sources, embedded = false }: { sources: AdvisorySource[]; embedded?: boolean }) {
  const content = <>
    <h3 className="flex items-center gap-2 font-semibold text-[#173f31]"><BookOpen size={17} aria-hidden="true" />Tài liệu tham khảo</h3>
    {sources.length ? <ol className="mt-3 space-y-4">{sources.map((source, index) => {
      const href = originalSourceHref(source.source_url);
      return <li key={`${source.source_id ?? source.evidence_id ?? href}-${index}`} className="min-w-0 border-l-2 border-emerald-200 pl-3">
        <p className="break-words text-sm font-semibold leading-6 text-slate-900">[{index + 1}] {weatherDisplayText(source.title ?? source.source_title ?? "Tài liệu nông nghiệp")}</p>
        <p className="mt-1 text-xs leading-5 text-slate-600">{weatherDisplayText(source.source_org ?? source.organization ?? "Đơn vị ban hành chưa được ghi nhận")}</p>
        <p className="mt-1 break-words text-xs leading-5 text-slate-600">{sourceLocator(source)}</p>
        <p className="mt-1 text-xs leading-5 text-slate-600">{verificationLabel(source)}</p>
        {source.quote && <blockquote className="mt-2 whitespace-pre-wrap break-words text-sm leading-6 text-slate-700">“{source.quote}”</blockquote>}
        {source.conditions?.length ? <p className="mt-1 text-xs leading-5 text-slate-600">Điều kiện áp dụng: {source.conditions.join("; ")}</p> : null}
        {source.restrictions?.length ? <p className="mt-1 text-xs leading-5 text-slate-600">Giới hạn áp dụng: {source.restrictions.join("; ")}</p> : null}
        {href ? <a className="mt-1 inline-flex min-h-11 max-w-full items-center gap-2 rounded text-sm font-semibold text-emerald-800 underline decoration-emerald-300 underline-offset-4 transition-colors hover:text-emerald-950" href={href} target="_blank" rel="noopener noreferrer"><ExternalLink size={15} className="shrink-0" aria-hidden="true" />Xem tài liệu nguồn<span className="sr-only"> (mở trang mới)</span></a> : <p className="mt-2 text-xs text-slate-500">Chưa có đường dẫn gốc hợp lệ.</p>}
        {href && !/(?:^|\.)open-meteo\.com$/i.test(new URL(href).hostname) && <p className="break-all text-[11px] leading-5 text-slate-500">{href}</p>}
      </li>;
    })}</ol> : <p className="mt-2 text-sm leading-6 text-slate-600">Chưa có tài liệu nông nghiệp phù hợp được trích dẫn cho câu trả lời này.</p>}
  </>;
  return embedded ? <section className="min-w-0 border-t border-[#e1e9de] pt-4">{content}</section> : <Card>{content}</Card>;
}

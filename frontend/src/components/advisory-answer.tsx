import { useState } from "react";
import { Check, Download, FileText, LoaderCircle } from "lucide-react";
import type { AdvisorySource, ChatResponse } from "../types";
import { api } from "../services/api";
import { SourceList, originalSourceHref } from "./source-list";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { farmerText } from "../lib/farmer-language";

type Data = Record<string, unknown>;
const record = (value: unknown): Data => value !== null && typeof value === "object" && !Array.isArray(value) ? value as Data : {};
const rows = (value: unknown): Data[] => Array.isArray(value) ? value.map(record) : [];
const strings = (value: unknown): string[] => Array.isArray(value) ? value.filter((item): item is string => typeof item === "string" && Boolean(item.trim())) : [];
const content = (value: unknown): string => typeof value === "string" ? value : "";
const unique = (values: string[]) => [...new Set(values.filter(Boolean))];
const referenceLabel = "Khuyến nghị tham khảo từ tài liệu nông nghiệp; chưa được thẩm định riêng cho địa phương.";

export function SourceLinkedText({ text }: { text: string }) {
  const parts = []; let cursor = 0;
  for (const match of text.matchAll(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g)) {
    const at = match.index ?? 0; const href = originalSourceHref(match[2]);
    parts.push(farmerText(text.slice(cursor, at)));
    parts.push(href ? <a key={at} href={href} target="_blank" rel="noopener noreferrer" className="font-semibold text-emerald-800 underline">{farmerText(match[1])}</a> : farmerText(match[1]));
    cursor = at + match[0].length;
  }
  parts.push(farmerText(text.slice(cursor)));
  return <>{parts}</>;
}

export function AdvisoryDownloadButton({ traceId }: { traceId: string }) {
  const [state, setState] = useState<"idle" | "loading" | "saved">("idle");
  const [error, setError] = useState("");
  const download = async () => {
    setState("loading");
    setError("");
    try {
      const { blob, filename } = await api.downloadAdvisoryDocument(traceId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setState("saved");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Chưa thể tải phiếu tư vấn.");
      setState("idle");
    }
  };
  return <div className="min-w-0">
    <Button variant="outline" className="min-h-11 w-full sm:w-auto" onClick={download} disabled={state === "loading"}>
      {state === "loading" ? <LoaderCircle size={16} className="animate-spin motion-reduce:animate-none" aria-hidden="true" /> : state === "saved" ? <Check size={16} aria-hidden="true" /> : <Download size={16} aria-hidden="true" />}
      {state === "loading" ? "Đang tải phiếu…" : "Tải phiếu tư vấn"}
    </Button>
    {error && <p role="alert" className="mt-2 text-xs leading-5 text-rose-800">{error}</p>}
    {state === "saved" && <p role="status" className="mt-2 text-xs leading-5 text-emerald-800">Đã gửi phiếu PDF đến trình duyệt.</p>}
  </div>;
}

function AnswerList({ title, items, numbered = false }: { title: string; items: string[]; numbered?: boolean }) {
  if (!items.length) return null;
  const Tag = numbered ? "ol" : "ul";
  return <section className="min-w-0"><h3 className="text-sm font-semibold text-[#173f31]">{title}</h3><Tag className={`mt-2 space-y-2 pl-5 text-sm leading-7 text-slate-700 ${numbered ? "list-decimal marker:font-semibold marker:text-emerald-800" : "list-disc marker:text-emerald-600"}`}>{items.map((item, index) => <li className="break-words pl-1" key={`${item}-${index}`}>{item}</li>)}</Tag></section>;
}

export function AdvisoryAnswer({ result, compact = false }: { result: ChatResponse; compact?: boolean }) {
  const data = record(result.agronomic_advisory);
  const plan = record(data.irrigation_planning);
  const sections = result.advisory_sections;
  const mode = result.advisory_mode ?? (data.mode === "reference" ? "reference" : data.mode === "published" ? "published" : undefined);
  const isReference = mode === "reference";
  const isResearch = result.advisory_mode === "preview" || data.mode === "preview" || data.mode === "RESEARCH_PREVIEW";
  if (isResearch) return <Card><p className="text-sm text-amber-900">Kết quả nghiên cứu dành cho quản trị viên. Hãy gửi câu hỏi bằng chế độ tư vấn tham khảo hoặc tri thức đã xuất bản.</p></Card>;
  const weatherMissing = Boolean(record(result.research_weather).error);
  const savedMainAnswer = sections?.main_answer || result.summary || result.answer;
  const mainAnswer = weatherMissing && savedMainAnswer.includes("Không đọc được Weather AI đã chọn")
    ? "Dự báo cho khoảng thời gian này đang được cập nhật. Bạn có thể hỏi tiếp về kỹ thuật chăm sóc cây hoặc chọn một khoảng ngày khác."
    : savedMainAnswer;
  const isAnalysis = sections?.presentation === "source_bound_analysis";
  const isWeatherOnly = sections?.presentation === "weather_values";
  const reasons = unique(sections?.reasons ?? [result.weather_narrative ?? "", content(plan.reasoning)]).map(farmerText);
  const recommended = rows(data.selected_care_actions ?? data.selected_actions ?? data.care_recommendations).filter(action =>
    ["RECOMMENDED", "MATCHED"].includes(content(action.selection_status ?? action.relevance_status ?? action.decision_status)));
  const steps = (sections?.steps ?? recommended.map(action => content(action.title_vi ?? action.recommended_action))).map(farmerText);
  const notes = unique(sections?.notes ?? result.limitations ?? []).filter(note =>
    !weatherMissing || !/^Lý do: [A-Z0-9_]+/.test(note)).map(farmerText);
  const supplemental = [...rows(data.conditional_actions), ...rows(data.related_references)].filter(action =>
    !["EXCLUDED", "RECOMMENDED"].includes(content(action.selection_status ?? action.relevance_status ?? action.decision_status)));
  const conditionalReferences = unique(sections?.conditional_references ?? supplemental.map(action => [
    content(action.reference_summary_vi ?? action.title_vi ?? action.recommended_action), content(action.condition_text_vi),
  ].filter(Boolean).join(" "))).map(farmerText);
  const sources: AdvisorySource[] = sections?.sources?.length ? sections.sources : result.sources?.length ? result.sources : rows(data.evidence) as AdvisorySource[];
  const period = result.advisory_analysis?.weather_window.label ?? result.requested_period?.label ?? result.time_label;
  const crop = sections?.concise ? "" : content(record(data.crop_profile).name_vi);
  const age = record(plan.age);
  const hourlySource = result.hourly_weather?.points.length ? originalSourceHref(result.hourly_weather.provider_url) : undefined;
  const AnswerContainer = compact ? "div" : Card;
  return <AnswerContainer className={`motion-answer ${compact ? "chat-answer space-y-4" : "space-y-5 sm:p-6"}`} data-testid="advisory-answer" data-advisory-mode={mode ?? "unspecified"}>
    <header className="min-w-0">
      {compact ? <p className="text-xs font-semibold text-emerald-900">Trợ lý</p> : <p className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-50 px-2.5 py-1.5 text-xs font-semibold text-emerald-900"><FileText size={14} aria-hidden="true" />{isWeatherOnly || weatherMissing ? "Thông tin thời tiết" : isReference ? "Tư vấn tham khảo có nguồn" : mode === "published" ? "Tư vấn từ nguồn đã duyệt" : "Kết quả tư vấn"}</p>}
      {(crop || result.location?.label || period) && <p className="mt-3 break-words text-xs leading-6 text-slate-500">{[crop && `${crop}${age.days != null ? `, ${age.days} ngày ${age.basis === "DAT" ? "sau trồng/cấy" : age.basis === "DAC" ? "sau cắt" : "sau gieo"}` : ""}`, result.location?.label, period].filter(Boolean).join(" · ")}</p>}
    </header>
    <section className="min-w-0"><h2 className="sr-only">{weatherMissing ? "Thông tin thời tiết" : result.status === "answered" ? "Câu trả lời" : "Thông tin cần bổ sung"}</h2><p className="max-w-prose whitespace-pre-wrap break-words text-base leading-8 text-slate-800"><SourceLinkedText text={mainAnswer} /></p></section>
    {isAnalysis ? <section className="min-w-0 space-y-3" aria-label="Phân tích thời tiết và cây trồng">{reasons.map((text, index) => <p key={index} className="max-w-prose whitespace-pre-wrap break-words text-sm leading-7 text-slate-700">{text}</p>)}</section> : <AnswerList title="Lý do" items={reasons} />}
    <AnswerList title="Cách thực hiện" items={steps} numbered />
    <AnswerList title="Lưu ý" items={notes} />
    <AnswerList title="Thông tin chăm sóc liên quan" items={conditionalReferences} />
    {result.follow_up_question && <p className="rounded-xl bg-[#eef3eb] p-3 text-sm leading-6 text-[#314e40]">{result.follow_up_question}</p>}
    {(sources.length>0 || hourlySource || isReference) && <section className="space-y-2" aria-label="Nguồn tham khảo và phạm vi áp dụng">
      {sources.length>0 && <SourceList sources={sources} embedded />}
      {hourlySource && <p className="text-xs leading-6 text-slate-600"><a href={hourlySource} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-11 items-center font-semibold text-emerald-800 underline">Nguồn dữ liệu dự báo theo giờ</a></p>}
      {isReference && !isWeatherOnly && <p role="note" className="mt-2 max-w-prose text-xs leading-5 text-slate-600">{result.reference_label || sections?.reference_label || referenceLabel}</p>}
    </section>}
    {result.trace_id && result.status === "answered" && <footer className="border-t border-[#e1e9de] pt-4"><AdvisoryDownloadButton key={result.trace_id} traceId={result.trace_id} /></footer>}
  </AnswerContainer>;
}

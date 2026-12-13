import { useState } from "react";

import { useConversation, useConversations } from "../hooks/use-api";
import type { ChatResponse } from "../types";
import { AdvisoryAnswer } from "../components/advisory-answer";
import { Card } from "../components/ui/card";
import { EmptyState, ErrorState } from "../components/status";
import { farmerText } from "../lib/farmer-language";

const format = (value: string) => new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));

function savedAdvisory(metadata: Record<string, unknown>): ChatResponse | undefined {
  const value = metadata.response_snapshot;
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const response = value as Record<string, unknown>;
  if (typeof response.conversation_id !== "string" || typeof response.answer !== "string"
      || !["answered", "needs_clarification", "unavailable"].includes(String(response.status))
      || !["reference", "published"].includes(String(response.advisory_mode))) return undefined;
  const sections = response.advisory_sections;
  if (!sections || typeof sections !== "object" || Array.isArray(sections)) return undefined;
  const fields = sections as Record<string, unknown>;
  if (typeof fields.main_answer !== "string" || !["reasons", "steps", "notes"].every(key =>
      Array.isArray(fields[key]) && (fields[key] as unknown[]).every(item => typeof item === "string"))
      || !Array.isArray(fields.sources) || !fields.sources.every(item => item && typeof item === "object" && !Array.isArray(item))) return undefined;
  return value as ChatResponse;
}

export function ConversationsPage() {
  const conversations = useConversations();
  const [selected, setSelected] = useState<string>();
  const detail = useConversation(selected);
  return <div className="space-y-5">
    <div><h1 className="text-2xl font-bold">Lịch sử hội thoại</h1><p className="mt-1 text-slate-600">Xem lại câu trả lời, mở nguồn tài liệu và tải phiếu tư vấn đã lưu.</p></div>
    {conversations.error && <ErrorState message={conversations.error.message} />}
    {conversations.data && !conversations.data.length && <EmptyState title="Chưa có hội thoại" detail="Các câu hỏi đã gửi sẽ xuất hiện tại đây." />}
    {conversations.data && conversations.data.length > 0 && <div className="grid items-start gap-4 md:grid-cols-[18rem_minmax(0,1fr)]">
      <Card className="p-2"><ul>{conversations.data.map(item => <li key={item.conversation_id}>
        <button onClick={() => setSelected(item.conversation_id)} aria-pressed={selected === item.conversation_id} className={`min-h-11 w-full rounded-xl p-3 text-left text-sm transition-colors ${selected === item.conversation_id ? "bg-emerald-50" : "hover:bg-slate-50"}`}>
          <p className="break-words font-medium">{item.title ?? "Không tiêu đề"}</p><p className="mt-1 text-xs text-slate-500">{format(item.updated_at)}</p>
        </button>
      </li>)}</ul></Card>
      <div className="min-w-0">
        {!selected ? <Card><EmptyState title="Chọn một hội thoại" detail="Nội dung hội thoại sẽ hiện ở đây." /></Card>
          : detail.isPending ? <Card><p role="status">Đang tải nội dung…</p></Card>
          : detail.error ? <ErrorState message={detail.error.message} />
          : <div className="space-y-4">{detail.data?.messages.map(message => {
            const snapshot = message.role === "assistant" ? savedAdvisory(message.metadata) : undefined;
            return <article key={message.message_id} className="min-w-0">
              <p className="mb-2 text-xs font-semibold text-slate-500">{message.role === "user" ? "Bạn" : "Trợ lý"}<span className="ml-2 font-normal">{format(message.created_at)}</span></p>
              {snapshot ? <AdvisoryAnswer result={snapshot} /> : <Card className={message.role === "user" ? "bg-[#eef3eb] shadow-none" : ""}><p className="whitespace-pre-wrap break-words text-sm leading-7">{message.role === "user" ? message.content : farmerText(message.content)}</p></Card>}
            </article>;
          })}</div>}
      </div>
    </div>}
  </div>;
}

import { useEffect, useRef } from "react";
import { Bot, LoaderCircle, Send } from "lucide-react";
import { Link } from "react-router-dom";
import { useFarm, cropNames } from "../hooks/farm-context";
import { AdvisoryAnswer } from "./advisory-answer";
import type { ChatRequest } from "../types";
import { selectedWeatherContext } from "../lib/weather-selection";
import { weatherSourceName } from "../lib/weather-selection";
import { localTime } from "../lib/hourly-presentation";

export function AgriculturalChat({ actorMode, windowLabel, dashboardWindow, context }: {
  actorMode?: "admin"; windowLabel?: string; dashboardWindow?: ChatRequest["dashboard_window"]; context?: Partial<ChatRequest>;
}) {
  const farm = useFarm(); const chat = farm.chats[actorMode ?? "user"];
  const selection = !actorMode && !context?.weather_mode ? selectedWeatherContext(farm.weatherSelection, farm.location) : undefined;
  const activeWindow = dashboardWindow ?? context?.dashboard_window ?? selection?.dashboard_window;
  const activeLabel = windowLabel ?? activeWindow?.label;
  const input = useRef<HTMLTextAreaElement>(null); const feed = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  useEffect(() => {
    if (!nearBottom.current || !feed.current) return;
    const list = feed.current;
    const answers = list.querySelectorAll<HTMLElement>('[data-testid="advisory-answer"]');
    const latestAnswer = answers[answers.length - 1];
    if (!chat.pending && !chat.error && latestAnswer) {
      // Show the start of a long answer, rather than skipping to its sources.
      // Scroll only the feed so the page and composer stay in place.
      list.scrollTop += latestAnswer.getBoundingClientRect().top - list.getBoundingClientRect().top - 8;
    } else list.scrollTop = list.scrollHeight;
  }, [chat.turns.length, chat.pending, chat.error]);
  const submit = async (event: React.FormEvent) => {
    event.preventDefault(); const question = chat.draft.trim(); if (!question || chat.pending) return;
    input.current?.focus({ preventScroll: true }); nearBottom.current = true;
    await farm.send({ crop: farm.crop, crop_age_days: farm.cropAge === "" ? undefined : Number(farm.cropAge), age_basis: "DAS",
      production_system: "upland", location_label: farm.location.label, latitude: farm.location.latitude, longitude: farm.location.longitude,
      ...selection, ...context, question, dashboard_window: activeWindow }, actorMode);
  };
  return <section id="tro-ly" className="weather-assistant-panel agricultural-chat" aria-label="Trợ lý canh tác">
    <header className="flex items-start gap-3"><span className="grid size-10 shrink-0 place-items-center rounded-xl bg-emerald-800 text-white"><Bot size={22} /></span>
      <div className="min-w-0 flex-1"><h2 className="farm-title mt-0">Trợ lý canh tác</h2><p className="mt-1 text-sm leading-6 text-slate-600">Hỏi về chăm sóc rau theo thời tiết tại địa điểm đang chọn.</p></div>
      <Link to="/conversations" className="inline-flex min-h-11 shrink-0 items-center text-xs font-semibold text-emerald-800 underline">Lịch sử</Link>
    </header>
    <p className="mt-3 text-xs leading-5 text-slate-600" data-testid="chat-current-context">{cropNames[farm.crop]} · {farm.cropAge || "Chưa rõ tuổi"} ngày sau gieo · {context?.location_label ?? farm.location.label}</p>
    {activeLabel && <p className="mt-1 text-xs leading-5 text-emerald-800">Mốc đang xem: {activeLabel}. Bạn có thể hỏi về thời điểm khác.</p>}
    <div ref={feed} className="chat-messages" role="log" aria-label="Nội dung hội thoại" aria-live="polite" onScroll={() => {
      const el = feed.current; if (el) nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 100;
    }}>
      {!chat.turns.length && !chat.pending && <div className="py-5"><p className="text-sm leading-6 text-slate-600">Bạn có thể hỏi tiếp trong cùng hội thoại.</p><div className="mt-3 flex flex-wrap gap-2">{["Sáng mai có nên tưới không?", "Ngày mai có cần che mưa không?", "Hôm nay cần chú ý gì cho cây?"].map(text => <button type="button" key={text} onClick={() => { farm.setDraft(text, actorMode); input.current?.focus({ preventScroll: true }); }} className="min-h-11 rounded-xl border border-emerald-200 bg-white px-3 py-2 text-left text-xs font-semibold text-emerald-900 hover:bg-emerald-50">{text}</button>)}</div></div>}
      {chat.turns.map((turn, index) => <article key={turn.response.trace_id ?? index} className="min-w-0 space-y-3" data-testid="chat-turn">
        {turn.context.dashboard_window && <p className="text-xs leading-5 text-slate-600">{turn.context.weather_mode === "open_meteo" ? weatherSourceName("open_meteo") : turn.context.weather_mode?.startsWith("ai_") ? "Xu hướng nhiều ngày" : "Dự báo đã chọn"} · {turn.response.time_start && turn.response.time_end ? `${localTime(turn.response.time_start,true)} – ${localTime(turn.response.time_end,true)}` : turn.context.dashboard_window.label ?? `${turn.context.dashboard_window.start} – ${turn.context.dashboard_window.end}`} · {turn.context.location_label}</p>}
        <p className="chat-question whitespace-pre-wrap break-words rounded-xl bg-emerald-100/70 p-3 text-sm leading-6 text-emerald-950"><span className="mb-1 block text-xs font-semibold">Bạn</span>{turn.question}</p>
        <AdvisoryAnswer result={turn.response} compact />
      </article>)}
      {chat.pending && <div role="status" className="space-y-2 py-3"><p className="whitespace-pre-wrap break-words text-sm text-slate-700">{chat.pendingQuestion}</p><p className="flex items-center gap-2 text-sm text-emerald-900"><LoaderCircle size={16} className="animate-spin motion-reduce:animate-none" />Đang chuẩn bị câu trả lời…</p></div>}
    </div>
    {chat.error && <p role="alert" className="my-2 rounded-lg bg-rose-50 p-3 text-sm leading-6 text-rose-900">{chat.error}</p>}
    <form onSubmit={submit} className="chat-composer">
      <label className="sr-only" htmlFor={`chat-question-${actorMode ?? "user"}`}>Câu hỏi</label>
      <textarea id={`chat-question-${actorMode ?? "user"}`} ref={input} value={chat.draft} onChange={event => farm.setDraft(event.target.value, actorMode)} rows={2} maxLength={4000} placeholder="Nhập câu hỏi…" onKeyDown={event => {
        if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); }
      }} className="min-w-0 flex-1 resize-y rounded-xl border border-emerald-200 bg-white px-3 py-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-emerald-700" />
      <button type="submit" disabled={chat.pending || !chat.draft.trim()} className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 self-end rounded-xl bg-emerald-800 px-4 py-3 text-sm font-semibold text-white transition-colors hover:bg-emerald-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-700 focus-visible:ring-offset-2 disabled:opacity-50"><Send size={17} aria-hidden="true" />Gửi</button>
    </form>
    <p className="mt-2 text-xs text-slate-500">Enter để gửi · Shift+Enter để xuống dòng</p>
  </section>;
}

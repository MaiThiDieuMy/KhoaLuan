import { Link } from "react-router-dom";
import { AgriculturalChat } from "../components/agricultural-chat";
import { AdvisoryAnswer } from "../components/advisory-answer";
import { cropNames, useFarm } from "../hooks/farm-context";
import type { ChatResponse, CropId } from "../types";
import { WeatherSelectionBar } from "../components/weather-selection";

export function AdviceResult({ result }: { result: ChatResponse }) { return <AdvisoryAnswer result={result} />; }
export function ChatPage() {
  const farm = useFarm();
  return <div className="mx-auto max-w-4xl space-y-5">
    <header><h1 className="page-title">Hỏi đáp chăm sóc rau</h1><p className="mt-2 text-sm leading-6 text-slate-600">Hỏi điều bạn đang cân nhắc ở vườn. Câu trả lời kết hợp thời tiết tại vị trí đã chọn với hướng dẫn chăm sóc phù hợp cho cây.</p></header>
    <section className="farm-card" aria-label="Hồ sơ canh tác"><div className="grid gap-3 sm:grid-cols-2">
      <label className="text-sm font-semibold text-slate-700">Chọn rau<select aria-label="Chọn rau" value={farm.crop} onChange={event => farm.setCrop(event.target.value as CropId)} className="mt-2 min-h-11 w-full rounded-xl border border-emerald-200 bg-white px-3 py-2">{Object.entries(cropNames).map(([id,name]) => <option key={id} value={id}>{name}</option>)}</select></label>
      <label className="text-sm font-semibold text-slate-700">Tuổi cây (ngày)<input aria-label="Tuổi cây (ngày)" type="number" min="0" max="3650" inputMode="numeric" value={farm.cropAge} onChange={event => farm.setCropAge(event.target.value)} className="mt-2 min-h-11 w-full rounded-xl border border-emerald-200 px-3 py-2" /><span className="mt-1 block text-xs font-normal text-slate-500">Ngày sau gieo; có thể nêu sau cấy hoặc sau cắt trong câu hỏi.</span></label>
    </div><p className="mt-3 text-sm leading-6 text-slate-600">{farm.location.label} <Link to="/weather" className="ml-2 font-semibold text-emerald-800 underline">Xem thời tiết và vị trí</Link></p></section>
    <WeatherSelectionBar />
    <AgriculturalChat />
  </div>;
}

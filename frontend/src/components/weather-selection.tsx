import { Link } from "react-router-dom";
import { useFarm } from "../hooks/farm-context";
import { selectedWeatherContext, weatherSourceName } from "../lib/weather-selection";
import { Button } from "./ui/button";

export function WeatherSelectionBar({ showChatLink = false }: { showChatLink?: boolean }) {
  const farm = useFarm();
  const selection = farm.weatherSelection;
  if (!selection || !selectedWeatherContext(selection, farm.location)) return null;
  return <aside className="rounded-xl border border-emerald-200 bg-emerald-50 p-4" aria-label="Thời tiết đã chọn để hỏi" data-testid="selected-weather-context">
    <p className="text-sm font-semibold text-emerald-950">Đang chọn: {selection.window.label}</p>
    <p className="mt-1 break-words text-sm leading-6 text-emerald-900">{weatherSourceName(selection.mode)} · {farm.location.label}</p>
    <p className="mt-1 text-xs leading-5 text-slate-600">Chat dùng khoảng này nếu câu hỏi không nêu ngày, giờ khác. Đổi vị trí vườn sẽ bỏ lựa chọn.</p>
    <div className="mt-3 flex flex-wrap items-center gap-3">{showChatLink && <Link to="/chat" className="inline-flex min-h-11 items-center rounded-xl bg-emerald-800 px-4 py-2 text-sm font-semibold text-white">Hỏi về thời tiết đã chọn</Link>}<Button variant="outline" onClick={() => farm.setWeatherSelection(undefined)}>Bỏ lựa chọn</Button></div>
  </aside>;
}

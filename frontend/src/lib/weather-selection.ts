import type { ChatRequest, DashboardTimeWindow } from "../types";

export interface WeatherSelection {
  mode: "open_meteo" | "ai_experimental";
  latitude: number;
  longitude: number;
  window: DashboardTimeWindow;
  snapshotAt?: string;
  runId?: string;
}
export const weatherSourceName = (mode: WeatherSelection["mode"]) => mode === "open_meteo" ? "Dự báo từng giờ" : "Xu hướng nhiều ngày · mỗi 6 giờ";
export function selectedWeatherContext(selection: WeatherSelection | undefined, location: { latitude: number; longitude: number }): Partial<ChatRequest> | undefined {
  if (!selection || selection.latitude !== location.latitude || selection.longitude !== location.longitude) return undefined;
  const start = Date.parse(selection.window.start), end = Date.parse(selection.window.end);
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start || end-start > 15*86_400_000) return undefined;
  if (selection.mode === "open_meteo" && !Number.isFinite(Date.parse(selection.snapshotAt ?? ""))) return undefined;
  if (selection.mode === "ai_experimental" && !selection.runId) return undefined;
  return { weather_mode: selection.mode, weather_run_id: selection.mode === "ai_experimental" ? selection.runId : undefined,
    weather_snapshot_at: selection.mode === "open_meteo" ? selection.snapshotAt : undefined, dashboard_window: selection.window };
}

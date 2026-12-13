import type { HourlyWeatherPoint } from "../types";

export const HOUR_MS = 3_600_000;
export const finite = (value: unknown): number | null => typeof value === "number" && Number.isFinite(value) ? value : null;
export function localDate(time: string | number) {
  return new Date(Date.parse(typeof time === "string" ? time : new Date(time).toISOString()) + 7 * HOUR_MS).toISOString().slice(0, 10);
}
export function localTime(time: string | number, day = false) {
  return new Intl.DateTimeFormat("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", ...(day ? { day: "2-digit", month: "2-digit" } : {}), hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(time));
}

/** Keep every expected hour, including null gaps. Never resample six-hour AI into hourly weather. */
export function hourlyTimeline(points: HourlyWeatherPoint[], start: number, hours: number) {
  const byTime = new Map(points.map(point => [Date.parse(point.valid_time), point]));
  return Array.from({ length: hours }, (_, index) => {
    const time = start + index * HOUR_MS;
    const point = byTime.get(time);
    const interval = (begin?: string, end?: string) => !!begin && !!end && Date.parse(begin) === time - HOUR_MS && Date.parse(end) === time;
    return { time, point,
      temperature: finite(point?.temperature_c), humidity: finite(point?.relative_humidity_percent),
      wind: finite(point?.wind_speed_m_s), gust: finite(point?.wind_gust_m_s), cloud: finite(point?.cloud_cover_percent),
      probability: finite(point?.precipitation_probability_percent),
      rain: interval(point?.precipitation_interval_start, point?.precipitation_interval_end) ? finite(point?.precipitation_mm) : null,
      solar: interval(point?.radiation_interval_start, point?.radiation_interval_end) ? finite(point?.shortwave_radiation_w_m2) : null,
    };
  });
}
export type HourRow = ReturnType<typeof hourlyTimeline>[number];

/** Calendar-day extrema are labelled partial until all 24 samples are present.
 * Rain belongs to its preceding-hour interval, so midnight rain counts toward the previous day. */
export function dailySummary(rows: HourRow[]) {
  const days = new Map<string, { temperatures: number[]; rain: number[]; hours: number; rainHours: number }>();
  const get = (day: string) => { if (!days.has(day)) days.set(day, { temperatures: [], rain: [], hours: 0, rainHours: 0 }); return days.get(day)!; };
  for (const row of rows) {
    const day = get(localDate(row.time)); day.hours++;
    if (row.temperature !== null) day.temperatures.push(row.temperature);
    const rainDay = get(localDate(row.time - HOUR_MS)); rainDay.rainHours++;
    if (row.rain !== null) rainDay.rain.push(row.rain);
  }
  return [...days].sort(([a], [b]) => a.localeCompare(b)).filter(([, day]) => day.hours > 0).map(([date, day]) => ({ date,
    low: day.temperatures.length ? Math.min(...day.temperatures) : null,
    high: day.temperatures.length ? Math.max(...day.temperatures) : null,
    temperatureCount: day.temperatures.length,
    rain: day.rain.length ? day.rain.reduce((sum, value) => sum + value, 0) : null,
    rainCount: day.rain.length,
  }));
}

/** WMO code only: no sunshine/cloud/temperature inference from zero radiation. */
export function condition(code: unknown, night = false): { text: string; icon: "sun" | "moon" | "cloud" | "rain" | "storm" | "snow" | "unknown" } {
  const value = finite(code);
  if (value === 0) return { text: "Trời quang", icon: night ? "moon" : "sun" };
  if (value === 1 || value === 2) return { text: "Có mây", icon: "cloud" };
  if (value === 3) return { text: "Nhiều mây", icon: "cloud" };
  if (value === 45 || value === 48) return { text: "Sương mù", icon: "cloud" };
  if (value !== null && [51,53,55,56,57,61,63,65,66,67,80,81,82].includes(value)) return { text: "Có mưa", icon: "rain" };
  if (value !== null && [95,96,99].includes(value)) return { text: "Mưa dông", icon: "storm" };
  if (value !== null && [71,73,75,77,85,86].includes(value)) return { text: "Có tuyết", icon: "snow" };
  return { text: "Chưa có trạng thái trời", icon: "unknown" };
}

export function nearestAiGrid(latitude: number, longitude: number) {
  // Explicit registered grid envelope; never attach a distant farm to Binh Dinh AI.
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude) || latitude < 13.5 || latitude > 14.75 || longitude < 108.75 || longitude > 109.25) return null;
  const radians = (value: number) => value * Math.PI / 180;
  const cells = [14.75,14.5,14.25,14,13.75,13.5].flatMap(lat => [108.75,109,109.25].map(lon => {
    const distance = Math.sin(radians(lat-latitude)/2)**2 + Math.cos(radians(latitude))*Math.cos(radians(lat))*Math.sin(radians(lon-longitude)/2)**2;
    return { key: `${lat},${lon}`, distance };
  }));
  return cells.reduce((a,b) => a.distance <= b.distance ? a : b).key;
}

import type { HourlyWeatherPoint, WeatherContext, WeatherValue } from "../types";

export type DashboardRange = "3d" | "7d" | "15d";

export interface TimelinePoint {
  time: string;
  temperatureC: number | null;
  humidityPercent: number | null;
  vpdKpa: number | null;
  rainMm: number | null;
  windSpeedMs: number | null;
  windGustMs: number | null;
  solarRadiationWm2: number | null;
  et0Mm: number | null;
}

export interface MosRadiationPoint {
  time: string;
  solar: number | null;
  thermal: number | null;
  net: number | null;
  unit: string;
}

export interface DailyTrend {
  date: string;
  label: string;
  minTemperatureC: number | null;
  maxTemperatureC: number | null;
  rainMm: number | null;
  et0Mm: number | null;
  source: "hourly" | "mos";
  rainSource: "hourly" | "mos" | null;
  rainCoverage: "complete" | "partial" | "none";
}

export interface WindowAnalysis {
  start: string;
  end: string;
  temperatureMinC: number | null;
  temperatureMaxC: number | null;
  humidityMinPercent: number | null;
  humidityMaxPercent: number | null;
  vpdMaxKpa: number | null;
  windMaxMs: number | null;
  rainTotalMm: number | null;
  et0TotalMm: number | null;
  partialAccumulations: boolean;
}

const LOCAL_TIMEZONE = "Asia/Ho_Chi_Minh";

const dateFormatter = new Intl.DateTimeFormat("vi-VN", {
  weekday: "short",
  day: "2-digit",
  month: "2-digit",
  timeZone: LOCAL_TIMEZONE,
});
const timeFormatter = new Intl.DateTimeFormat("vi-VN", {
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
  timeZone: LOCAL_TIMEZONE,
});

export function formatDashboardTime(value: string): string {
  return timeFormatter.format(new Date(value));
}

export function formatDashboardHour(value: string): string {
  return new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: LOCAL_TIMEZONE }).format(new Date(value));
}

export function formatDashboardDay(value: string): string {
  return dateFormatter.format(new Date(value.length === 10 ? `${value}T00:00:00+07:00` : value));
}

export function formatWeatherWindow(start: string, end: string): string {
  const day = (value: string) => new Intl.DateTimeFormat("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: LOCAL_TIMEZONE }).format(new Date(value));
  const sameDay = localDayKey(start) === localDayKey(end);
  if (formatDashboardHour(start) === "00:00" && new Date(end).getTime() - new Date(start).getTime() === 86400000) return `Trong ngày ${day(start)}`;
  return sameDay ? `${formatDashboardHour(start)}–${formatDashboardHour(end)} ngày ${day(start)}` : `${formatDashboardHour(start)} ngày ${day(start)} đến ${formatDashboardHour(end)} ngày ${day(end)}`;
}

export function hourlyRainSeries(points: HourlyWeatherPoint[], start: string, end: string) {
  const byInterval = new Map(points.map(p => [`${new Date(p.precipitation_interval_start).getTime()}/${new Date(p.precipitation_interval_end).getTime()}`, p]));
  const rows = [];
  for (let instant = new Date(start).getTime(); instant < new Date(end).getTime(); instant += 3600000) {
    const right = Math.min(instant + 3600000, new Date(end).getTime());
    const point = byInterval.get(`${instant}/${right}`);
    rows.push({ time: new Date(instant).toISOString(), rainStart: new Date(instant).toISOString(), rainEnd: new Date(right).toISOString(),
      rainMm: point?.precipitation_mm ?? null, probability: point?.precipitation_probability_percent ?? null, source: "Dự báo theo giờ" });
  }
  return rows;
}

export function localDayKey(value: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    timeZone: LOCAL_TIMEZONE,
  }).formatToParts(new Date(value));
  const field = (type: string) => parts.find((part) => part.type === type)?.value ?? "";
  return `${field("year")}-${field("month")}-${field("day")}`;
}

export function numberLabel(value: number | null | undefined, digits = 1): string {
  return value === null || value === undefined
    ? "Chưa có"
    : new Intl.NumberFormat("vi-VN", { maximumFractionDigits: digits }).format(value);
}

export function hourlyTimeline(points: HourlyWeatherPoint[]): TimelinePoint[] {
  return [...points]
    .sort((left, right) => left.valid_time.localeCompare(right.valid_time))
    .map((point) => ({
      time: point.valid_time,
      temperatureC: point.temperature_c ?? null,
      humidityPercent: point.relative_humidity_percent ?? null,
      vpdKpa: point.vapour_pressure_deficit_kpa ?? null,
      rainMm: point.precipitation_mm ?? null,
      windSpeedMs: point.wind_speed_m_s ?? null,
      windGustMs: point.wind_gust_m_s ?? null,
      solarRadiationWm2: point.shortwave_radiation_w_m2 ?? null,
      et0Mm: point.et0_mm ?? null,
    }));
}

function convertedMosValue(value: WeatherValue): number {
  if (["2t", "2d"].includes(value.target) && value.unit === "K") return value.corrected_value - 273.15;
  if (value.target === "tp" && value.unit === "m") return value.corrected_value * 1000;
  return value.corrected_value;
}

function sourceUnit(value: WeatherValue): string {
  if (["2t", "2d"].includes(value.target) && value.unit === "K") return "°C";
  if (value.target === "tp" && value.unit === "m") return "mm";
  return value.unit.replace("**-", "-").replace("**", "^").replace("m-2", "m⁻²");
}

export function mosRadiationTimeline(weather: WeatherContext): MosRadiationPoint[] {
  const byTime = new Map<string, { solar?: WeatherValue; thermal?: WeatherValue }>();
  for (const value of weather.values) {
    if (value.target !== "ssr" && value.target !== "str") continue;
    const current = byTime.get(value.valid_time) ?? {};
    if (value.target === "ssr") current.solar = value;
    if (value.target === "str") current.thermal = value;
    byTime.set(value.valid_time, current);
  }
  return [...byTime.entries()]
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([time, values]) => {
      const solar = values.solar ? convertedMosValue(values.solar) : null;
      const thermal = values.thermal ? convertedMosValue(values.thermal) : null;
      const sameUnit = values.solar && values.thermal && sourceUnit(values.solar) === sourceUnit(values.thermal);
      return {
        time,
        solar,
        thermal,
        net: sameUnit && solar !== null && thermal !== null ? solar + thermal : null,
        unit: sourceUnit(values.solar ?? values.thermal!),
      };
    });
}

export function sixHourWindow(time: string): { start: string; end: string } {
  const start = new Date(time);
  const end = new Date(start.getTime() + 6 * 60 * 60 * 1000);
  return { start: start.toISOString(), end: end.toISOString() };
}

function rangeValues(values: Array<number | null>): number[] {
  return values.filter((value): value is number => typeof value === "number" && Number.isFinite(value));
}

function isInstantInWindow(time: string, start: Date, end: Date): boolean {
  const value = new Date(time).getTime();
  return value >= start.getTime() && value < end.getTime();
}

export function analyseWindow(points: HourlyWeatherPoint[], startIso: string, endIso: string): WindowAnalysis {
  const start = new Date(startIso);
  const end = new Date(endIso);
  const selected = points.filter((point) => isInstantInWindow(point.valid_time, start, end));
  const temperatures = rangeValues(selected.map((point) => point.temperature_c ?? null));
  const humidities = rangeValues(selected.map((point) => point.relative_humidity_percent ?? null));
  const vpds = rangeValues(selected.map((point) => point.vapour_pressure_deficit_kpa ?? null));
  const winds = rangeValues(selected.map((point) => point.wind_speed_m_s ?? null));
  const precipitation = completeAccumulation(points.map((point) => ({ start: point.precipitation_interval_start, end: point.precipitation_interval_end, value: point.precipitation_mm })), start, end);
  const et0 = completeAccumulation(points.map((point) => ({ start: point.et0_interval_start, end: point.et0_interval_end, value: point.et0_mm })), start, end);
  return {
    start: startIso,
    end: endIso,
    temperatureMinC: temperatures.length ? Math.min(...temperatures) : null,
    temperatureMaxC: temperatures.length ? Math.max(...temperatures) : null,
    humidityMinPercent: humidities.length ? Math.min(...humidities) : null,
    humidityMaxPercent: humidities.length ? Math.max(...humidities) : null,
    vpdMaxKpa: vpds.length ? Math.max(...vpds) : null,
    windMaxMs: winds.length ? Math.max(...winds) : null,
    rainTotalMm: precipitation.total,
    et0TotalMm: et0.total,
    partialAccumulations: precipitation.coverage === "partial" || et0.coverage === "partial",
  };
}

type Accumulation = { start: string; end: string; value: number | null | undefined };

function completeAccumulation(items: Accumulation[], start: Date, end: Date): { total: number | null; coverage: DailyTrend["rainCoverage"] } {
  const overlapping = items.filter((item) => new Date(item.end) > start && new Date(item.start) < end)
    .sort((left, right) => left.start.localeCompare(right.start) || left.end.localeCompare(right.end));
  if (!overlapping.length) return { total: null, coverage: "none" };
  let cursor = start.getTime();
  let total = 0;
  for (const item of overlapping) {
    const intervalStart = new Date(item.start).getTime();
    const intervalEnd = new Date(item.end).getTime();
    if (intervalStart !== cursor || intervalEnd > end.getTime() || intervalEnd <= cursor || typeof item.value !== "number" || !Number.isFinite(item.value)) {
      return { total: null, coverage: "partial" };
    }
    cursor = intervalEnd;
    total += item.value;
  }
  return cursor === end.getTime() ? { total, coverage: "complete" } : { total: null, coverage: "partial" };
}

function localDayBounds(date: string): { start: Date; end: Date } {
  const start = new Date(`${date}T00:00:00+07:00`);
  return { start, end: new Date(start.getTime() + 24 * 3600000) };
}

function dailyHourlyTrends(points: HourlyWeatherPoint[]): DailyTrend[] {
  const groups = new Map<string, HourlyWeatherPoint[]>();
  for (const point of points) {
    const key = localDayKey(point.valid_time);
    groups.set(key, [...(groups.get(key) ?? []), point]);
  }
  return [...groups.entries()].sort(([left], [right]) => left.localeCompare(right)).map(([date, entries]) => {
    const temperatures = rangeValues(entries.map((entry) => entry.temperature_c ?? null));
    const bounds = localDayBounds(date);
    const rain = completeAccumulation(points.map((point) => ({ start: point.precipitation_interval_start, end: point.precipitation_interval_end, value: point.precipitation_mm })), bounds.start, bounds.end);
    const et0 = completeAccumulation(points.map((point) => ({ start: point.et0_interval_start, end: point.et0_interval_end, value: point.et0_mm })), bounds.start, bounds.end);
    return {
      date,
      label: formatDashboardDay(entries[0].valid_time),
      minTemperatureC: temperatures.length ? Math.min(...temperatures) : null,
      maxTemperatureC: temperatures.length ? Math.max(...temperatures) : null,
      rainMm: rain.total,
      et0Mm: et0.total,
      source: "hourly",
      rainSource: rain.coverage === "complete" ? "hourly" : null,
      rainCoverage: rain.coverage,
    };
  });
}

function dailyMosTrends(weather: WeatherContext): DailyTrend[] {
  const groups = new Map<string, WeatherValue[]>();
  for (const value of weather.values) {
    const key = localDayKey(value.target === "tp" ? value.interval_start : value.valid_time);
    groups.set(key, [...(groups.get(key) ?? []), value]);
  }
  return [...groups.entries()].sort(([left], [right]) => left.localeCompare(right)).map(([date, values]) => {
    const temperatures = values.filter((value) => value.target === "2t").map(convertedMosValue);
    const bounds = localDayBounds(date);
    const rain = completeAccumulation(weather.values.filter((value) => value.target === "tp").map((value) => ({
      start: value.interval_start, end: value.interval_end, value: convertedMosValue(value),
    })), bounds.start, bounds.end);
    return {
      date,
      label: formatDashboardDay(values[0].valid_time),
      minTemperatureC: temperatures.length ? Math.min(...temperatures) : null,
      maxTemperatureC: temperatures.length ? Math.max(...temperatures) : null,
      rainMm: rain.total,
      et0Mm: null,
      source: "mos",
      rainSource: rain.coverage === "complete" ? "mos" : null,
      rainCoverage: rain.coverage,
    };
  });
}

export function dailyTrends(hourlyPoints: HourlyWeatherPoint[], weather: WeatherContext): DailyTrend[] {
  const hourly = dailyHourlyTrends(hourlyPoints);
  const hourlyByDate = new Map(hourly.map((item) => [item.date, item]));
  const mos = dailyMosTrends(weather);
  const merged = new Map(mos.map((item) => [item.date, item]));
  for (const item of hourly) {
    const existing = merged.get(item.date);
    merged.set(item.date, existing ? {
      ...existing,
      label: item.label,
      minTemperatureC: item.minTemperatureC ?? existing.minTemperatureC,
      maxTemperatureC: item.maxTemperatureC ?? existing.maxTemperatureC,
      rainMm: item.rainCoverage === "complete" ? item.rainMm : existing.rainMm,
      et0Mm: item.et0Mm,
      source: "hourly",
      rainSource: item.rainCoverage === "complete" ? "hourly" : existing.rainSource,
      rainCoverage: item.rainCoverage === "complete" ? "complete" : existing.rainCoverage === "complete" ? "complete" : "partial",
    } : item);
  }
  return [...merged.values()].sort((left, right) => left.date.localeCompare(right.date)).map((item) => ({
    ...item,
    source: hourlyByDate.has(item.date) ? "hourly" : "mos",
  }));
}

export function mosWindDirection(weather: WeatherContext, nearTime: string): { speedMs: number; direction: string } | null {
  const uValues = weather.values.filter((item) => item.target === "10u");
  const vValues = weather.values.filter((item) => item.target === "10v");
  const matching = uValues.flatMap((u) => vValues.filter((v) => v.valid_time === u.valid_time).map((v) => ({ u, v })));
  if (!matching.length) return null;
  const chosen = matching.sort((left, right) => (
    Math.abs(new Date(left.u.valid_time).getTime() - new Date(nearTime).getTime())
    - Math.abs(new Date(right.u.valid_time).getTime() - new Date(nearTime).getTime())
  ))[0];
  const u = convertedMosValue(chosen.u);
  const v = convertedMosValue(chosen.v);
  const degrees = (Math.atan2(-u, -v) * 180 / Math.PI + 360) % 360;
  const directions = ["Bắc", "Đông Bắc", "Đông", "Đông Nam", "Nam", "Tây Nam", "Tây", "Tây Bắc"];
  return { speedMs: Math.hypot(u, v), direction: directions[Math.round(degrees / 45) % 8] };
}

export function mosValueLabel(value: WeatherValue): { value: number; unit: string } {
  return { value: convertedMosValue(value), unit: sourceUnit(value) };
}

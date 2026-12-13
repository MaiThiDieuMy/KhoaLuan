/** Read-only research transport. No production API, auth or forecast synthesis. */
export const TARGETS = ["2t", "2d", "10u", "10v", "tp", "ssr", "str"] as const;
export type Target = typeof TARGETS[number];
export const TARGET_INFO: Record<Target, { name: string; unit: string }> = {
  "2t": { name: "Nhiệt độ 2 m", unit: "K" }, "2d": { name: "Điểm sương 2 m", unit: "K" },
  "10u": { name: "Gió đông–tây", unit: "m s-1" }, "10v": { name: "Gió bắc–nam", unit: "m s-1" },
  tp: { name: "Lượng mưa 6 giờ", unit: "mm" }, ssr: { name: "Bức xạ sóng ngắn thuần", unit: "J m-2" },
  str: { name: "Bức xạ sóng dài thuần", unit: "J m-2" },
};
export const GRIDS = [14.75, 14.5, 14.25, 14, 13.75, 13.5].flatMap((lat) =>
  [108.75, 109, 109.25].map((lon) => ({ lat, lon, key: `${lat},${lon}` })));
export interface Query { runId: string; origin: string; grid: string }
export interface PointValue {
  target: Target; corrected_value: number; unit: string; valid_time: string;
  interval_start: string; interval_end: string; lead_time_hours: number;
  quality_flags: { qc: number; agronomic_use_allowed: boolean; interval_fully_within_request: boolean };
}
export interface UncertaintyValue {
  lead_time_hours: number; quantiles: Record<Target, (number | null)[]>;
  rain_occurrence_gt0: number | null; rain_exceedance: (number | null)[];
  conditional_positive_mean: number | null;
}
export interface ShadowResponse {
  contract: string; mode: string; agronomic_use_allowed: boolean; production_switch: boolean;
  forecast_metadata: { issue_time: string; produced_at: string; available_at: string | null; served_cutoff: string;
    forecast_sha256: string; expected_values: number; display_values: number; excluded_qc_values: number; partial_intervals: number };
  display_context: { forecast_run_id: string; grid_latitude: number; grid_longitude: number; run_time: string;
    source: string; model_version: string; status: string; limitations: string[]; values: PointValue[] };
  decision_context: { status: string; values: unknown[] };
  derived?: { values: { lead_hours: number; valid_time: string; relative_humidity_percent: number | null; wind_speed_10m_m_s: number | null }[];
    rain_total_mm: number | null; rain_total_status: string; ET0: { value: null; status: string; reason: string }; ETc: { value: null; status: string; reason: string } };
  uncertainty: { status?: string; reason?: string; model_version?: string; warning_approval: boolean;
    operational_approval?: boolean; quantile_alphas?: number[]; rain_thresholds_mm_6h?: number[];
    values?: UncertaintyValue[]; uncertainty_flags?: string[]; calibration?: Record<string, {
      method: string; role: string; status: string; source_model_version: string;
      fit_cohort_sha256: string; parameters_sha256: string }> };
}
export interface SeriesRow {
  lead: number; validTime: string; intervalStart: string; value: number | null;
  quantiles: [number, number, number] | null; rain: UncertaintyValue | null;
}
const HOUR = 3_600_000;
export function queryParams(query: Query) {
  if (!/^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}$/.test(query.runId)) throw new Error("Nhập mã forecast đã lưu, chỉ gồm chữ, số, dấu chấm, hai chấm, gạch ngang hoặc gạch dưới.");
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(Z|\+00:00)$/.test(query.origin)) throw new Error("Nhập giờ khởi tạo UTC, kết thúc bằng Z hoặc +00:00.");
  const time = Date.parse(query.origin);
  if (!Number.isFinite(time) || time % (6 * HOUR)) throw new Error("Giờ khởi tạo phải nằm trên bước UTC 00, 06, 12 hoặc 18 giờ.");
  if (new Date(time).toISOString().slice(0, 16) !== query.origin.slice(0, 16)) throw new Error("Ngày khởi tạo UTC không tồn tại trong lịch.");
  const grid = GRIDS.find((g) => g.key === query.grid);
  if (!grid) throw new Error("Chọn một trong 18 điểm lưới đã đăng ký.");
  return new URLSearchParams({ run_id: query.runId, latitude: String(grid.lat), longitude: String(grid.lon),
    start: new Date(time).toISOString(), end: new Date(time + 360 * HOUR).toISOString() });
}
function requireTrue(condition: unknown, reason: string): asserts condition {
  if (!condition) throw new Error(`Phản hồi không đúng contract: ${reason}.`);
}
function utcMillis(value: string) {
  requireTrue(typeof value === "string" && /(Z|\+00:00)$/.test(value) && Number.isFinite(Date.parse(value)), "UTC timestamp");
  return Date.parse(value);
}
export function validateResponse(data: ShadowResponse, query: Query): ShadowResponse {
  const params = queryParams(query); const origin = Date.parse(params.get("start")!);
  requireTrue(data.contract === "surface_forecast_15d_v1" && ["shadow", "retrospective"].includes(data.mode), "phiên bản/research mode");
  requireTrue(data.production_switch === false && data.agronomic_use_allowed === false &&
    data.decision_context.status === "missing" && data.decision_context.values.length === 0, "gate khuyến nghị");
  const ctx = data.display_context; const meta = data.forecast_metadata;
  requireTrue(ctx.forecast_run_id === query.runId && utcMillis(ctx.run_time) === origin && utcMillis(meta.issue_time) === origin, "run/origin");
  requireTrue(ctx.grid_latitude === Number(params.get("latitude")) && ctx.grid_longitude === Number(params.get("longitude")), "điểm lưới");
  if (meta.available_at === null) requireTrue(data.mode === "retrospective", "missing actual available_at outside historical replay");
  else requireTrue(utcMillis(meta.available_at) <= utcMillis(meta.served_cutoff) && utcMillis(meta.produced_at) <= utcMillis(meta.available_at), "available_at/cutoff");
  requireTrue(/^[a-f0-9]{64}$/.test(meta.forecast_sha256), "forecast hash");
  const seen = new Set<string>();
  for (const row of ctx.values) {
    requireTrue(TARGETS.includes(row.target) && Number.isFinite(row.corrected_value), "biến/finite");
    requireTrue(Number.isInteger(row.lead_time_hours) && row.lead_time_hours >= 6 && row.lead_time_hours <= 360 && row.lead_time_hours % 6 === 0, "lead");
    const end = origin + row.lead_time_hours * HOUR;
    const accum = ["tp", "ssr", "str"].includes(row.target);
    requireTrue(utcMillis(row.valid_time) === end && utcMillis(row.interval_end) === end &&
      utcMillis(row.interval_start) === end - (accum ? 6 * HOUR : 0), "valid time/interval");
    requireTrue(row.unit === TARGET_INFO[row.target].unit && row.quality_flags.qc === 0 && row.quality_flags.agronomic_use_allowed === false, "unit/QC");
    const key = `${row.target}:${row.lead_time_hours}`;
    requireTrue(!seen.has(key), "duplicate identity"); seen.add(key);
  }
  requireTrue(ctx.values.length === meta.display_values && meta.expected_values === 420 &&
    meta.display_values + meta.excluded_qc_values === 420, "coverage counts");
  requireTrue(data.uncertainty.warning_approval === false, "warning gate");
  const bank = data.uncertainty.values;
  if (bank) {
    requireTrue(JSON.stringify(data.uncertainty.quantile_alphas) === "[0.1,0.5,0.9]" &&
      JSON.stringify(data.uncertainty.rain_thresholds_mm_6h) === "[0.1,1,5,10]", "uncertainty axes");
    const leads = new Set<number>();
    for (const row of bank) {
      requireTrue(Number.isInteger(row.lead_time_hours) && row.lead_time_hours >= 6 && row.lead_time_hours <= 360 && row.lead_time_hours % 6 === 0 && !leads.has(row.lead_time_hours), "uncertainty identity");
      leads.add(row.lead_time_hours);
      for (const t of TARGETS) {
        const q = row.quantiles[t];
        requireTrue(q?.length === 3 && (q.every((x) => x === null) || q.every((x) => x !== null && Number.isFinite(x))), "quantile availability");
        if (q[0] !== null) requireTrue(q[0]! <= q[1]! && q[1]! <= q[2]!, "quantile crossing");
        if (["tp", "ssr"].includes(t)) requireTrue(q.every((x) => x === null || x >= 0), "quantile support");
      }
      const p = row.rain_exceedance;
      requireTrue(p.length === 4 && p.every((v) => v === null || Number.isFinite(v) && v >= 0 && v <= 1), "exceedance bank");
      if (p.some((v) => v === null) && p.some((v) => v !== null)) requireTrue(data.uncertainty.uncertainty_flags?.includes("PARTIAL_RAIN_ABSTENTION"), "explicit partial abstention");
      requireTrue(row.rain_occurrence_gt0 === null || Number.isFinite(row.rain_occurrence_gt0) && row.rain_occurrence_gt0 >= 0 && row.rain_occurrence_gt0 <= 1, "occurrence");
      for (let j = 0; j < p.length; j++) if (p[j] !== null) {
        for (let k = j + 1; k < p.length; k++) if (p[k] !== null) requireTrue(p[j]! >= p[k]!, "probability coherence");
        if (row.rain_occurrence_gt0 !== null) requireTrue(row.rain_occurrence_gt0 >= p[j]!, "gt0 coherence");
      }
      requireTrue(row.conditional_positive_mean === null || Number.isFinite(row.conditional_positive_mean) && row.conditional_positive_mean > 0, "positive amount");
    }
    requireTrue(leads.size === 60, "60 uncertainty leads");
  }
  return data;
}
export function series(data: ShadowResponse, target: Target): SeriesRow[] {
  const origin = Date.parse(data.display_context.run_time);
  const points = new Map(data.display_context.values.filter((r) => r.target === target).map((r) => [r.lead_time_hours, r]));
  const uncertainty = new Map(data.uncertainty.values?.map((r) => [r.lead_time_hours, r]));
  return Array.from({ length: 60 }, (_, i) => {
    const lead = (i + 1) * 6; const row = points.get(lead); const u = uncertainty.get(lead);
    const q = u?.quantiles[target];
    return { lead, validTime: new Date(origin + lead * HOUR).toISOString(),
      intervalStart: new Date(origin + (lead - (["tp", "ssr", "str"].includes(target) ? 6 : 0)) * HOUR).toISOString(),
      value: row?.corrected_value ?? null, quantiles: q?.every((v) => v !== null) ? q as [number, number, number] : null, rain: u ?? null };
  });
}
export function formatUtc(value: string | null) { return value === null ? "Chưa có available_at thực" : value.replace("T", " ").replace(/(:00)?(\.000)?(Z|\+00:00)$/, " UTC"); }
export function number(value: number | null) {
  return value === null ? "Không có" : new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 3 }).format(value);
}
/** Consecutive segments only; a missing lead never gets interpolated. */
export function segments<T>(rows: T[], available: (row: T) => boolean): T[][] {
  const result: T[][] = []; let active: T[] = [];
  for (const row of rows) {
    if (available(row)) active.push(row);
    else if (active.length) { result.push(active); active = []; }
  }
  if (active.length) result.push(active);
  return result;
}

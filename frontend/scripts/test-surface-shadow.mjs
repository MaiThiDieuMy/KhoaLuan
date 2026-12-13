/** Software fixtures only; never saved as scientific forecasts/predictions. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { writeFileSync, readFileSync } from "node:fs";
import { GRIDS, TARGETS, TARGET_INFO, queryParams, validateResponse, series, segments } from "../src/lib/surface-shadow.ts";

export const query = { runId: "engineering_fixture_only", origin: "2026-01-01T00:00:00Z", grid: GRIDS[0].key };
export function fixture() {
  const iso = (hour) => new Date(Date.parse(query.origin) + hour * 3_600_000).toISOString();
  return { contract: "surface_forecast_15d_v1", mode: "shadow", agronomic_use_allowed: false, production_switch: false,
    forecast_metadata: { issue_time: iso(0), produced_at: iso(1), available_at: iso(2), served_cutoff: iso(3),
      forecast_sha256: "a".repeat(64), expected_values: 420, display_values: 420, excluded_qc_values: 0, partial_intervals: 0 },
    display_context: { forecast_run_id: query.runId, grid_latitude: 14.75, grid_longitude: 108.75, run_time: iso(0), source: "SOFTWARE_FIXTURE_ONLY",
      model_version: "NOT_A_SCIENTIFIC_FORECAST", status: "available", limitations: ["Fixture phần mềm kiểm thử giao diện; không phải kết quả dự báo.", "Chưa có nghiệm thu vận hành."],
      values: Array.from({ length: 60 }, (_, i) => TARGETS.map((target) => {
        const lead = (i + 1) * 6; const v = { "2t": 290, "2d": 280, "10u": 1, "10v": -2, tp: 1, ssr: 600, str: -500 }[target];
        return { target, corrected_value: v, unit: TARGET_INFO[target].unit, valid_time: iso(lead), interval_end: iso(lead),
          interval_start: iso(lead - (["tp", "ssr", "str"].includes(target) ? 6 : 0)), lead_time_hours: lead,
          quality_flags: { qc: 0, agronomic_use_allowed: false, interval_fully_within_request: true } };
      })).flat() }, decision_context: { status: "missing", values: [] },
    uncertainty: { status: "NOT_AVAILABLE", warning_approval: false, complete_all_seven_target_quantiles: false } };
}
export function probabilityFixture() {
  const data = fixture();
  data.uncertainty = { warning_approval: false, operational_approval: false, model_version: "SOFTWARE_FIXTURE_QUANTILES",
    quantile_alphas: [.1, .5, .9], rain_thresholds_mm_6h: [.1, 1, 5, 10],
    values: Array.from({ length: 60 }, (_, i) => ({ lead_time_hours: (i + 1) * 6,
      quantiles: Object.fromEntries(TARGETS.map((t) => [t, t === "2t" ? [288, 290, 292] : [null, null, null]])),
      rain_occurrence_gt0: .6, rain_exceedance: [.5, .3, .1, .01], conditional_positive_mean: 2 })),
    calibration: { "quantile:2t": { method: "identity", role: "train", status: "EXPERIMENTAL", source_model_version: "SOFTWARE_FIXTURE_QUANTILES", fit_cohort_sha256: "b".repeat(64), parameters_sha256: "c".repeat(64) } } };
  return data;
}

test("exact 18 grids, full 360h request, explicit UTC", () => {
  assert.equal(GRIDS.length, 18); const p = queryParams(query);
  assert.equal(Date.parse(p.get("end")) - Date.parse(p.get("start")), 360 * 3_600_000);
  assert.throws(() => queryParams({ ...query, origin: "2026-01-01T00:00:00" }), /UTC/);
  assert.throws(() => queryParams({ ...query, origin: "2026-01-01T01:00:00Z" }), /UTC/);
  assert.throws(() => queryParams({ ...query, origin: "2026-02-31T00:00:00Z" }), /lịch/);
  assert.throws(() => queryParams({ ...query, grid: "14.751,108.75" }), /18/);
  assert.throws(() => queryParams({ ...query, runId: "../production" }));
});
test("full 60 leads and signed radiation, no fabricated uncertainty", () => {
  const data = validateResponse(fixture(), query); const rows = series(data, "str");
  assert.equal(rows.length, 60); assert.equal(rows[59].lead, 360);
  assert.equal(rows[0].value, -500); assert.equal(rows[0].quantiles, null);
  assert.equal(rows[0].rain, null);
});
test("missing point stays null, segments never bridge it", () => {
  const data = fixture(); data.display_context.values = data.display_context.values.filter((r) => !(r.target === "2t" && r.lead_time_hours === 12));
  data.forecast_metadata.display_values--; data.forecast_metadata.excluded_qc_values++;
  const rows = series(validateResponse(data, query), "2t");
  assert.equal(rows[1].value, null);
  assert.deepEqual(segments(rows, (r) => r.value !== null).map((s) => s.length), [1, 58]);
});
test("exact probability axes/null products, no point-to-quantile fabrication", () => {
  const data = validateResponse(probabilityFixture(), query);
  assert.deepEqual(series(data, "2t")[0].quantiles, [288, 290, 292]);
  assert.equal(series(data, "tp")[0].quantiles, null);
  assert.deepEqual(series(data, "tp")[0].rain.rain_exceedance, [.5, .3, .1, .01]);
});
test("historical replay keeps unknown available_at and partial ge10 support",()=>{
  const data=probabilityFixture();data.mode="retrospective";data.forecast_metadata.available_at=null;
  data.uncertainty.uncertainty_flags=["PARTIAL_RAIN_ABSTENTION"];
  data.uncertainty.values.forEach((r,i)=>{if(i<50)r.rain_exceedance[3]=null;});
  const result=validateResponse(data,query);assert.equal(series(result,"tp")[0].rain.rain_exceedance[3],null);
  assert.equal(series(result,"tp")[50].rain.rain_exceedance[3],.01);
  data.mode="shadow";assert.throws(()=>validateResponse(data,query),/available_at/);
});
if(process.env.SURFACE_UI_ENGINE_RESPONSE) test("accepted cached engine API serialization",()=>{
  const data=JSON.parse(readFileSync(process.env.SURFACE_UI_ENGINE_RESPONSE,"utf8"));
  const query={runId:data.display_context.forecast_run_id,origin:data.forecast_metadata.issue_time,grid:"14.75,108.75"};
  const result=validateResponse(data,query);assert.equal(result.mode,"retrospective");
  assert.equal(series(result,"2t").length,60);assert.equal(result.forecast_metadata.available_at,null);
  assert.equal(series(result,"tp")[0].rain.rain_exceedance[3],null);
  assert.notEqual(series(result,"tp")[50].rain.rain_exceedance[3],null);
});
for (const [label, change] of [
  ["wrong grid", (d) => d.display_context.grid_latitude = 14.5],
  ["wrong origin", (d) => d.forecast_metadata.issue_time = "2026-01-02T00:00:00Z"],
  ["future availability", (d) => d.forecast_metadata.available_at = "2026-02-01T00:00:00Z"],
  ["wrong interval", (d) => d.display_context.values[4].interval_start = query.origin.replace("00:00:00", "01:00:00")],
  ["wrong unit", (d) => d.display_context.values[0].unit = "C"],
  ["duplicate", (d) => d.display_context.values.push(d.display_context.values[0])],
  ["unflagged nonfinite", (d) => d.display_context.values[0].corrected_value = NaN],
  ["QC ingress", (d) => d.display_context.values[0].quality_flags.qc = 1],
  ["agronomic bypass", (d) => d.decision_context.values.push({})],
  ["warning bypass", (d) => d.uncertainty.warning_approval = true],
]) test(`reject ${label}`, () => { const data = fixture(); change(data); assert.throws(() => validateResponse(data, query)); });
for (const [label, change] of [
  ["quantile crossing", (d) => d.uncertainty.values[0].quantiles["2t"] = [291, 290, 292]],
  ["partial quantile bank", (d) => d.uncertainty.values[0].quantiles["2t"][0] = null],
  ["probability crossing", (d) => d.uncertainty.values[0].rain_exceedance = [.3, .5, .1, .01]],
  ["gt0 coherence", (d) => d.uncertainty.values[0].rain_occurrence_gt0 = .1],
  ["uncertainty duplicate", (d) => d.uncertainty.values[1].lead_time_hours = 6],
]) test(`reject ${label}`, () => { const data = probabilityFixture(); change(data); assert.throws(() => validateResponse(data, query)); });

// Explicit QA export, never the default UI or a research result.
if (process.env.SURFACE_UI_FIXTURE_PATH) writeFileSync(process.env.SURFACE_UI_FIXTURE_PATH, JSON.stringify(probabilityFixture(), null, 2));
if (process.env.SURFACE_UI_API_FIXTURE) test("TypeScript consumes exact backend TestClient serialization", () => {
  const data = JSON.parse(readFileSync(process.env.SURFACE_UI_API_FIXTURE, "utf8"));
  const q = { runId: data.display_context.forecast_run_id, origin: data.forecast_metadata.issue_time, grid: "14.75,108.75" };
  validateResponse(data, q);
  assert.equal(series(data, "2t")[0].value, 290);
  assert.deepEqual(series(data, "2t")[0].quantiles, [288, 290, 292]);
  assert.deepEqual(series(data, "str")[0].quantiles, [-3, -2, -1]);
  assert.equal(series(data, "tp")[0].quantiles, null);
});

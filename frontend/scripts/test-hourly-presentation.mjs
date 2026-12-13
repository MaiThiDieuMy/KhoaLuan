/** Development software regressions, not forecast skill or agronomic validation. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { condition, dailySummary, hourlyTimeline, HOUR_MS, localDate, nearestAiGrid } from "../src/lib/hourly-presentation.ts";
const start = Date.parse("2026-11-28T15:00:00Z"); // 22:00 Vietnam
const point = (time, extra = {}) => ({ valid_time: new Date(time).toISOString(), temperature_c: 25,
  precipitation_mm: 2, precipitation_interval_start: new Date(time-HOUR_MS).toISOString(), precipitation_interval_end: new Date(time).toISOString(),
  shortwave_radiation_w_m2: 0, radiation_interval_start: new Date(time-HOUR_MS).toISOString(), radiation_interval_end: new Date(time).toISOString(), ...extra });
test("missing hour and missing field stay null; no interpolation and no zero fill", () => {
  const rows = hourlyTimeline([point(start), point(start+2*HOUR_MS,{temperature_c:null})], start, 4);
  assert.equal(rows.length,4); assert.equal(rows[1].temperature,null); assert.equal(rows[1].rain,null); assert.equal(rows[2].temperature,null); assert.equal(rows[0].solar,0);
});
test("six-hour accumulation is rejected as hourly rain/radiation", () => {
  const rows = hourlyTimeline([point(start,{precipitation_interval_start:new Date(start-6*HOUR_MS).toISOString(),radiation_interval_end:new Date(start+HOUR_MS).toISOString()})], start,1);
  assert.equal(rows[0].rain,null); assert.equal(rows[0].solar,null); assert.equal(rows[0].temperature,25);
});
test("midnight rain belongs to the preceding calendar day; partial days have explicit counts", () => {
  const days = dailySummary(hourlyTimeline(Array.from({length:4},(_,i)=>point(start+i*HOUR_MS,{temperature_c:20+i,precipitation_mm:i+1})),start,4));
  assert.equal(days[0].date,"2026-11-28"); assert.equal(days[0].temperatureCount,2); assert.equal(days[0].low,20); assert.equal(days[0].high,21);
  assert.equal(days[0].rain,6); assert.equal(days[0].rainCount,3); assert.equal(days[1].rain,4); assert.equal(days[1].rainCount,1);
});
test("complete local day has 24 instantaneous and preceding-hour rain samples", () => {
  const midnight = Date.parse("2026-11-28T00:00:00+07:00");
  const days = dailySummary(hourlyTimeline(Array.from({length:25},(_,i)=>point(midnight+i*HOUR_MS)),midnight,25));
  assert.equal(days[0].temperatureCount,24); assert.equal(days[0].rainCount,24); assert.equal(days[0].rain,48);
});
test("missing rain produces missing total, never a dry day", () => {
  const day = dailySummary(hourlyTimeline([point(start,{precipitation_mm:null})],start,1))[0]; assert.equal(day.rain,null); assert.equal(day.rainCount,0);
});
test("nonfinite fields remain missing and zeros remain valid", () => {
  const row = hourlyTimeline([point(start,{temperature_c:NaN,wind_speed_m_s:Infinity,relative_humidity_percent:0})],start,1)[0];
  assert.equal(row.temperature,null); assert.equal(row.wind,null); assert.equal(row.humidity,0);
});
test("calendar uses Vietnam boundary rather than UTC", () => { assert.equal(localDate("2026-11-28T17:00:00Z"),"2026-11-29"); });
test("unknown weather stays unknown; zero radiation never implies sunshine or cool weather", () => {
  assert.equal(condition(undefined).icon,"unknown"); assert.equal(condition(null).icon,"unknown"); assert.equal(condition(999).icon,"unknown");
  assert.equal(condition(0,true).icon,"moon"); assert.equal(condition(3).icon,"cloud"); assert.equal(condition(63).icon,"rain");
});
test("AI maps only within its registered domain; external location gets no substituted AI grid", () => {
  assert.equal(nearestAiGrid(14.1,109.02),"14,109"); assert.equal(nearestAiGrid(10.8,106.7),null); assert.equal(nearestAiGrid(NaN,109),null);
});

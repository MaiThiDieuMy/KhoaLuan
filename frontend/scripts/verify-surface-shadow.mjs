/** Headless software-fixture UI checks. No provider, live forecast or advice. */
import { spawn, execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { resolve } from "node:path";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";

// Actual acceptance uses the same app/API with no request interception. Keep
// the older synthetic UI regression mode explicit and separate below.
if (process.env.SURFACE_UI_ACTUAL === "1") {
  execFileSync("python", ["-X", "utf8", "-m", "pipelines.weather.historical_replay", "ui", "--destination",
    "reports/weather_ai/forecast_engine/historical_replay_v1_20261125"], { cwd: resolve(".."), stdio: "inherit", timeout: 240_000, windowsHide: true });
  process.exit(0);
}

const output = resolve(process.env.SURFACE_UI_QA_DIR ?? "../.runtime/weather_ai_surface18/ui_v1");
const origin = "http://127.0.0.1:5175/research-surface.html";
// A fresh dedicated process profile avoids attaching to a stale DevTools port
// from an earlier run. Existing browser/user profiles are never changed.
const profile = resolve(output, `chrome-profile-${process.pid}`);
mkdirSync(output, { recursive: true }); mkdirSync(profile, { recursive: true });
const fixture = JSON.parse(readFileSync(resolve(output, "software_fixture_only.json"), "utf8"));
const chromePath = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const chrome = spawn(chromePath, ["--headless=new", `--user-data-dir=${profile}`, "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-gpu", "--window-size=1440,900", "about:blank"], { stdio: "ignore", windowsHide: true });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const receipt = { status: "RUNNING", evidence: "SOFTWARE_FIXTURE_ONLY_NOT_FORECAST_SKILL", origin, checks: [], requests: [], browserErrors: [], screenshots: [] };
const sha = (file) => createHash("sha256").update(readFileSync(resolve(file))).digest("hex");
receipt.sources = Object.fromEntries(["scripts/verify-surface-shadow.mjs", "src/lib/surface-shadow.ts", "src/pages/surface-shadow-page.tsx", "src/surface-shadow.css", "src/research-surface.tsx", "vite.surface.config.ts"].map((p) => [p, sha(p)]));
receipt.fixture_sha256 = sha(resolve(output, "software_fixture_only.json"));
receipt.utc = new Date().toISOString();
const trace = (step) => console.log("UI QA:", step);
let ws; let mode = "probability"; let sequence = 0; let activeSession; const pending = new Map();
function send(method, params = {}, sessionId = activeSession) {
  const id = ++sequence; ws.send(JSON.stringify({ id, method, params, sessionId }));
  return new Promise((ok, fail) => {
    const timeout = setTimeout(() => { pending.delete(id); fail(new Error("CDP timeout: " + method)); }, 10_000);
    pending.set(id, { ok: (v) => { clearTimeout(timeout); ok(v); }, fail: (e) => { clearTimeout(timeout); fail(e); } });
  });
}
async function evaluate(expression) {
  const result = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.text + ": " + result.exceptionDetails.exception?.description);
  return result.result.value;
}
async function until(expression) {
  for (let i = 0; i < 100; i++) { if (await evaluate(expression)) return; await sleep(50); }
  throw new Error("DOM timeout: " + expression);
}
function check(name, value) { assert.ok(value, name); receipt.checks.push({ name, status: "PASS" }); }
async function shot(name) {
  await sleep(200);
  const png = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
  writeFileSync(resolve(output, name + ".png"), Buffer.from(png.data, "base64")); receipt.screenshots.push(name + ".png");
}
async function submit() {
  await evaluate(`(() => {
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    for(const [name,value] of ${JSON.stringify([['run_id',fixture.display_context.forecast_run_id],['origin',fixture.forecast_metadata.issue_time]])}) {
      const el=document.querySelector('[name="'+name+'"]');set.call(el,value);el.dispatchEvent(new Event('input',{bubbles:true}));
    }
  })()`);
  await sleep(50); await evaluate("document.querySelector('button[type=submit]').click()");
}
const timer = setTimeout(() => { try { chrome.kill(); } catch {} process.exitCode = 1; }, 120_000);
try {
  const portPath = resolve(profile, "DevToolsActivePort");
  let port;
  trace('starting Chrome pid ' + chrome.pid);
  for (let i = 0; i < 100; i++) { if (existsSync(portPath)) { port = Number(readFileSync(portPath, "utf8").split("\n")[0]); try { await fetch(`http://127.0.0.1:${port}/json/version`, { signal: AbortSignal.timeout(1000) }); break; } catch {} } await sleep(100); }
  if (!port) throw new Error("Headless Chrome did not start");
  const ver = await fetch(`http://127.0.0.1:${port}/json/version`, { signal: AbortSignal.timeout(2000) }).then((r) => r.json());
  receipt.browser_version = ver.Browser;
  trace('connecting CDP ' + port);
  ws = new WebSocket(ver.webSocketDebuggerUrl);
  await new Promise((ok, fail) => { ws.addEventListener("open", ok, { once: true }); ws.addEventListener("error", fail, { once: true }); });
  ws.addEventListener("message", (e) => {
    const msg = JSON.parse(e.data);
    if (msg.id && pending.has(msg.id)) { const p = pending.get(msg.id); pending.delete(msg.id); msg.error ? p.fail(new Error(msg.error.message)) : p.ok(msg.result); }
    if (msg.method === "Runtime.exceptionThrown") receipt.browserErrors.push(msg.params.exceptionDetails.exception?.description ?? msg.params.exceptionDetails.text);
    if (msg.method === "Fetch.requestPaused") {
      const { requestId, request } = msg.params; receipt.requests.push({ mode, url: request.url, method: request.method });
      const data = structuredClone(fixture);
      if (mode === "missing") data.uncertainty = { status: "NOT_AVAILABLE", warning_approval: false };
      if (mode === "qc") { data.display_context.values = data.display_context.values.filter((r) => !(r.target === "2t" && r.lead_time_hours === 12)); data.forecast_metadata.display_values--; data.forecast_metadata.excluded_qc_values++; }
      if (mode === "invalid") data.display_context.values[0].unit = "C";
      void send("Fetch.fulfillRequest", { requestId, responseCode: mode === "404" ? 404 : 200,
        responseHeaders: [{ name: "content-type", value: "application/json" }], body: Buffer.from(JSON.stringify(mode === "404" ? { detail: "Forecast unavailable" } : data)).toString("base64") }).catch((e) => receipt.browserErrors.push(String(e)));
    }
  });
  trace('creating target');
  const target = await send("Target.createTarget", { url: "about:blank" }, undefined);
  const attach = await send("Target.attachToTarget", { targetId: target.targetId, flatten: true }, undefined); activeSession = attach.sessionId;
  await send("Runtime.enable"); await send("Page.enable");
  await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "no-preference" }] });
  await send("Fetch.enable", { patterns: [{ urlPattern: "*/api/research/weather/surface15d*", requestStage: "Request" }] });
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await send("Page.navigate", { url: origin });
  trace('loading empty state');
  await until("document.querySelector('h1')?.textContent.includes('15 ngày')");
  check("empty state has no fabricated forecast", await evaluate("document.body.innerText.includes('Chưa chọn forecast') && !document.querySelector('svg')"));
  await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
  check("skip link is first keyboard stop", await evaluate("document.activeElement.className==='shadow-skip'"));
  await shot("empty_desktop"); await submit();
  await until("document.querySelector('#result-heading')?.textContent.includes('engineering_fixture')");
  check("software fixture labeled and decision gate visible", await evaluate("document.body.innerText.includes('SOFTWARE_FIXTURE_ONLY') && document.body.innerText.includes('Chưa dùng cho khuyến nghị')"));
  check("uncertainty band rendered", await evaluate("document.querySelectorAll('[data-band]').length===1"));
  for (const [width, height] of [[1440, 900], [1024, 768], [820, 1180], [768, 1024], [390, 844], [320, 844]]) {
    await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
    await evaluate("window.scrollTo(0,0)"); await sleep(100);
    check(`no document overflow ${width}`, await evaluate("document.documentElement.scrollWidth<=document.documentElement.clientWidth+1"));
    check(`controls at least44px ${width}`, await evaluate("Array.from(document.querySelectorAll('input,select,button')).every(e=>e.getBoundingClientRect().height>=44)"));
    await shot(`forecast_${width}`);
  }
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await evaluate("document.querySelector('button[type=submit]').scrollIntoView({block:'center'})");
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 1, y: 1 }); await sleep(200);
  const button = await evaluate("(() => {const r=document.querySelector('button[type=submit]').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2,top:r.top}})()");
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: button.x, y: button.y }); await sleep(200);
  const hoverTop = await evaluate("document.querySelector('button[type=submit]').getBoundingClientRect().top");
  receipt.hover = { before: button.top, after: hoverTop, state: await evaluate("({reduced:matchMedia('(prefers-reduced-motion: reduce)').matches,transform:getComputedStyle(document.querySelector('button[type=submit]')).transform,hover:document.querySelector('button[type=submit]').matches(':hover')})") };
  check("rendered hover lifts button", hoverTop < button.top - .5);
  await send("Input.dispatchMouseEvent", { type: "mousePressed", x: button.x, y: button.y, button: "left", clickCount: 1 }); await sleep(200);
  check("rendered press answers pointer", await evaluate("document.querySelector('button[type=submit]').getBoundingClientRect().top") > hoverTop);
  // Release away from button so this motion check does not submit another request.
  await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: 1, y: 1 });
  await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: 1, y: 1, button: "left", clickCount: 1 });
  await evaluate("Array.from(document.querySelectorAll('.shadow-targets button')).find(e=>e.textContent==='tp').click(); document.querySelector('.shadow-details summary').click()");
  check("60 table rows and360h present", await evaluate("document.querySelector('tbody').rows.length===60 && document.querySelector('tbody').lastChild.innerText.includes('+360')"));
  check("rain quantiles unavailable, not copied from point", await evaluate("document.querySelector('tbody').rows[0].cells[3].textContent==='Không có'"));
  await evaluate("document.querySelector('#uncertainty-heading').scrollIntoView()"); await shot("probability_table_region");
  mode = "qc"; await submit(); await until("document.body.innerText.includes('loại QC: 1')");
  await evaluate("Array.from(document.querySelectorAll('.shadow-targets button')).find(e=>e.textContent==='2t').click()");
  check("missing lead separates chart segments", await evaluate("document.querySelectorAll('[data-series=point]').length===2"));
  await evaluate("document.querySelector('#chart-heading').scrollIntoView()"); await shot("qc_gap");
  mode = "missing"; await submit(); await until("document.body.innerText.includes('NOT_AVAILABLE')");
  check("no artificial uncertainty when absent", await evaluate("document.querySelectorAll('[data-band]').length===0"));
  await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  await evaluate("window.scrollTo(0,0)");
  const boxBefore = await evaluate("JSON.stringify(document.querySelector('h1').getBoundingClientRect().toJSON())"); await sleep(500);
  check("reduced motion content rests", boxBefore === await evaluate("JSON.stringify(document.querySelector('h1').getBoundingClientRect().toJSON())"));
  check("reduced motion transitions disabled", await evaluate("getComputedStyle(document.querySelector('button')).transitionDuration==='0s'"));
  await shot("reduced_motion_missing_uncertainty");
  mode = "invalid"; await submit(); await until("document.querySelector('[role=alert]')?.textContent.includes('contract')");
  check("invalid response hides stale forecast", await evaluate("!document.querySelector('#result-heading')")); await shot("contract_error");
  mode = "404"; await submit(); await until("document.querySelector('[role=alert]')?.textContent.includes('Không có forecast')");
  check("404 gives recovery direction", true); await shot("not_found");
  check("research GET requests only", receipt.requests.every((r) => r.method === "GET" && r.url.startsWith("http://127.0.0.1:5175/api/research/weather/surface15d?")));
  check("no browser runtime exceptions", receipt.browserErrors.length === 0);
  receipt.status = "PASS";
} catch (error) { receipt.status = "FAIL"; receipt.error = String(error.stack ?? error); process.exitCode = 1; }
finally {
  clearTimeout(timer); if (ws) ws.close();
  try { execFileSync("taskkill", ["/PID", String(chrome.pid), "/T", "/F"], { stdio: "ignore" }); } catch { chrome.kill(); }
  writeFileSync(resolve(output, "browser_receipt.json"), JSON.stringify(receipt, null, 2));
  console.log(JSON.stringify({ status: receipt.status, checks: receipt.checks.length, screenshots: receipt.screenshots.length, error: receipt.error }, null, 2));
}

// Browser layout check only. Auth/chat are fixtures; forecasts are a saved API
// response. Nothing is written to accounts, conversations or model services.
import assert from "node:assert/strict";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const origin = process.env.APP_ORIGIN ?? "http://127.0.0.1:5173";
const port = process.env.CDP_PORT ?? "9241";
const output = resolve(process.env.LAYOUT_OUTPUT ?? ".taste-skill/shots/weather-layout-20261203");
mkdirSync(output, { recursive: true });
const overview = JSON.parse(readFileSync(resolve(output, "overview.json"), "utf8"));
const baseline = process.env.LAYOUT_BASELINE ? JSON.parse(readFileSync(resolve(process.env.LAYOUT_BASELINE), "utf8")) : undefined;
const targets = await fetch(`http://127.0.0.1:${port}/json/list`).then(r => r.json());
const target = targets.find(t => t.type === "page" && (t.url === "about:blank" || t.url.startsWith(origin) || /^http:\/\/(127\.0\.0\.1|localhost):5173\//.test(t.url)));
assert(target, "Use an isolated headless browser with its own profile.");
const socket = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((yes, no) => { socket.addEventListener("open", yes, { once: true }); socket.addEventListener("error", no, { once: true }); });
const pending = new Map(); let sequence = 0;
const errors = []; const requests = []; const checks = [];
function call(method, params = {}) {
  const id = ++sequence;
  return new Promise((yes, no) => { pending.set(id, { yes, no }); socket.send(JSON.stringify({ id, method, params })); });
}
socket.addEventListener("message", event => {
  const message = JSON.parse(event.data);
  if (message.id) {
    const p = pending.get(message.id); if (!p) return;
    pending.delete(message.id); message.error ? p.no(Error(message.error.message)) : p.yes(message.result); return;
  }
  if (message.method === "Runtime.exceptionThrown") errors.push(message.params.exceptionDetails);
  if (message.method !== "Fetch.requestPaused") return;
  const { requestId, request } = message.params;
  const path = new URL(request.url).pathname;
  let body;
  if (request.method === "OPTIONS") body = {};
  else if (path === "/api/account/me") body = { user_id: "layout-fixture", full_name: "Vườn kiểm thử giao diện", email: "layout@example.test", location: null, created_at: new Date().toISOString() };
  else if (path === "/api/admin/auth/me") body = { username: "layout-fixture", expires_at: new Date(Date.now() + 3600000).toISOString() };
  else if (path === "/api/weather/source") body = { default_mode: "external_reference", no_external_fallback: true };
  else if (path === "/api/weather/overview") body = overview;
  else if (path === "/api/chat") {
    const payload = JSON.parse(request.postData); requests.push(payload);
    body = { conversation_id: "layout-fixture", status: "answered", crop: payload.crop,
      answer: "Nội dung mẫu chỉ để kiểm tra cách trình bày hội thoại.", summary: "Nội dung mẫu chỉ để kiểm tra cách trình bày hội thoại.",
      weather_evidence: [], conditional_actions: [], limitations: [], missing_information: [], sources: [], weather: overview.mos,
      hourly_weather: overview.hourly,
      advisory_sections: { main_answer: "Nội dung mẫu chỉ để kiểm tra cách trình bày hội thoại.",
        reasons: Array.from({ length: 18 }, (_, i) => `Đoạn ${i + 1} kiểm tra khung đọc: giữ chữ rõ ràng, xuống dòng đầy đủ và không đè lên ô nhập câu hỏi.`),
        steps: Array.from({length: 4}, (_,i) => `Bước kiểm tra hiển thị ${i+1}.`),
        notes: Array.from({length: 5}, (_,i) => `Lưu ý kiểm tra hiển thị ${i+1}.`),
        conditional_references: Array.from({length: 4}, (_,i) => `Nội dung liên quan ${i+1}: chỉ áp dụng khi điều kiện trong tài liệu được đáp ứng.`),
        sources: [{ title: "Weather data by Open-Meteo.com", source_org: "Open-Meteo", source_url: "https://open-meteo.com/" }] } };
  } else body = { items: [], total: 0 };
  void call("Fetch.fulfillRequest", { requestId, responseCode: 200, responseHeaders: [{ name: "Content-Type", value: "application/json" },
    { name: "Access-Control-Allow-Origin", value: origin }, { name: "Access-Control-Allow-Credentials", value: "true" },
    { name: "Access-Control-Allow-Methods", value: "GET, POST, OPTIONS" }, { name: "Access-Control-Allow-Headers", value: "content-type, x-actor-role" }],
    body: Buffer.from(JSON.stringify(body)).toString("base64") }).catch(error => errors.push(String(error)));
});
async function evaluate(expression) {
  const result = await call("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
  if (result.exceptionDetails) throw Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
}
const wait = ms => new Promise(yes => setTimeout(yes, ms));
async function until(expression) {
  for (let i = 0; i < 100; i++) { if (await evaluate(expression)) return; await wait(80); }
  throw Error(`Timed out: ${expression}`);
}
async function shot(name) {
  const { data } = await call("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
  writeFileSync(resolve(output, `${name}.png`), Buffer.from(data, "base64"));
}
try {
  await call("Page.enable"); await call("Runtime.enable");
  await call("Fetch.enable", { patterns: [{ urlPattern: "*/api/*" }] });
  const widths = process.env.LAYOUT_WIDTHS?.split(",").map(Number);
  for (const [width, height] of [[1440,900], [1024,768], [768,1024], [390,844], [320,740]].filter(([w]) => !widths || widths.includes(w))) {
    for (const reduced of [false, true]) {
      const label = `${width}-${reduced ? "reduced" : "normal"}`;
      await call("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
      await call("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: reduced ? "reduce" : "no-preference" }] });
      await call("Page.navigate", { url: `${origin}/admin/customer-view` });
      await until("document.querySelectorAll('.farm-hour').length > 0 && Boolean(document.querySelector('.agricultural-chat textarea'))");
      await wait(700);
      const geometry = await evaluate(`(() => {
        const rect = selector => {const r=document.querySelector(selector).getBoundingClientRect(); return {x:r.x,y:r.y,width:r.width,height:r.height,bottom:r.bottom};};
        return {chat:rect('.agricultural-chat'), hourly:rect('.farm-hourly-strip'), charts:rect('.weather-technical-charts'),
          profile:rect('.farm-profile-card'), summary:rect('.farm-summary-card'), map:rect('.farm-map-card'),
          overviewAlignment:getComputedStyle(document.querySelector('.farm-overview-grid')).alignItems,
          transform:getComputedStyle(document.querySelector('.motion-route')).transform,
          overflow:document.documentElement.scrollWidth-innerWidth,
          plots:document.querySelectorAll('.weather-technical-charts .recharts-responsive-container').length,
          beforeChat:document.querySelector('.agricultural-chat').previousElementSibling.textContent};
      })()`);
      assert(geometry.overflow <= 0, `${label}: horizontal page overflow`);
      assert.equal(geometry.transform, "none", `${label}: route traps fixed rail`);
      assert(geometry.chat.bottom <= geometry.charts.y, `${label}: chat must precede charts`);
      assert(geometry.beforeChat.includes("Đọc nhanh điều kiện ngoài vườn"), `${label}: chat must immediately follow the selected-hour readings`);
      assert(Math.abs(geometry.chat.width - geometry.charts.width) < 2, `${label}: chat must fill content width`);
      assert.equal(geometry.plots, 5, `${label}: five charts visible without expanding`);
      assert.equal(geometry.overviewAlignment, "stretch", `${label}: overview cards must share row height`);
      if (width >= 1280) {
        const cards = [geometry.profile, geometry.summary, geometry.map];
        assert(Math.max(...cards.map(r => r.width)) - Math.min(...cards.map(r => r.width)) < 1, `${label}: three equal column widths`);
        assert(Math.max(...cards.map(r => r.height)) - Math.min(...cards.map(r => r.height)) < 1, `${label}: three equal card heights`);
        assert(Math.max(...cards.map(r => r.y)) - Math.min(...cards.map(r => r.y)) < 1, `${label}: three aligned card tops`);
      }
      assert(await evaluate("document.querySelectorAll('.weather-dashboard button').length > 0 && [...document.querySelectorAll('.weather-dashboard button')].filter(el=>el.textContent === 'Đổi vị trí').length === 1 && document.querySelector('.farm-map-card button').textContent === 'Đổi vị trí'"), `${label}: change location must live in map card`);
      await shot(`${label}-top`);
      await evaluate("document.querySelector('.farm-map-card').scrollIntoView({block:'center'}); document.querySelector('.farm-map-card button').click()");
      await until("document.querySelector('.location-dialog').open");
      await call("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
      await until("!document.querySelector('.location-dialog').open");
      await evaluate("window.scrollTo(0, document.querySelector('.agricultural-chat').previousElementSibling.getBoundingClientRect().top + scrollY - 90)");
      await shot(`${label}-readout-chat`);
      await evaluate("window.scrollTo(0, document.querySelector('.weather-technical-charts').getBoundingClientRect().top + scrollY - 90)");
      await wait(300);
      await shot(`${label}-plots`);
      await evaluate("window.scrollTo(0, document.querySelector('.agricultural-chat').getBoundingClientRect().top + scrollY - 90)");
      await wait(200);
      const navigation = await evaluate(`(() => {
        const rail=document.querySelector('.admin-rail'), header=document.querySelector('.product-topbar');
        const r=rail.getBoundingClientRect(),h=header.getBoundingClientRect();
        return {scrollY,top:h.top,headerBottom:h.bottom,railTop:r.top,railBottom:r.bottom,railDisplay:getComputedStyle(rail).display,
          feedHeight:document.querySelector('.chat-messages').clientHeight};})()`);
      assert(navigation.scrollY > 500, `${label}: actually scrolled`);
      assert.equal(navigation.top, 0, `${label}: header scrolls away`);
      assert(navigation.feedHeight >= (width < 640 ? 224 : 256), `${label}: conversation too small`);
      const before = baseline?.checks.find(row => row.label === label);
      if (before) assert(navigation.feedHeight < before.navigation.feedHeight, `${label}: chat should be shorter than prior layout`);
      if (width >= 1024) {
        assert.equal(navigation.railTop, navigation.headerBottom, `${label}: rail must sit below header`);
        assert.equal(navigation.railBottom, height, `${label}: rail must fill viewport`);
      } else {
        await evaluate("document.querySelector('.admin-menu-toggle').click()");
        await wait(100);
        assert(await evaluate("document.querySelector('.admin-mobile-rail').getBoundingClientRect().top === 0"), `${label}: mobile menu not visible after scrolling`);
        await shot(`${label}-menu`);
        await call("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
        await until("!document.querySelector('.admin-mobile-layer')");
      }
      await shot(`${label}-chat`);
      await evaluate("document.querySelectorAll('.farm-hour')[1].click(); window.scrollTo(0, document.querySelector('.agricultural-chat').getBoundingClientRect().top + scrollY - 90); document.querySelector('.chat-messages button').click()");
      await wait(100);
      await evaluate("document.querySelector('.chat-composer').requestSubmit()");
      await until("Boolean(document.querySelector('[data-testid=advisory-answer]')) && document.querySelector('.chat-composer textarea').value === ''");
      const payload = requests.at(-1);
      assert.equal(payload.crop, "ngo"); assert.equal(payload.age_basis, "DAS");
      assert.equal(payload.production_system, "upland"); assert.equal(payload.weather_mode, "current");
      assert(payload.dashboard_window?.start && payload.dashboard_window?.end, "selection window retained");
      const feed = await evaluate("(() => {const el=document.querySelector('.chat-messages');return {scrollable:el.scrollHeight>el.clientHeight,top:el.scrollTop,height:el.clientHeight};})()");
      assert(feed.scrollable, `${label}: long answer must scroll inside the feed`);
      const answerView = await evaluate(`(() => {
        const answer=document.querySelector('[data-testid="advisory-answer"]'), list=document.querySelector('.chat-messages');
        const a=answer.getBoundingClientRect(),f=list.getBoundingClientRect(),style=getComputedStyle(answer);
        return {background:style.backgroundColor,shadow:style.boxShadow,details:answer.querySelectorAll('details').length,
          text:answer.textContent,top:a.top-f.top,sourceLink:!!answer.querySelector('a[href="https://open-meteo.com/"]')};})()`);
      assert.equal(answerView.background, "rgba(0, 0, 0, 0)", `${label}: answer must not have a white card`);
      assert.equal(answerView.shadow, "none", `${label}: answer must not have a card shadow`);
      assert.equal(answerView.details, 0, `${label}: complete answer and sources must be expanded`);
      for (const text of ["Bước kiểm tra hiển thị 4.","Lưu ý kiểm tra hiển thị 5.","Nội dung liên quan 4:"])
        assert(answerView.text.includes(text), `${label}: visible content must not be truncated`);
      assert(answerView.top >= -20 && answerView.top <= 30, `${label}: show the start of the answer rather than its sources`);
      assert(answerView.sourceLink, `${label}: retain original source link at answer end`);
      await evaluate("window.scrollTo(0, document.querySelector('.agricultural-chat').getBoundingClientRect().top + scrollY - 90)");
      await wait(300);
      await shot(`${label}-answer`);
      await evaluate("document.querySelectorAll('details').forEach(el=>el.open=true)");
      assert(await evaluate("!/open[-_ ]?meteo/i.test(document.body.innerText)"), `${label}: provider branding remains visible`);
      checks.push({ label, geometry, navigation, answerView, chat_request: { crop: payload.crop, weather_mode: payload.weather_mode, dashboard_window: payload.dashboard_window } });
    }
  }
  // Same reusable dashboard in the customer shell, without changing its source default.
  await call("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await call("Page.navigate", { url: `${origin}/weather?source=external` });
  await until("Boolean(document.querySelector('.weather-dashboard > .agricultural-chat'))");
  assert(await evaluate("document.querySelector('.product-nav').textContent.includes('Hỏi đáp')"));
  assert.equal(errors.length, 0, JSON.stringify(errors));
  console.log(JSON.stringify({ status: "PASS", layouts: checks.length, browserExceptions: errors.length, fixtureOnly: true, output }));
} finally {
  writeFileSync(resolve(output, "checks.json"), JSON.stringify({ checks, errors, fixtureOnly: true, forecastSource: "overview.json saved from local API", chatRequests: requests.length }, null, 2));
  await call("Fetch.disable").catch(() => {}); socket.close();
}

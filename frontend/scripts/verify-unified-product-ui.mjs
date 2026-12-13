import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const cdpPort = process.env.CDP_PORT ?? "9239";
const origin = process.env.APP_ORIGIN ?? "http://localhost:8080";
const shotsDir = resolve(process.cwd(), ".taste-skill", "shots", "unified-product-ui");
mkdirSync(shotsDir, { recursive: true });

const targets = await fetch(`http://127.0.0.1:${cdpPort}/json/list`).then((response) => response.json());
const page = targets.find((target) => target.type === "page");
if (!page?.webSocketDebuggerUrl) throw new Error(`No browser page on CDP port ${cdpPort}`);

const socket = new WebSocket(page.webSocketDebuggerUrl);
let sequence = 0;
const pending = new Map();
const browserErrors = [];

await new Promise((resolveOpen, rejectOpen) => {
  socket.addEventListener("open", resolveOpen, { once: true });
  socket.addEventListener("error", rejectOpen, { once: true });
});

function call(method, params = {}) {
  const id = ++sequence;
  socket.send(JSON.stringify({ id, method, params }));
  return new Promise((resolveCall, reject) => pending.set(id, { resolve: resolveCall, reject }));
}

socket.addEventListener("message", (event) => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    const active = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) active.reject(new Error(message.error.message));
    else active.resolve(message.result);
    return;
  }
  if (message.method === "Runtime.exceptionThrown") browserErrors.push(message.params.exceptionDetails?.text ?? "Runtime exception");
  if (message.method === "Log.entryAdded" && message.params.entry.level === "error") browserErrors.push(message.params.entry.text);
  if (message.method === "Fetch.requestPaused") {
    const { requestId, request } = message.params;
    const now = new Date().toISOString();
    const fulfill = (value) => call("Fetch.fulfillRequest", {
      requestId,
      responseCode: 200,
      responseHeaders: [
        { name: "content-type", value: "application/json; charset=utf-8" },
        { name: "access-control-allow-origin", value: new URL(origin).origin },
        { name: "access-control-allow-credentials", value: "true" },
      ],
      body: Buffer.from(JSON.stringify(value)).toString("base64"),
    });
    if (request.url.includes("/api/account/me")) {
      void fulfill({ user_id: "visual-check", full_name: "Vườn rau Nhơn Bình", email: "demo@example.test", location: null, created_at: now });
    } else if (request.url.includes("/api/admin/auth/me")) {
      void fulfill({ username: "visual-admin", expires_at: now });
    } else if (request.url.includes("/api/admin/dashboard")) {
      const earlier = new Date(Date.now() - 60 * 60 * 1000).toISOString();
      void fulfill({
        generated_at: now,
        window: { key: "1h", start: earlier, end: now, step_seconds: 60 },
        prometheus: { status: "connected", checked_at: now },
        summary: { requests: 1284, request_rate_per_second: 0.42, errors_5xx: 0, error_rate_5xx: 0, p50_seconds: 0.18, p95_seconds: 0.61, jobs_active: 1, jobs_failed: 0 },
        charts: [
          { key: "throughput", series: [{ name: "API", labels: {}, points: [{ at: earlier, value: 0.21 }, { at: now, value: 0.42 }] }] },
          { key: "latency", series: [{ name: "p95", labels: {}, points: [{ at: earlier, value: 0.55 }, { at: now, value: 0.61 }] }] },
        ],
        services: [
          { id: "Backend", status: "healthy", detail: "API sẵn sàng", checked_at: now },
          { id: "Weather", status: "ready", detail: "Snapshot đã sẵn sàng", checked_at: now },
          { id: "RAG", status: "connected", detail: "Kho tri thức kết nối", checked_at: now },
        ],
        weather: { latest_run: { run_time: now, source: "forecast snapshot", targets: ["temperature", "rain"] }, freshness_hours: 1.2, jobs: { completed: 8 } },
        rag: { documents_by_status: { ready: 14 }, documents_by_scope: { archive_clean: 14 }, consistency: { status: "healthy", checked_at: now } },
        recent_operations: [{ operation_id: "visual-check-operation", operation_type: "weather_update", status: "completed", payload: {}, progress: {}, actor: "visual-check", created_at: now }],
        alerts: [],
        links: {},
      });
    } else if (request.url.includes("/api/admin/logs")) {
      void fulfill({ status: "available", checked_at: now, items: [] });
    } else {
      void call("Fetch.continueRequest", { requestId });
    }
  }
});

async function evaluate(expression) {
  const result = await call("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  return result.result.value;
}

const wait = (milliseconds) => new Promise((resolveWait) => setTimeout(resolveWait, milliseconds));

async function navigate(path, selector) {
  await call("Page.navigate", { url: `${origin}${path}` });
  for (let attempt = 0; attempt < 100; attempt += 1) {
    if (await evaluate(`document.readyState === 'complete' && Boolean(document.querySelector(${JSON.stringify(selector)}))`)) break;
    await wait(80);
  }
  await wait(260);
}

async function screenshot(name) {
  const capture = await call("Page.captureScreenshot", { format: "png", fromSurface: true });
  writeFileSync(resolve(shotsDir, name), Buffer.from(capture.data, "base64"));
}

async function inspect(label, selector) {
  const value = await evaluate(`(() => {
    const target = document.querySelector(${JSON.stringify(selector)});
    const rect = target?.getBoundingClientRect();
    const style = target ? getComputedStyle(target) : null;
    return {
      label: ${JSON.stringify(label)},
      url: location.pathname + location.search,
      viewport: [innerWidth, innerHeight],
      overflowX: document.documentElement.scrollWidth - innerWidth,
      bodyBackground: getComputedStyle(document.body).backgroundColor,
      target: rect ? { x: rect.x, y: rect.y, width: rect.width, height: rect.height } : null,
      targetBackground: style?.backgroundColor ?? null,
      authFrame: Boolean(document.querySelector('.auth-frame')),
      productTopbar: Boolean(document.querySelector('.product-topbar')),
      adminSidebar: Boolean(document.querySelector('.admin-sidebar')),
      overflowing: [...document.querySelectorAll('body *')].map((node) => {
        const box = node.getBoundingClientRect();
        return { node: node.tagName.toLowerCase(), className: String(node.className || '').slice(0, 120), left: Math.round(box.left), right: Math.round(box.right), width: Math.round(box.width) };
      }).filter((item) => item.right > innerWidth + 1 || item.left < -1).sort((a, b) => b.right - a.right).slice(0, 6),
      visibleButtons: [...document.querySelectorAll('button')].filter((button) => {
        const box = button.getBoundingClientRect();
        return box.width > 0 && box.height > 0;
      }).length,
    };
  })()`);
  console.log(JSON.stringify(value));
  return value;
}

await Promise.all([call("Runtime.enable"), call("Page.enable")]);
await call("Page.navigate", { url: "about:blank" });
await wait(180);
browserErrors.length = 0;

await Promise.all([
  call("Log.enable"),
  call("Fetch.enable", { patterns: [
    { urlPattern: "*/api/account/me*", requestStage: "Request" },
    { urlPattern: "*/api/admin/auth/me*", requestStage: "Request" },
    { urlPattern: "*/api/admin/dashboard*", requestStage: "Request" },
    { urlPattern: "*/api/admin/logs*", requestStage: "Request" },
  ] }),
  call("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "no-preference" }] }),
]);

await call("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await navigate("/login", ".auth-frame");
await inspect("customer-login-desktop", ".auth-frame");
await screenshot("customer-login-desktop.png");
await evaluate(`document.querySelectorAll('.auth-tabs button')[1].click()`);
await wait(220);
await inspect("customer-register-desktop", ".auth-frame");
await screenshot("customer-register-desktop.png");

await navigate("/admin/login", ".auth-frame");
await inspect("admin-login-desktop", ".auth-frame");
await screenshot("admin-login-desktop.png");

await navigate("/weather", ".product-topbar");
await inspect("customer-shell-desktop", ".product-topbar");
await screenshot("customer-shell-desktop.png");

await navigate("/admin", ".admin-sidebar");
await inspect("admin-shell-desktop", ".admin-sidebar");
await screenshot("admin-shell-desktop.png");

await call("Emulation.setDeviceMetricsOverride", { width: 768, height: 1024, deviceScaleFactor: 1, mobile: false });
await navigate("/login", ".auth-frame");
await inspect("customer-login-tablet", ".auth-frame");
await screenshot("customer-login-tablet.png");

await navigate("/admin", ".admin-sidebar");
await inspect("admin-shell-tablet", ".admin-sidebar");
await screenshot("admin-shell-tablet.png");

await call("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
await navigate("/login", ".auth-frame");
await inspect("customer-login-mobile", ".auth-frame");
await screenshot("customer-login-mobile.png");

await navigate("/admin/login", ".auth-frame");
await inspect("admin-login-mobile", ".auth-frame");
await screenshot("admin-login-mobile.png");

await navigate("/weather", ".product-topbar");
await inspect("customer-shell-mobile", ".product-topbar");
await screenshot("customer-shell-mobile.png");

await navigate("/admin", ".admin-sidebar");
await inspect("admin-shell-mobile", ".admin-sidebar");
await screenshot("admin-shell-mobile.png");

console.log(JSON.stringify({ label: "browser-errors", errors: browserErrors }));
socket.close();

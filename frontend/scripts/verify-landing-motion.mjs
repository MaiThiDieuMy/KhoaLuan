import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const cdpPort = process.env.CDP_PORT ?? "9237";
const baseUrl = process.env.APP_URL ?? "http://127.0.0.1:8080/";
const shotsDir = resolve(process.cwd(), ".taste-skill", "shots");
mkdirSync(shotsDir, { recursive: true });

const targets = await fetch(`http://127.0.0.1:${cdpPort}/json/list`).then((response) => response.json());
const page = targets.find((target) => target.type === "page");

if (!page?.webSocketDebuggerUrl) {
  throw new Error(`No Chrome page target found on CDP port ${cdpPort}`);
}

const socket = new WebSocket(page.webSocketDebuggerUrl);
let sequence = 0;
const pending = new Map();
const browserErrors = [];

await new Promise((resolveOpen, rejectOpen) => {
  socket.addEventListener("open", resolveOpen, { once: true });
  socket.addEventListener("error", rejectOpen, { once: true });
});

socket.addEventListener("message", (event) => {
  const message = JSON.parse(event.data);

  if (message.id && pending.has(message.id)) {
    const { resolve: resolveCall, reject } = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) reject(new Error(message.error.message));
    else resolveCall(message.result);
    return;
  }

  if (message.method === "Runtime.exceptionThrown") {
    browserErrors.push(message.params.exceptionDetails?.text ?? "Runtime exception");
  }

  if (message.method === "Log.entryAdded" && message.params.entry.level === "error") {
    browserErrors.push(message.params.entry.text);
  }
});

function call(method, params = {}) {
  const id = ++sequence;
  socket.send(JSON.stringify({ id, method, params }));
  return new Promise((resolveCall, reject) => pending.set(id, { resolve: resolveCall, reject }));
}

async function evaluate(expression) {
  const result = await call("Runtime.evaluate", {
    expression,
    awaitPromise: true,
    returnByValue: true,
  });
  return result.result.value;
}

async function wait(milliseconds) {
  await new Promise((resolveWait) => setTimeout(resolveWait, milliseconds));
}

async function waitForPage() {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    const ready = await evaluate("document.readyState === 'complete' && Boolean(document.querySelector('.scene-clouds-high'))");
    if (ready) return;
    await wait(100);
  }
  throw new Error("Landing page did not become ready");
}

async function navigate(url) {
  await call("Page.navigate", { url });
  await waitForPage();
  await wait(120);
}

async function screenshot(name) {
  const shot = await call("Page.captureScreenshot", { format: "png", fromSurface: true });
  writeFileSync(resolve(shotsDir, name), Buffer.from(shot.data, "base64"));
}

async function sample(label) {
  const value = await evaluate(`(() => {
    const selectors = {
      high: '.scene-clouds-high',
      low: '.scene-clouds-low',
      light: '.scene-light-wash',
      plantLeft: '.scene-plant-left',
      plantMid: '.scene-plant-mid'
    };
    const layers = Object.fromEntries(Object.entries(selectors).map(([key, selector]) => {
      const node = document.querySelector(selector);
      const rect = node.getBoundingClientRect();
      const style = getComputedStyle(node);
      return [key, {
        x: Number(rect.x.toFixed(2)),
        y: Number(rect.y.toFixed(2)),
        opacity: style.opacity,
        animation: style.animationName,
        duration: style.animationDuration,
        playState: style.animationPlayState,
        transform: style.transform
      }];
    }));
    const panel = document.querySelector('.motion-debug-panel');
    const panelRect = panel?.getBoundingClientRect();
    return {
      label: ${JSON.stringify(label)},
      reducedMotion: matchMedia('(prefers-reduced-motion: reduce)').matches,
      hidden: document.hidden,
      viewport: [innerWidth, innerHeight],
      scroll: [scrollX, scrollY],
      overflowX: document.documentElement.scrollWidth - innerWidth,
      sceneForward: getComputedStyle(document.querySelector('.landing-hero')).getPropertyValue('--scene-forward').trim(),
      layers,
      panel: panel ? {
        x: Math.round(panelRect.x),
        y: Math.round(panelRect.y),
        width: Math.round(panelRect.width),
        height: Math.round(panelRect.height),
        visible: panelRect.top >= 0 && panelRect.bottom <= innerHeight,
        text: panel.innerText.replace(/\\s+/g, ' ').slice(0, 260)
      } : null
    };
  })()`);
  console.log(JSON.stringify(value));
  return value;
}

await Promise.all([
  call("Runtime.enable"),
  call("Page.enable"),
  call("Log.enable"),
  call("Emulation.setDeviceMetricsOverride", {
    width: 1440,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  }),
]);

const continueExisting = process.env.MOTION_CONTINUE === "1";
const quickInteractionPass = process.env.MOTION_QUICK === "1";

if (!continueExisting) {
  await navigate(`${baseUrl}?motionDebug=1`);
}

const checkpoints = continueExisting
  ? [["30s+", 0]]
  : quickInteractionPass
    ? [["0s", 0], ["3s", 3000]]
  : [
      ["0s", 0],
      ["3s", 3000],
      ["6s", 3000],
      ["12s", 6000],
      ["30s", 18000],
    ];

for (const [label, delay] of checkpoints) {
  await wait(delay);
  await sample(label);
  await screenshot(`motion-final-${label}.png`);
}

const previewBefore = await evaluate(`(() => {
  const node = document.querySelector('.weather-preview');
  return { transform: getComputedStyle(node).transform, y: node.getBoundingClientRect().y };
})()`);
const previewPoint = await evaluate(`(() => {
  const rect = document.querySelector('.weather-preview').getBoundingClientRect();
  return { x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 };
})()`);
await call("Input.dispatchMouseEvent", { type: "mouseMoved", x: previewPoint.x, y: previewPoint.y });
await wait(350);
const previewAfter = await evaluate(`(() => {
  const node = document.querySelector('.weather-preview');
  return { transform: getComputedStyle(node).transform, y: node.getBoundingClientRect().y };
})()`);
console.log(JSON.stringify({ label: "hover", before: previewBefore, after: previewAfter }));
await screenshot("motion-final-hover.png");

await evaluate("scrollTo({ top: 720, behavior: 'instant' })");
await wait(450);
await sample("scroll-720");
await screenshot("motion-final-scroll.png");

await call("Emulation.setDeviceMetricsOverride", {
  width: 390,
  height: 844,
  deviceScaleFactor: 1,
  mobile: true,
});
await navigate(baseUrl);
const mobile = await evaluate(`(() => {
  const header = document.querySelector('header')?.getBoundingClientRect();
  const preview = document.querySelector('.weather-preview')?.getBoundingClientRect();
  return {
    viewport: [innerWidth, innerHeight],
    documentWidth: document.documentElement.scrollWidth,
    overflowX: document.documentElement.scrollWidth - innerWidth,
    header: header && { x: Math.round(header.x), width: Math.round(header.width) },
    preview: preview && { x: Math.round(preview.x), width: Math.round(preview.width) },
    reducedMotion: matchMedia('(prefers-reduced-motion: reduce)').matches
  };
})()`);
console.log(JSON.stringify({ label: "mobile", ...mobile }));
await screenshot("motion-final-mobile.png");

console.log(JSON.stringify({ label: "browser-errors", errors: browserErrors }));
socket.close();

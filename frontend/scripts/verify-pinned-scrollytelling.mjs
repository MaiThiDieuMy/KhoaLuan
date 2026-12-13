import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const cdpPort = process.env.CDP_PORT ?? "9239";
const appUrl = process.env.APP_URL ?? "http://127.0.0.1:8080/";
const shotsDir = resolve(process.cwd(), ".taste-skill", "shots", "pinned-scrollytelling");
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
});

function call(method, params = {}) {
  const id = ++sequence;
  socket.send(JSON.stringify({ id, method, params }));
  return new Promise((resolveCall, reject) => pending.set(id, { resolve: resolveCall, reject }));
}

async function evaluate(expression) {
  const result = await call("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  return result.result.value;
}

const wait = (milliseconds) => new Promise((resolveWait) => setTimeout(resolveWait, milliseconds));

async function navigate() {
  await call("Page.navigate", { url: appUrl });
  for (let attempt = 0; attempt < 80; attempt += 1) {
    if (await evaluate(`document.readyState === 'complete' && Boolean(document.querySelector('[data-pinned-story]')) && Boolean(document.querySelector('canvas[data-living-weather]'))`)) break;
    await wait(100);
  }
  await wait(350);
}

async function screenshot(name) {
  const capture = await call("Page.captureScreenshot", { format: "png", fromSurface: true });
  writeFileSync(resolve(shotsDir, name), Buffer.from(capture.data, "base64"));
}

async function scrollToProgress(progress) {
  await evaluate(`(() => {
    const track = document.querySelector('[data-pinned-story]');
    const stage = track.querySelector('[data-scrolly-stage]');
    const trackTop = scrollY + track.getBoundingClientRect().top;
    const travel = Math.max(1, track.offsetHeight - stage.offsetHeight);
    scrollTo({ top: trackTop + travel * ${progress}, behavior: 'instant' });
  })()`);
  await wait(280);
}

async function sample(label) {
  const result = await evaluate(`(() => {
    const track = document.querySelector('[data-pinned-story]');
    const stage = track.querySelector('[data-scrolly-stage]');
    const canvas = track.querySelector('canvas[data-living-weather]');
    const read = (selector) => {
      const node = track.querySelector(selector);
      const rect = node.getBoundingClientRect();
      const style = getComputedStyle(node);
      return {
        x: Number(rect.x.toFixed(2)),
        y: Number(rect.y.toFixed(2)),
        width: Number(rect.width.toFixed(2)),
        height: Number(rect.height.toFixed(2)),
        opacity: style.opacity,
        clipPath: style.clipPath,
        transform: style.transform,
        position: style.position,
      };
    };
    const stageRect = stage.getBoundingClientRect();
    const trackRect = track.getBoundingClientRect();
    return {
      label: ${JSON.stringify(label)},
      viewport: [innerWidth, innerHeight],
      scrollY: Number(scrollY.toFixed(2)),
      progress: track.dataset.scrollProgress,
      scene: track.dataset.scrollScene,
      step: track.dataset.scrollStep,
      mode: track.dataset.scrollyMode,
      overflowX: document.documentElement.scrollWidth - innerWidth,
      track: { y: Number(trackRect.y.toFixed(2)), height: Number(trackRect.height.toFixed(2)) },
      stage: { y: Number(stageRect.y.toFixed(2)), height: Number(stageRect.height.toFixed(2)), position: getComputedStyle(stage).position },
      objects: {
        heroCopy: read('.landing-hero-copy'),
        preview: read('.landing-preview-scrolly'),
        intelligence: read('.landing-scroll-intelligence'),
        copy: read('.landing-intelligence-copy'),
        visual: read('.intelligence-visual'),
        answer: read('.intelligence-answer-card'),
        start: read('.landing-scroll-start'),
        final: read('.landing-scroll-final'),
      },
      canvas: {
        time: canvas.dataset.livingWeatherTime,
        frames: canvas.dataset.livingWeatherFrames,
        state: canvas.dataset.livingWeatherState,
        scroll: canvas.dataset.livingWeatherScroll,
      },
      clipping: {
        previewOutside: read('.landing-preview-scrolly').y < stageRect.top || read('.landing-preview-scrolly').y + read('.landing-preview-scrolly').height > stageRect.bottom,
        visualOutside: read('.intelligence-visual').y < stageRect.top || read('.intelligence-visual').y + read('.intelligence-visual').height > stageRect.bottom,
      },
    };
  })()`);
  console.log(JSON.stringify(result));
  return result;
}

await Promise.all([
  call("Runtime.enable"),
  call("Page.enable"),
  call("Log.enable"),
  call("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false }),
  call("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "no-preference" }] }),
]);

await navigate();
for (const progress of [0, 0.15, 0.25, 0.405, 0.5, 0.655, 0.75, 1]) {
  const checkpoint = String(Math.round(progress * 1000)).padStart(4, "0");
  await scrollToProgress(progress);
  await sample(`desktop-${progress * 100}`);
  await screenshot(`desktop-${checkpoint}.png`);
}

await scrollToProgress(0.5);
const ambientBefore = await sample("ambient-mid-before");
await wait(1400);
const ambientAfter = await sample("ambient-mid-after");
console.log(JSON.stringify({ label: "ambient-delta", frames: Number(ambientAfter.canvas.frames) - Number(ambientBefore.canvas.frames), time: Number(ambientAfter.canvas.time) - Number(ambientBefore.canvas.time) }));

for (const progress of [0.75, 0.25, 0]) {
  await scrollToProgress(progress);
  await sample(`desktop-reverse-${progress * 100}`);
}

await call("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
await navigate();
await sample("mobile-document-flow");
await screenshot("mobile-document-flow.png");
await evaluate("scrollTo({ top: document.querySelector('.landing-scroll-intelligence').offsetTop, behavior: 'instant' })");
await wait(250);
await sample("mobile-intelligence");
await screenshot("mobile-intelligence.png");

await call("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await call("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
await navigate();
for (const progress of [0, 0.25, 0.5, 0.75, 1]) {
  await scrollToProgress(progress);
  await sample(`reduced-${progress * 100}`);
  await screenshot(`reduced-${String(progress * 100).padStart(3, "0")}.png`);
}

console.log(JSON.stringify({ label: "browser-errors", errors: browserErrors }));
socket.close();

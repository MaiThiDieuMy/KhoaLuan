import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const cdpPort = process.env.CDP_PORT ?? "9237";
const appUrl = process.env.APP_URL ?? "http://127.0.0.1:8080/";
const shotsDir = resolve(process.cwd(), ".taste-skill", "shots");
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

async function wait(milliseconds) {
  await new Promise((resolveWait) => setTimeout(resolveWait, milliseconds));
}

async function waitForCanvas() {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    if (await evaluate("document.readyState === 'complete' && Boolean(document.querySelector('canvas[data-living-weather]'))")) return;
    await wait(100);
  }
  throw new Error("Living Weather canvas did not mount");
}

async function navigate() {
  await call("Page.navigate", { url: appUrl });
  await waitForCanvas();
  await wait(150);
}

async function screenshot(name) {
  const capture = await call("Page.captureScreenshot", { format: "png", fromSurface: true });
  writeFileSync(resolve(shotsDir, name), Buffer.from(capture.data, "base64"));
}

async function sample(label) {
  const result = await evaluate(`(() => {
    const canvas = document.querySelector('canvas[data-living-weather]');
    const rect = canvas.getBoundingClientRect();
    const context = canvas.getContext('2d', { alpha: false });
    let signal = 0;
    for (let row = 0; row < 12; row += 1) {
      for (let column = 0; column < 18; column += 1) {
        const x = Math.min(canvas.width - 1, Math.round((column / 17) * (canvas.width - 1)));
        const y = Math.min(canvas.height - 1, Math.round((row / 11) * (canvas.height - 1)));
        const pixel = context.getImageData(x, y, 1, 1).data;
        signal = (signal + pixel[0] * 3 + pixel[1] * 5 + pixel[2] * 7 + row * 11 + column * 13) % 1000000007;
      }
    }
    return {
      label: ${JSON.stringify(label)},
      reducedMotion: matchMedia('(prefers-reduced-motion: reduce)').matches,
      viewport: [innerWidth, innerHeight],
      overflowX: document.documentElement.scrollWidth - innerWidth,
      canvas: {
        rect: [Math.round(rect.x), Math.round(rect.y), Math.round(rect.width), Math.round(rect.height)],
        bitmap: [canvas.width, canvas.height],
        time: canvas.dataset.livingWeatherTime,
        frames: canvas.dataset.livingWeatherFrames,
        state: canvas.dataset.livingWeatherState,
        visualSignal: signal,
      },
    };
  })()`);
  console.log(JSON.stringify(result));
}

await Promise.all([
  call("Runtime.enable"),
  call("Page.enable"),
  call("Log.enable"),
  call("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false }),
  call("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] }),
]);

await navigate();
await wait(1200);
await sample("reduced-motion-always-on");
await screenshot("living-weather-reduced-always-on.png");

await call("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "no-preference" }] });
await navigate();
const checkpoints = process.env.VERIFY_QUICK === "1"
  ? [["0s", 0], ["3s", 3000], ["6s", 3000]]
  : [["0s", 0], ["5s", 5000], ["15s", 10000], ["30s", 15000]];
for (const [label, delay] of checkpoints) {
  await wait(delay);
  await sample(label);
  await screenshot(`living-weather-${label}.png`);
}

const preview = await evaluate(`(() => {
  const node = document.querySelector('.weather-preview');
  const rect = node.getBoundingClientRect();
  return { transform: getComputedStyle(node).transform, x: rect.x + rect.width / 2, y: rect.y + rect.height / 2 };
})()`);
await call("Input.dispatchMouseEvent", { type: "mouseMoved", x: preview.x, y: preview.y });
await wait(350);
console.log(JSON.stringify({ label: "hover", before: preview.transform, after: await evaluate("getComputedStyle(document.querySelector('.weather-preview')).transform") }));

await evaluate(`(() => {
  const story = document.querySelector('.landing-intelligence-story');
  const travel = Math.max(1, story.offsetHeight - innerHeight * .46);
  scrollTo({ top: story.offsetTop + Math.min(travel * .6, 640), behavior: 'instant' });
})()`);
await wait(450);
console.log(JSON.stringify({ label: "scroll-story", value: await evaluate(`(() => {
  const story = document.querySelector('.landing-intelligence-story');
  return { step: story.dataset.scrollStep, progress: getComputedStyle(story).getPropertyValue('--story-progress').trim() };
})()`) }));
await screenshot("living-weather-scroll-story.png");

await call("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
await navigate();
await sample("mobile");
await screenshot("living-weather-mobile.png");

await call("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
await navigate();
await wait(500);
await sample("reduced-motion");
await screenshot("living-weather-reduced-motion.png");
console.log(JSON.stringify({ label: "browser-errors", errors: browserErrors }));
socket.close();

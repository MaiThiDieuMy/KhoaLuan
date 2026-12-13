import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

const port = process.env.CDP_PORT ?? "9239";
const url = process.env.APP_URL ?? "http://127.0.0.1:8080/";
const output = resolve(process.cwd(), ".taste-skill", "shots", "full-page-scroll-video");
mkdirSync(output, { recursive: true });

const targets = await fetch(`http://127.0.0.1:${port}/json/list`).then((response) => response.json());
const page = targets.find((target) => target.type === "page");
if (!page?.webSocketDebuggerUrl) throw new Error(`No Chrome page on CDP port ${port}`);

const socket = new WebSocket(page.webSocketDebuggerUrl);
let sequence = 0;
let frameNumber = 0;
const pending = new Map();

await new Promise((resolveOpen, rejectOpen) => {
  socket.addEventListener("open", resolveOpen, { once: true });
  socket.addEventListener("error", rejectOpen, { once: true });
});

function call(method, params = {}) {
  const id = ++sequence;
  socket.send(JSON.stringify({ id, method, params }));
  return new Promise((resolveCall, rejectCall) => pending.set(id, { resolveCall, rejectCall }));
}

socket.addEventListener("message", (event) => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    const active = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) active.rejectCall(new Error(message.error.message));
    else active.resolveCall(message.result);
    return;
  }
  if (message.method === "Page.screencastFrame") {
    const name = `frame-${String(frameNumber).padStart(5, "0")}.jpg`;
    writeFileSync(resolve(output, name), Buffer.from(message.params.data, "base64"));
    frameNumber += 1;
    socket.send(JSON.stringify({
      id: ++sequence,
      method: "Page.screencastFrameAck",
      params: { sessionId: message.params.sessionId },
    }));
  }
});

await Promise.all([
  call("Page.enable"),
  call("Runtime.enable"),
  call("Emulation.setDeviceMetricsOverride", {
    width: 1440,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  }),
  call("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-reduced-motion", value: "no-preference" }],
  }),
]);

await call("Page.navigate", { url });
for (let attempt = 0; attempt < 80; attempt += 1) {
  const ready = await call("Runtime.evaluate", {
    expression: "document.readyState === 'complete' && Boolean(document.querySelector('[data-pinned-story]'))",
    returnByValue: true,
  });
  if (ready.result.value) break;
  await new Promise((resolveWait) => setTimeout(resolveWait, 100));
}

await call("Page.startScreencast", {
  format: "jpeg",
  quality: 88,
  maxWidth: 1440,
  maxHeight: 900,
  everyNthFrame: 1,
});

await call("Runtime.evaluate", {
  awaitPromise: true,
  expression: `new Promise((resolve) => {
    const track = document.querySelector('[data-pinned-story]');
    const stage = track.querySelector('[data-scrolly-stage]');
    const top = scrollY + track.getBoundingClientRect().top;
    const travel = Math.max(1, track.offsetHeight - stage.offsetHeight);
    const legs = [
      { from: 0, to: 1, duration: 7200 },
      { from: 1, to: 0.5, duration: 2400 },
    ];
    let leg = 0;
    let started = performance.now();
    const ease = (value) => value < 0.5
      ? 4 * value * value * value
      : 1 - Math.pow(-2 * value + 2, 3) / 2;
    const tick = (now) => {
      const current = legs[leg];
      const raw = Math.min(1, (now - started) / current.duration);
      const progress = current.from + (current.to - current.from) * ease(raw);
      scrollTo(0, top + travel * progress);
      if (raw < 1) return requestAnimationFrame(tick);
      leg += 1;
      if (leg >= legs.length) return setTimeout(resolve, 500);
      started = now + 350;
      setTimeout(() => requestAnimationFrame(tick), 350);
    };
    scrollTo(0, top);
    setTimeout(() => requestAnimationFrame(tick), 500);
  })`,
});

await call("Page.stopScreencast");
writeFileSync(resolve(output, "capture.json"), JSON.stringify({ frames: frameNumber, fps: 30, url }, null, 2));
console.log(JSON.stringify({ output, frames: frameNumber, fps: 30 }));
socket.close();

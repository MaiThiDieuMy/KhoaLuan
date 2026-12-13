/**
 * Procedural living landscape from design-references/living-weather.
 * It stays independent from page data, routes, and UI content.
 */
const TAU = Math.PI * 2;

type SceneOptions = {
  /** Draws local diagnostic markers only; it is never enabled on the public page. */
  debug?: boolean;
  /** Scroll-linked camera state; ambient movement remains driven by elapsed time. */
  scrollProgress?: number;
};

type CloudLayer = {
  y: number;
  start: number;
  speed: number;
  size: number;
  alpha: number;
};

type CloudPosition = CloudLayer & {
  x: number;
  yPosition: number;
  renderedSize: number;
};

type LeafLayer = {
  x: number;
  y: number;
  scale: number;
  angle: number;
  color: string;
  amplitude: number;
  frequency: number;
  phase: number;
};

function ellipse(ctx: CanvasRenderingContext2D, x: number, y: number, rx: number, ry: number) {
  ctx.beginPath();
  ctx.ellipse(x, y, rx, ry, 0, 0, TAU);
  ctx.fill();
}

function hill(ctx: CanvasRenderingContext2D, w: number, h: number, top: string, bottom: string, startY: number, offset: number, phase: number) {
  const gradient = ctx.createLinearGradient(0, startY * h, 0, h);
  gradient.addColorStop(0, top);
  gradient.addColorStop(1, bottom);
  ctx.fillStyle = gradient;
  ctx.beginPath();
  ctx.moveTo(0, (startY + offset) * h);
  ctx.bezierCurveTo(w * 0.18, (startY - 0.21 + phase) * h, w * 0.28, (startY + 0.18) * h, w * 0.53, (startY - 0.025) * h);
  ctx.bezierCurveTo(w * 0.75, (startY - 0.17 - phase) * h, w * 0.84, (startY + 0.19) * h, w, (startY - 0.09) * h);
  ctx.lineTo(w, h);
  ctx.lineTo(0, h);
  ctx.closePath();
  ctx.fill();
}

function cloud(ctx: CanvasRenderingContext2D, x: number, y: number, size: number, alpha = 1) {
  ctx.save();
  ctx.translate(x, y);
  ctx.globalAlpha = alpha;
  ctx.shadowColor = "rgba(33, 82, 63, .2)";
  ctx.shadowBlur = size * 0.13;
  ctx.shadowOffsetY = size * 0.028;
  const body = ctx.createLinearGradient(0, -size * 0.28, 0, size * 0.45);
  body.addColorStop(0, "rgba(255,255,255,.98)");
  body.addColorStop(0.72, "rgba(248,253,248,.96)");
  body.addColorStop(1, "rgba(216,235,222,.94)");
  ctx.fillStyle = body;
  ellipse(ctx, 0, size * 0.21, size * 0.6, size * 0.19);
  ellipse(ctx, -size * 0.22, size * 0.07, size * 0.24, size * 0.26);
  ellipse(ctx, size * 0.06, -size * 0.025, size * 0.32, size * 0.32);
  ellipse(ctx, size * 0.32, size * 0.11, size * 0.24, size * 0.23);
  ctx.restore();
}

function leaf(ctx: CanvasRenderingContext2D, x: number, y: number, scale: number, angle: number, color: string, bend: number) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle + bend);
  ctx.scale(scale, scale);
  ctx.strokeStyle = "#315b46";
  ctx.lineWidth = 3;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(0, 70);
  ctx.quadraticCurveTo(-4, -22, 0, -130);
  ctx.stroke();
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.moveTo(0, -92);
  ctx.bezierCurveTo(-106, -171, -99, -241, 0, -194);
  ctx.bezierCurveTo(81, -166, 75, -112, 0, -92);
  ctx.fill();
  ctx.strokeStyle = "rgba(231,255,213,.33)";
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.moveTo(0, -94);
  ctx.quadraticCurveTo(-7, -147, 0, -190);
  ctx.stroke();
  ctx.restore();
}

function sunlitSky(ctx: CanvasRenderingContext2D, w: number, h: number, t: number, camera = 0) {
  // Four seconds from resting to full glow makes the light readable without flashing.
  const progress = (1 - Math.cos((t / 16) * TAU)) * 0.5;
  const strength = 0.16 + 0.84 * progress;
  const sunX = w * (0.84 + 0.018 * Math.sin(t / 10) + camera * 0.035);
  const sunY = h * (0.145 - 0.01 * progress - camera * 0.025);
  const radius = Math.max(24, Math.min(w * 0.037, 52)) * (1 - camera * 0.18);
  const extent = Math.min(w * 0.5, 680);

  const warmth = ctx.createRadialGradient(sunX, sunY, 8, sunX, sunY, extent);
  warmth.addColorStop(0, `rgba(255,225,133,${0.27 + 0.27 * strength})`);
  warmth.addColorStop(0.32, `rgba(255,239,163,${0.13 + 0.17 * strength})`);
  warmth.addColorStop(1, "rgba(255,250,211,0)");
  ctx.fillStyle = warmth;
  ctx.fillRect(0, 0, w, h);

  ctx.save();
  ctx.translate(sunX, sunY);
  ctx.lineCap = "round";
  for (let i = 0; i < 14; i += 1) {
    const angle = (i / 14) * TAU + 0.11;
    const beamVariation = 0.84 + 0.16 * Math.sin(i * 2.37);
    const inner = radius * 1.25;
    const outer = inner + (42 + 150 * progress) * beamVariation;
    const leftFade = Math.cos(angle) < -0.45 ? 0.62 : 1;
    ctx.beginPath();
    ctx.moveTo(Math.cos(angle) * inner, Math.sin(angle) * inner);
    ctx.lineTo(Math.cos(angle) * outer, Math.sin(angle) * outer);
    ctx.strokeStyle = `rgba(255,202,78,${(0.11 + 0.42 * progress) * leftFade})`;
    ctx.lineWidth = 2.4 + 1.55 * progress;
    ctx.shadowColor = "rgba(255,211,108,.48)";
    ctx.shadowBlur = 17 + progress * 18;
    ctx.stroke();
  }
  ctx.shadowBlur = 0;
  const halo = ctx.createRadialGradient(0, 0, radius * 0.2, 0, 0, radius * (1.8 + 0.35 * progress));
  halo.addColorStop(0, `rgba(255,250,217,${0.9 + 0.06 * progress})`);
  halo.addColorStop(0.45, `rgba(255,230,151,${0.71 + 0.2 * progress})`);
  halo.addColorStop(1, "rgba(255,233,172,0)");
  ctx.fillStyle = halo;
  ellipse(ctx, 0, 0, radius * (1.8 + 0.35 * progress), radius * (1.8 + 0.35 * progress));
  ctx.restore();
  return { sunX, sunY, progress };
}

function leafBend(t: number, layer: LeafLayer) {
  const primary = Math.sin(t * layer.frequency + layer.phase);
  const gust = Math.sin(t * (layer.frequency * 0.43) + layer.phase * 2.1) * 0.38;
  return (primary + gust) * layer.amplitude;
}

function drawDebugMarker(ctx: CanvasRenderingContext2D, x: number, y: number, label: string, color: string, direction: number) {
  const safeX = Math.max(18, Math.min(x, ctx.canvas.width));
  const safeY = Math.max(18, Math.min(y, ctx.canvas.height - 18));
  ctx.save();
  ctx.lineWidth = 2;
  ctx.strokeStyle = color;
  ctx.fillStyle = color;
  ctx.setLineDash([5, 4]);
  ctx.beginPath();
  ctx.moveTo(safeX - 34, safeY);
  ctx.lineTo(safeX + 34, safeY);
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.beginPath();
  ctx.arc(safeX, safeY, 5, 0, TAU);
  ctx.fill();
  ctx.font = "700 12px ui-monospace, SFMono-Regular, Menlo, monospace";
  ctx.textBaseline = "bottom";
  ctx.fillText(`${label} ${direction >= 0 ? "→" : "←"}`, safeX + 9, safeY - 7);
  ctx.restore();
}

function drawDebugOverlay(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  clouds: CloudPosition[],
  leaves: LeafLayer[],
  sun: { sunX: number; sunY: number; progress: number },
) {
  clouds.forEach((cloudLayer, index) => {
    drawDebugMarker(ctx, cloudLayer.x, cloudLayer.yPosition, `C${index + 1}`, "#0e7490", cloudLayer.speed);
  });
  leaves.forEach((leafLayer, index) => {
    const tipY = leafLayer.y * h - leafLayer.scale * 175;
    drawDebugMarker(ctx, leafLayer.x * w, tipY, `L${index + 1}`, "#be185d", Math.sin(leafLayer.phase) || 1);
  });
  drawDebugMarker(ctx, sun.sunX, sun.sunY, `S ${(sun.progress * 100).toFixed(0)}%`, "#b45309", 1);
}

export function drawScene(ctx: CanvasRenderingContext2D, w: number, h: number, t: number, options: SceneOptions = {}): void {
  if (w < 1 || h < 1) return;
  const camera = Math.min(1, Math.max(0, options.scrollProgress ?? 0));
  ctx.clearRect(0, 0, w, h);
  const sky = ctx.createLinearGradient(0, 0, 0, h);
  sky.addColorStop(0, "#edf8f3");
  sky.addColorStop(0.48, "#f5f9ed");
  sky.addColorStop(1, "#e3f0db");
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, w, h);

  const sun = sunlitSky(ctx, w, h, t, camera);
  const { sunX, progress: daylight } = sun;
  // Keep two large clouds in the clear upper sky, above the headline and preview card.
  const clouds: CloudLayer[] = [
    { y: 0.105, start: 0.18, speed: 48, size: 235, alpha: 0.94 },
    { y: 0.205, start: 0.73, speed: -42, size: 265, alpha: 0.9 },
    { y: 0.58, start: 0.06, speed: 29, size: 150, alpha: 0.72 },
  ];
  const cloudScale = Math.max(0.65, Math.min(w / 1440, 1.15));
  const cloudPositions: CloudPosition[] = [];
  clouds.forEach((cloudLayer, index) => {
    const depth = index === 2 ? 0.72 : 0.42 + index * 0.12;
    const size = cloudLayer.size * cloudScale * (1 - camera * depth * 0.12);
    const traverse = w + size * 2.2;
    const raw = cloudLayer.start * w + cloudLayer.speed * t;
    const x = ((raw + size * 1.1) % traverse + traverse) % traverse - size * 1.1;
    const yPosition = h * (cloudLayer.y - camera * depth * 0.045) + Math.sin(t / 4.2 + cloudLayer.start * 9) * 7;
    cloudPositions.push({ ...cloudLayer, x, yPosition, renderedSize: size });
    cloud(ctx, x, yPosition, size, cloudLayer.alpha);
    if (x < size) cloud(ctx, x + traverse, yPosition, size, cloudLayer.alpha);
    if (x > w - size) cloud(ctx, x - traverse, yPosition, size, cloudLayer.alpha);
  });

  hill(ctx, w, h, "#dcebd5", "#bfdbc2", 0.65 + camera * 0.04, 0.02, 0.025);
  hill(ctx, w, h, "#a8d2b2", "#76b69b", 0.78 + camera * 0.085, 0.05, -0.035);
  hill(ctx, w, h, "#73b295", "#397e67", 0.92 + camera * 0.145, 0.03, 0.04);

  const fieldLight = ctx.createRadialGradient(sunX, h * 0.76, 0, sunX, h * 0.76, w * 0.48);
  fieldLight.addColorStop(0, `rgba(255,243,169,${0.035 + 0.12 * daylight})`);
  fieldLight.addColorStop(1, "rgba(255,243,169,0)");
  ctx.fillStyle = fieldLight;
  ctx.fillRect(0, h * 0.52, w, h * 0.48);

  const mistOffset = Math.sin(t * 0.27) * w * 0.075;
  const fog = ctx.createLinearGradient(0, h * 0.58, 0, h * 0.9);
  fog.addColorStop(0, "rgba(254,255,240,0)");
  fog.addColorStop(0.48, "rgba(250,255,238,.27)");
  fog.addColorStop(1, "rgba(242,252,229,0)");
  ctx.save();
  ctx.translate(mistOffset, 0);
  ctx.fillStyle = fog;
  ctx.beginPath();
  ctx.ellipse(w * 0.45, h * 0.7, w * 0.75, h * 0.125, -0.06, 0, TAU);
  ctx.fill();
  ctx.restore();

  ctx.save();
  ctx.translate(0, h * camera * 0.12);
  ctx.strokeStyle = "rgba(229,250,191,.26)";
  ctx.lineWidth = Math.max(3, h * 0.006);
  for (let i = 0; i < 7; i += 1) {
    const x = w * (-0.16 + i * 0.2);
    ctx.beginPath();
    ctx.moveTo(x, h * 1.04);
    ctx.bezierCurveTo(x + w * 0.12, h * 0.83, x + w * 0.18, h * 0.81, x + w * 0.28, h * 0.77);
    ctx.stroke();
  }
  ctx.restore();

  const leafScale = Math.max(0.56, Math.min(w / 1500, 1));
  // Leaves sit inside the bottom corners rather than beyond the canvas edge.
  const leaves: LeafLayer[] = [
    { x: 0.095, y: 1.13 + camera * 0.18, scale: leafScale * 1.25, angle: -0.34, color: "#57976f", amplitude: 0.165, frequency: 1.18, phase: 0.25 },
    { x: 0.19, y: 1.18 + camera * 0.22, scale: leafScale * 0.92, angle: 0.29, color: "#86bb8d", amplitude: 0.13, frequency: 0.82, phase: 1.9 },
    { x: 0.93, y: 1.12 + camera * 0.2, scale: leafScale * 1.38, angle: 0.34, color: "#367f65", amplitude: 0.175, frequency: 1.03, phase: 2.65 },
    { x: 0.82, y: 1.18 + camera * 0.24, scale: leafScale * 0.9, angle: -0.38, color: "#4f9c78", amplitude: 0.12, frequency: 0.67, phase: 4.1 },
  ];
  leaves.forEach((leafLayer) => {
    leaf(ctx, w * leafLayer.x, h * leafLayer.y, leafLayer.scale, leafLayer.angle, leafLayer.color, leafBend(t, leafLayer));
  });

  // The camera recedes into a quiet information surface while the ambient
  // cloud, leaf and sunlight clocks continue independently underneath.
  if (camera > 0) {
    ctx.fillStyle = `rgba(248,250,245,${(camera * 0.72).toFixed(3)})`;
    ctx.fillRect(0, 0, w, h);
  }

  // Preserve contrast for the copy without bleaching cloud motion across most of the hero.
  const readable = ctx.createLinearGradient(0, 0, w * 0.56, 0);
  readable.addColorStop(0, "rgba(250,253,243,.43)");
  readable.addColorStop(0.58, "rgba(250,253,243,.1)");
  readable.addColorStop(1, "rgba(250,253,243,0)");
  ctx.fillStyle = readable;
  ctx.fillRect(0, 0, w, h);

  if (options.debug) drawDebugOverlay(ctx, w, h, cloudPositions, leaves, sun);
}

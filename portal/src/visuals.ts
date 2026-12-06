// Generative card art for the checkpoint cards. Ported from site/src/visuals.ts (grid, circuit, trace, bars, graph),
// recoloured to the dashboard accents and stripped of every label and figure: it is motion design, not data.

import type { Tint } from "./links";

type RGB = [number, number, number];
type Ctx = CanvasRenderingContext2D;

export const TINT_RGB: Record<Tint, RGB> = {
  raspberry: [224, 64, 95],
  periwinkle: [147, 166, 255],
  satin: [95, 199, 149],
};

export type ArtKind = "trace" | "circuit" | "bars" | "network";
/** One drawing per checkpoint, in DESTINATIONS order. */
export const ART_BY_INDEX: ArtKind[] = ["trace", "circuit", "bars", "network"];

/** The logical size every drawing is laid out in (the card's own size). */
export const ART_W = 640;
export const ART_H = 400;

const rgba = (c: RGB, a: number) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

// a small deterministic generator so every drawing looks the same on every load
function rng(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function grid(ctx: Ctx, w: number, h: number, c: RGB, step = 32) {
  ctx.strokeStyle = rgba(c, 0.07);
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let x = 0; x <= w; x += step) {
    ctx.moveTo(x + 0.5, 0);
    ctx.lineTo(x + 0.5, h);
  }
  for (let y = 0; y <= h; y += step) {
    ctx.moveTo(0, y + 0.5);
    ctx.lineTo(w, y + 0.5);
  }
  ctx.stroke();
}

// An invented circuit outline (not a real track): a closed curve of a few harmonics.
function circuit(u: number, w: number, h: number) {
  const a = u * Math.PI * 2;
  const r = 1 + 0.22 * Math.sin(2 * a + 0.6) + 0.12 * Math.sin(3 * a + 1.9) + 0.06 * Math.cos(5 * a);
  return [w * 0.5 + Math.cos(a) * r * w * 0.3, h * 0.5 + Math.sin(a) * r * h * 0.3];
}

function drawCircuit(ctx: Ctx, w: number, h: number, t: number, c: RGB) {
  grid(ctx, w, h, c);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.strokeStyle = rgba(c, 0.18);
  ctx.lineWidth = 14;
  ctx.beginPath();
  for (let i = 0; i <= 360; i++) {
    const [x, y] = circuit(i / 360, w, h);
    i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
  }
  ctx.stroke();
  ctx.strokeStyle = rgba(c, 0.7);
  ctx.lineWidth = 1.5;
  ctx.stroke();
  // three dots chasing round the line, with fading tails
  for (let k = 0; k < 3; k++) {
    const head = (t * (0.07 + k * 0.012) + k * 0.31) % 1;
    for (let j = 0; j < 40; j++) {
      const u = (head - j * 0.0025 + 1) % 1;
      const [x, y] = circuit(u, w, h);
      ctx.fillStyle = rgba(k === 0 ? [255, 255, 255] : c, (1 - j / 40) * 0.8);
      ctx.beginPath();
      ctx.arc(x, y, (k === 0 ? 4 : 3) * (1 - j / 50), 0, Math.PI * 2);
      ctx.fill();
    }
  }
}

function drawTrace(ctx: Ctx, w: number, h: number, t: number, c: RGB) {
  grid(ctx, w, h, c, 40);
  const rows = [0.32, 0.55, 0.78];
  rows.forEach((row, k) => {
    ctx.strokeStyle = rgba(k === 0 ? [255, 255, 255] : c, k === 0 ? 0.75 : 0.45);
    ctx.lineWidth = k === 0 ? 1.6 : 1.2;
    ctx.beginPath();
    for (let x = 0; x <= w; x += 3) {
      const u = x / w + t * 0.05;
      // a saw-like "accelerate, brake" rhythm, purely decorative
      const ph = (u * (3 + k)) % 1;
      const v = ph < 0.78 ? Math.pow(ph / 0.78, 0.6) : 1 - (ph - 0.78) / 0.22;
      const y = h * row - v * h * 0.14 + Math.sin(u * 40 + k) * 1.5;
      x ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.stroke();
  });
  // the "cut": a dashed line sweeping across, the one thing the replay may not see past
  const sx = ((t * 0.12) % 1) * w;
  ctx.strokeStyle = rgba(c, 0.8);
  ctx.setLineDash([3, 5]);
  ctx.beginPath();
  ctx.moveTo(sx, 0);
  ctx.lineTo(sx, h);
  ctx.stroke();
  ctx.setLineDash([]);
}

function drawBars(ctx: Ctx, w: number, h: number, t: number, c: RGB) {
  grid(ctx, w, h, c, 40);
  const r = rng(7);
  const n = 18;
  const bw = (w * 0.72) / n;
  for (let i = 0; i < n; i++) {
    const base = 0.25 + r() * 0.5;
    const v = base + 0.08 * Math.sin(t * 1.4 + i * 0.7);
    const x = w * 0.14 + i * bw;
    const bh = v * h * 0.6;
    const g = ctx.createLinearGradient(0, h * 0.82 - bh, 0, h * 0.82);
    g.addColorStop(0, rgba(c, 0.85));
    g.addColorStop(1, rgba(c, 0.05));
    ctx.fillStyle = g;
    ctx.fillRect(x, h * 0.82 - bh, bw * 0.56, bh);
  }
  ctx.strokeStyle = rgba(c, 0.5);
  ctx.beginPath();
  ctx.moveTo(w * 0.12, h * 0.82 + 0.5);
  ctx.lineTo(w * 0.9, h * 0.82 + 0.5);
  ctx.stroke();
}

// Seven linked nodes with dots travelling along the links: a record of how one thing led to another. No labels.
function drawNetwork(ctx: Ctx, w: number, h: number, t: number, c: RGB) {
  grid(ctx, w, h, c, 36);
  const pts = [
    [0.14, 0.3], [0.38, 0.22], [0.38, 0.62], [0.6, 0.42], [0.8, 0.26], [0.8, 0.66], [0.94, 0.46],
  ].map(([x, y]) => [x * w, y * h]);
  const edges = [[0, 1], [0, 2], [1, 3], [2, 3], [3, 4], [3, 5], [4, 6], [5, 6], [1, 2]];
  ctx.lineWidth = 1;
  edges.forEach(([a, b], i) => {
    ctx.strokeStyle = rgba(c, 0.3);
    ctx.beginPath();
    ctx.moveTo(pts[a][0], pts[a][1]);
    ctx.lineTo(pts[b][0], pts[b][1]);
    ctx.stroke();
    const f = (t * 0.35 + i * 0.17) % 1;
    ctx.fillStyle = "rgba(255,255,255,0.9)";
    ctx.beginPath();
    ctx.arc(pts[a][0] + (pts[b][0] - pts[a][0]) * f, pts[a][1] + (pts[b][1] - pts[a][1]) * f, 2.4, 0, Math.PI * 2);
    ctx.fill();
  });
  pts.forEach(([x, y], i) => {
    const pulse = 0.5 + 0.5 * Math.sin(t * 2 + i);
    ctx.fillStyle = rgba(c, 0.12 + pulse * 0.1);
    ctx.strokeStyle = rgba(c, 0.8);
    ctx.beginPath();
    ctx.arc(x, y, 9 + pulse * 3, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  });
}

const DRAW: Record<ArtKind, (ctx: Ctx, w: number, h: number, t: number, c: RGB) => void> = {
  trace: drawTrace,
  circuit: drawCircuit,
  bars: drawBars,
  network: drawNetwork,
};

/** Prepare a card's art canvas; `draw(t)` paints one frame at time t (seconds). */
export function createCardArt(canvas: HTMLCanvasElement, kind: ArtKind, tint: Tint) {
  const dpr = Math.min(2, Math.max(1, window.devicePixelRatio || 1));
  canvas.width = Math.round(ART_W * dpr);
  canvas.height = Math.round(ART_H * dpr);
  const ctx = canvas.getContext("2d");
  const c = TINT_RGB[tint];
  const fn = DRAW[kind];
  return {
    draw(t: number) {
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, ART_W, ART_H);
      ctx.save();
      fn(ctx, ART_W, ART_H, t, c);
      ctx.restore();
    },
  };
}

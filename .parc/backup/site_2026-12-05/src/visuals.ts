// Generative card and detail visuals. They are motion design, not data: none of them plots a Parc Fermé figure,
// and the detail frame labels every one of them as illustrative.

import type { Visual } from "./registry";

export const TINTS: Record<string, [number, number, number]> = {
  teal: [95, 227, 212],
  amber: [241, 181, 75],
  green: [127, 224, 163],
  violet: [165, 139, 255],
  steel: [159, 180, 201],
  rose: [255, 126, 157],
};

type Ctx = CanvasRenderingContext2D;
const rgba = (c: [number, number, number], a: number) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

// a small deterministic generator so every visual looks the same on every load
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

function grid(ctx: Ctx, w: number, h: number, c: [number, number, number], step = 32) {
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

function drawLine(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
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

function drawTrace(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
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
  const sx = ((t * 0.12) % 1) * w;
  ctx.strokeStyle = rgba(c, 0.8);
  ctx.setLineDash([3, 5]);
  ctx.beginPath();
  ctx.moveTo(sx, 0);
  ctx.lineTo(sx, h);
  ctx.stroke();
  ctx.setLineDash([]);
}

function drawGraph(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number], labels?: string[]) {
  grid(ctx, w, h, c, 36);
  const names = labels ?? ["KNOWLEDGE", "CONTEXT", "MEMORY", "TASK", "AGENT", "REVIEW", "RESULT"];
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
    const x = pts[a][0] + (pts[b][0] - pts[a][0]) * f;
    const y = pts[a][1] + (pts[b][1] - pts[a][1]) * f;
    ctx.fillStyle = rgba([255, 255, 255], 0.9);
    ctx.beginPath();
    ctx.arc(x, y, 2.4, 0, Math.PI * 2);
    ctx.fill();
  });
  const fs = Math.max(10, Math.round(w / 64));
  ctx.font = `${fs}px "Share Tech Mono", monospace`;
  ctx.textAlign = "center";
  pts.forEach(([x, y], i) => {
    const pulse = 0.5 + 0.5 * Math.sin(t * 2 + i);
    ctx.fillStyle = rgba(c, 0.12 + pulse * 0.1);
    ctx.strokeStyle = rgba(c, 0.8);
    ctx.beginPath();
    ctx.arc(x, y, 9 + pulse * 3, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "rgba(230,240,240,.8)";
    ctx.fillText(names[i] ?? "", x, y + 30);
  });
}

function drawBars(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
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

function drawHelix(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
  // streamlines bending round a generic aerofoil-like body
  const cx = w * 0.5;
  const cy = h * 0.52;
  ctx.fillStyle = rgba(c, 0.18);
  ctx.strokeStyle = rgba(c, 0.8);
  ctx.beginPath();
  ctx.ellipse(cx, cy, w * 0.16, h * 0.06, -0.08, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  for (let k = 0; k < 22; k++) {
    const y0 = (k / 21) * h;
    ctx.strokeStyle = rgba(k % 4 === 0 ? [255, 255, 255] : c, 0.35);
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let x = 0; x <= w; x += 4) {
      const dx = (x - cx) / (w * 0.22);
      const dy = y0 - cy;
      const push = Math.exp(-dx * dx) * (h * 0.09) * Math.sign(dy || 1) * Math.exp(-Math.abs(dy) / (h * 0.25));
      const y = y0 + push + Math.sin(x * 0.02 - t * 3 + k) * 1.2;
      x ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.stroke();
  }
}

function drawFilms(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
  const fw = w * 0.34;
  const fh = h * 0.5;
  const gap = w * 0.04;
  const off = (t * 40) % (fw + gap);
  const titles = ["HOW AN F1 CAR WORKS", "HOW AN F1 CAR USES ENERGY", "WHY OUR AI CARS CRASH", "ONE LAP, EXPLAINED", "TEACHING AN AI TO RACE"];
  const fs = Math.max(10, Math.round(w / 60));
  ctx.font = `${fs}px "Share Tech Mono", monospace`;
  for (let i = -1; i < 5; i++) {
    const x = i * (fw + gap) - off + gap;
    const y = (h - fh) / 2;
    ctx.strokeStyle = rgba(c, 0.6);
    ctx.fillStyle = rgba(c, 0.07);
    ctx.fillRect(x, y, fw, fh);
    ctx.strokeRect(x + 0.5, y + 0.5, fw, fh);
    for (let s = 0; s < 8; s++) {
      ctx.fillStyle = rgba(c, 0.35);
      ctx.fillRect(x + 10 + s * (fw / 8), y - 16, fw / 16, 7);
      ctx.fillRect(x + 10 + s * (fw / 8), y + fh + 9, fw / 16, 7);
    }
    const idx = ((i % titles.length) + titles.length) % titles.length;
    ctx.fillStyle = "rgba(235,240,240,.85)";
    ctx.fillText(`0${idx + 1}`, x + 14, y + 26);
    ctx.fillStyle = rgba(c, 0.9);
    wrap(ctx, titles[idx], x + 14, y + fh - 40, fw - 28, fs * 1.3);
  }
}

function wrap(ctx: Ctx, text: string, x: number, y: number, maxW: number, lh: number) {
  const words = text.split(" ");
  let line = "";
  let yy = y;
  for (const word of words) {
    const test = line ? line + " " + word : word;
    if (ctx.measureText(test).width > maxW && line) {
      ctx.fillText(line, x, yy);
      line = word;
      yy += lh;
    } else line = test;
  }
  ctx.fillText(line, x, yy);
}

function drawTimeline(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
  grid(ctx, w, h, c, 40);
  const n = 10;
  const y = h * 0.55;
  const x0 = w * 0.08;
  const x1 = w * 0.92;
  ctx.strokeStyle = rgba(c, 0.35);
  ctx.beginPath();
  ctx.moveTo(x0, y);
  ctx.lineTo(x1, y);
  ctx.stroke();
  // W0 and W1 accepted, W2 and W3 open, the rest not gated (see registry TIMELINE)
  const fs = Math.max(10, Math.round(w / 58));
  ctx.font = `${fs}px "Share Tech Mono", monospace`;
  ctx.textAlign = "center";
  for (let i = 0; i < n; i++) {
    const x = x0 + ((x1 - x0) * i) / (n - 1);
    const done = i < 2;
    const open = i === 2 || i === 3;
    const pulse = open ? 0.5 + 0.5 * Math.sin(t * 3 + i) : 0;
    ctx.fillStyle = done ? rgba([127, 224, 163], 0.95) : open ? rgba([241, 181, 75], 0.6 + pulse * 0.4) : "rgba(140,145,152,.5)";
    ctx.beginPath();
    ctx.arc(x, y, done ? 6 : open ? 5 + pulse * 2 : 3.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "rgba(230,235,240,.75)";
    ctx.fillText(`W${i}`, x, y + 30);
  }
}

function drawMachine(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
  // a generic open-wheel plan view in primitives, rotating slowly in pseudo-3D
  grid(ctx, w, h, c, 32);
  const cx = w * 0.5;
  const cy = h * 0.5;
  const s = Math.min(w, h) / 420;
  const yaw = Math.sin(t * 0.4) * 0.25;
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(-Math.PI / 2 + yaw);
  ctx.scale(s, s * (0.75 + 0.1 * Math.cos(t * 0.4)));
  ctx.strokeStyle = rgba(c, 0.85);
  ctx.fillStyle = rgba(c, 0.08);
  ctx.lineWidth = 1.4 / s;
  const body = [[-200, -14], [-120, -22], [-40, -46], [70, -52], [150, -30], [190, -26], [190, 26], [150, 30], [70, 52], [-40, 46], [-120, 22], [-200, 14]];
  ctx.beginPath();
  body.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
  const wheels = [[-130, -70], [-130, 70], [120, -74], [120, 74]];
  wheels.forEach(([x, y]) => {
    ctx.strokeRect(x - 30, y - 18, 60, 36);
  });
  ctx.strokeRect(-232, -88, 30, 176); // front wing
  ctx.strokeRect(186, -62, 34, 124); // rear wing
  ctx.beginPath();
  ctx.arc(-10, 0, 18, 0, Math.PI * 2); // halo/cockpit
  ctx.stroke();
  ctx.restore();
  // scanning section line
  const sx = ((t * 0.15) % 1) * w;
  ctx.strokeStyle = "rgba(255,255,255,.4)";
  ctx.setLineDash([2, 6]);
  ctx.beginPath();
  ctx.moveTo(sx, 0);
  ctx.lineTo(sx, h);
  ctx.stroke();
  ctx.setLineDash([]);
}

export function drawVisual(canvas: HTMLCanvasElement, kind: Visual, t: number, tint: string, labels?: string[]) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const w = canvas.width;
  const h = canvas.height;
  const c = TINTS[tint] ?? TINTS.teal;
  ctx.clearRect(0, 0, w, h);
  ctx.save();
  switch (kind) {
    case "line": drawLine(ctx, w, h, t, c); break;
    case "trace": drawTrace(ctx, w, h, t, c); break;
    case "graph": drawGraph(ctx, w, h, t, c, labels); break;
    case "bars": drawBars(ctx, w, h, t, c); break;
    case "helix": drawHelix(ctx, w, h, t, c); break;
    case "films": drawFilms(ctx, w, h, t, c); break;
    case "timeline": drawTimeline(ctx, w, h, t, c); break;
    case "machine": drawMachine(ctx, w, h, t, c); break;
  }
  ctx.restore();
}

export function fitCanvas(canvas: HTMLCanvasElement, maxDpr = 2) {
  const dpr = Math.min(window.devicePixelRatio || 1, maxDpr);
  const r = canvas.getBoundingClientRect();
  const w = Math.max(2, Math.round(r.width * dpr));
  const h = Math.max(2, Math.round(r.height * dpr));
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
}

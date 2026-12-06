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

function drawArchitecture(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
  grid(ctx, w, h, c, 44);
  const nodes = [
    { name: "WORLD", sub: "SIMULATION", x: .18, y: .25, tint: [110, 205, 190] as [number, number, number] },
    { name: "HALO SPARK", sub: "ENGINEERING UI", x: .5, y: .17, tint: [186, 165, 224] as [number, number, number] },
    { name: "RUST PLATFORM", sub: "RUNS · JOBS · PROVENANCE", x: .5, y: .52, tint: [216, 188, 114] as [number, number, number] },
    { name: "PYTHON", sub: "LAB RUNTIME", x: .82, y: .27, tint: [133, 182, 137] as [number, number, number] },
    { name: "HPC / SLURM", sub: "QUEUE VISIBILITY", x: .82, y: .72, tint: [131, 170, 194] as [number, number, number] },
    { name: "PIT WALL", sub: "READ-ONLY CHECK", x: .18, y: .76, tint: [198, 154, 130] as [number, number, number] },
  ];
  const links: [number, number, boolean][] = [[0, 2, false], [1, 2, false], [2, 3, false], [3, 2, false], [2, 4, true], [5, 2, true]];
  links.forEach(([a, b, optional], i) => {
    const from = nodes[a];
    const to = nodes[b];
    const x1 = from.x * w, y1 = from.y * h, x2 = to.x * w, y2 = to.y * h;
    ctx.save();
    ctx.setLineDash(optional ? [5, 6] : []);
    ctx.strokeStyle = rgba(optional ? [193, 173, 132] : c, optional ? .36 : .48);
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
    ctx.restore();
    const phase = (t * .18 + i * .19) % 1;
    ctx.fillStyle = rgba(optional ? [218, 188, 116] : [236, 243, 228], .85);
    ctx.beginPath();
    ctx.arc(x1 + (x2 - x1) * phase, y1 + (y2 - y1) * phase, 3, 0, Math.PI * 2);
    ctx.fill();
  });
  nodes.forEach((node) => {
    const x = node.x * w, y = node.y * h;
    const pulse = .5 + .5 * Math.sin(t * 1.2 + node.x * 8);
    ctx.fillStyle = rgba(node.tint, .08 + pulse * .05);
    ctx.strokeStyle = rgba(node.tint, .88);
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.roundRect(x - 72, y - 24, 144, 48, 12);
    ctx.fill();
    ctx.stroke();
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = "rgba(239,243,231,.94)";
    ctx.font = '12px "Share Tech Mono", monospace';
    ctx.fillText(node.name, x, y - 3);
    ctx.fillStyle = rgba(node.tint, .88);
    ctx.font = '8px "Share Tech Mono", monospace';
    ctx.fillText(node.sub, x, y + 11);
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

// —— box-and-arrow diagrams (documented structure, drawn as motion design) ——

type DNode = { id: string; x: number; y: number; label: string; sub?: string; hue?: [number, number, number] };

function roundRect(ctx: Ctx, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function diagram(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number], nodes: DNode[], edges: [string, string][]) {
  grid(ctx, w, h, c, Math.round(w / 24));
  const fs = Math.max(9, Math.round(w / 64));
  const bw = w * 0.2;
  const bh = fs * 3.4;
  const at = (id: string) => nodes.find((n) => n.id === id)!;
  edges.forEach(([a, b], i) => {
    const A = at(a);
    const B = at(b);
    const x1 = A.x * w, y1 = A.y * h, x2 = B.x * w, y2 = B.y * h;
    ctx.strokeStyle = rgba(c, 0.35);
    ctx.lineWidth = Math.max(1, w / 900);
    ctx.setLineDash([4, 5]);
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
    ctx.setLineDash([]);
    const f = (t * 0.4 + i * 0.23) % 1;
    ctx.fillStyle = "rgba(255,255,255,.95)";
    ctx.beginPath();
    ctx.arc(x1 + (x2 - x1) * f, y1 + (y2 - y1) * f, Math.max(2, w / 360), 0, Math.PI * 2);
    ctx.fill();
  });
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  nodes.forEach((n, i) => {
    const hue = n.hue ?? c;
    const x = n.x * w - bw / 2;
    const y = n.y * h - bh / 2;
    const pulse = 0.5 + 0.5 * Math.sin(t * 1.6 + i);
    ctx.fillStyle = "rgba(4,7,10,.92)";
    roundRect(ctx, x, y, bw, bh, fs * 0.5);
    ctx.fill();
    ctx.fillStyle = rgba(hue, 0.1 + pulse * 0.06);
    ctx.fill();
    ctx.strokeStyle = rgba(hue, 0.85);
    ctx.lineWidth = Math.max(1, w / 700);
    ctx.stroke();
    ctx.fillStyle = "rgba(240,244,246,.95)";
    ctx.font = `${fs}px "Share Tech Mono", monospace`;
    ctx.fillText(n.label, n.x * w, n.y * h - (n.sub ? fs * 0.6 : 0));
    if (n.sub) {
      ctx.fillStyle = rgba(hue, 0.95);
      ctx.font = `${Math.round(fs * 0.82)}px "Share Tech Mono", monospace`;
      ctx.fillText(n.sub, n.x * w, n.y * h + fs * 0.75);
    }
  });
}

const VIOLET: [number, number, number] = [165, 139, 255];
const AMBER: [number, number, number] = [241, 181, 75];
const GREEN: [number, number, number] = [127, 224, 163];
const ROSE: [number, number, number] = [255, 126, 157];
const TEAL: [number, number, number] = [95, 227, 212];

// From BUILD_PROMPT.md <roles_and_cost>, <owner_rules> and <state_and_resume>.
function drawAgents(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
  diagram(ctx, w, h, t, c, [
    { id: "owner", x: 0.5, y: 0.1, label: "OWNER", sub: "commits · accepts gates", hue: ROSE },
    { id: "lead", x: 0.5, y: 0.31, label: "LEAD · OPUS 5.5", sub: "plans · dispatches · gates", hue: VIOLET },
    { id: "t1i", x: 0.15, y: 0.53, label: "TIER 1 · OPUS", sub: "fresh implementer", hue: VIOLET },
    { id: "t1r", x: 0.15, y: 0.75, label: "TIER 1 · OPUS", sub: "fresh reviewer", hue: VIOLET },
    { id: "t2i", x: 0.5, y: 0.53, label: "TIER 2 · SONNET", sub: "implements, high effort", hue: TEAL },
    { id: "t2r", x: 0.5, y: 0.75, label: "PHASE REVIEW · OPUS", sub: "whole phase diff", hue: VIOLET },
    { id: "read", x: 0.85, y: 0.53, label: "READ-ONLY SUBAGENTS", sub: "parallel · cite file:line", hue: GREEN },
    { id: "state", x: 0.85, y: 0.75, label: "STATE ON DISK", sub: "build_state · handoff · gates", hue: AMBER },
    { id: "hpc", x: 0.85, y: 0.31, label: "HPC · SLURM", sub: "long runs only", hue: AMBER },
  ], [
    ["owner", "lead"], ["lead", "t1i"], ["t1i", "t1r"], ["lead", "t2i"], ["t2i", "t2r"], ["lead", "read"], ["lead", "state"], ["lead", "hpc"], ["t1r", "lead"],
  ]);
}

// From the owner's account, config/models.yaml and src/parc/agent.
function drawQwen(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
  diagram(ctx, w, h, t, c, [
    { id: "dev", x: 0.13, y: 0.2, label: "DEVELOPER", sub: "on the Mac", hue: ROSE },
    { id: "aider", x: 0.4, y: 0.2, label: "AIDER", sub: "terminal pair-programmer", hue: AMBER },
    { id: "repo", x: 0.4, y: 0.5, label: "REPOSITORY", sub: "edits, diffs", hue: TEAL },
    { id: "agent", x: 0.13, y: 0.8, label: "TRACK A AGENT", sub: "fixed playbooks, ≤3 calls", hue: VIOLET },
    { id: "litellm", x: 0.4, y: 0.8, label: "LITELLM", sub: "OpenAI-compatible", hue: VIOLET },
    { id: "ollama", x: 0.66, y: 0.5, label: "OLLAMA", sub: "localhost:11434", hue: GREEN },
    { id: "q7", x: 0.88, y: 0.3, label: "QWEN2.5 · 7B", sub: "Instruct · Q4_K_M", hue: AMBER },
    { id: "q3", x: 0.88, y: 0.7, label: "QWEN2.5 · 3B", sub: "agent default", hue: AMBER },
  ], [
    ["dev", "aider"], ["aider", "repo"], ["aider", "ollama"], ["agent", "litellm"], ["litellm", "ollama"], ["ollama", "q7"], ["ollama", "q3"],
  ]);
}

// The real dashboard's layout (ui/src: TopBar, TimingTower, TrackPanels, charts, AuditorPanel), as a wireframe.
function drawPitwall(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
  grid(ctx, w, h, c, Math.round(w / 24));
  const fs = Math.max(9, Math.round(w / 70));
  ctx.font = `${fs}px "Share Tech Mono", monospace`;
  ctx.textBaseline = "middle";
  const box = (x: number, y: number, bw: number, bh: number, label: string) => {
    ctx.strokeStyle = rgba(c, 0.6);
    ctx.lineWidth = Math.max(1, w / 800);
    ctx.fillStyle = "rgba(4,7,10,.75)";
    roundRect(ctx, x * w, y * h, bw * w, bh * h, fs * 0.4);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = rgba(c, 0.95);
    ctx.textAlign = "left";
    ctx.fillText(label, x * w + fs, y * h + fs * 1.2);
  };
  // top bar with the four modes
  box(0.04, 0.05, 0.92, 0.1, "");
  ["REPLAY", "WHAT-IF", "COMPARE LAPS", "FULL RACE"].forEach((m, i) => {
    const active = Math.floor(t / 3) % 4 === i;
    ctx.fillStyle = active ? rgba(c, 0.9) : "rgba(220,225,230,.55)";
    ctx.textAlign = "left";
    ctx.fillText(m, w * (0.07 + i * 0.13), h * 0.1);
  });
  ctx.fillStyle = "rgba(220,225,230,.55)";
  ctx.textAlign = "right";
  ctx.fillText("CUT · LAP N", w * 0.93, h * 0.1);
  // timing tower
  box(0.04, 0.19, 0.2, 0.76, "TIMING TOWER");
  for (let r = 0; r < 12; r++) {
    const y = 0.28 + r * 0.055;
    ctx.fillStyle = "rgba(220,225,230,.35)";
    ctx.fillRect(w * 0.06, h * y, w * 0.025, h * 0.03);
    ctx.fillStyle = rgba(c, 0.25 + 0.05 * ((r * 7) % 5));
    ctx.fillRect(w * 0.095, h * y, w * (0.09 - r * 0.004), h * 0.03);
  }
  // track map with trails
  box(0.27, 0.19, 0.4, 0.5, "TRACK MAP · POSITION TRAILS");
  ctx.save();
  ctx.translate(w * 0.47, h * 0.47);
  const pt = (u: number) => {
    const a = u * Math.PI * 2;
    const r = 1 + 0.25 * Math.sin(2 * a + 0.4) + 0.1 * Math.sin(3 * a);
    return [Math.cos(a) * r * w * 0.13, Math.sin(a) * r * h * 0.15];
  };
  ctx.strokeStyle = "rgba(220,225,230,.35)";
  ctx.lineWidth = Math.max(1.5, w / 400);
  ctx.beginPath();
  for (let i = 0; i <= 200; i++) {
    const [x, y] = pt(i / 200);
    i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
  }
  ctx.stroke();
  for (let k = 0; k < 8; k++) {
    const head = (t * 0.05 + k * 0.037) % 1;
    for (let j = 0; j < 14; j++) {
      const [x, y] = pt((head - j * 0.004 + 1) % 1);
      ctx.fillStyle = k === 0 ? `rgba(255,255,255,${(1 - j / 14) * 0.9})` : rgba(c, (1 - j / 14) * 0.7);
      ctx.beginPath();
      ctx.arc(x, y, Math.max(1.5, w / 380) * (1 - j / 20), 0, Math.PI * 2);
      ctx.fill();
    }
  }
  ctx.restore();
  // pace panels and auditor
  box(0.7, 0.19, 0.26, 0.5, "PACE VS TYRE AGE");
  [0, 1, 2].forEach((p) => {
    const x0 = w * 0.72, y0 = h * (0.3 + p * 0.13);
    ctx.strokeStyle = rgba(c, 0.45);
    ctx.beginPath();
    for (let i = 0; i <= 20; i++) {
      const x = x0 + (i / 20) * w * 0.22;
      const y = y0 + h * 0.06 - (i / 20) * h * (0.02 + p * 0.012) - Math.sin(i + p) * 2;
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.stroke();
  });
  box(0.27, 0.73, 0.69, 0.22, "DECISION AUDITOR · EX_ANTE / EX_POST");
  ["GOOD CALL", "MISTAKE", "UNLUCKY", "LUCKY", "TOO CLOSE TO CALL"].forEach((v, i) => {
    ctx.fillStyle = i === Math.floor(t / 2) % 5 ? rgba(c, 0.9) : "rgba(220,225,230,.45)";
    ctx.textAlign = "left";
    ctx.fillText(v, w * (0.29 + i * 0.13), h * 0.88);
  });
}

// Measured: the gate reports' own numbers (registry GATES, from .parc/gates).
export interface GateData {
  testsPassed: { gate: string; n: number }[];
  criteria: { gate: string; pass: number; caveat: number; partial: number; out: number }[];
}
let gateData: GateData | null = null;
export function setGateData(d: GateData) {
  gateData = d;
}

function drawGates(ctx: Ctx, w: number, h: number, t: number, c: [number, number, number]) {
  grid(ctx, w, h, c, Math.round(w / 24));
  if (!gateData) return;
  const fs = Math.max(9, Math.round(w / 62));
  const grow = Math.min(1, 0.35 + ((t * 0.5) % 6) / 1.2); // a short regrow every few seconds, then holds
  ctx.font = `${fs}px "Share Tech Mono", monospace`;
  ctx.textBaseline = "alphabetic";

  // left: tests passed at each gate
  const base = h * 0.84;
  const top = h * 0.34;
  const maxN = Math.max(...gateData.testsPassed.map((d) => d.n));
  ctx.fillStyle = "rgba(235,240,242,.9)";
  ctx.textAlign = "left";
  ctx.fillText("TESTS PASSED AT THE GATE", w * 0.06, h * 0.13);
  gateData.testsPassed.forEach((d, i) => {
    const bw = w * 0.1;
    const x = w * (0.1 + i * 0.16);
    const bh = ((base - top) * d.n) / maxN * grow;
    const g = ctx.createLinearGradient(0, base - bh, 0, base);
    g.addColorStop(0, rgba(c, 0.95));
    g.addColorStop(1, rgba(c, 0.15));
    ctx.fillStyle = g;
    ctx.fillRect(x, base - bh, bw, bh);
    ctx.fillStyle = "rgba(245,248,250,.95)";
    ctx.textAlign = "center";
    ctx.fillText(String(d.n), x + bw / 2, base - bh - fs * 0.6);
    ctx.fillStyle = "rgba(200,206,212,.8)";
    ctx.fillText(d.gate, x + bw / 2, base + fs * 1.5);
  });

  // right: criteria verdicts per gate, stacked
  const cols: [keyof GateData["criteria"][number], [number, number, number], string][] = [
    ["pass", GREEN, "PASS"],
    ["caveat", AMBER, "WITH CAVEAT"],
    ["partial", ROSE, "PARTIAL"],
    ["out", [140, 146, 152], "OUT OF SCOPE"],
  ];
  const maxC = Math.max(...gateData.criteria.map((d) => d.pass + d.caveat + d.partial + d.out));
  ctx.fillStyle = "rgba(235,240,242,.9)";
  ctx.textAlign = "left";
  ctx.fillText("GATE CRITERIA", w * 0.56, h * 0.13);
  gateData.criteria.forEach((d, i) => {
    const bw = w * 0.07;
    const x = w * (0.58 + i * 0.12);
    let y = base;
    cols.forEach(([k, hue]) => {
      const n = d[k] as number;
      if (!n) return;
      const bh = ((base - top) * n) / maxC * grow;
      ctx.fillStyle = rgba(hue, 0.85);
      ctx.fillRect(x, y - bh, bw, bh - 1);
      y -= bh;
    });
    const total = d.pass + d.caveat + d.partial + d.out;
    ctx.fillStyle = "rgba(245,248,250,.95)";
    ctx.textAlign = "center";
    ctx.fillText(`${d.pass}/${total}`, x + bw / 2, y - fs * 0.6);
    ctx.fillStyle = "rgba(200,206,212,.8)";
    ctx.fillText(d.gate, x + bw / 2, base + fs * 1.5);
  });
  // legend, under its title (the frame's provenance pill sits in the bottom corner)
  ctx.textAlign = "left";
  cols.forEach(([, hue, label], i) => {
    const x = w * (0.56 + (i % 2) * 0.2);
    const y = h * (0.19 + Math.floor(i / 2) * 0.055);
    ctx.fillStyle = rgba(hue, 0.85);
    ctx.fillRect(x, y - fs * 0.7, fs * 0.8, fs * 0.8);
    ctx.fillStyle = "rgba(200,206,212,.85)";
    ctx.fillText(label, x + fs * 1.3, y);
  });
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
    case "architecture": drawArchitecture(ctx, w, h, t, c); break;
    case "machine": drawMachine(ctx, w, h, t, c); break;
    case "agents": drawAgents(ctx, w, h, t, c); break;
    case "qwen": drawQwen(ctx, w, h, t, c); break;
    case "pitwall": drawPitwall(ctx, w, h, t, c); break;
    case "gates": drawGates(ctx, w, h, t, c); break;
    default: break;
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

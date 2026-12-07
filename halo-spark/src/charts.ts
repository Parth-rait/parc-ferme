// Small SVG chart kit for the workbench. It draws figures it is given and computes none:
// axis ticks and pixel positions only. Every chart ships a legend (2+ series), a hover
// readout, and a data table, so identity never rests on colour alone.

const NS = "http://www.w3.org/2000/svg";
// One design language with the page: the Lab's line in the one orange, everything else in ink and greys.
// Ink and grey are not hues, so identity never rests on colour: World lines are dashed, and lines are
// labelled at their ends. Orange against ink: ΔE 40.9 normal, 31.7 worst CVD (validate_palette.js).
export const SERIES = { qss: "#c4501a", world: "#161616", aqua: "#6b6b6b" } as const;
export const DASH = { world: "7 5", aqua: "2 4" } as const;
// One-tone sequential ramp (light → dark grey) for magnitudes such as speed.
const RAMP = ["#c4c5c2", "#a6a7a4", "#898a87", "#6c6d6a", "#50514e", "#353634", "#1b1b1a"];

type Pt = { x: number; y: number | null };
export type Series = { id: string; name: string; color: string; points: Pt[]; dashed?: boolean; dash?: string; markers?: boolean };
type LineOptions = {
  title: string;
  xLabel: string;
  yLabel: string;
  xFormat?: (v: number) => string;
  yFormat?: (v: number) => string;
  yMin?: number;
  height?: number;
  /** Label each line at its right end (for up to four series). */
  direct?: boolean;
};

function el<K extends keyof SVGElementTagNameMap>(name: K, attrs: Record<string, string | number> = {}, parent?: Element) {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  parent?.appendChild(node);
  return node;
}

function niceTicks(min: number, max: number, count: number) {
  const span = max - min || 1;
  const raw = span / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= count) ?? mag * 10;
  const ticks: number[] = [];
  // Start at or below the minimum and stop at the first tick at or above the maximum, so the data always fits.
  for (let v = Math.floor(min / step) * step; ; v += step) {
    ticks.push(Number(v.toFixed(10)));
    if (v >= max - step * 1e-6) break;
  }
  return ticks;
}

function legend(host: HTMLElement, series: Series[]) {
  if (series.length < 2) return;
  const list = document.createElement("ul");
  list.className = "chart-legend";
  for (const s of series) {
    const item = document.createElement("li");
    item.innerHTML = `<i style="--c:${s.color}" class="${s.dashed || s.dash ? "dashed" : ""}"></i>`;
    item.append(s.name);
    list.append(item);
  }
  host.append(list);
}

/** A table view of the plotted values (every `stride`-th row when the series is long). */
export function dataTable(host: HTMLElement, caption: string, headers: string[], rows: (string | number)[][], note?: string) {
  const details = document.createElement("details");
  details.className = "data-table";
  const summary = document.createElement("summary");
  summary.textContent = "Show data table";
  details.append(summary);
  const table = document.createElement("table");
  const cap = document.createElement("caption");
  cap.textContent = caption + (note ? ` · ${note}` : "");
  table.append(cap);
  const head = table.createTHead().insertRow();
  headers.forEach((h) => { const th = document.createElement("th"); th.scope = "col"; th.textContent = h; head.append(th); });
  const body = table.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    row.forEach((v) => { tr.insertCell().textContent = String(v); });
  }
  details.append(table);
  host.append(details);
}

/** Line chart with gaps kept, one y-axis, a crosshair and a tooltip. */
export function lineChart(host: HTMLElement, series: Series[], o: LineOptions) {
  host.replaceChildren();
  host.classList.add("chart");
  const width = Math.max(280, host.clientWidth || 640);
  const height = o.height ?? Math.round(Math.min(360, Math.max(220, width * 0.42)));
  const pad = { l: 52, r: o.direct ? Math.min(150, Math.round(width * 0.24)) : 18, t: 14, b: 42 };
  const pw = width - pad.l - pad.r;
  const ph = height - pad.t - pad.b;
  const xs = series.flatMap((s) => s.points.map((p) => p.x));
  const ys = series.flatMap((s) => s.points.flatMap((p) => (p.y === null ? [] : [p.y])));
  const xMin = Math.min(...xs), xMax = Math.max(...xs);
  const yTicks = niceTicks(o.yMin ?? Math.min(0, ...ys), Math.max(...ys), 5);
  const yMin = yTicks[0], yMax = yTicks[yTicks.length - 1];
  const X = (v: number) => pad.l + ((v - xMin) / (xMax - xMin || 1)) * pw;
  const Y = (v: number) => pad.t + ph - ((v - yMin) / (yMax - yMin || 1)) * ph;
  const fx = o.xFormat ?? ((v: number) => v.toLocaleString("en-GB"));
  const fy = o.yFormat ?? ((v: number) => v.toLocaleString("en-GB"));

  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img", "aria-label": o.title });
  const grid = el("g", { class: "grid" }, svg);
  for (const t of yTicks) {
    el("line", { x1: pad.l, x2: width - pad.r, y1: Y(t), y2: Y(t) }, grid);
    el("text", { x: pad.l - 8, y: Y(t) + 4, "text-anchor": "end", class: "tick" }, grid).textContent = fy(t);
  }
  for (const t of niceTicks(xMin, xMax, Math.max(3, Math.floor(pw / 110))).filter((t) => t >= xMin && t <= xMax)) {
    el("text", { x: X(t), y: height - pad.b + 18, "text-anchor": "middle", class: "tick" }, grid).textContent = fx(t);
  }
  el("text", { x: pad.l + pw / 2, y: height - 4, "text-anchor": "middle", class: "axis-label" }, svg).textContent = o.xLabel;
  el("text", { x: 12, y: pad.t + ph / 2, "text-anchor": "middle", class: "axis-label", transform: `rotate(-90 12 ${pad.t + ph / 2})` }, svg).textContent = o.yLabel;

  // Direct labels: nudge a label down when it would sit on the one above it.
  const used: number[] = [];
  const labelY = (y: number) => {
    let v = y;
    while (used.some((u) => Math.abs(u - v) < 13)) v += 13;
    used.push(v);
    return v;
  };
  for (const s of series) {
    let d = "";
    let pen = false;
    for (const p of s.points) {
      if (p.y === null) { pen = false; continue; }
      d += `${pen ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.y).toFixed(1)}`;
      pen = true;
    }
    el("path", { d, fill: "none", stroke: s.color, "stroke-width": 1.6, "stroke-linejoin": "round", "stroke-linecap": "round", "stroke-dasharray": s.dash ?? (s.dashed ? "7 5" : "none") }, svg);
    if (o.direct) {
      const last = [...s.points].reverse().find((p) => p.y !== null);
      if (last) el("text", { x: X(last.x) + 8, y: labelY(Y(last.y as number) + 4), class: "line-label" }, svg).textContent = s.name;
    }
    if (s.markers) {
      for (const p of s.points) {
        if (p.y === null) {
          el("circle", { cx: X(p.x), cy: Y(yMin), r: 4, class: "gap-marker" }, svg);
        } else {
          el("circle", { cx: X(p.x), cy: Y(p.y), r: 4.5, fill: s.color, stroke: "var(--panel)", "stroke-width": 2 }, svg);
        }
      }
    }
  }

  // Hover layer: a crosshair snapped to the nearest x, with every series' value at that x.
  const cross = el("line", { y1: pad.t, y2: pad.t + ph, class: "crosshair", visibility: "hidden" }, svg);
  const dots = series.map((s) => el("circle", { r: 5, fill: s.color, stroke: "var(--panel)", "stroke-width": 2, visibility: "hidden" }, svg));
  const tip = document.createElement("div");
  tip.className = "chart-tip";
  tip.hidden = true;
  const hit = el("rect", { x: pad.l, y: pad.t, width: pw, height: ph, fill: "transparent" }, svg);
  const base = series[0].points;
  const move = (clientX: number) => {
    const rect = svg.getBoundingClientRect();
    const px = ((clientX - rect.left) / rect.width) * width;
    const xv = xMin + ((px - pad.l) / pw) * (xMax - xMin);
    let i = 0;
    let best = Infinity;
    for (let j = 0; j < base.length; j++) { const dx = Math.abs(base[j].x - xv); if (dx < best) { best = dx; i = j; } }
    const x = base[i].x;
    cross.setAttribute("x1", String(X(x)));
    cross.setAttribute("x2", String(X(x)));
    cross.setAttribute("visibility", "visible");
    const lines = [`<b>${o.xLabel.split(" (")[0]} ${fx(x)}</b>`];
    series.forEach((s, k) => {
      const p = s.points[i];
      if (!p || p.y === null) { dots[k].setAttribute("visibility", "hidden"); lines.push(`<span><i style="--c:${s.color}"></i>${s.name}: no value</span>`); return; }
      dots[k].setAttribute("cx", String(X(p.x)));
      dots[k].setAttribute("cy", String(Y(p.y)));
      dots[k].setAttribute("visibility", "visible");
      lines.push(`<span><i style="--c:${s.color}"></i>${s.name}: ${fy(p.y)}</span>`);
    });
    tip.innerHTML = lines.join("");
    tip.hidden = false;
    const left = (X(x) / width) * rect.width;
    tip.style.left = `${Math.min(Math.max(left, 90), rect.width - 90)}px`;
  };
  const leave = () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); dots.forEach((d) => d.setAttribute("visibility", "hidden")); };
  hit.addEventListener("pointermove", (e) => move((e as PointerEvent).clientX));
  hit.addEventListener("pointerleave", leave);

  const wrap = document.createElement("div");
  wrap.className = "chart-plot";
  wrap.append(svg, tip);
  host.append(wrap);
  legend(host, series);
  return svg;
}

export type Bar = { label: string; value: number; color: string; note?: string; emphasis?: boolean };

/** Horizontal bars from a zero baseline, value labels in text ink. */
export function barChart(host: HTMLElement, bars: Bar[], o: { title: string; unit: string; format: (v: number) => string }) {
  host.replaceChildren();
  host.classList.add("chart");
  const width = Math.max(280, host.clientWidth || 520);
  const row = 34;
  const pad = { l: 92, r: Math.min(230, Math.round(width * 0.42)), t: 8, b: 30 };
  const height = pad.t + pad.b + bars.length * row;
  const max = Math.max(...bars.map((b) => b.value));
  const ticks = niceTicks(0, max, 4);
  const top = ticks[ticks.length - 1];
  const pw = width - pad.l - pad.r;
  const X = (v: number) => pad.l + (v / top) * pw;
  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img", "aria-label": o.title });
  const grid = el("g", { class: "grid" }, svg);
  for (const t of ticks) {
    el("line", { x1: X(t), x2: X(t), y1: pad.t, y2: height - pad.b }, grid);
    el("text", { x: X(t), y: height - 10, "text-anchor": "middle", class: "tick" }, grid).textContent = `${t} ${o.unit}`;
  }
  bars.forEach((b, i) => {
    const y = pad.t + i * row + 6;
    const h = row - 12;
    el("text", { x: pad.l - 10, y: y + h / 2 + 4, "text-anchor": "end", class: b.emphasis ? "bar-label strong" : "bar-label" }, svg).textContent = b.label;
    const w = Math.max(2, X(b.value) - pad.l);
    // 4 px rounded data end, square at the baseline.
    el("path", { d: `M${pad.l},${y}h${w - 4}a4,4 0 0 1 4,4v${h - 8}a4,4 0 0 1 -4,4h${-(w - 4)}z`, fill: b.color, opacity: b.emphasis === false ? 0.45 : 1 }, svg);
    el("text", { x: X(b.value) + 8, y: y + h / 2 + 4, class: "bar-value" }, svg).textContent = `${o.format(b.value)}${b.note ? ` · ${b.note}` : ""}`;
  });
  host.append(svg);
}

/** A small sparkline for the docked preview: no axes, two series, decorative alongside its text. */
export function sparkline(host: HTMLElement, series: Series[]) {
  host.replaceChildren();
  const width = 160, height = 44;
  const xs = series.flatMap((s) => s.points.map((p) => p.x));
  const ys = series.flatMap((s) => s.points.flatMap((p) => (p.y === null ? [] : [p.y])));
  const xMin = Math.min(...xs), xMax = Math.max(...xs), yMin = Math.min(...ys), yMax = Math.max(...ys);
  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, "aria-hidden": "true" });
  for (const s of series) {
    let d = "";
    s.points.forEach((p, i) => {
      if (p.y === null) return;
      d += `${i ? "L" : "M"}${(((p.x - xMin) / (xMax - xMin)) * width).toFixed(1)},${(height - 3 - ((p.y - yMin) / (yMax - yMin)) * (height - 6)).toFixed(1)}`;
    });
    el("path", { d, fill: "none", stroke: s.color, "stroke-width": 1.5 }, svg);
  }
  host.append(svg);
}

type Band = { id: string; name: string; distanceM: number[]; values: number[] };

/**
 * Speed along the lap as coloured bands, one per model, on one shared scale: light is slow, dark is fast.
 * Each band is the model's own copied samples; nothing is combined. Hovering reads both at a distance.
 */
export function speedRibbon(host: HTMLElement, bands: Band[], o: { title: string; unit: string; format: (v: number) => string }) {
  host.replaceChildren();
  host.classList.add("chart");
  const width = Math.max(280, host.clientWidth || 640);
  const narrow = width < 480;
  const row = narrow ? 30 : 36;
  const pad = { l: narrow ? 74 : 104, r: 12, t: 6, b: 40 };
  const height = pad.t + bands.length * (row + 8) + pad.b;
  const pw = width - pad.l - pad.r;
  const xs = bands[0].distanceM;
  const xMin = xs[0], xMax = xs[xs.length - 1];
  const all = bands.flatMap((b) => b.values);
  const vMin = Math.min(...all), vMax = Math.max(...all);
  const X = (v: number) => pad.l + ((v - xMin) / (xMax - xMin || 1)) * pw;
  const shade = (v: number) => RAMP[Math.min(RAMP.length - 1, Math.floor(((v - vMin) / (vMax - vMin || 1)) * RAMP.length))];
  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img", "aria-label": o.title });
  bands.forEach((band, r) => {
    const y = pad.t + r * (row + 8);
    el("text", { x: pad.l - 10, y: y + row / 2 + 4, "text-anchor": "end", class: "bar-label strong" }, svg).textContent = band.name;
    // Merge neighbouring samples of the same shade into one rect, so the band stays light to draw.
    let start = 0;
    for (let i = 1; i <= band.values.length; i++) {
      if (i < band.values.length && shade(band.values[i]) === shade(band.values[start])) continue;
      const x0 = X(band.distanceM[start]);
      const x1 = i < band.values.length ? X(band.distanceM[i]) : X(xMax);
      el("rect", { x: x0, y, width: Math.max(0.6, x1 - x0 + 0.4), height: row, fill: shade(band.values[start]) }, svg);
      start = i;
    }
  });
  const grid = el("g", { class: "grid" }, svg);
  for (const t of niceTicks(xMin, xMax, Math.max(3, Math.floor(pw / 120))).filter((t) => t >= xMin && t <= xMax)) {
    el("text", { x: X(t), y: height - pad.b + 18, "text-anchor": "middle", class: "tick" }, grid).textContent = Math.round(t).toLocaleString("en-GB");
  }
  el("text", { x: pad.l + pw / 2, y: height - 4, "text-anchor": "middle", class: "axis-label" }, svg).textContent = "Distance along the lap (m)";

  const cross = el("line", { y1: pad.t - 2, y2: pad.t + bands.length * (row + 8) - 6, class: "crosshair", visibility: "hidden" }, svg);
  const tip = document.createElement("div");
  tip.className = "chart-tip";
  tip.hidden = true;
  const hit = el("rect", { x: pad.l, y: pad.t, width: pw, height: bands.length * (row + 8), fill: "transparent" }, svg);
  hit.addEventListener("pointermove", (e) => {
    const rect = svg.getBoundingClientRect();
    const xv = xMin + ((((e as PointerEvent).clientX - rect.left) / rect.width) * width - pad.l) / pw * (xMax - xMin);
    let i = 0;
    for (let j = 0; j < xs.length; j++) if (Math.abs(xs[j] - xv) < Math.abs(xs[i] - xv)) i = j;
    cross.setAttribute("x1", String(X(xs[i])));
    cross.setAttribute("x2", String(X(xs[i])));
    cross.setAttribute("visibility", "visible");
    tip.innerHTML = `<b>${Math.round(xs[i]).toLocaleString("en-GB")} m</b>` + bands.map((b) => `<span><i style="--c:${shade(b.values[i])}"></i>${b.name}: ${o.format(b.values[i])}</span>`).join("");
    tip.hidden = false;
    tip.style.left = `${Math.min(Math.max((X(xs[i]) / width) * rect.width, 90), rect.width - 90)}px`;
  });
  hit.addEventListener("pointerleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });
  const wrap = document.createElement("div");
  wrap.className = "chart-plot";
  wrap.append(svg, tip);
  host.append(wrap);
  // The scale: what light and dark mean, with the shared range read from the two bands.
  const scale = document.createElement("div");
  scale.className = "ramp-legend";
  scale.innerHTML = `<span>${o.format(vMin)}</span><i style="background:linear-gradient(90deg,${RAMP.join(",")})"></i><span>${o.format(vMax)}</span><em>speed, shared scale</em>`;
  host.append(scale);
}

type Outline = { name: string; points: [number, number][]; turns: { number: number; name: string; sample: number; x: number; z: number }[] };

/** A circuit drawn from its own centreline, seen from above, with its corners numbered. */
export function trackMap(host: HTMLElement, t: Outline, o: { title: string }) {
  host.replaceChildren();
  host.classList.add("chart", "track-map");
  const width = Math.max(260, host.clientWidth || 520);
  const xs = t.points.map((p) => p[0]), zs = t.points.map((p) => p[1]);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minZ = Math.min(...zs), maxZ = Math.max(...zs);
  const pad = 30;
  const k = (width - pad * 2) / (maxX - minX);
  const height = Math.round((maxZ - minZ) * k + pad * 2);
  const P = (x: number, z: number) => [pad + (x - minX) * k, pad + (z - minZ) * k] as const;
  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img", "aria-label": o.title });
  const d = t.points.map(([x, z], i) => `${i ? "L" : "M"}${P(x, z).map((v) => v.toFixed(1)).join(",")}`).join("") + "Z";
  el("path", { d, class: "track-casing" }, svg);
  el("path", { d, class: "track-line" }, svg);
  // Start/finish: a short bar across the line at the first sample.
  const [sx, sz] = P(...t.points[0]);
  const [nx, nz] = P(...t.points[3]);
  const ang = Math.atan2(nz - sz, nx - sx);
  el("line", { x1: sx - Math.sin(ang) * 9, y1: sz + Math.cos(ang) * 9, x2: sx + Math.sin(ang) * 9, y2: sz - Math.cos(ang) * 9, class: "track-start" }, svg);
  const cx = (minX + maxX) / 2, cz = (minZ + maxZ) / 2;
  for (const turn of t.turns) {
    const [px, pz] = P(turn.x, turn.z);
    const [qx, qz] = P(...t.points[Math.min(t.points.length - 1, turn.sample + 2)]);
    // Put the number on the outside of the bend: the side of the line facing away from the centre.
    let ox = -(qz - pz), oz = qx - px;
    const len = Math.hypot(ox, oz) || 1;
    ox /= len; oz /= len;
    const [ccx, ccz] = P(cx, cz);
    if ((px - ccx) * ox + (pz - ccz) * oz < 0) { ox = -ox; oz = -oz; }
    const g = el("g", { class: "turn" }, svg);
    el("title", {}, g).textContent = `Turn ${turn.number}: ${turn.name}`;
    el("circle", { cx: px + ox * 15, cy: pz + oz * 15, r: 9 }, g);
    el("text", { x: px + ox * 15, y: pz + oz * 15 + 3.5, "text-anchor": "middle" }, g).textContent = String(turn.number);
  }
  host.append(svg);
}

/**
 * The landing page's one chart: two speed traces along the lap, drawn in as the reader scrolls.
 * Returns a function that sets how much of the lap is shown (0 → 1); it changes a clip, never the data.
 */
export function speedTrace(host: HTMLElement, series: Series[], o: { title: string; yLabel: string; xLabel: string; format: (v: number) => string }) {
  host.replaceChildren();
  host.classList.add("chart", "trace");
  const width = Math.max(280, host.clientWidth || 960);
  const narrow = width < 600;
  const height = Math.round(Math.min(420, Math.max(220, width * 0.3)));
  const pad = { l: narrow ? 34 : 44, r: narrow ? 64 : 110, t: 22, b: 34 };
  const pw = width - pad.l - pad.r, ph = height - pad.t - pad.b;
  const xs = series[0].points.map((p) => p.x);
  const ys = series.flatMap((s) => s.points.flatMap((p) => (p.y === null ? [] : [p.y])));
  const xMin = xs[0], xMax = xs[xs.length - 1];
  const yTicks = niceTicks(0, Math.max(...ys), 4);
  const yMax = yTicks[yTicks.length - 1];
  const X = (v: number) => pad.l + ((v - xMin) / (xMax - xMin || 1)) * pw;
  const Y = (v: number) => pad.t + ph - (v / (yMax || 1)) * ph;
  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, width, height, role: "img", "aria-label": o.title });
  const grid = el("g", { class: "grid" }, svg);
  for (const t of yTicks) {
    el("line", { x1: pad.l, x2: pad.l + pw, y1: Y(t), y2: Y(t) }, grid);
    el("text", { x: pad.l - 8, y: Y(t) + 4, "text-anchor": "end", class: "tick" }, grid).textContent = String(t);
  }
  for (const t of niceTicks(xMin, xMax, narrow ? 3 : 6).filter((t) => t >= xMin && t <= xMax)) {
    el("text", { x: X(t), y: height - 10, "text-anchor": "middle", class: "tick" }, grid).textContent = `${Math.round(t).toLocaleString("en-GB")}`;
  }
  el("text", { x: pad.l + pw + 10, y: height - 10, class: "tick unit" }, svg).textContent = o.xLabel;
  el("text", { x: pad.l - 8, y: pad.t - 2 + 0, "text-anchor": "end", class: "tick unit", dy: -4 }, svg).textContent = o.yLabel;
  const id = `clip-${Math.random().toString(36).slice(2, 8)}`;
  const clip = el("clipPath", { id }, el("defs", {}, svg));
  const rect = el("rect", { x: pad.l - 2, y: 0, width: pw + 4, height }, clip);
  const lines = el("g", { "clip-path": `url(#${id})` }, svg);
  const used: number[] = [];
  const labelY = (y: number) => {
    let v = y;
    while (used.some((u) => Math.abs(u - v) < 13)) v += 13;
    used.push(v);
    return v;
  };
  for (const s of series) {
    let d = "", pen = false;
    for (const p of s.points) {
      if (p.y === null) { pen = false; continue; }
      d += `${pen ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.y).toFixed(1)}`;
      pen = true;
    }
    el("path", { d, fill: "none", stroke: s.color, "stroke-width": 1.5, "stroke-linejoin": "round", "stroke-dasharray": s.dash ?? "none" }, lines);
    const last = [...s.points].reverse().find((p) => p.y !== null);
    if (last) el("text", { x: X(last.x) + 10, y: labelY(Y(last.y as number) + 4), class: "line-label" }, svg).textContent = s.name;
  }
  // Hover: one readout of both traces at a distance.
  const cross = el("line", { y1: pad.t, y2: pad.t + ph, class: "crosshair", visibility: "hidden" }, svg);
  const tip = document.createElement("div");
  tip.className = "chart-tip";
  tip.hidden = true;
  const hit = el("rect", { x: pad.l, y: pad.t, width: pw, height: ph, fill: "transparent" }, svg);
  hit.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect();
    const xv = xMin + ((((e as PointerEvent).clientX - r.left) / r.width) * width - pad.l) / pw * (xMax - xMin);
    let i = 0;
    for (let j = 0; j < xs.length; j++) if (Math.abs(xs[j] - xv) < Math.abs(xs[i] - xv)) i = j;
    cross.setAttribute("x1", String(X(xs[i]))); cross.setAttribute("x2", String(X(xs[i]))); cross.setAttribute("visibility", "visible");
    tip.innerHTML = `<b>${Math.round(xs[i]).toLocaleString("en-GB")} m</b>` + series.map((s) => `<span><i style="--c:${s.color}" class="${s.dash ? "dashed" : ""}"></i>${s.name}: ${s.points[i]?.y == null ? "no value" : o.format(s.points[i].y as number)}</span>`).join("");
    tip.hidden = false;
    tip.style.left = `${Math.min(Math.max((X(xs[i]) / width) * r.width, 90), r.width - 90)}px`;
  });
  hit.addEventListener("pointerleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });
  const wrap = document.createElement("div");
  wrap.className = "chart-plot";
  wrap.append(svg, tip);
  host.append(wrap);
  legend(host, series);
  return (p: number) => rect.setAttribute("width", String(Math.max(0, Math.min(1, p)) * (pw + 4)));
}

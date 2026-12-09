// Live page. Globals come from the inlined kit (iso, pathOf, solidSvg, lineSvg, dotsSvg, fadedSvg, lineOnTop,
// translateAlong), the inlined lathe module (G), and LIB (the model, wings, wheels and loft code the build also uses).
const DATA = __DATA__;
const { P, V, HEAVE, HEAVE_MM, DIALS, BELTS, SOC, CORNERS, SCALE } = DATA;
const { stateAt, lap, CAR, LEGS, WINGS, wingRings, wingSpans, WHEELS, wheelDyn, spokesSvg, loftPaths, cornerPose, rodMarkup, rockerMarkup, dragPose } = LIB;

const stage = document.querySelector(".f1-stage");
const svg = stage.querySelector("svg");
const holder = svg.querySelector(".f1-items");
const readout = document.querySelector("[data-readout]");
const still = matchMedia("(prefers-reduced-motion: reduce)");
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const smoothstep = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

const L = lap();
const PLAY_SECONDS = 36;

// ---- items, depth keys and the sprung set ------------------------------------------------------------
const nodes = [...holder.querySelectorAll(".it")];
const K = nodes.map((n) => Number(n.dataset.k));
const LIFT = nodes.map((n) => Number(n.dataset.l || 0));
const sprung = nodes.map((n, i) => (n.dataset.l ? i : -1)).filter((i) => i >= 0);
let order = nodes.map((_, i) => i);
function resort(share) {
  const next = order.slice().sort((a, b) => K[a] + LIFT[a] * share - (K[b] + LIFT[b] * share));
  let same = true;
  for (let i = 0; i < next.length; i++) if (next[i] !== order[i]) { same = false; break; }
  if (same) return;
  order = next;
  const frag = document.createDocumentFragment();
  for (const i of order) frag.appendChild(nodes[i]);
  holder.appendChild(frag);
}

// ---- refs -----------------------------------------------------------------------------------------------------
const q = (sel) => [...svg.querySelectorAll(sel)];
const wheelEls = Object.fromEntries(WHEELS.map((w) => [w.key, svg.querySelector(`[data-wheel="${w.key}"]`)]));
const heatEls = Object.fromEntries(WHEELS.map((w) => [w.key, svg.querySelector(`[data-heat="${w.key}"]`)]));
const needleEls = Object.fromEntries(Object.keys(DIALS).map((name) => [name, svg.querySelector(`[data-dial="${name}"]`)]));
const wingEls = {};
q("[data-wing]").forEach((el) => { (wingEls[el.dataset.wing] ||= []).push(el); });
const segEls = {};
q("[data-seg]").forEach((el) => { segEls[el.dataset.seg] = el; });
const socEl = svg.querySelector('[data-part="soc"]');
const beltEls = Object.fromEntries(Object.keys(BELTS).map((key) => [key, svg.querySelector(`[data-belt="${key}"]`)]));
const env = { G, P, lineSvg, dotsSvg, fadedSvg, solidSvg };
const spokeEls = Object.fromEntries(WHEELS.map((w) => [w.key, svg.querySelector(`[data-spokes="${w.key}"]`)]));
const loftEnv = { at: (p) => iso(p, P), pathOf, toneOf: (n) => G.toneOf(n, P), V };

// ---- state -----------------------------------------------------------------------------------------------------
let u = 0.0;
let playing = !still.matches;
let clock = 0;
const sm = { zmix: 1, heave: 0, hv: 0, spin: 0, belt: 0, loads: { fl: 0, fr: 0, rl: 0, rr: 0 }, drag: 0, tf: 120, tr: 120, soc: 0.3 };
const calm = () => still.matches;
const SPIN = 0.04;
const f1 = (x, n = 0) => x.toFixed(n);

// ---- belts: transverse marks that slide back as the car "drives" -------------------------------------------------
const PITCH = 24;
function drawBelt(key, offset) {
  const b = BELTS[key];
  const out = [];
  const len = b.x1 - b.x0;
  const first = Math.floor((offset - 0) / PITCH);
  for (let i = -2; i < len / PITCH + 3; i++) {
    const x = b.x0 + ((((i * PITCH - offset) % (len + PITCH)) + (len + PITCH)) % (len + PITCH));
    if (x > b.x1) continue;
    const edge = Math.min(x - b.x0, b.x1 - x);
    const a = smoothstep(0, 5, edge);
    if (a < 0.03) continue;
    out.push(`<g opacity="${a.toFixed(2)}">${lineSvg(lineOnTop([x, b.y0], [x, b.y1], b.z, P), { tone: "faint" })}</g>`);
  }
  void first;
  return out.join("");
}

// ---- drawing ------------------------------------------------------------------------------------------------------
const flapAngle = (el, zmix) => el.x + (el.z - el.x) * zmix;
function draw(s) {
  // heave: the sprung body sinks by the mean wheel travel
  const share = clamp(sm.heave, 0, 1);
  const t = share > 1e-3 ? translateAlong(P, [0, 0, -HEAVE * share]) : "";
  for (const i of sprung) { if (t) nodes[i].setAttribute("transform", t); else nodes[i].removeAttribute("transform"); }
  resort(share);
  // suspension: the body sinks, the rockers turn, the dampers shorten
  const dropUnits = HEAVE * share;
  const at3 = (p) => iso(p, P);
  for (const c of CORNERS) {
    const pose = cornerPose(c, dropUnits);
    for (const seg of pose.segs) segEls[`${c.key}.${seg.id}`].innerHTML = rodMarkup(seg, at3, SCALE);
    segEls[`${c.key}.rocker`].innerHTML = rockerMarkup(pose.rocker, at3);
  }
  segEls["drag.strut"].innerHTML = rodMarkup(dragPose(dropUnits), at3, SCALE);
  // wings
  for (const el of WINGS) {
    if (el.fixed !== undefined) continue;
    const targets = wingEls[el.id];
    if (!targets) continue;
    const angle = flapAngle(el, sm.zmix);
    const spans = wingSpans(el);
    targets.forEach((g) => { const span = spans[Number(g.dataset.span)]; g.innerHTML = solidSvg(loftPaths(wingRings(el, angle, span), loftEnv), { tone: "hi" }); });
  }
  // wheels, belts
  for (const w of WHEELS) {
    const phase = sm.spin * (w.side > 0 ? 1 : -1) / w.R * 36;
    wheelEls[w.key].innerHTML = wheelDyn(env, w, phase);
    spokeEls[w.key].innerHTML = spokesSvg(env, w, phase);
    const T = w.axle === "f" ? sm.tf : sm.tr;
    heatEls[w.key].style.opacity = clamp((T - 260) / 620, 0, 0.92).toFixed(2);
  }
  for (const key of Object.keys(BELTS)) beltEls[key].innerHTML = drawBelt(key, sm.belt);
  // dials
  const full = 12000;
  for (const w of WHEELS) {
    const name = `dial.${w.key}`;
    const d = DIALS[name];
    const a = d.from + d.span * clamp(sm.loads[w.key] / full, 0, 1);
    const tail = [d.c[0] - Math.sin(a) * 3, d.c[1] + Math.cos(a) * 3];
    const tip = [d.c[0] + Math.sin(a) * (d.R - 3.4), d.c[1] - Math.cos(a) * (d.R - 3.4)];
    needleEls[name].setAttribute("d", lineOnTop(tail, tip, d.top + 0.2, P));
  }
  {
    const d = DIALS["dial.drag"];
    const a = d.from + d.span * clamp(sm.drag / 6000, 0, 1);
    const tail = [d.c[0] - Math.sin(a) * 3, d.c[1] + Math.cos(a) * 3];
    const tip = [d.c[0] + Math.sin(a) * (d.R - 3.4), d.c[1] - Math.cos(a) * (d.R - 3.4)];
    needleEls["dial.drag"].setAttribute("d", lineOnTop(tail, tip, d.top + 0.2, P));
  }
  // battery lights
  if (socEl) {
    const n = SOC.count;
    const lit = Math.round(clamp(sm.soc, 0, 1) * n);
    const pts = (from, to) => { const a = []; for (let i = from; i < to; i++) a.push(iso([SOC.x0 + ((SOC.x1 - SOC.x0) * (i + 0.5)) / n, SOC.y, SOC.z + 2.2], P)); return a; };
    socEl.innerHTML = dotsSvg(pts(0, lit), { size: 0.85, tone: "hi" }) + dotsSvg(pts(lit, n), { size: 0.5, tone: "lo" });
  }
}

// ---- readout panel and timeline ----------------------------------------------------------------------------------------
const cells = {};
document.querySelectorAll("[data-v]").forEach((el) => { cells[el.dataset.v] = el; });
const put = (k, text) => { const el = cells[k]; if (el && el.textContent !== text) el.textContent = text; };
let lastWords = "";
let lastAria = "";
function panel(s) {
  put("kmh", f1(s.kmh));
  put("gear", `${s.gear} · ${f1(s.rpm / 1000, 1)}k`);
  put("mode", s.mode === "Z" ? "Z · closed" : "X · flat");
  put("down", f1(s.loads.down / 1000, 1));
  put("drag", f1(s.loads.drag / 1000, 1));
  put("lat", f1(Math.abs(s.ay), 1));
  put("long", `${s.ax >= 0 ? "+" : "−"}${f1(Math.abs(s.ax), 1)}`);
  put("ice", f1(s.pIce / 1000));
  put("k", `${s.pK >= 0 ? "+" : "−"}${f1(Math.abs(s.pK) / 1000)}`);
  put("soc", `${f1(s.soc * 100)}%`);
  put("tf", f1(sm.tf));
  put("tr", f1(sm.tr));
  put("travel", f1((s.travel.fl + s.travel.fr + s.travel.rl + s.travel.rr) / 4, 1));
  const leg = LEGS[s.leg];
  const words = `${leg.name} · ${f1(s.kmh)} km/h · ${s.mode === "Z" ? "wings closed" : "wings flat"}`;
  if (words !== lastWords) { readout.textContent = words; lastWords = words; }
  const bar = document.querySelector("[data-bar]");
  if (bar && words !== lastAria) { bar.setAttribute("aria-valuetext", words); bar.setAttribute("aria-valuenow", String(Math.round(u * 100))); lastAria = words; }
  if (bar) bar.style.setProperty("--u", `${(u * 100).toFixed(2)}%`);
}

// the speed trace under the card
(function trace() {
  const el = document.querySelector("[data-trace]");
  if (!el) return;
  const W = 1000, H = 64, n = L.v.length;
  const x = (i) => (L.t[i] / L.lapTime) * W;
  const vmax = Math.max(...L.v) * 3.6;
  const y = (v) => H - 6 - (v * 3.6 / vmax) * (H - 14);
  let z = "", brake = "", line = "";
  for (let i = 0; i < n; i++) {
    const x0 = x(i), x1 = i + 1 < n ? x(i + 1) : W;
    if (L.mode[i] === "Z") z += `M${x0.toFixed(1)} 0H${x1.toFixed(1)}V${H}H${x0.toFixed(1)}Z`;
    if (L.phase[i] === "brake") brake += `M${x0.toFixed(1)} ${H - 4}H${x1.toFixed(1)}`;
    line += `${i ? "L" : "M"}${x0.toFixed(1)} ${y(L.v[i]).toFixed(1)}`;
  }
  el.querySelector("[data-z]").setAttribute("d", z);
  el.querySelector("[data-brake]").setAttribute("d", brake);
  el.querySelector("[data-speed]").setAttribute("d", line);
})();

// ---- the loop ---------------------------------------------------------------------------------------------------------------
let frame = 0, last = 0, visible = false, idle = 0;
function step(dt, s) {
  const c = calm();
  const ease = (cur, target, tau) => (c ? target : cur + (target - cur) * (1 - Math.exp(-dt / tau)));
  sm.zmix = ease(sm.zmix, s.mode === "Z" ? 1 : 0, 0.14);
  const meanTravel = (s.travel.fl + s.travel.fr + s.travel.rl + s.travel.rr) / 4;
  const want = clamp(meanTravel / HEAVE_MM, 0, 1);
  for (let i = 0; i < 4; i++) { sm.hv += ((want - sm.heave) * 380 - sm.hv * 24) * dt / 4; sm.heave += sm.hv * dt / 4; }
  if (c) { sm.heave = want; sm.hv = 0; }
  for (const key of ["fl", "fr", "rl", "rr"]) sm.loads[key] = ease(sm.loads[key], s.loads[key], 0.07);
  sm.drag = ease(sm.drag, s.loads.drag, 0.07);
  sm.tf = ease(sm.tf, s.tf, 0.2);
  sm.tr = ease(sm.tr, s.tr, 0.2);
  sm.soc = ease(sm.soc, s.soc, 0.1);
  if (!c) {
    sm.spin += (s.v / 0.36) * dt * SPIN;
    sm.belt += s.v * 100 * dt * SPIN;
  }
}
function tick(now) {
  const dt = last ? Math.min((now - last) / 1000, 1 / 30) : 1 / 60;
  last = now;
  if (playing) u = (u + dt / PLAY_SECONDS) % 1;
  const s = stateAt(u);
  step(dt, s);
  draw(s);
  panel(s);
  const settled = !playing && calm();
  frame = visible && !settled ? requestAnimationFrame(tick) : 0;
}
const run = () => { if (!frame && visible) { last = 0; frame = requestAnimationFrame(tick); } };
new IntersectionObserver((entries) => { visible = entries[entries.length - 1].isIntersecting; if (visible) run(); }, { rootMargin: "120px 0px" }).observe(stage);

// ---- controls -------------------------------------------------------------------------------------------------------------------
const playBtn = document.querySelector("[data-play]");
const setPlaying = (on) => { playing = on; if (playBtn) { playBtn.textContent = on ? "Pause" : "Play"; playBtn.setAttribute("aria-pressed", String(!on)); } run(); };
const hold = () => { setPlaying(false); clearTimeout(idle); idle = setTimeout(() => { if (!calm()) setPlaying(true); }, 4200); };
if (playBtn) playBtn.addEventListener("click", () => { clearTimeout(idle); setPlaying(!playing); });
const bar = document.querySelector("[data-bar]");
if (bar) {
  const seek = (e) => { const r = bar.getBoundingClientRect(); u = clamp((e.clientX - r.left) / r.width, 0, 0.9999); hold(); if (!frame) { visible = true; run(); } };
  bar.addEventListener("pointerdown", (e) => { bar.setPointerCapture(e.pointerId); seek(e); bar.dataset.drag = "1"; });
  bar.addEventListener("pointermove", (e) => { if (bar.dataset.drag) seek(e); });
  const up = () => { delete bar.dataset.drag; };
  bar.addEventListener("pointerup", up);
  bar.addEventListener("pointercancel", up);
  bar.addEventListener("keydown", (e) => {
    const k = e.key;
    if (k === "ArrowRight" || k === "ArrowLeft") { u = clamp(u + (k === "ArrowRight" ? 1 : -1) * (e.shiftKey ? 0.05 : 0.01), 0, 0.9999); hold(); e.preventDefault(); }
    if (k === "Home") { u = 0; hold(); e.preventDefault(); }
    if (k === "End") { u = 0.9999; hold(); e.preventDefault(); }
    if (k === " ") { setPlaying(!playing); e.preventDefault(); }
  });
}
document.querySelectorAll("[data-focus-btn]").forEach((b) => b.addEventListener("click", () => {
  const which = b.dataset.focusBtn;
  const on = stage.dataset.focus === which ? "" : which;
  if (on) stage.dataset.focus = on; else delete stage.dataset.focus;
  document.querySelectorAll("[data-focus-btn]").forEach((o) => o.setAttribute("aria-pressed", String(o.dataset.focusBtn === on)));
}));

if (still.matches) { u = 0.12; playing = false; }
visible = true;
const s0 = stateAt(u);
for (let i = 0; i < 40; i++) step(1 / 30, s0);
draw(s0);
panel(s0);
if (playBtn) playBtn.textContent = playing ? "Pause" : "Play";
visible = false;

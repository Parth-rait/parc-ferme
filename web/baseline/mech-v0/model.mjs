// The lap model. Pure functions, no DOM. Everything the figure shows (belt speed, wheel loads,
// wing mode, engine rpm, battery charge, brake heat) comes from here.
//
// Numbers are approximate 2026-regulation values, rounded: 800 kg with driver and fuel, a 1.6 L
// V6 turbo of about 400 kW, an MGU-K of 350 kW, a battery window of about 4 MJ, active aero with a
// low-drag "X" mode and a high-downforce "Z" mode. The circuit is our own, not a real one.

export const GRAV = 9.81;
export const RHO = 1.2;

export const CAR = {
  mass: 800,
  wheelbase: 3.4,
  track: 1.6,
  cgHeight: 0.27,
  frontStatic: 0.455, // share of static weight on the front axle
  aero: {
    Z: { ClA: 3.1, CdA: 1.15 }, // corner mode: wings closed, most downforce
    X: { ClA: 1.9, CdA: 0.78 }, // straight mode: wings flat, low drag
    frontShare: 0.4, // share of downforce on the front axle
  },
  ice: 400e3, // W at the crank
  kDeploy: 350e3, // W electrical, MGU-K driving
  kRegen: 350e3, // W electrical, MGU-K harvesting
  deployFull: 290 / 3.6, // m/s: full deployment up to here
  deployZero: 345 / 3.6, // m/s: none from here
  store: 4e6, // J usable in the battery
  mu: 1.65, // tyre grip, total
  rearBrakeShare: 0.42,
  wheelRate: [250e3, 300e3], // N/m, front and rear
  wheelRadius: [0.355, 0.36],
  gearTop: [95, 135, 170, 205, 240, 275, 310, 345].map((k) => k / 3.6),
  maxRpm: 15000,
  discMass: 1.3, // kg per disc, carbon
  discC: 1400, // J/kg/K
  idleRpm: 4000,
};

// A lap of our own. Each leg is a straight (r = 0) or an arc (r metres, angle degrees, side +1 left, -1 right).
export const LEGS = [
  { name: "start straight", len: 850 },
  { name: "hairpin", r: 32, deg: 160, side: 1 },
  { name: "short straight", len: 380 },
  { name: "medium right", r: 95, deg: 100, side: -1 },
  { name: "straight", len: 620 },
  { name: "slow left", r: 45, deg: 90, side: 1 },
  { name: "esse right", r: 70, deg: 70, side: -1 },
  { name: "esse left", r: 70, deg: 70, side: 1 },
  { name: "back straight", len: 1250 },
  { name: "last hairpin", r: 28, deg: 170, side: -1 },
  { name: "exit straight", len: 420 },
  { name: "fast sweeper", r: 240, deg: 80, side: 1 },
  { name: "run to line", len: 400 },
];

const DS = 4;

function profile() {
  const pts = [];
  let s = 0;
  for (const leg of LEGS) {
    const len = leg.r ? (leg.r * leg.deg * Math.PI) / 180 : leg.len;
    const n = Math.max(1, Math.round(len / DS));
    for (let i = 0; i < n; i++) pts.push({ s: s + (i * len) / n, ds: len / n, k: leg.r ? leg.side / leg.r : 0, leg });
    s += len;
  }
  return { pts, length: s };
}

const dragOf = (v, aero) => 0.5 * RHO * aero.CdA * v * v;
const downOf = (v, aero) => 0.5 * RHO * aero.ClA * v * v;

// Aero mode: Z in corners and under braking, X on straights.
function modeAt(k, braking) {
  return Math.abs(k) > 1 / 900 || braking ? "Z" : "X";
}

function electricLimit(v) {
  const c = CAR;
  if (v <= c.deployFull) return c.kDeploy;
  if (v >= c.deployZero) return 0;
  return (c.kDeploy * (c.deployZero - v)) / (c.deployZero - c.deployFull);
}

export function simulate() {
  const { pts, length } = profile();
  const n = pts.length;
  const c = CAR;
  const vmax = 100; // m/s, a guard
  // 1. corner speed limit from grip with Z aero
  const vc = pts.map((p) => {
    const k = Math.abs(p.k);
    if (k < 1e-9) return vmax;
    const den = c.mass * k - 0.5 * c.mu * RHO * c.aero.Z.ClA;
    if (den <= 0) return vmax;
    return Math.min(vmax, Math.sqrt((c.mu * c.mass * GRAV) / den));
  });
  // 2. backward pass: braking
  const vb = [...vc];
  for (let pass = 0; pass < 2; pass++) {
    for (let i = n - 1; i >= 0; i--) {
      const next = vb[(i + 1) % n];
      const v = next;
      const grip = c.mu * (c.mass * GRAV + downOf(v, c.aero.Z));
      const a = (grip + dragOf(v, c.aero.Z)) / c.mass;
      vb[i] = Math.min(vb[i], Math.sqrt(next * next + 2 * a * pts[i].ds));
    }
  }
  // 3. forward pass: power limited, with energy bookkeeping. Run it round the lap until speed and charge close up.
  let soc0 = 0.3;
  let v0 = Math.min(vb[0], 70);
  let out = null;
  for (let iter = 0; iter < 8; iter++) {
    out = forward(pts, vb, soc0, v0);
    const endSoc = out.soc[out.soc.length - 1];
    const endV = out.vEnd;
    if (Math.abs(endSoc - soc0) < 0.002 && Math.abs(endV - v0) < 0.05) break;
    soc0 = Math.min(1, Math.max(0, (soc0 + endSoc) / 2));
    v0 = endV;
  }
  out.length = length;
  out.legs = LEGS;
  return out;
}

function forward(pts, vb, soc0, v0) {
  const c = CAR;
  const n = pts.length;
  const r = { s: [], t: [], v: [], ax: [], ay: [], k: [], mode: [], pIce: [], pK: [], soc: [], brakeP: [], regenP: [], tf: [], tr: [], leg: [], phase: [] };
  let v = Math.min(v0, vb[0]);
  let t = 0;
  let soc = soc0;
  let tf = 220;
  let tr = 200;
  for (let i = 0; i < n; i++) {
    const p = pts[i];
    const next = vb[(i + 1) % n];
    const k = p.k;
    v = Math.min(v, vb[i]);
    const braking = next < vb[i] - 1e-4 && v >= vb[i] - 0.05;
    const mode = modeAt(k, braking);
    const aero = c.aero[mode];
    const drag = dragOf(v, aero);
    const down = downOf(v, aero);
    let a = 0;
    let pIce = 0;
    let pK = 0;
    let brakeP = 0;
    let regenP = 0;
    let phase = "power";
    if (braking) {
      phase = "brake";
      const grip = c.mu * (c.mass * GRAV + down);
      const aMax = (grip + drag) / c.mass;
      const vNext = Math.max(next, Math.sqrt(Math.max(0, v * v - 2 * aMax * p.ds)));
      a = (vNext * vNext - v * v) / (2 * p.ds);
      const fBrake = Math.max(0, -c.mass * a - drag);
      const rear = fBrake * c.rearBrakeShare * v;
      regenP = Math.min(c.kRegen, rear, (1 - soc) * c.store * 12);
      brakeP = Math.max(0, fBrake * v - regenP);
      pK = -regenP;
    } else {
      const pe = c.ice * (v > 5 ? 1 : 0.4);
      const traction = c.mu * (c.mass * GRAV * (1 - c.frontStatic) + down * (1 - c.aero.frontShare));
      const free = Math.max(0.5, Math.min(vb[i], 99));
      const holding = v >= vb[i] - 0.02 && vb[i] < 90 && next >= vb[i] - 1e-4;
      if (holding) {
        phase = "hold";
        a = 0;
        const need = drag * v;
        pIce = Math.min(pe, need + 150e3);
        // spare engine power recharges the battery through the MGU-K
        regenP = Math.min(c.kRegen, Math.max(0, pIce - need), (1 - soc) * c.store * 12);
        pK = -regenP;
      } else {
        const pk = soc > 0.001 ? electricLimit(v) : 0;
        const f = Math.min((pe + pk) / Math.max(v, 8), traction);
        const fe = Math.min(pe / Math.max(v, 8), f);
        pIce = fe * v;
        pK = Math.max(0, f - fe) * v;
        a = (f - drag) / c.mass;
        void free;
      }
    }
    const vn = Math.min(next, Math.sqrt(Math.max(1, v * v + 2 * a * p.ds)));
    const dt = (2 * p.ds) / (v + vn);
    soc = Math.min(1, Math.max(0, soc + ((regenP - Math.max(0, pK)) * dt) / c.store));
    const heat = brakeP * dt;
    const cool = (m) => 6 + 1.6 * v * m;
    const C = c.discMass * c.discC;
    tf += (heat * 0.29) / C - ((cool(1.0) * (tf - 60)) / C) * dt;
    tr += (heat * 0.21) / C - ((cool(0.9) * (tr - 60)) / C) * dt;
    r.s.push(p.s);
    r.t.push(t);
    r.v.push(v);
    r.ax.push(a / GRAV);
    r.ay.push((v * v * k) / GRAV);
    r.k.push(k);
    r.mode.push(mode);
    r.pIce.push(pIce);
    r.pK.push(pK);
    r.soc.push(soc);
    r.brakeP.push(brakeP);
    r.regenP.push(regenP);
    r.tf.push(tf);
    r.tr.push(tr);
    r.leg.push(LEGS.indexOf(p.leg));
    r.phase.push(phase);
    t += dt;
    v = vn;
  }
  r.lapTime = t;
  r.vEnd = v;
  return r;
}

// ---- state at a fraction of the lap ----

export function gearOf(v) {
  const top = CAR.gearTop;
  for (let i = 0; i < top.length; i++) if (v <= top[i] * 0.985) return i + 1;
  return top.length;
}
export function rpmOf(v) {
  const g = gearOf(v);
  return Math.max(CAR.idleRpm, (CAR.maxRpm * v) / CAR.gearTop[g - 1]);
}

// Loads on the four wheels in newtons: static weight, aero, braking/accelerating transfer, cornering transfer.
export function wheelLoads(v, ax, ay, mode) {
  const c = CAR;
  const aero = c.aero[mode];
  const down = downOf(v, aero);
  const w = c.mass * GRAV;
  const front = w * c.frontStatic + down * c.aero.frontShare;
  const rear = w * (1 - c.frontStatic) + down * (1 - c.aero.frontShare);
  const long = (c.mass * ax * GRAV * c.cgHeight) / c.wheelbase; // positive accelerating: load moves rearward
  const lat = (c.mass * ay * GRAV * c.cgHeight) / c.track; // positive: left turn, load moves to the right wheels
  const fAxle = front - long;
  const rAxle = rear + long;
  const fl = fAxle / 2 - lat * 0.5;
  const fr = fAxle / 2 + lat * 0.5;
  const rl = rAxle / 2 - lat * 0.5;
  const rr = rAxle / 2 + lat * 0.5;
  return { fl, fr, rl, rr, down, drag: dragOf(v, aero) };
}

// Wheel travel in mm: how far each corner's spring is compressed from the static (v = 0) load.
export function travel(loads) {
  const c = CAR;
  const w = c.mass * GRAV;
  const sf = (w * c.frontStatic) / 2;
  const sr = (w * (1 - c.frontStatic)) / 2;
  return {
    fl: ((loads.fl - sf) / c.wheelRate[0]) * 1000,
    fr: ((loads.fr - sf) / c.wheelRate[0]) * 1000,
    rl: ((loads.rl - sr) / c.wheelRate[1]) * 1000,
    rr: ((loads.rr - sr) / c.wheelRate[1]) * 1000,
  };
}

let CACHE = null;
export function lap() {
  if (!CACHE) CACHE = simulate();
  return CACHE;
}

// u in [0, 1): the share of the lap time. Returns every quantity the figure shows.
export function stateAt(u) {
  const L = lap();
  const t = (((u % 1) + 1) % 1) * L.lapTime;
  let lo = 0;
  let hi = L.t.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (L.t[mid] <= t) lo = mid;
    else hi = mid;
  }
  const f = Math.min(1, Math.max(0, (t - L.t[lo]) / Math.max(1e-6, L.t[hi] - L.t[lo])));
  const m = (a) => a[lo] + (a[hi] - a[lo]) * f;
  const v = m(L.v);
  const ax = m(L.ax);
  const ay = m(L.ay);
  const mode = L.mode[lo];
  const loads = wheelLoads(v, ax, ay, mode);
  return {
    t,
    s: m(L.s),
    v,
    kmh: v * 3.6,
    ax,
    ay,
    k: m(L.k),
    mode,
    pIce: m(L.pIce),
    pK: m(L.pK),
    soc: m(L.soc),
    brakeP: m(L.brakeP),
    regenP: m(L.regenP),
    tf: m(L.tf),
    tr: m(L.tr),
    gear: gearOf(v),
    rpm: rpmOf(v),
    loads,
    travel: travel(loads),
    leg: L.leg[lo],
    steer: (CAR.wheelbase * m(L.k) * 180) / Math.PI, // degrees at the wheels, small-angle
  };
}

if (process.argv[1] && process.argv[1].endsWith("model.mjs")) {
  const L = lap();
  const kmh = (x) => (x * 3.6).toFixed(0);
  console.log("lap time", L.lapTime.toFixed(1), "s over", L.length.toFixed(0), "m");
  console.log("top speed", kmh(Math.max(...L.v)), "km/h; slowest", kmh(Math.min(...L.v)), "km/h");
  console.log("soc start", L.soc[0].toFixed(2), "end", L.soc[L.soc.length - 1].toFixed(2), "min", Math.min(...L.soc).toFixed(2), "max", Math.max(...L.soc).toFixed(2));
  console.log("peak brake friction MW", (Math.max(...L.brakeP) / 1e6).toFixed(2), "peak disc C", Math.max(...L.tf).toFixed(0), Math.max(...L.tr).toFixed(0));
  console.log("max lateral g", Math.max(...L.ay.map(Math.abs)).toFixed(2), "max braking g", Math.min(...L.ax).toFixed(2), "max accel g", Math.max(...L.ax).toFixed(2));
  for (const u of [0, 0.1, 0.25, 0.4, 0.6, 0.75, 0.9]) {
    const s = stateAt(u);
    console.log(u.toFixed(2), s.mode, kmh(s.v), "km/h", "gear", s.gear, s.rpm.toFixed(0), "rpm", "ax", s.ax.toFixed(2), "ay", s.ay.toFixed(2), "down", (s.loads.down / 1000).toFixed(1), "kN", "soc", s.soc.toFixed(2), "travel", s.travel.fl.toFixed(1), s.travel.rr.toFixed(1), "loads", [s.loads.fl, s.loads.fr, s.loads.rl, s.loads.rr].map((x) => (x / 1000).toFixed(1)).join("/"));
  }
}

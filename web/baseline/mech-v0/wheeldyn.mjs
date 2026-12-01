// Pure wheel data and the turning parts of a wheel, shared by the build and the live page.
import { AXLE, TRACK_Y } from "./layout.mjs";

export const WHEELS = [];
for (const [id, ax] of [["f", AXLE.f], ["r", AXLE.r]]) {
  for (const side of [1, -1]) {
    WHEELS.push({ key: `${id}${side > 0 ? "l" : "r"}`, axle: id, side, x: ax.x, y: side * TRACK_Y, z: ax.r, R: ax.r, w: ax.w });
  }
}

export const RIM_R = 22.9;
export const DISC_R = 14.2;

// frame: origin at the wheel centre, axis pointing outward, u forward, v up
export const wheelFrame = (G, w) => G.frameOf([w.x, w.y, w.z], [0, w.side, 0], [1, 0, 0], [0, 0, 1]);

// the tyre profile: flat tread, rounded shoulders, a short sidewall down to the bead. Analytic so the shading is smooth.
export function tyreProfile(w) {
  const h = w.w / 2;
  const Ro = w.R;
  const drop = 4.2;
  const rr = (s) => Ro - drop * Math.pow(Math.min(1, Math.abs(s) / h), 7);
  const dr = (s) => (-drop * 7 * Math.pow(Math.min(1, Math.abs(s) / h), 6) * Math.sign(s)) / h;
  const knots = [];
  const n = 26;
  for (let i = 0; i <= n; i++) {
    const s = -h + (2 * h * i) / n;
    knots.push([s, rr(s), 1]);
  }
  knots[0] = [knots[0][0], knots[0][1]];
  knots[n] = [knots[n][0], knots[n][1]];
  return { profile: [[-h, RIM_R + 0.6], ...knots, [h, RIM_R + 0.6]], slope: dr, radius: rr };
}

// everything that turns, as markup. env = { G, P, lineSvg, dotsSvg, fadedSvg }
export function wheelDyn(env, w, phase) {
  const { G, P, lineSvg, dotsSvg, fadedSvg } = env;
  const F = wheelFrame(G, w);
  const h = w.w / 2;
  const face = h - 1.6; // the rim's outer face, recessed in the tyre
  const out = [];
  // lug-nut mark and bolt circle
  out.push(dotsSvg(G.dotsOf(F, face, 7.2, 6, P, { phase, all: true }), { size: 0.55, tone: "hi" }));
  out.push(lineSvg(G.spokesOf(F, face + 0.4, 0.8, 3.0, 1, P, { phase }), { tone: "lit", free: true }));
  // tread marks: ribs on the tyre's shoulder, fading toward the limb
  out.push(fadedSvg(G.ribsOf(F, -h + 3.5, h - 3.5, w.R - 0.15, 60, P, { phase, fade: [0.1, 0.5], seams: true }), { tone: "lo" }));
  // sidewall dashes: short arcs of a printed ring, turning
  out.push(lineSvg(G.spokesOf(F, h + 0.02, RIM_R + 2.2, RIM_R + 4.6, 36, P, { phase }), { tone: "faint", free: true }));
  return out.join("");
}

// ten solid spokes from the hub to the rim lip, turning. Each is a thin prism in the wheel's frame.
export const SPOKES = { n: 10, r0: 4.8, r1: RIM_R - 3.2, half: 0.7 };
export function spokePolys(phase) {
  const polys = [];
  for (let i = 0; i < SPOKES.n; i++) {
    const a = phase + (i * 2 * Math.PI) / SPOKES.n;
    const c = Math.cos(a), s = Math.sin(a);
    const d = [c, s], t = [-s, c];
    const pt = (r, q) => [d[0] * r + t[0] * q, d[1] * r + t[1] * q];
    polys.push([pt(SPOKES.r0, -SPOKES.half), pt(SPOKES.r1, -SPOKES.half), pt(SPOKES.r1, SPOKES.half), pt(SPOKES.r0, SPOKES.half)]);
  }
  return polys;
}
export function spokesSvg(env, w, phase) {
  const { G, P, solidSvg } = env;
  const F = wheelFrame(G, w);
  const h = w.w / 2;
  return spokePolys(phase).map((poly) => solidSvg(G.prismOf(F, poly, h - 3.2, h - 1.6, P), { tone: "mid" })).join("");
}

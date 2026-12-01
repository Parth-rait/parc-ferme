// The test cell: a base plate, a central rolling-road belt, four wheel belts with load cells and dials.
import { k, G, A } from "./kitx.mjs";
import { PLATE, PLATE_TOP, PLATE_H, FOOT_H, AXLE, TRACK_Y } from "./layout.mjs";

export const DIALS = {}; // filled by rig(): centre, radius, top, from, span for the live needles
export const BELTS = {}; // belt rectangles for the scrolling marks

export function dialGauge(X, name, [cx, cy], z, R, { ticks = 50, every = 5, span = 300, from = 30, puck = 7, label = "kN" } = {}) {
  const { at, S, Ln, Dots, record, turned } = X;
  const P = X.P;
  const top = z + puck;
  const F = G.frameOf([cx, cy, z], [0, 0, 1], [1, 0, 0], [0, 1, 0]);
  const t = k.radialTicks(cx, cy, R - 2.6, ticks, every, top, [1.1, 2.4], P, (from * Math.PI) / 180, (span * Math.PI) / 180);
  const extra =
    Ln(k.knurl(cx, cy, R, top - 2.6, top, Math.round(R * 3.4), P, 0.3), { tone: "lo" }) +
    Ln(k.sideArc(cx, cy, R, top - 2.6, P, 36), { tone: "faint" }) +
    Ln(k.ring(cx, cy, R - 1.8, top, P, 56), { tone: "lo" }) +
    Ln(t.minor, { tone: "lo" }) +
    Ln(t.major, { tone: "mid" }) +
    Ln(k.ring(cx, cy, 1.3, top, P, 14), { tone: "mid" }) +
    k.faceTextSvg(k.topMatrix([cx, cy + R * 0.5], top, P, "x"), label, { size: 2.2, tone: "lo", anchor: "middle" });
  const item = turned(name, F, [[0, R], [puck, R]], { tone: "hi", crease: "lo" }, { extra, steps: 56 });
  DIALS[name] = { c: [cx, cy], R, top, from: (from * Math.PI) / 180, span: (span * Math.PI) / 180 };
  // the needle is drawn on its own, above the puck, by the live code
  R_needle(X, name);
  return item;
}
function R_needle(X, name) {
  const { R } = X;
  const d = DIALS[name];
  const base = X.at([d.c[0], d.c[1], d.top + 0.2]);
  void base;
  R.put({
    name: `${name}.needle`,
    at: [d.c[0], d.c[1], d.top + 0.4],
    bias: 0.5,
    svg: `<path data-part="needle" data-dial="${name}" class="iso-line" data-tone="lit" data-free="start" d="${k.lineOnTop([d.c[0], d.c[1]], [d.c[0], d.c[1] + d.R - 3.6], d.top + 0.2, X.P)}" style="stroke-width:1.1"/>`,
    shapes: [R.solid(A.tube([[d.c[0], d.c[1] - 3, d.top + 0.3], [d.c[0], d.c[1] + d.R - 3.6, d.top + 0.3]], 0.5, { name: `${name}.hub`, round: [true, true] }))],
  });
}

export function rig(X, back) {
  const { at, S, Ln, Dots, R, box, plan, turned, record, P } = X;
  const top = PLATE_TOP - PLATE_H - FOOT_H;
  back.push(`<path class="iso-halo" d="${k.haloOf(PLATE, top, PLATE_H, P)}"/>`);
  const byDepth = (pts) => [...pts].sort((a, b) => k.depthOf([a[0], a[1], 0], P) - k.depthOf([b[0], b[1], 0], P));
  for (const [x, y] of byDepth(k.corners(PLATE, 26))) {
    back.push(S(k.cylinder(x, y, 8, top, 1.8, P, 28), { tone: "lo" }));
    back.push(S(k.cylinder(x, y, 6.2, top + 1.8, FOOT_H - 1.8, P, 28), { tone: "mid" }));
  }
  back.push(S(k.slabOf(PLATE, PLATE_TOP - PLATE_H, PLATE_H, P, 8, 1.6), { tone: "mid", inner: Ln(k.sideSeam(PLATE, PLATE_TOP - 5, P, 8), { tone: "faint" }) }));
  R.solid(A.slab(PLATE, PLATE_TOP - PLATE_H, PLATE_H, { name: "stand.plate", ground: true }, 8));
  back.push(Ln(k.planOutline(k.insetPlan(PLATE, 5), PLATE_TOP, P), { tone: "lo" }));
  const screws = k.corners(PLATE, 12);
  back.push(Ln(screws.map(([x, y]) => k.ring(x, y, 2.4, PLATE_TOP, P, 16)).join(""), { tone: "lo" }));
  back.push(Dots(screws.map(([x, y]) => at([x, y, PLATE_TOP])), { size: 0.55 }));
  // ruler strip along the near edge (+y), and a label plate
  const strip = { x: PLATE.x + 20, y: PLATE.y + PLATE.d - 15, w: PLATE.w - 40, d: 7, r: 1 };
  back.push(S(k.slabOf(strip, PLATE_TOP, 0.6, P, 3), { tone: "lo", crease: "none" }));
  const tk = k.topTicks(strip.x + 4, strip.x + strip.w - 4, 5, 10, strip.y + 0.8, PLATE_TOP + 0.6, [2, 3.6], P);
  back.push(Ln(tk.minor, { tone: "lo" }), Ln(tk.major, { tone: "mid" }));
  back.push(Dots([at([strip.x + 2, strip.y + 3.5, PLATE_TOP + 0.6]), at([strip.x + strip.w - 2, strip.y + 3.5, PLATE_TOP + 0.6])], { size: 0.5 }));
  const LAB = { x: PLATE.x + 40, y: PLATE.y + 14, w: 44, d: 20, r: 1.6 };
  back.push(S(k.slabOf(LAB, PLATE_TOP, 0.8, P, 3), { tone: "lo", crease: "none" }));
  back.push(Ln(k.planOutline(k.insetPlan(LAB, 2), PLATE_TOP + 0.8, P, 3), { tone: "faint" }));
  back.push(Ln([30, 20, 25].map((w, i) => k.lineOnTop([LAB.x + 6, LAB.y + 5.2 + i * 4.6], [LAB.x + 6 + w, LAB.y + 5.2 + i * 4.6], PLATE_TOP + 0.8, P)).join(""), { tone: "lo", free: true }));
  back.push(Dots([at([LAB.x + LAB.w - 3.6, LAB.y + 3.4, PLATE_TOP + 0.8]), at([LAB.x + LAB.w - 3.6, LAB.y + LAB.d - 3.4, PLATE_TOP + 0.8])], { size: 0.5 }));

  // central belt: a bed with a belt skin; marks scroll on it
  const bed = { x: -250, y: -48, w: 520, d: 96, r: 10 };
  const belt = { x: -243, y: -41, w: 506, d: 82, r: 7 };
  back.push(S(k.slabOf(bed, PLATE_TOP, 1.5, P, 8, 0.5), { tone: "lo" }));
  back.push(S(k.slabOf(belt, PLATE_TOP + 1.5, -PLATE_TOP - 1.5, P, 7, 0.3), { tone: "mid", crease: "faint" }));
  R.solid(A.slab(bed, PLATE_TOP, 1.5, { name: "stand.bed", ground: true }, 8));
  R.solid(A.slab(belt, PLATE_TOP + 1.5, -PLATE_TOP - 1.5, { name: "stand.belt", ground: true }, 7));
  BELTS.centre = { x0: belt.x + 6, x1: belt.x + belt.w - 6, y0: belt.y, y1: belt.y + belt.d, z: 0 };
  back.push(`<g data-part="belt" data-belt="centre"></g>`);

  // roller housings at both ends of the central belt
  for (const [nm, x0, x1] of [["front", 270, 284], ["rear", -264, -250]]) {
    box(`beltmotor.${nm}`, [x0, -34, PLATE_TOP], [x1, 34, 7], { tone: "mid" }, { sys: "rig", r: 1.4, steps: 3, bevel: 0.5, extra: Ln(Array.from({ length: 6 }, (_, i) => k.lineOnTop([x0, -26 + i * 10.4], [x1, -26 + i * 10.4], 7, P)).join(""), { tone: "faint" }) + Dots([at([x0 + 3, -30, 7]), at([x1 - 3, -30, 7]), at([x0 + 3, 30, 7]), at([x1 - 3, 30, 7])], { size: 0.5, tone: "hi" }) });
  }

  // the four wheel belts, each on a pod with its own load cell and dial
  for (const [id, ax] of [["f", AXLE.f], ["r", AXLE.r]]) {
    for (const side of [1, -1]) {
      const key = `${id}${side > 0 ? "l" : "r"}`;
      const yc = side * TRACK_Y;
      const pbed = { x: ax.x - 42, y: yc - 31, w: 84, d: 62, r: 7 };
      const pbelt = { x: ax.x - 37, y: yc - 26, w: 74, d: 52, r: 6 };
      back.push(S(k.slabOf(pbed, PLATE_TOP, 1.5, P, 6, 0.5), { tone: "lo" }));
      back.push(S(k.slabOf(pbelt, PLATE_TOP + 1.5, -PLATE_TOP - 1.5, P, 6, 0.3), { tone: "mid", crease: "faint" }));
      R.solid(A.slab(pbed, PLATE_TOP, 1.5, { name: `stand.pbed.${key}`, ground: true }, 6));
      R.solid(A.slab(pbelt, PLATE_TOP + 1.5, -PLATE_TOP - 1.5, { name: `stand.pbelt.${key}`, ground: true }, 6));
      BELTS[key] = { x0: pbelt.x + 5, x1: pbelt.x + pbelt.w - 5, y0: pbelt.y, y1: pbelt.y + pbelt.d, z: 0 };
      back.push(`<g data-part="belt" data-belt="${key}"></g>`);
    }
  }

  // the drag dial sits on top of the strut's post
  dialGauge(X, "dial.drag", [-282, 0], 44, 9, { ticks: 24, every: 4, span: 270, from: 45 });

  // load cells on the pods' outer edges, cables to dial stands
  for (const w of WHEELS_RIG) {
    const ax = w.axle === "f" ? AXLE.f : AXLE.r;
    const y0 = w.side * (TRACK_Y + 31);
    const lc = [ax.x - 6, Math.min(y0, y0 + w.side * 9), 0.8];
    const ya = w.side * (TRACK_Y + 31 + 3);
    box(`loadcell.${w.key}`, [ax.x - 7, Math.min(y0, w.side * (TRACK_Y + 40)), PLATE_TOP + 1.5], [ax.x + 7, Math.max(y0, w.side * (TRACK_Y + 40)), 6], { tone: "mid" }, { sys: "rig", r: 1, steps: 3, bevel: 0.4, extra: Dots([at([ax.x - 4, ya, 6]), at([ax.x + 4, ya, 6])], { size: 0.45, tone: "hi" }) });
    void lc;
    const dx = ax.x + (w.axle === "f" ? 48 : -48);
    const dy = w.side * (TRACK_Y + 44);
    box(`dialstand.base.${w.key}`, [dx - 8, dy - 8, PLATE_TOP], [dx + 8, dy + 8, PLATE_TOP + 3], { tone: "lo" }, { sys: "rig", r: 2, steps: 3, extra: Dots([at([dx - 6, dy - 6, PLATE_TOP + 3]), at([dx + 6, dy + 6, PLATE_TOP + 3])], { size: 0.45 }) });
    turned(`dialstand.post.${w.key}`, G.frameOf([dx, dy, PLATE_TOP + 3], [0, 0, 1], [1, 0, 0], [0, 1, 0]), [[0, 3.6], [23, 3.6]], { tone: "mid" }, { sys: "rig", steps: 20 });
    dialGauge(X, `dial.${w.key}`, [dx, dy], 24, 9, { ticks: 24, every: 4, span: 270, from: 45 });
    {
      const sx = ax.x;
      const yL = w.side * (TRACK_Y + 36);
      const out = w.axle === "f" ? 1 : -1;
      X.pipe(`signal.${w.key}`, [[sx, dy - w.side * 6.2, 6], [sx, dy - w.side * 6.2, 16], [dx, dy - w.side * 6.2, 16], [dx, dy - w.side * 6.2, PLATE_TOP + 3]], 0.7, { tone: "lo", bend: 5, sys: "rig", flange: [true, true], ends: [false, false] });
      void out;
    }
  }
}

const WHEELS_RIG = [
  { key: "fl", axle: "f", side: 1 }, { key: "fr", axle: "f", side: -1 },
  { key: "rl", axle: "r", side: 1 }, { key: "rr", axle: "r", side: -1 },
];

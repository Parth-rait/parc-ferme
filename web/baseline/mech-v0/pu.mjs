// The power unit and what it drives, with every part resting flush on what holds it:
// fuel tank, battery, MGU-K, V6 (a round crankcase with the cylinder banks tangent to it), turbo on its exhaust pipes,
// gearbox cut away, driveshafts.
import { k, G, A } from "./kitx.mjs";
import { SPRUNG, FLOOR_Z } from "./car.mjs";

export const SOC_LEDS = { x0: -84, x1: -56, y: 12.9, z: 32, count: 12 };
export const CRANK = { x: -118, z: 15.6, r: 10 };
export const GB = { x0: -196, x1: -146, z0: FLOOR_Z, top: 34 };
export const TURBO_Z = 46;

export function pu(X) {
  const { at, Ln, Dots, box, loft, prism, turned, disc, annulus, ball, pipe, R, P } = X;
  const O = (extra = {}) => ({ ...SPRUNG, ...extra });
  const pm = { piece: "sprung", move: SPRUNG.move };
  const Z0 = FLOOR_Z;

  // ---- fuel tank (sustainable fuel) --------------------------------------------------------------
  box("fuel.tank", [-52, -21, Z0], [-8, 21, 42], { tone: "mid" }, O({ sys: "pu", r: 4, steps: 4, bevel: 0.6, inner: Ln(k.sideSeam({ x: -52, y: -21, w: 44, d: 42, r: 4 }, 24, P, 4), { tone: "faint" }) }));
  box("fuel.filler", [-40, 6, 42], [-30, 16, 44.4], { tone: "lo" }, O({ sys: "pu", r: 2, steps: 4, extra: Dots([at([-35, 11, 44.4])], { size: 0.7, tone: "hi" }) }));

  // ---- the battery (energy store) and its inverter ----------------------------------------------
  box("es.case", [-88, -20, Z0], [-54, 20, 29.6], { tone: "hi" }, O({ sys: "pu", r: 2, steps: 3, bevel: 0.5, inner: Ln(k.sideSeam({ x: -88, y: -20, w: 34, d: 40, r: 2 }, 16, P, 3), { tone: "faint" }) }));
  box("es.lid", [-86, -18, 29.6], [-56, 18, 31], { tone: "mid" }, O({ sys: "pu", r: 1.4, steps: 3 }));
  {
    const cells = [];
    for (let i = 0; i < 6; i++) for (let j = 0; j < 4; j++) cells.push(at([-82 + i * 4.8, -14 + j * 5.2, 31]));
    R.put({ name: "es.cells", at: [-70, -4, 31.2], bias: 0.1, svg: Dots(cells, { size: 0.7, tone: "lo" }) + Ln(k.planOutline({ x: -85, y: -17, w: 28, d: 22, r: 1.2 }, 31, P, 3), { tone: "faint" }), shapes: [R.solid(A.slab({ x: -85, y: -17, w: 28, d: 22, r: 1.2 }, 31, 0.1, { name: "es.cells" }, 3))], ...pm, sys: "pu" });
  }
  box("es.led.bar", [-86, 10.4, 31], [-54, 15.4, 32], { tone: "lo" }, O({ sys: "pu", r: 0.8, steps: 2, bias: 0.2 }));
  R.put({ name: "es.leds", at: [-70, 12.9, 32.2], bias: 0.4, svg: `<g data-part="soc"></g>`, shapes: [R.solid(A.slab({ x: -84, y: 11, w: 28, d: 3.8, r: 0.6 }, 32, 0.1, { name: "es.leds" }, 2))], ...pm, sys: "pu" });
  box("cu.inverter", [-76, -16, 31], [-64, -4, 38.6], { tone: "mid" }, O({ sys: "pu", r: 1.2, steps: 3, bevel: 0.4, extra: Dots([at([-74, -14, 38.6]), at([-66, -14, 38.6]), at([-74, -6, 38.6]), at([-66, -6, 38.6])], { size: 0.45, tone: "hi" }) }));

  // ---- the crankcase, the MGU-K in front of it, and two banks of three cylinders ----------------------
  const C = CRANK;
  const FX = G.frameOf([C.x - 24, 0, C.z], [1, 0, 0], [0, 1, 0], [0, 0, 1]);
  disc("crankcase", FX, 0, 48, C.r, { tone: "mid", crease: "lo" }, O({ sys: "pu", steps: 40, extra: Ln(G.arcOf(FX, 24, C.r, P, {}), { tone: "faint" }) }));
  disc("mguk", G.frameOf([-94, 0, C.z], [1, 0, 0], [0, 1, 0], [0, 0, 1]), 0, 6, 8, { tone: "hi", crease: "lo" }, O({ sys: "pu", steps: 40, extra: Ln(G.arcOf(G.frameOf([-94, 0, C.z], [1, 0, 0], [0, 1, 0], [0, 0, 1]), 3, 8, P, {}), { tone: "faint" }) }));
  for (const s of [1, -1]) {
    const a = [0, s * 0.866, 0.5];
    const u = [1, 0, 0];
    const v = [0, s * 0.5, -0.866]; // down and out, mirrored with the bank
    const F = G.frameOf([C.x, 0, C.z], a, u, v);
    const rect = (hu, hv) => [[-hu, -hv], [hu, -hv], [hu, hv], [-hu, hv]];
    prism(`bank.block${s}`, F, rect(24, 6.4), 10, 16, { tone: "mid" }, O({ sys: "pu", bias: 0.05 }));
    prism(`bank.head${s}`, F, rect(24, 6.4), 16, 20.8, { tone: "hi", crease: "lo" }, O({ sys: "pu", bias: 0.1 }));
    prism(`bank.cover${s}`, F, rect(22.6, 5.2), 20.8, 22.6, { tone: "mid" }, O({ sys: "pu", bias: 0.15, extra: Dots([-18, -6, 6, 18].flatMap((du) => [4, -4].map((dv) => at(G.add3(G.add3(G.add3(F.o, G.mul3(F.a, 22.6)), G.mul3(F.u, du)), G.mul3(F.v, dv))))), { size: 0.45, tone: "hi" }) }));
    for (const du of [-14, 0, 14]) {
      const o = G.add3(G.add3(F.o, G.mul3(F.a, 22.6)), G.mul3(F.u, du));
      disc(`coil${s}.${du}`, G.frameAlong(o, a), 0, 3.2, 1.5, { tone: "hi" }, O({ sys: "pu", bias: 0.25, steps: 14 }));
    }
    // the exhaust manifold: a box on each head's lower outer face
    const vdir = v;
    const FM = G.frameOf(F.o, vdir, u, a);
    prism(`exhaust.manifold${s}`, FM, [[-22, 16.4], [22, 16.4], [22, 20.4], [-22, 20.4]], 6.4, 10.4, { tone: "mid" }, O({ sys: "pu", bias: 0.1 }));
  }
  // the plenum, and trumpets down to the heads
  loft("plenum", [[[-100, -6, 36], [-100, 6, 36], [-100, 6, 44], [-100, -6, 44]], [[-130, -6, 36], [-130, 6, 36], [-130, 6, 44], [-130, -6, 44]]], { tone: "hi" }, O({ sys: "pu" }));
  for (const x of [-106, -124]) disc(`plenum.post${x}`, G.frameOf([x, 0, C.z + C.r], [0, 0, 1], [1, 0, 0], [0, 1, 0]), 0, 36 - (C.z + C.r), 2.2, { tone: "mid" }, O({ sys: "pu", steps: 16 }));

  // ---- turbocharger, hung on its two exhaust pipes -------------------------------------------------------------------------
  {
    const T = G.frameOf([-141, 0, TURBO_Z], [-1, 0, 0], [0, 1, 0], [0, 0, 1]);
    turned("turbo.compressor", T, [[0, 5.4], [2, 9.6], [8, 9.6], [8, 4]], { tone: "hi", crease: "lo" }, O({ sys: "pu", steps: 40, bias: 0.1 }));
    turned("turbo.centre", T, [[8, 4], [14.4, 4]], { tone: "mid" }, O({ sys: "pu", steps: 24 }));
    turned("turbo.turbine", T, [[14.4, 8], [21, 8]], { tone: "hi", crease: "lo" }, O({ sys: "pu", steps: 40, bias: 0.1 }));
    for (const s of [1, -1]) {
      const nm = s > 0 ? "l" : "r";
      const E = [-152, s * 20.13, TURBO_Z]; // an elbow ball: the line turns inside it
      const off = Math.sqrt(2.2 * 2.2 - 1.0 * 1.0);
      ball(`exhaust.elbow.${nm}`, E, 2.2, { tone: "hi" }, O({ sys: "pu", bias: 0.3 }));
      pipe(`exhaust.${nm}`, [[-140, s * 20.13, 17.53], [-152, s * 20.13, 17.53], [-152, s * 20.13, TURBO_Z - off]], 1.0, { tone: "mid", bend: 4, sys: "pu", ...pm, flange: [true, false], ends: [false, false], maxLength: 14 });
      pipe(`exhaust.in.${nm}`, [[-152, s * (20.13 - off), TURBO_Z], [-152, s * 5.5, TURBO_Z], [-155.4, s * 5.5, TURBO_Z]], 1.0, { tone: "mid", bend: 3, sys: "pu", ...pm, ends: [false, false], maxLength: 14 });
    }
    pipe("tailpipe", [[-162, 0, TURBO_Z], [-176, 0, TURBO_Z], [-188, 0, 60], [-208, 0, 60]], 2.4, { tone: "hi", bend: 8, sys: "pu", ...pm, ends: [false, false] });
    disc("tailpipe.trumpet", G.frameAlong([-208, 0, 60], [-1, 0, 0]), 0, 3, 4, { tone: "mid" }, O({ sys: "pu", steps: 24 }));
    pipe("intake", [[-38, 0, 68], [-64, 0, 68], [Number(process.env.IX ?? -112), 0, Number(process.env.IZ ?? 62)], [-132, 0, Number(process.env.IZ ?? 62)], [-132, 0, TURBO_Z], [-141, 0, TURBO_Z]], 2.8, { tone: "mid", bend: 9, sys: "pu", maxLength: 24, ...pm, flange: [true, true], ends: [false, false] });
  }

  // ---- gearbox, cut away on the near side -----------------------------------------------------------------------------
  {
    const { x0, x1 } = GB;
    box("gearbox.floor", [x0, -16, Z0], [x1, 16, 8.4], { tone: "lo" }, O({ sys: "pu", r: 2, steps: 3 }));
    box("gearbox.wall", [x0, -16, 8.4], [x1, -14.4, GB.top], { tone: "mid" }, O({ sys: "pu", r: 0.6, extra: Ln(k.pathOf([at([x0, -14.4, 22]), at([x1, -14.4, 22])]), { tone: "faint" }) }));
    box("gearbox.rear", [x0, -14.4, 8.4], [x0 + 1.6, 16, GB.top], { tone: "mid" }, O({ sys: "pu", r: 0.6, extra: Dots([-10, 0, 10].flatMap((y) => [14, 28].map((z) => at([x0, y, z]))), { size: 0.45, tone: "hi" }) }));
    box("gearbox.front", [x1 - 3, -14.4, 8.4], [x1, 16, GB.top], { tone: "mid" }, O({ sys: "pu", r: 0.6 }));
    // three shafts across the box, each carrying two gears; gear pairs mesh edge to edge
    const shafts = [[-157, 26, 5.2, 7.2], [-171, 22, 7.2, 5.2], [-185, 26, 5.2, 7.2]];
    shafts.forEach(([x, z, r1, r2], i) => {
      const F = G.frameAlong([x, -14.4, z], [0, 1, 0]);
      // the shaft is cut where a gear sits, so no gear wraps it
      const runs = i === 1 ? [[0, 8], [11.4, 17], [20.4, 22.6], [28, 30.4]] : [[0, 8], [11.4, 17], [20.4, 30.4]];
      runs.forEach(([s0, s1], j) => turned(`shaft${i}.${j}`, F, [[s0, 1.2], [s1, 1.2]], { tone: "lo" }, O({ sys: "pu", steps: 14 })));
      disc(`gear${i}.a`, F, 8, 11.4, r1, { tone: "hi", crease: "lo" }, O({ sys: "pu", steps: 36, bias: 0.1 }));
      disc(`gear${i}.b`, F, 17, 20.4, r2, { tone: "mid", crease: "lo" }, O({ sys: "pu", steps: 36, bias: 0.1 }));
    });
  }
}

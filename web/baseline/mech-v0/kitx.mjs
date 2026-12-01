// Shared drawing helpers: a factory over the projection P and the audit recorder R.
// Everything drawn goes through put(), so every item has a recorded shape and a depth key.
import * as k from "../kit/iso-kit.mjs";
import * as G from "../kit/lathe.mjs";
import * as A from "../kit/audit.mjs";
import { tubePieces, tubeSvg } from "../kit/tube.mjs";
import { loftPaths as loftPaths0 } from "./loft.mjs";

const f2 = (v) => Math.round(v * 100) / 100;
const signed = (poly) => poly.reduce((a, [x, y], i) => {
  const [x2, y2] = poly[(i + 1) % poly.length];
  return a + x * y2 - x2 * y;
}, 0);
const screenOriented = (pts) => (signed(pts) < 0 ? [...pts].reverse() : pts);

export function makeKit(P, R) {
  const V = G.viewOf(P);
  const KS = G.scaleOf(P);
  const at = (p) => k.iso(p, P);
  const S = (paths, style) => k.solidSvg(paths, style);
  const Ln = (d, style) => k.lineSvg(d, style);
  const Dots = (points, style) => k.dotsSvg(points, style);
  const path3 = (points, closed = false) => k.pathOf(points.map(at), closed);
  const record = R.solid;

  const loftEnv = { at, pathOf: k.pathOf, toneOf: (n) => G.toneOf(n, P), V };
  const loftPaths = (rings) => loftPaths0(rings, loftEnv);

  // Sections along any axis: each is { o: centre point, poly: [[u,v]...] } in the frame F's u,v plane at position s.
  function sectionRing(F, s, poly) {
    return poly.map(([u, v]) => G.add3(G.add3(G.add3(F.o, G.mul3(F.a, s)), G.mul3(F.u, u)), G.mul3(F.v, v)));
  }

  function loft(name, rings, style = {}, { extra = "", inner = "", bias = 0, owner, piece, move, sys, wrap = "", shapes: shapeList, slices = 1 } = {}) {
    // Record each stretch between rings as a prism of its mean section. When the rings lie in planes of constant x, y or z the
    // slice runs along that axis, so its end faces are those planes.
    const shapes = [];
    const meanOf = (r) => G.mul3(r.reduce((s2, p) => G.add3(s2, p), [0, 0, 0]), 1 / r.length);
    const planar = (r, i) => r.every((p) => Math.abs(p[i] - r[0][i]) < 1e-6);
    const fine = [];
    for (let j = 0; j < rings.length - 1; j++) for (let t = 0; t < slices; t++) fine.push(rings[j].map((p, i) => p.map((v, c) => v + (rings[j + 1][i][c] - v) * (t / slices))));
    fine.push(rings[rings.length - 1]);
    for (let j = 0; j < fine.length - 1 && !shapeList; j++) {
      const a = fine[j];
      const b = fine[j + 1];
      const mid = a.map((p, i) => G.mul3(G.add3(p, b[i]), 0.5));
      const ca = meanOf(a), cb = meanOf(b);
      const ax = [0, 1, 2].find((i) => planar(a, i) && planar(b, i));
      let axis, len, c;
      if (ax !== undefined) {
        axis = [0, 0, 0]; axis[ax] = Math.sign(cb[ax] - ca[ax]) || 1;
        len = Math.abs(cb[ax] - ca[ax]);
        c = meanOf(mid);
        c[ax] = (ca[ax] + cb[ax]) / 2;
      } else {
        axis = G.unit3(G.sub3(cb, ca)); len = G.len3(G.sub3(cb, ca)); c = meanOf(mid);
      }
      const ref = Math.abs(axis[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0];
      const u = G.unit3(G.cross3(axis, ref));
      const v = G.cross3(axis, u);
      const F = G.frameOf(c, axis, u, v);
      const poly = mid.map((p) => [G.dot3(G.sub3(p, c), u), G.dot3(G.sub3(p, c), v)]);
      shapes.push(record(A.prism(F, poly, -len / 2, len / 2, { name, owner: owner ?? name })));
    }
    if (shapeList) { shapeList.forEach((sh) => shapes.push(record({ ...sh, name, owner: owner ?? name }))); }
    const centre = G.mul3(rings.flat().reduce((s, p) => G.add3(s, p), [0, 0, 0]), 1 / rings.flat().length);
    return R.put({ name, at: centre, bias, svg: (wrap ? `<g ${wrap}>` : "") + S(loftPaths(rings), { tone: "mid", ...style, inner }) + extra + (wrap ? "</g>" : ""), shapes, piece, move, sys });
  }

  const XF = G.frameOf([0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]);

  // A box: a rounded slab on the floor plan, from z0 to z1.
  function box(name, [x0, y0, z0], [x1, y1, z1], style = {}, { r = 0.4, steps = 2, bevel = 0, extra = "", inner = "", bias = 0, piece, move, sys } = {}) {
    const plan = { x: x0, y: y0, w: x1 - x0, d: y1 - y0, r };
    const shape = record(A.slab(plan, z0, z1 - z0, { name }, steps));
    return R.put({ name, at: [(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2], bias, svg: S(k.slabOf(plan, z0, z1 - z0, P, steps, bevel), { tone: "mid", ...style, inner }) + extra, shapes: [shape], piece, move, sys });
  }

  // Any convex polygon ring (floor plan) extruded up.
  function plan(name, ring, z0, z1, style = {}, { extra = "", inner = "", bias = 0, bevel = 0, piece, move, sys } = {}) {
    const shape = record(A.extruded(ring, z0, z1 - z0, { name }));
    const cx = ring.reduce((a, p) => a + p[0], 0) / ring.length;
    const cy = ring.reduce((a, p) => a + p[1], 0) / ring.length;
    return R.put({ name, at: [cx, cy, (z0 + z1) / 2], bias, svg: S(k.extrude(ring, z0, z1 - z0, P, { bevel }), { tone: "mid", ...style, inner }) + extra, shapes: [shape], piece, move, sys });
  }

  // A turned part along any axis.
  function turned(name, F, profile, style = {}, { extra = "", inner = "", bias = 0, smooth, steps, rims, bevel = 0, owner, piece, move, sys, shape: shapeOverride, hole } = {}) {
    const opts = { bevel, ...(hole ? { hole } : {}), ...(smooth !== undefined ? { smooth } : {}), ...(steps ? { steps } : {}), ...(rims ? { rims } : {}) };
    const paths = G.solidOf(profile, F, P, opts);
    const mid = (profile[0][0] + profile[profile.length - 1][0]) / 2;
    const shape = shapeOverride ? record(shapeOverride) : record(A.solid(F, profile, { name, owner, radius: smooth && smooth.radius ? smooth.radius : null }));
    return R.put({ name, at: G.add3(F.o, G.mul3(F.a, mid)), bias, svg: S(paths, { tone: "mid", ...style, inner }) + extra, shapes: [shape], piece, move, sys });
  }
  const disc = (name, F, s0, s1, r, style = {}, options = {}) => turned(name, F, [[s0, r], [s1, r]], style, options);
  // an annulus: a ring with a real hole, drawn with ringBand and recorded as a ring
  function annulus(name, F, s0, s1, rIn, rOut, style = {}, { extra = "", inner = "", bias = 0, steps, owner, piece, move, sys } = {}) {
    const paths = { ...G.ringBand(s0, s1, rIn, rOut, F, P, steps ? { steps } : {}), fill: "" };
    const shape = record(A.ring(F, s0, s1, rIn, rOut, { name, owner }));
    return R.put({ name, at: G.add3(F.o, G.mul3(F.a, (s0 + s1) / 2)), bias, svg: S(paths, { tone: "mid", ...style, inner }) + extra, shapes: [shape], piece, move, sys });
  }
  function ball(name, c, r, style = {}, { bias = 0, extra = "", piece, move, sys } = {}) {
    const shape = record(A.ball(c, r, { name }));
    return R.put({ name, at: c, bias, svg: S(G.sphereOf(c, r, P, { steps: 32 }), { tone: "mid", ...style }) + extra, shapes: [shape], piece, move, sys });
  }
  // A slender rod between two points (round section), drawn as a turned cylinder.
  function rod(name, a, b, r, style = {}, options = {}) {
    const axis = G.sub3(b, a);
    const len = G.len3(axis);
    const F = G.frameAlong(a, G.unit3(axis));
    return turned(name, F, [[0, r], [len, r]], style, options);
  }


  // A prism of any convex polygon in the frame's u,v plane, extruded along its axis.
  function prism(name, F, poly, s0, s1, style = {}, { extra = "", inner = "", bias = 0, ref, piece, move, owner, sys } = {}) {
    const shape = record(A.prism(F, poly, s0, s1, { name, owner }));
    const cx = poly.reduce((a, p) => a + p[0], 0) / poly.length;
    const cy = poly.reduce((a, p) => a + p[1], 0) / poly.length;
    const centre = G.add3(G.add3(G.add3(F.o, G.mul3(F.a, (s0 + s1) / 2)), G.mul3(F.u, cx)), G.mul3(F.v, cy));
    return R.put({ name, at: ref ?? centre, bias, svg: S(G.prismOf(F, poly, s0, s1, P), { tone: "mid", ...style, inner }) + extra, shapes: [shape], piece, move, sys });
  }
  // A side plate: a polygon in the x,z plane, extruded across y from y0 to y1.
  const XZ = G.frameOf([0, 0, 0], [0, 1, 0], [1, 0, 0], [0, 0, 1]);
  const side = (name, polyXZ, y0, y1, style, options) => prism(name, XZ, polyXZ, y0, y1, style, options);


  // A pipe, hose or cable: filleted, cut into depth-sortable chunks, every chunk recorded for the audit.
  function pipe(name, points, r, { tone = "mid", bend = 3, maxLength = 16, gaps = [], piece, move, sys, ends = [true, true], rings, bias = 0.05, limp = false, touch, bundle, owner, flange = [false, false], flangeTone = "mid" } = {}) {
    const route = G.fillet(points, Math.max(bend, r * 2.6), 10, { P, tube: r });
    const total = G.pathLength(route);
    const FT = 1.0;
    const FR = r * 1.9;
    const allGaps = [...gaps, ...(flange[0] ? [[0, FT]] : []), ...(flange[1] ? [[total - FT, total]] : [])];
    R.route(name, route, r, { gaps: allGaps, limp, piece, move, touch, bundle, owner, rims: flange.map((on) => (on ? FR : r)) });
    tubePieces(route, r, P, { maxLength, spacing: Math.max(0.6, Math.min(1.6, r)), gaps: allGaps, ...(rings ? { rings } : {}) }).forEach((c, i) =>
      R.put({ name: `${name}:${i}`, at: c.mid, bias, svg: tubeSvg(c, { tone }), shapes: [A.tube(c.points, c.radii)], piece, move, sys, route: name, chunk: i }),
    );
    [0, 1].forEach((i) => {
      const end = i ? route[route.length - 1] : route[0];
      if (flange[i]) {
        const t = G.tangentAlong(route, i ? total : 0);
        const F = G.frameAlong(end, t);
        const [s0, s1] = i ? [-FT, 0] : [0, FT];
        const shape = A.disc(F, s0, s1, FR, { name: `${name}.flange${i}`, owner: name });
        R.put({ name: `${name}.flange${i}`, at: G.add3(end, G.mul3(t, (s0 + s1) / 2)), bias: bias + 0.1, svg: S(G.disc(s0, s1, FR, F, P, { steps: 18, bevel: 0.15 }), { tone: flangeTone }), shapes: [record(shape)], piece, move, sys });
      } else if (ends[i]) {
        const size = Math.max(0.5, r * KS * 0.9);
        R.put({ name: `${name}.end${i}`, at: end, bias: bias + 0.15, svg: Dots([at(end)], { size, tone: "hi" }), shapes: [A.ball(end, size / KS, { name: `${name}.end${i}`, owner: name })], piece, move, sys });
      }
    });
    return route;
  }

  // The plane matrix for drawing flat things (dials, screens, lettering) on a plane.
  function planeMatrix(o, ex, ey) {
    const p0 = at(o);
    const px = at(G.add3(o, ex));
    const py = at(G.add3(o, ey));
    const v = (x) => x.toFixed(4);
    return `matrix(${v(px[0] - p0[0])} ${v(px[1] - p0[1])} ${v(py[0] - p0[0])} ${v(py[1] - p0[1])} ${p0[0].toFixed(2)} ${p0[1].toFixed(2)})`;
  }

  return { annulus, P, R, V, KS, pipe, prism, side, XZ, at, S, Ln, Dots, path3, record, loft, loftPaths, sectionRing, XF, box, plan, turned, disc, ball, rod, planeMatrix, f2 };
}

export { k, G, A };

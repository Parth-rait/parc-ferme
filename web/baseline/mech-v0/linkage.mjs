// Corner linkage geometry. Pure: the build draws it at rest and the live page redraws it every frame as the body sinks.
// Each corner has an upright carrying three balls on its inner face, two wishbones (two legs each) reaching the chassis,
// a pushrod to a rocker, and a spring-damper from the rocker to a fixed point on the sprung body.
// The sprung body drops by h; the upright does not. The pushrod keeps its length, so the rocker turns, and the damper shortens.

export const BALL = 1.8;

export function cornerDef({ key, side, axle, x, y, z, h }, noseHalf) {
  const s = side;
  const mIn = Math.abs(y) - (h - 10); // inner face of the upright
  const front = axle === "f";
  const ub = [x, s * (mIn - BALL), z + 4.2];
  const lb = [x, s * (mIn - BALL), z - 4.2];
  const pb = front ? [x, s * (mIn - BALL), z] : ub; // the pushrod's ball on the upright
  let up1, up2, lo1, lo2, piv, tower, D;
  const XR = x + 2.3; // the rocker plate lies against the tower's fore face
  if (front) {
    const hw = (xx) => noseHalf(xx);
    const face = (xx, zz) => [xx, s * (hw(xx) + 2.4 + BALL), zz];
    up1 = face(x + 14, 33); up2 = face(x - 14, 33);
    lo1 = face(x + 14, 20); lo2 = face(x - 14, 20);
    tower = { x, y0: 7, y1: 11.4, z0: 44.7, top: 76 };
    piv = [XR, s * 9.2, 62];
    D = [x, s * 9.2, 76 + BALL];
  } else {
    up1 = [x + 14, s * (18.4 + BALL), 38]; up2 = [x - 14, s * (18.4 + BALL), 38];
    lo1 = [x + 14, s * (18.4 + BALL), 12]; lo2 = [x - 14, s * (18.4 + BALL), 12];
    tower = { x, y0: 15, y1: 19.4, z0: 43, top: 78 };
    piv = [XR, s * 17.2, 62];
    D = [x, s * 17.2, 78 + BALL];
  }
  // rocker arms relative to the pivot, in (outboard, up)
  const r1 = [7.5, -6];
  const r2 = [-8, 6];
  const p1 = [piv[0], piv[1] + s * r1[0], piv[2] + r1[1]];
  const Lp = Math.hypot(Math.abs(pb[1]) - Math.abs(p1[1]), pb[2] - p1[2]);
  return { key, side: s, axle, front, x, ub, lb, pb, up1, up2, lo1, lo2, piv, r1, r2, Lp, D, tower, rodR: 1.0 };
}

// 2D solve in (outboard, up): returns the rocker angle that keeps the pushrod's length when the pivot drops by h
function rocker(c, h) {
  const P0 = [Math.abs(c.piv[1]), c.piv[2] - h];
  const U = [Math.abs(c.pb[1]), c.pb[2]];
  let th = 0;
  const pin1 = (t) => [P0[0] + Math.cos(t) * c.r1[0] - Math.sin(t) * c.r1[1], P0[1] + Math.sin(t) * c.r1[0] + Math.cos(t) * c.r1[1]];
  const f = (t) => { const p = pin1(t); return Math.hypot(p[0] - U[0], p[1] - U[1]) - c.Lp; };
  for (let i = 0; i < 12; i++) {
    const e = 1e-4;
    const d = (f(th + e) - f(th - e)) / (2 * e);
    if (Math.abs(d) < 1e-6) break;
    th -= f(th) / d;
  }
  return { th, P0, pin1: pin1(th), pin2: [P0[0] + Math.cos(th) * c.r2[0] - Math.sin(th) * c.r2[1], P0[1] + Math.sin(th) * c.r2[0] + Math.cos(th) * c.r2[1]] };
}

// every moving segment of a corner for body drop h: [{ id, a, b, r, kind }]
const trimmed = (seg, ballA, ballB) => {
  const dir = seg.b.map((v, i) => v - seg.a[i]);
  const len = Math.hypot(...dir);
  const off = Math.sqrt(Math.max(0, BALL * BALL - seg.r * seg.r));
  const u = dir.map((v) => v / len);
  return { ...seg, a: ballA ? seg.a.map((v, i) => v + u[i] * off) : seg.a, b: ballB ? seg.b.map((v, i) => v - u[i] * off) : seg.b };
};

export function cornerPose(c, h) {
  const s = c.side;
  const drop = (p) => [p[0], p[1], p[2] - h];
  const w3 = (o, u) => [c.piv[0], s * o, u];
  const R = rocker(c, h);
  const pin1 = w3(R.pin1[0], R.pin1[1]);
  const pin2 = w3(R.pin2[0], R.pin2[1]);
  const piv = drop(c.piv);
  const D = drop(c.D);
  // the damper: a barrel fixed to the body, a rod to the rocker pin
  const dir = [pin2[0] - D[0], pin2[1] - D[1], pin2[2] - D[2]];
  const len = Math.hypot(...dir);
  const barrelEnd = D.map((v, i) => v + (dir[i] / len) * Math.min(len * 0.55, 8));
  const drive = c.front ? [] : [{ id: "drive", a: drop([c.x - 1, s * 17.2, 22]), b: [c.x, s * (Math.abs(c.ub[1]) + BALL), c.pb[2] - 4.2 - 0], r: 1.6, kind: "arm" }];
  return {
    segs: [
      ...drive,
      trimmed({ id: "up1", a: drop(c.up1), b: c.ub, r: c.rodR, kind: "arm" }, true, true),
      trimmed({ id: "up2", a: drop(c.up2), b: c.ub, r: c.rodR, kind: "arm" }, true, true),
      trimmed({ id: "lo1", a: drop(c.lo1), b: c.lb, r: c.rodR, kind: "arm" }, true, true),
      trimmed({ id: "lo2", a: drop(c.lo2), b: c.lb, r: c.rodR, kind: "arm" }, true, true),
      trimmed({ id: "push", a: c.pb, b: pin1, r: 0.9, kind: "arm" }, true, false),
      trimmed({ id: "barrel", a: D, b: barrelEnd, r: 2.0, kind: "barrel" }, true, false),
      { id: "dampod", a: barrelEnd, b: pin2, r: 0.8, kind: "arm" },
    ],
    rocker: [piv, pin1, pin2],
    angle: R.th,
    damper: len,
  };
}

// a slender rod as two strokes: a dark body and a paper core, so it reads as an outlined tube
export function rodMarkup(seg, at, scale) {
  const a = at(seg.a);
  const b = at(seg.b);
  const w = Math.max(1.1, seg.r * 2 * scale);
  const d = `M${a[0].toFixed(1)} ${a[1].toFixed(1)}L${b[0].toFixed(1)} ${b[1].toFixed(1)}`;
  return `<path class="rod-edge" d="${d}" style="stroke-width:${(w + 0.9).toFixed(2)}"/><path class="rod-core" d="${d}" style="stroke-width:${w.toFixed(2)}"/>`;
}
export function rockerMarkup(pts, at) {
  const q = pts.map(at);
  return `<path class="rock-plate" d="M${q.map((p) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("L")}Z"/>`;
}

// the drag strut: from a load cell on a post to a ball on the car's rear structure; the ball sinks with the body
export const DRAG = { a: [-272, 0, 30], ball: [-227.8, 0, 30], r: 1.0 };
export function dragPose(h) {
  const b = [DRAG.ball[0], DRAG.ball[1], DRAG.ball[2] - h];
  return trimmed({ id: "strut", a: DRAG.a, b, r: DRAG.r, kind: "arm" }, false, true);
}

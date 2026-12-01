// Suspension and driveline: lugs and towers on the chassis, ball joints, wishbones, pushrods, rockers, dampers
// (drawn at rest here, redrawn by the live page as the body sinks), and the driveshafts to the rear wheels.
import { k, G, A } from "./kitx.mjs";
import { SPRUNG, FLOOR_Z, noseHalf } from "./car.mjs";
import { GB } from "./pu.mjs";
import { WHEELS } from "./wheeldyn.mjs";
import { cornerDef, cornerPose, rodMarkup, rockerMarkup, BALL, DRAG, dragPose } from "./linkage.mjs";
import { dialGauge } from "./rig.mjs";
import { PLATE_TOP } from "./layout.mjs";

export const CORNERS = WHEELS.map((w) => cornerDef({ key: w.key, side: w.side, axle: w.axle, x: w.x, y: w.y, z: w.z, h: w.w / 2 }, noseHalf));

export function susp(X) {
  const { at, S, Ln, Dots, box, ball, disc, annulus, turned, pipe, R, P, KS } = X;
  const O = (extra = {}) => ({ ...SPRUNG, ...extra });
  const SP = { piece: "sprung", move: SPRUNG.move };

  // driveline: output flanges on the gearbox; the half-shafts are drawn with the linkage, since they swing as the body sinks
  {
    const x = -171;
    disc("cv.near", G.frameAlong([x, 16, 22], [0, 1, 0]), 0, 1.2, 3.2, { tone: "mid" }, O({ sys: "pu", steps: 20 }));
    disc("cv.far", G.frameAlong([x, -16, 22], [0, -1, 0]), 0, 1.2, 3.2, { tone: "mid" }, O({ sys: "pu", steps: 20 }));
    disc("diff", G.frameAlong([x, -14.4, 22], [0, 1, 0]), 22.6, 28, 7.4, { tone: "mid", crease: "lo" }, O({ sys: "pu", steps: 40, bias: -0.05 }));
  }

  for (const c of CORNERS) {
    const s = c.side;
    // chassis mounts: lugs and a tower
    if (c.front) {
      for (const dx of [14, -14]) {
        const cx = c.x + dx;
        const hw = noseHalf(cx);
        const y0 = hw, y1 = hw + 2.4;
        box(`lug.${c.key}.${dx}`, [cx - 2, Math.min(s * y0, s * y1), 17], [cx + 2, Math.max(s * y0, s * y1), 35], { tone: "lo" }, O({ sys: "susp", r: 0.3 }));
      }
      box(`tower.${c.key}`, [c.x - 2, Math.min(s * c.tower.y0, s * c.tower.y1), c.tower.z0], [c.x + 2, Math.max(s * c.tower.y0, s * c.tower.y1), c.tower.top], { tone: "mid" }, O({ sys: "susp", r: 0.4 }));
    } else {
      for (const dx of [-14, 14]) {
        const cx = c.x + dx;
        box(`fin.${c.key}.${dx}`, [cx - 2, Math.min(s * 16, s * 18.4), FLOOR_Z], [cx + 2, Math.max(s * 16, s * 18.4), 41], { tone: "lo" }, O({ sys: "susp", r: 0.3 }));
      }
      box(`bar.${c.key}`, [c.x - 16, Math.min(s * 16, s * 18.4), 41], [c.x + 16, Math.max(s * 16, s * 18.4), 43], { tone: "lo" }, O({ sys: "susp", r: 0.2 }));
      box(`tower.${c.key}`, [c.x - 2, Math.min(s * c.tower.y0, s * c.tower.y1), c.tower.z0], [c.x + 2, Math.max(s * c.tower.y0, s * c.tower.y1), c.tower.top], { tone: "mid" }, O({ sys: "susp", r: 0.4 }));
    }
    // balls: on the chassis (they sink with it) and on the upright (they don't)
    for (const [nm, p] of [["up1", c.up1], ["up2", c.up2], ["lo1", c.lo1], ["lo2", c.lo2], ["D", c.D]]) ball(`ball.${c.key}.${nm}`, p, BALL, { tone: "hi" }, O({ sys: "susp", bias: 0.3 }));
    const uprightBalls = c.front ? [["ub", c.ub], ["lb", c.lb], ["pb", c.pb]] : [["ub", c.ub], ["lb", c.lb]];
    for (const [nm, p] of uprightBalls) ball(`ball.${c.key}.${nm}`, p, BALL, { tone: "hi" }, { sys: "susp", bias: 0.3 });

    // moving segments
    const pose = cornerPose(c, 0);
    for (const seg of pose.segs) {
      const mid = G.mul3(G.add3(seg.a, seg.b), 0.5);
      // trim each end to the ball it meets (rim on sphere)
      const dir = G.unit3(G.sub3(seg.b, seg.a));
      const off = Math.sqrt(Math.max(0, BALL * BALL - seg.r * seg.r));
      const a2 = seg.id === "barrel" ? seg.a : G.add3(seg.a, G.mul3(dir, off));
      const b2 = seg.id === "barrel" || seg.id === "dampod" ? seg.b : G.sub3(seg.b, G.mul3(dir, off));
      void a2; void b2;
      R.put({
        name: `${c.key}.${seg.id}`,
        at: mid,
        bias: 0.1,
        svg: `<g data-seg="${c.key}.${seg.id}">${rodMarkup(seg, at, KS)}</g>`,
        shapes: [R.solid(A.tube([seg.a, seg.b].map((p) => p), seg.r, { name: `${c.key}.${seg.id}`, round: [true, true] }))],
        sys: "susp",
      });
    }
    {
      const ys = pose.rocker.map((p) => p[1]), zs = pose.rocker.map((p) => p[2]);
      const x0 = pose.rocker[0][0];
      R.put({ name: `${c.key}.rocker`, at: pose.rocker[0], bias: 0.2, svg: `<g data-seg="${c.key}.rocker">${rockerMarkup(pose.rocker, at)}</g>`, shapes: [R.solid(A.box([x0 - 0.3, Math.min(...ys), Math.min(...zs)], [x0 + 0.3, Math.max(...ys), Math.max(...zs)], { name: `${c.key}.rocker` }))], sys: "susp" });
    }
  }
  void turned; void S; void Ln; void P;

  // the drag strut, its load cell, its post and its dial
  {
    box("strutpost", [-286, -6, PLATE_TOP], [-278, 6, 44], { tone: "mid" }, { sys: "rig", r: 1, steps: 3, bevel: 0.4, extra: Dots([at([-282, -4, 44]), at([-282, 4, 44])], { size: 0.45, tone: "hi" }) });
    disc("strut.loadcell", G.frameOf([-278, 0, 30], [1, 0, 0], [0, 1, 0], [0, 0, 1]), 0, 6, 4, { tone: "hi", crease: "lo" }, { sys: "rig", steps: 24 });
    ball("ball.strut", DRAG.ball, BALL, { tone: "hi" }, O({ sys: "rig", bias: 0.3 }));
    const seg = dragPose(0);
    R.put({ name: "strut.rod", at: G.mul3(G.add3(seg.a, seg.b), 0.5), bias: 0.1, svg: `<g data-seg="drag.strut">${rodMarkup(seg, at, KS)}</g>`, shapes: [R.solid(A.tube([seg.a, seg.b], seg.r, { name: "strut.rod", round: [true, true] }))], sys: "rig" });
  }
}

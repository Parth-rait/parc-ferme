// The car's bodywork, laid out so every part rests flush on what holds it: nose and tub, cockpit and driver, halo,
// floor and diffuser, the far sidepod, the near sidepod's tray and radiator, rear structure, wings.
// Everything here is sprung: it moves down with the body.
import { k, G, A } from "./kitx.mjs";
import { HEAVE_MAX } from "./layout.mjs";
import { WINGS, wingRings, wingSpans, undersideAt } from "./wings.mjs";

export const SPRUNG = { piece: "sprung", move: [0, 0, -HEAVE_MAX] };
export const FLOOR_Z = 5.6; // the top of the floor plank: the body's datum

// the nose and front tub: x, half-width, bottom, top
export const NOSE = [
  [248, 3, 18.6, 25.2], [236, 4, 17, 26], [226, 7, 15.5, 28.5], [212, 11, 14, 33], [196, 14, 12.7, 37.5], [180, 16, 11.5, 42],
  [160, 18, 9.5, 46.5], [140, 19.6, 7, 50.5], [118, 21, FLOOR_Z, 56.5],
];
const lerp = (a, b, t) => a + (b - a) * t;
function noseAt(x, col) {
  for (let i = 0; i < NOSE.length - 1; i++) {
    const [xa, ...a] = NOSE[i];
    const [xb, ...b] = NOSE[i + 1];
    if (x <= xa && x >= xb) return lerp(a[col], b[col], (xa - x) / (xa - xb));
  }
  return NaN;
}
export const noseHalf = (x) => noseAt(x, 0);
export const noseBottom = (x) => noseAt(x, 1);
export const noseTop = (x) => noseAt(x, 2);

// an eight-sided section in the y,z plane at station x
export function ring(x, hw, z0, z1, { c = 0.34, yc = 0 } = {}) {
  const h = z1 - z0;
  const cb = Math.min(hw, h / 2) * c;
  const ct = Math.min(hw, h / 2) * c * 1.15;
  return [
    [x, yc - hw + cb, z0], [x, yc + hw - cb, z0], [x, yc + hw, z0 + cb], [x, yc + hw, z1 - ct],
    [x, yc + hw - ct, z1], [x, yc - hw + ct, z1], [x, yc - hw, z1 - ct], [x, yc - hw, z0 + cb],
  ];
}

export function body(X) {
  const { at, Ln, Dots, box, plan, loft, side, ball, rod, R, P } = X;
  const O = (extra = {}) => ({ ...SPRUNG, ...extra });
  const Z0 = FLOOR_Z;

  // ---- nose and front tub ------------------------------------------------------------------------------
  loft("nose", NOSE.map(([x, hw, z0, z1]) => ring(x, hw, z0, z1)), { tone: "hi" }, O({ sys: "chassis", slices: 4, extra: Ln(k.pathOf(NOSE.map(([x, , z0, z1]) => at([x, 0, z1]))), { tone: "faint" }) }));

  // ---- cockpit: scuttle, two walls, a floor, a rear bulkhead -----------------------------------------------
  box("scuttle", [104, -25, Z0], [118, 25, 56.5], { tone: "mid" }, O({ sys: "chassis", r: 1.6, steps: 3, bevel: 0.5 }));
  {
    const faceY = 25.02;
    const wallExtra = (yy) => {
      const p3 = (pts, closed = false) => k.pathOf(pts.map((p) => at(p)), closed);
      const plate = [[44, yy, 27], [66, yy, 27], [66, yy, 37], [44, yy, 37]];
      const dotsAt = [];
      for (let x = 26; x <= 98; x += 8) dotsAt.push(at([x, yy, 52.6]), at([x, yy, 10.6]));
      return (
        Ln(p3([[18, yy, 44], [104, yy, 44]]), { tone: "faint" }) +
        Ln(p3(plate, true), { tone: "lo" }) +
        Ln([30, 22, 26].map((w, i) => p3([[47, yy, 34.2 - i * 2.8], [47 + w * 0.6, yy, 34.2 - i * 2.8]])).join(""), { tone: "lo", free: true }) +
        Dots(dotsAt, { size: 0.45, tone: "mid" })
      );
    };
    box("tub.wall.l", [18, 21, Z0], [104, 25, 56.5], { tone: "hi", crease: "lo" }, O({ sys: "chassis", r: 1.2, steps: 3, bevel: 0.5, extra: wallExtra(faceY) }));
    box("tub.wall.r", [18, -25, Z0], [104, -21, 56.5], { tone: "hi", crease: "lo" }, O({ sys: "chassis", r: 1.2, steps: 3, bevel: 0.5 }));
  }
  box("cockpit.floor", [18, -21, Z0], [104, 21, 7.6], { tone: "lo" }, O({ sys: "chassis", r: 0.4 }));
  box("tub.bulkhead", [12, -25, Z0], [18, 25, 62], { tone: "mid" }, O({ sys: "chassis", r: 1.2, steps: 3 }));

  // ---- the driver: a seat, a torso, a helmet on a headrest, a wheel on its column ---------------------------
  box("seat", [18, -14, 7.6], [26, 14, 40], { tone: "lo" }, O({ sys: "chassis", r: 2, steps: 3 }));
  loft("driver.torso", [
    [[26, -13, 7.6], [46, -13, 7.6], [46, 13, 7.6], [26, 13, 7.6]],
    [[26, -13, 52], [40, -13, 52], [40, 13, 52], [26, 13, 52]],
  ], { tone: "mid" }, O({ sys: "chassis" }));
  box("headrest", [18, -9, 52], [26, 9, 66], { tone: "lo" }, O({ sys: "chassis", r: 2, steps: 3 }));
  {
    const visor = [];
    for (let i = 0; i < 24; i++) {
      const t = (i / 24) * Math.PI * 2;
      const ph = Math.cos(t) * 0.62;
      const th = Math.sin(t) * 0.26;
      visor.push([38 + 12 * Math.cos(th) * Math.cos(ph), 12 * Math.cos(th) * Math.sin(ph), 64 + 12 * Math.sin(th)]);
    }
    ball("helmet", [38, 0, 64], 12, { tone: "hi" }, O({ sys: "chassis", bias: 0.2, extra: Ln(k.pathOf(visor.map(at), true), { tone: "lo" }) }));
  }
  rod("steering.column", [104, 0, 44], [92, 0, 44], 1.2, { tone: "mid" }, O({ sys: "susp", bias: 0.1 }));
  box("steering.wheel", [88, -12, 38], [92, 12, 50], { tone: "hi" }, O({ sys: "susp", r: 3, steps: 4, bias: 0.15 }));

  // ---- halo -----------------------------------------------------------------------------------------------------
  {
    const hp = (name, pts, flange) => X.pipe(name, pts, 1.7, { tone: "hi", bend: 7, maxLength: 10, piece: "sprung", move: SPRUNG.move, sys: "chassis", flange, ends: [false, false] });
    box("halo.pillar.foot", [100, -4, 56.5], [108, 4, 58.5], { tone: "lo" }, O({ sys: "chassis", r: 0.8, steps: 3 }));
    ball("halo.joint", [86, 0, 92], 2.6, { tone: "hi" }, O({ sys: "chassis" }));
    const off = Math.sqrt(2.6 * 2.6 - 1.7 * 1.7);
    {
      const prev = [94, 0, 88];
      const d = G.unit3(G.sub3([86, 0, 92], prev));
      hp("halo.pillar", [[104, 0, 58.5], [104, 0, 74], prev, G.sub3([86, 0, 92], G.mul3(d, off))], [true, false]);
    }
    for (const s of [1, -1]) {
      box(`halo.foot${s}`, [18, s > 0 ? 19.5 : -26.5, 56.5], [26, s > 0 ? 26.5 : -19.5, 58.5], { tone: "lo" }, O({ sys: "chassis", r: 0.8, steps: 3 }));
      const t = G.unit3([-10, s * 9, -1]);
      hp(`halo.arm${s}`, [[86 + t[0] * off, t[1] * off, 92 + t[2] * off], [74, s * 11, 90], [48, s * 22, 86], [22, s * 23, 78], [22, s * 23, 58.5]], [false, true]);
    }
  }

  // ---- floor plank, edge fences, diffuser --------------------------------------------------------------------
  {
    const ringFloor = [[126, 30], [70, 60], [-128, 60], [-200, 56], [-200, -56], [-128, -60], [70, -60], [126, -30]];
    plan("floor", ringFloor, 4, Z0, { tone: "lo" }, O({ sys: "aero", bias: -0.2 }));
    box("floor.fence.l", [-196, 54.4, Z0], [-136, 56, 9.5], { tone: "lo" }, O({ sys: "aero", r: 0.3 }));
    box("floor.fence.r", [-196, -56, Z0], [-136, -54.4, 9.5], { tone: "lo" }, O({ sys: "aero", r: 0.3 }));
    const slope = 20 / 46;
    loft("diffuser", [
      [[-200, -56, 4], [-200, 56, 4], [-200, 56, Z0], [-200, -56, Z0]],
      [[-246, -44, 4 + 46 * slope], [-246, 44, 4 + 46 * slope], [-246, 44, Z0 + 46 * slope], [-246, -44, Z0 + 46 * slope]],
    ], { tone: "mid" }, O({ sys: "aero", shapes: [(() => { const L = Math.hypot(46, 20); const d = [-46 / L, 0, 20 / L]; return A.orientedBox([-223, 0, 4 + 23 * slope + 0.8], [d, [0, 1, 0], [-d[2], 0, d[0]]], [L / 2, 50, 0.8]); })()] }));
    for (const y of [-30, -15, 15, 30]) {
      side(`diffuser.strake${y}`, [[-200, Z0 + 0.1], [-246, Z0 + 46 * slope + 0.1], [-246, Z0 + 46 * slope + 4], [-200, Z0 + 4]], y - 0.5, y + 0.5, { tone: "lo" }, O({ sys: "aero", bias: 0.1 }));
    }
  }

  // ---- far sidepod (closed) and the near one cut away to a tray and a radiator ------------------------------
  {
    const st = [[100, 52], [70, 53], [20, 50], [-30, 42], [-70, 33], [-114, 26]];
    const outer = [58, 60, 58, 52, 42, 36];
    loft("sidepod.r", st.map(([x, z1], i) => ring(x, (outer[i] - 25) / 2, Z0, z1, { yc: -(25 + outer[i]) / 2, c: 0.3 })), { tone: "mid" }, O({ sys: "aero" }));
    box("sidepod.tray", [18, 25, Z0], [100, 60, 7.2], { tone: "lo" }, O({ sys: "aero", r: 1.2, steps: 3 }));
    const RAD = { x0: 52, x1: 60, y0: 29, y1: 56, z0: 7.2, z1: 40 };
    box("radiator.core", [RAD.x0, RAD.y0, RAD.z0], [RAD.x1, RAD.y1, RAD.z1], { tone: "mid" }, O({
      sys: "aero", r: 0.5, steps: 2,
      extra: Ln(Array.from({ length: 12 }, (_, i) => k.lineOnTop([RAD.x1, RAD.y0], [RAD.x1, RAD.y1], RAD.z0 + 2.2 + i * 2.6, P)).join(""), { tone: "faint" }),
    }));
    for (const [nm, y0, y1] of [["a", RAD.y0 - 3, RAD.y0], ["b", RAD.y1, RAD.y1 + 3]]) box(`radiator.tank.${nm}`, [RAD.x0, y0, RAD.z0], [RAD.x1, y1, RAD.z1], { tone: "lo" }, O({ sys: "aero", r: 0.6, steps: 2 }));
  }

  // ---- rear structure: a crash structure behind the gearbox, carrying the wing pylon ----------------------------------
  loft("crash.rear", [ring(-196, 14, 12, 50, { c: 0.2 }), ring(-226, 9, 22, 50, { c: 0.2 })], { tone: "mid" }, O({ sys: "chassis" }));
  box("airbox", [-6, -14, 62], [16, 14, 90], { tone: "hi" }, O({ sys: "chassis", r: 6, steps: 5, bevel: 0.6 }));
  loft("airbox.rear", [ring(-6, 14, 62, 90, { c: 0.3 }), ring(-24, 12.5, 62, 86, { c: 0.3 }), ring(-38, 9, 62, 74, { c: 0.3 })], { tone: "hi" }, O({ sys: "chassis" }));
  {
    const lip = [];
    for (let i = 0; i < 28; i++) { const t = (i / 28) * Math.PI * 2; lip.push([16, 7.6 * Math.cos(t), 76 + 10 * Math.sin(t)]); }
    R.put({ name: "airbox.mouth", at: [16, 0, 76], bias: 0.5, svg: Ln(k.pathOf(lip.map(at), true), { tone: "lo" }), shapes: [R.solid(A.slab({ x: 16, y: -7.6, w: 0.1, d: 15.2, r: 0.05 }, 66, 20, { name: "airbox.mouth" }, 2))], ...SPRUNG, sys: "chassis" });
  }

  // ---- the rear wing ---------------------------------------------------------------------------------------------------
  const RM = WINGS[0];
  side("rw.pylon", [[-226, 50], [-214, 50], [-214, undersideAt(RM, -214)], [-226, undersideAt(RM, -226)]], -1.4, 1.4, { tone: "mid" }, O({ sys: "aero" }));
  for (const s of [1, -1]) {
    {
      const yy = s > 0 ? 49.62 : -49.62;
      const slot = (x0, x1, z0, z1) => k.pathOf([[x0, yy, z0], [x1, yy, z0], [x1, yy, z1], [x0, yy, z1]].map((p) => at(p)), true);
      side(`rw.endplate${s}`, [[-208, 30], [-262, 34], [-264, 106], [-210, 98]], s > 0 ? 48 : -49.6, s > 0 ? 49.6 : -48, { tone: "mid" }, O({ sys: "aero", bias: 0.2, extra: Ln([slot(-222, -250, 94, 99), slot(-224, -252, 60, 64), slot(-224, -252, 52, 56)].join(""), { tone: "faint" }) }));
    }
  }
  const wingStatic = (el, angle, name) => { for (const [i, span] of wingSpans(el).entries()) loft(`${name}.${i}`, wingRings(el, angle, span), { tone: "hi" }, O({ sys: "aero" })); };
  wingStatic(WINGS[0], WINGS[0].fixed, "rw.main");
  wingStatic(WINGS[2], WINGS[2].fixed, "rw.beam");
  for (const [i, span] of wingSpans(WINGS[1]).entries()) loft(`rw.flap.${i}`, wingRings(WINGS[1], WINGS[1].z, span), { tone: "hi" }, O({ sys: "aero", wrap: `data-wing="r-flap" data-span="${i}"`, bias: 0.15 }));

  // ---- the front wing -----------------------------------------------------------------------------------------------------
  for (const s of [1, -1]) {
    side(`fw.endplate${s}`, [[266, 4.6], [214, 4.6], [212, 28], [262, 24]], s > 0 ? 86 : -87.6, s > 0 ? 87.6 : -86, { tone: "mid" }, O({ sys: "aero", bias: 0.2 }));
    box(`fw.footplate${s}`, [214, s > 0 ? 87.6 : -93, 4.6], [266, s > 0 ? 93 : -87.6, 6], { tone: "lo" }, O({ sys: "aero", r: 0.4 }));
  }
  side("fw.pylon", [[242, 10.1], [246, 10.1], [246, noseBottom(246)], [242, noseBottom(242)]], -1.8, 1.8, { tone: "mid" }, O({ sys: "aero" }));
  wingStatic(WINGS[3], WINGS[3].fixed, "fw.main");
  for (const idx of [4, 5]) for (const [i, span] of wingSpans(WINGS[idx]).entries()) loft(`${WINGS[idx].id}.${i}`, wingRings(WINGS[idx], WINGS[idx].z, span), { tone: "hi" }, O({ sys: "aero", wrap: `data-wing="${WINGS[idx].id}" data-span="${i}"` }));
}

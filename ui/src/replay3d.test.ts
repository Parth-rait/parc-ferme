// The 3D replay's geometry (D78): no WebGL, no browser. Outline rows to scene points, a car at the height of the
// nearest outline point, a trail cut from measured samples, and the two camera frames.
import { describe, expect, test } from "vitest";
import {
  FOV_3D,
  SCENE_SPAN,
  TILT_ELEVATION,
  TRAIL_WINDOW_S,
  Z_EXAGGERATION,
  buildOutlineModel,
  cameraPose,
  carScenePoint,
  nearestOutlineHeight,
  outlineColumns,
  scenePoint,
  trailRuns,
  webglAvailable,
  SECTOR_COLOURS,
  SECTORLESS_COLOUR,
  controlPoints,
  fitDistance,
  labelOrder,
  labelsOverlap,
  layoutFrame,
  pitLaneScenePoints,
  sectorBreaks,
  sectorColourIndex,
  validSectorEnds,
  viewDirection,
  EL_3D,
  FINISH_LIFT,
  finishLinePoint,
} from "./replay3d";
import {
  kerbRuns,
  leftNormal,
  lineAcross,
  resampleClosed,
  resampleOpen,
  sideOf,
  sideOfTrack,
  signedCurvature,
  smoothClosed,
  straightAround,
  terrainGrid,
  terrainSample,
} from "./scene/trackgeom";
import type { TrailCar } from "./trail";

// a 400 m by 200 m rectangle of five samples, climbing 10 m from the first to the last
const XYZ = ["x_m", "y_m", "z_m"];
const RING3: number[][] = [
  [1000, 500, 20],
  [1400, 500, 22],
  [1400, 700, 25],
  [1000, 700, 28],
  [1000, 520, 30],
];
const RING2: number[][] = RING3.map((r) => [r[0], r[1]]);

function car(t: number[], x: number[], y: number[], gaps: number[] = []): TrailCar {
  return { driver: "AAA", t, x, y, gaps: new Set(gaps) };
}

describe("outline columns", () => {
  test("named columns are found by name, an unnamed three-value row by position, a two-column store has no z", () => {
    expect(outlineColumns(["x_m", "y_m", "z_m"])).toEqual({ x: 0, y: 1, z: 2 });
    expect(outlineColumns(["y_m", "x_m", "z_m"])).toEqual({ x: 1, y: 0, z: 2 });
    expect(outlineColumns(["x_m", "y_m"]).z).toBe(-1);
    expect(outlineColumns(undefined).z).toBe(2);
  });
});

describe("outline model: centring, scaling and height", () => {
  test("the longest side is SCENE_SPAN wide and the outline is centred on its bounding box", () => {
    const m = buildOutlineModel(RING3, XYZ)!;
    expect(m.count).toBe(5);
    expect(m.scale).toBeCloseTo(SCENE_SPAN / 400, 10); // x spans 400 m, y spans 200 m
    const xs = m.points.map((p) => p[0]);
    const zs = m.points.map((p) => p[2]);
    expect(Math.min(...xs)).toBeCloseTo(-SCENE_SPAN / 2, 8);
    expect(Math.max(...xs)).toBeCloseTo(SCENE_SPAN / 2, 8);
    expect((Math.min(...zs) + Math.max(...zs)) / 2).toBeCloseTo(0, 8); // y is centred too
    expect(m.centre).toEqual({ x: 1200, y: 600 });
    expect(m.radius).toBeGreaterThan(SCENE_SPAN / 2 - 1e-6);
  });

  test("the map's +y is the scene's -z, so a straight-down camera shows the map the right way up", () => {
    const m = buildOutlineModel(RING3, XYZ)!;
    const south = m.points[0]; // y 500
    const north = m.points[3]; // y 700
    expect(north[2]).toBeLessThan(south[2]);
  });

  test("with a z column the height is exaggerated from the lowest point; the lowest sits at zero", () => {
    const m = buildOutlineModel(RING3, XYZ)!;
    expect(m.hasHeight).toBe(true);
    expect(m.zBase).toBe(20);
    expect(m.points[0][1]).toBe(0);
    expect(m.points[4][1]).toBeCloseTo(10 * m.scale * Z_EXAGGERATION, 10);
    expect(m.height).toBeCloseTo(10 * m.scale * Z_EXAGGERATION, 10);
    expect(m.points.map((p) => p[1])).toEqual([...m.points.map((p) => p[1])].sort((a, b) => a - b)); // it climbs
  });

  test("without a z column the track is flat and says so", () => {
    const m = buildOutlineModel(RING2, ["x_m", "y_m"])!;
    expect(m.hasHeight).toBe(false);
    expect(m.height).toBe(0);
    expect(m.points.every((p) => p[1] === 0)).toBe(true);
    // the same horizontal layout as with height
    const m3 = buildOutlineModel(RING3, XYZ)!;
    expect(m.points.map((p) => [p[0], p[2]])).toEqual(m3.points.map((p) => [p[0], p[2]]));
  });

  test("a store with a z column that is not finite on every row is drawn flat rather than guessed", () => {
    const rows = [...RING3.map((r) => [...r])];
    rows[2][2] = Number.NaN;
    const m = buildOutlineModel(rows, XYZ)!;
    expect(m.hasHeight).toBe(false);
    expect(m.points.every((p) => p[1] === 0)).toBe(true);
  });

  test("rows with a missing x or y are dropped; fewer than two usable rows is no outline", () => {
    expect(buildOutlineModel([[1, 2, 3]], XYZ)).toBeNull();
    expect(buildOutlineModel([], XYZ)).toBeNull();
    expect(buildOutlineModel(null, XYZ)).toBeNull();
    const m = buildOutlineModel([[0, 0, 1], [Number.NaN, 5, 1], [10, 0, 1], [10, 10, 1]], XYZ)!;
    expect(m.count).toBe(3);
  });

  test("a single repeated point does not divide by zero", () => {
    const m = buildOutlineModel([[5, 5, 1], [5, 5, 1]], XYZ)!;
    expect(Number.isFinite(m.scale)).toBe(true);
    expect(m.points.every((p) => p.every(Number.isFinite))).toBe(true);
  });
});

describe("a car at the height of the nearest outline point", () => {
  const m = buildOutlineModel(RING3, XYZ)!;

  test("a car on or near an outline point takes that point's height", () => {
    expect(nearestOutlineHeight(m, 1400, 700)).toBe(m.points[2][1]);
    expect(nearestOutlineHeight(m, 1010, 705)).toBe(m.points[3][1]); // nearest to (1000, 700)
    expect(nearestOutlineHeight(m, 990, 515)).toBe(m.points[4][1]); // nearest to (1000, 520)
  });

  test("a car's scene point is its map point centred and scaled, at that height", () => {
    const p = carScenePoint(m, 1400, 500);
    expect(p[0]).toBeCloseTo((1400 - 1200) * m.scale, 10);
    expect(p[2]).toBeCloseTo(-(500 - 600) * m.scale, 10);
    expect(p[1]).toBe(m.points[1][1]);
    expect(p).toEqual(scenePoint(m, 1400, 500, m.points[1][1]));
  });

  test("on a flat outline every car is at height zero", () => {
    const flat = buildOutlineModel(RING2, ["x_m", "y_m"])!;
    expect(nearestOutlineHeight(flat, 1400, 700)).toBe(0);
    expect(carScenePoint(flat, 1400, 700)[1]).toBe(0);
  });
});

describe("trail cut from the measured samples", () => {
  const t = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
  const x = t.map((v) => v * 10);
  const y = t.map(() => 0);

  test("at rest the trail is the last TRAIL_WINDOW_S seconds, oldest first, fading from 0 up to 1 at the car", () => {
    const [run] = trailRuns(car(t, x, y), null);
    const times = run.pts.map((p) => p.x / 10);
    expect(times[0]).toBe(12 - TRAIL_WINDOW_S);
    expect(times[times.length - 1]).toBe(12);
    expect(run.pts[0].u).toBeCloseTo(0, 10);
    expect(run.pts[run.pts.length - 1].u).toBe(1);
    const us = run.pts.map((p) => p.u);
    expect(us).toEqual([...us].sort((a, b) => a - b));
  });

  test("while the clock runs it stops at the clock: a sample after it is never in the trail", () => {
    const runs = trailRuns(car(t, x, y), 5.5);
    const last = runs[0].pts[runs[0].pts.length - 1];
    expect(last.x).toBeCloseTo(55, 10); // the display point between samples 5 and 6
    expect(runs[0].pts.every((p) => p.x <= 55 + 1e-9)).toBe(true);
  });

  test("a gap splits the trail into runs and is never joined", () => {
    const runs = trailRuns(car(t, x, y, [10]), null); // the step 9 -> 10 is a gap
    expect(runs.length).toBe(2);
    expect(runs[0].pts[runs[0].pts.length - 1].x).toBe(90);
    expect(runs[1].pts[0].x).toBe(100);
  });

  test("a clock inside a gap holds the car and adds no display point", () => {
    const c = car(t, x, y, [10]);
    const runs = trailRuns(c, 9.5);
    const all = runs.flatMap((r) => r.pts);
    expect(all.every((p) => p.x <= 90)).toBe(true);
  });

  test("the clock before the first sample, or no samples, gives no trail", () => {
    expect(trailRuns(car(t, x, y), -5)).toEqual([]);
    expect(trailRuns(car([], [], []), 3)).toEqual([]);
  });

  test("a clock past the last sample is the same as at rest", () => {
    expect(trailRuns(car(t, x, y), 99)).toEqual(trailRuns(car(t, x, y), null));
  });
});

describe("camera frames", () => {
  const m = buildOutlineModel(RING3, XYZ)!;
  const dist = (a: number[], b: number[]) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

  test("the plan view stands straight above the middle of the outline, looking down", () => {
    const p = cameraPose(m, "plan", 1.6);
    expect(p.target).toEqual([0, 0, 0]);
    expect(p.position[0]).toBeCloseTo(0, 6);
    expect(p.position[1]).toBeGreaterThan(m.radius);
    expect(Math.abs(p.position[2])).toBeLessThan(p.position[1] * 0.01); // almost exactly overhead, so "up" is defined
    expect(p.position[2]).toBeGreaterThan(0); // and the top of the screen is the map's +y
  });

  test("the tilted view stands off to one side and above, at the tilt elevation", () => {
    const p = cameraPose(m, "3d", 1.6);
    const d = dist(p.position, p.target);
    expect(Math.asin((p.position[1] - p.target[1]) / d)).toBeCloseTo(TILT_ELEVATION, 8);
    expect(p.fov).toBe(FOV_3D);
    expect(Math.hypot(p.position[0], p.position[2])).toBeGreaterThan(m.radius * 0.5);
    expect(p.target[1]).toBeLessThanOrEqual(m.height);
  });

  test("both frames keep the whole outline in view: the camera backs off on a narrow canvas", () => {
    for (const view of ["3d", "plan"] as const) {
      const wide = dist(cameraPose(m, view, 2).position, cameraPose(m, view, 2).target);
      const narrow = dist(cameraPose(m, view, 0.5).position, cameraPose(m, view, 0.5).target);
      expect(narrow).toBeGreaterThan(wide);
    }
  });

  test("near and far planes enclose the scene", () => {
    for (const view of ["3d", "plan"] as const) {
      const p = cameraPose(m, view, 1.6);
      const d = dist(p.position, p.target);
      expect(p.near).toBeLessThan(d - m.radius);
      expect(p.far).toBeGreaterThan(d + m.radius);
    }
  });

  test("with no outline yet it frames a default area, and a nonsense aspect does not give NaN", () => {
    for (const view of ["3d", "plan"] as const) {
      for (const aspect of [0, Number.NaN, -3, 1.5]) {
        const p = cameraPose(null, view, aspect);
        expect([...p.position, ...p.target, p.near, p.far].every(Number.isFinite)).toBe(true);
      }
    }
  });
});

describe("WebGL check", () => {
  test("is false where there is no DOM (these tests), so the 2D map is used", () => {
    expect(webglAvailable()).toBe(false);
  });
});

describe("sector colours by row index", () => {
  test("sector 1 ends at ends[0], sector 2 at ends[1]; no marks is one colour", () => {
    const ends: [number, number] = [10, 25];
    expect([0, 9, 10, 24, 25, 99].map((i) => sectorColourIndex(i, ends))).toEqual([0, 0, 1, 1, 2, 2]);
    expect(sectorColourIndex(50, null)).toBe(0);
    expect(SECTOR_COLOURS).toEqual(["#93a6ff", "#e0405f", "#5fc795"]);
    expect(SECTORLESS_COLOUR).toBe(SECTOR_COLOURS[0]);
  });

  test("ends must be two finite ascending rows", () => {
    expect(validSectorEnds([2, 5])).toEqual([2, 5]);
    expect(validSectorEnds([5, 2])).toBeNull();
    expect(validSectorEnds([NaN, 2])).toBeNull();
    expect(validSectorEnds(null)).toBeNull();
    expect(validSectorEnds([1])).toBeNull();
  });

  test("the API's row numbers are found among control points even when rows were dropped", () => {
    // row 1 has no finite y, so it is dropped: kept points come from rows 0, 2, 3, 4, 5, 6
    const rows: number[][] = [[0, 0], [5, NaN], [100, 0], [200, 100], [100, 200], [0, 100], [0, 50]];
    const m = buildOutlineModel(rows, ["x_m", "y_m"])!;
    expect(Array.from(m.sourceRows)).toEqual([0, 2, 3, 4, 5, 6]);
    const ctrl = controlPoints(m);
    expect(ctrl.rows).toEqual([0, 1, 2, 3, 4, 5]);
    expect(sectorBreaks(m, ctrl.rows, [3, 5])).toEqual([2, 4]); // API row 3 is the third kept point
    expect(sectorBreaks(m, ctrl.rows, null)).toBeNull();
    expect(sectorBreaks(m, ctrl.rows, [4, 2])).toBeNull();
  });

  test("control points drop repeats and a closing point equal to the first", () => {
    const rows: number[][] = [[0, 0], [0, 0], [100, 0], [100, 100], [0, 0]];
    const m = buildOutlineModel(rows, ["x_m", "y_m"])!;
    const ctrl = controlPoints(m);
    expect(ctrl.pts).toHaveLength(3);
    expect(ctrl.rows).toEqual([0, 2, 3]);
  });
});

describe("pit lane polyline mapping", () => {
  const m = buildOutlineModel(RING3, XYZ)!;

  test("rows map into the outline's scene space; own z is exaggerated from the outline's base", () => {
    const pts = pitLaneScenePoints(m, { columns: XYZ, values: [[1000, 500, 20], [1400, 500, 30]] })!;
    expect(pts).toHaveLength(2);
    expect(pts[0]).toEqual(scenePoint(m, 1000, 500, 0));
    expect(pts[1][1]).toBeCloseTo(10 * m.scale * Z_EXAGGERATION, 10);
    expect(pts[1][0]).toBeCloseTo(SCENE_SPAN / 2, 8);
  });

  test("a row without z takes the height of the nearest outline point; a flat outline stays flat", () => {
    const pts = pitLaneScenePoints(m, { columns: ["x_m", "y_m"], values: [[1000, 500], [1400, 500]] })!;
    expect(pts[0][1]).toBe(nearestOutlineHeight(m, 1000, 500));
    expect(pts[1][1]).toBe(nearestOutlineHeight(m, 1400, 500));
    const flat = buildOutlineModel(RING2, ["x_m", "y_m"])!;
    expect(pitLaneScenePoints(flat, { columns: XYZ, values: [[1000, 500, 99], [1400, 500, 99]] })!.every((p) => p[1] === 0)).toBe(true);
  });

  test("absent, null or too short means no pit lane; unusable rows are skipped", () => {
    expect(pitLaneScenePoints(m, null)).toBeNull();
    expect(pitLaneScenePoints(m, undefined)).toBeNull();
    expect(pitLaneScenePoints(m, { columns: XYZ, values: [[1000, 500, 20]] })).toBeNull();
    expect(pitLaneScenePoints(m, { columns: XYZ, values: [[1000, 500, 20], [NaN, 1, 1], [1100, 500, 21]] })).toHaveLength(2);
  });
});

describe("framing inside insets", () => {
  test("a full stage fits 85% of the free rectangle and centres the circuit in it", () => {
    const none = layoutFrame({ mode: "full", insetLeft: 0, insetRight: 0, insetTop: 0, insetBottom: 0 }, 1000, 600);
    expect(none.mx).toBeCloseTo(0.85, 10);
    expect(none.my).toBeCloseTo(0.85, 10);
    expect(none.shift).toEqual({ x: 0, y: 0 });
    const f = layoutFrame({ mode: "full", insetLeft: 300, insetRight: 0, insetTop: 100, insetBottom: 0 }, 1000, 600);
    expect(f.mx).toBeCloseTo(0.85 * 0.7, 10);
    expect(f.my).toBeCloseTo(0.85 * (500 / 600), 10);
    expect(f.shift.x).toBeCloseTo((300 + 350 - 500) / 1000, 10); // the free rectangle's centre is right of the canvas centre
    expect(f.shift.y).toBeCloseTo((100 + 250 - 300) / 600, 10);
  });

  test("a mini stage uses the whole canvas and ignores insets", () => {
    const f = layoutFrame({ mode: "mini", insetLeft: 300, insetRight: 10, insetTop: 50, insetBottom: 5 }, 380, 250);
    expect(f.shift).toEqual({ x: 0, y: 0 });
    expect(f.mx).toBeGreaterThan(0.85);
  });

  test("a smaller allowed share needs a bigger distance; a wider canvas a smaller one", () => {
    const m = buildOutlineModel(RING3, XYZ)!;
    const dir = viewDirection(0, EL_3D);
    const t: [number, number, number] = [0, 0, 0];
    const wide = fitDistance(m.points, t, dir, 1.8, 0.85, 0.85);
    const narrow = fitDistance(m.points, t, dir, 1.8, 0.6, 0.85);
    expect(narrow).toBeGreaterThan(wide);
    expect(fitDistance(m.points, t, dir, 3, 0.85, 0.85)).toBeLessThan(wide);
    expect(wide).toBeGreaterThan(0);
  });

  test("the view direction is a unit vector at the given elevation", () => {
    const d = viewDirection(0.7, EL_3D);
    expect(Math.hypot(...d)).toBeCloseTo(1, 10);
    expect(d[1]).toBeCloseTo(Math.sin(EL_3D), 10);
  });
});

describe("labels", () => {
  test("order: pinned, then hovered, then tower order, then the rest, once each", () => {
    expect(labelOrder(["A", "B", "C"], ["C", "D", "A", "B"], "C", "B")).toEqual(["C", "B", "A", "D"]);
    expect(labelOrder([], ["X"], null, null)).toEqual(["X"]);
  });

  test("two boxes collide when they overlap with the padding", () => {
    const a = { x: 0, y: 0, w: 50, h: 18 };
    expect(labelsOverlap(a, { x: 40, y: 10, w: 50, h: 18 }, 3)).toBe(true);
    expect(labelsOverlap(a, { x: 52, y: 0, w: 50, h: 18 }, 3)).toBe(true); // 2px apart, inside the 3px air
    expect(labelsOverlap(a, { x: 54, y: 0, w: 50, h: 18 }, 3)).toBe(false);
    expect(labelsOverlap(a, { x: 0, y: 30, w: 50, h: 18 }, 3)).toBe(false);
  });
});

describe("finish line point", () => {
  test("null for an empty or one-point model", () => {
    const one = buildOutlineModel(RING3, XYZ)!;
    expect(finishLinePoint({ ...one, count: 0 })).toBeNull();
    expect(finishLinePoint({ ...one, count: 1 })).toBeNull();
  });

  test("the scene position of the last outline row, lifted slightly above the track", () => {
    const m = buildOutlineModel(RING3, XYZ)!;
    const last = m.count - 1;
    const got = finishLinePoint(m)!;
    const want = scenePoint(m, m.xs[last], m.ys[last], m.ySceneOf[last] + FINISH_LIFT);
    expect(got).toEqual(want);
    expect(got[1]).toBeGreaterThan(m.ySceneOf[last]);
    expect(got[1] - m.ySceneOf[last]).toBeLessThan(2);
  });
});

// ---- the scenery's geometry (scene/trackgeom.ts): pure, drawn only ----
type V3 = [number, number, number];
/** A square of side s, travelled anticlockwise on the map (left turns): scene z is minus the map's y. */
const square = (s: number): V3[] => [
  [0, 0, 0],
  [s, 0, 0],
  [s, 0, -s],
  [0, 0, -s],
];
/** A circle of radius r, anticlockwise on the map (left turns) when `dir` is 1. */
const circle = (r: number, n: number, dir = 1): V3[] =>
  Array.from({ length: n }, (_, i) => [r * Math.cos((2 * Math.PI * i) / n), 0, -dir * r * Math.sin((2 * Math.PI * i) / n)] as V3);

describe("road centreline spline", () => {
  test("a closed spline is resampled evenly, passes through the control points and runs u along them", () => {
    const ctrl = square(100);
    const r = resampleClosed(ctrl, 4);
    const n = r.pts.length;
    const gap = (i: number) => Math.hypot(r.pts[i][0] - r.pts[(i + 1) % n][0], r.pts[i][2] - r.pts[(i + 1) % n][2]);
    const gaps = r.pts.map((_, i) => gap(i));
    expect(Math.max(...gaps) / Math.min(...gaps)).toBeLessThan(1.05);
    expect(r.length).toBeGreaterThan(400); // longer than the polygon: the corners are rounded outwards
    expect(r.length).toBeLessThan(460);
    for (const c of ctrl) expect(Math.min(...r.pts.map((p) => Math.hypot(p[0] - c[0], p[2] - c[2])))).toBeLessThan(4);
    expect(r.u[0]).toBe(0);
    for (let i = 1; i < n; i++) expect(r.u[i]).toBeGreaterThan(r.u[i - 1]);
    expect(r.u[n - 1]).toBeLessThan(ctrl.length);
  });

  test("the curve is smooth: no resampled point turns sharply, unlike the polygon's right angles", () => {
    const turn = signedCurvature(resampleClosed(square(100), 4).pts).map((k) => Math.abs(k) * 4);
    expect(Math.max(...turn)).toBeLessThan(0.5);
  });

  test("fewer than three control points come back unchanged; an open line keeps its ends", () => {
    expect(resampleClosed([[0, 0, 0], [1, 0, 0]], 0.1).pts).toEqual([[0, 0, 0], [1, 0, 0]]);
    const o = resampleOpen([[0, 0, 0], [10, 2, 0]], 1);
    expect(o).toHaveLength(11);
    expect(o[0]).toEqual([0, 0, 0]);
    expect(o[10][0]).toBeCloseTo(10, 10);
    expect(o[5][1]).toBeCloseTo(1, 10);
  });
});

describe("curvature and kerbs", () => {
  test("a left-turning circle has curvature +1/r; the same circle the other way round has -1/r", () => {
    for (const k of signedCurvature(circle(50, 200))) expect(k).toBeCloseTo(1 / 50, 4);
    for (const k of signedCurvature(circle(50, 200, -1))) expect(k).toBeCloseTo(-1 / 50, 4);
    expect(smoothClosed([0, 3, 0, 0], 1)).toEqual([1, 1, 1, 0]);
  });

  test("tight corners become kerb runs on their inside, padded, one per corner and turn direction", () => {
    const c = [0, 0, 0, 0, 0.1, 0.1, 0.1, 0.1, 0.1, 0, 0, 0, 0, 0, -0.1, -0.1, -0.1, 0, 0, 0];
    expect(kerbRuns(c, 0.05)).toEqual([
      { start: 3, length: 7, side: 1 },
      { start: 13, length: 5, side: -1 },
    ]);
  });

  test("a run across the lap's start is one run; short ones go; small gaps close; an all-tight path has none", () => {
    const wrap = [0.2, 0.2, 0, 0, 0, 0, 0, 0, 0.2, 0.2];
    expect(kerbRuns(wrap, 0.1, { pad: 0 })).toEqual([{ start: 8, length: 4, side: 1 }]);
    expect(kerbRuns([0, 0, 0.2, 0.2, 0, 0, 0, 0], 0.1, { pad: 0 })).toEqual([]);
    expect(kerbRuns([0, 0.2, 0.2, 0, 0.2, 0.2, 0, 0, 0, 0], 0.1, { pad: 0 })).toEqual([{ start: 1, length: 5, side: 1 }]);
    expect(kerbRuns([0.2, 0.2, 0.2, 0.2], 0.1)).toEqual([]);
  });

  test("the straight around a point runs until the curvature rises", () => {
    const c = [0.3, 0, 0, 0, 0, 0.3, 0.3, 0.3];
    expect(straightAround(c, 2, 0.1, 10)).toEqual({ back: 1, fwd: 2 });
    expect(straightAround(c, 2, 0.1, 1)).toEqual({ back: 1, fwd: 1 });
  });
});

describe("ground height from the outline", () => {
  const line: V3[] = Array.from({ length: 41 }, (_, i) => [i - 20, 2 + i * 0.1, 0] as V3);
  const opts = { clearance: 0.1, rise: 0.3, relax: 12, base: 3 };

  test("at a sample the ground is that sample's height less the clearance", () => {
    const s = terrainSample(0, 0, line, opts);
    expect(s.d).toBeCloseTo(0, 10);
    expect(s.h).toBeCloseTo(4 - 0.1, 6);
  });

  test("next to the circuit it stays within rise x distance of the nearest sample; far away it relaxes to base", () => {
    for (const z of [0.5, 1, 2, 4]) {
      const s = terrainSample(5, z, line, opts);
      const yNear = 2 + 25 * 0.1;
      expect(Math.abs(s.h + opts.clearance - yNear)).toBeLessThanOrEqual(opts.rise * s.d + 1e-9);
    }
    expect(terrainSample(0, 80, line, opts).h).toBeCloseTo(opts.base - opts.clearance, 6);
  });

  test("a flat circuit gives a flat ground", () => {
    const flat: V3[] = line.map((p) => [p[0], 0, p[2]]);
    for (const z of [0, 3, 9, 40]) expect(terrainSample(2, z, flat, { ...opts, base: 0 }).h).toBeCloseTo(-0.1, 9);
  });

  test("the splatted grid agrees with the point formula near the circuit and fills in far distances", () => {
    const half = 30;
    const cells = 30;
    const g = terrainGrid(half, cells, line, opts);
    const N = cells + 1;
    for (const [c, r] of [[15, 15], [20, 16], [10, 18], [25, 13]]) {
      const x = -half + 2 * c;
      const z = -half + 2 * r;
      const want = terrainSample(x, z, line, opts);
      expect(g.d[r * N + c]).toBeCloseTo(want.d, 5);
      expect(Math.abs(g.h[r * N + c] - want.h)).toBeLessThan(0.1); // only near samples are blended
    }
    // a corner past `relax` from the line: its distance comes from the distance transform (within a tenth)
    const far = Math.hypot(10, 30);
    expect(g.d[0]).toBeGreaterThan(far * 0.9);
    expect(g.d[0]).toBeLessThan(far * 1.1);
    expect(g.h[0]).toBeCloseTo(opts.base - opts.clearance, 5);
    const flat = terrainGrid(half, cells, line, opts, false);
    expect(flat.h.every((v) => Math.abs(v + 0.1) < 1e-6)).toBe(true);
  });
});

describe("start/finish band and sides", () => {
  const straight: V3[] = [
    [-10, 1, 0],
    [0, 1, 0],
    [10, 1, 0],
    [10, 1, -20],
    [-10, 1, -20],
  ];

  test("the band is centred on the point, at the road's height, across the direction of travel", () => {
    const f = lineAcross(straight, 0.5, 0.2)!;
    expect(f.index).toBe(1);
    expect(f.centre).toEqual([0.5, 1, 0.2]);
    expect(f.tangent[0]).toBeCloseTo(1, 10);
    expect(f.tangent[1]).toBeCloseTo(0, 10);
    // left of travel along +x is the map's +y, which is scene -z
    expect(f.normal[0]).toBeCloseTo(0, 10);
    expect(f.normal[1]).toBeCloseTo(-1, 10);
    expect(f.normal).toEqual(leftNormal(straight, 1, true));
    expect(lineAcross(straight.slice(0, 2), 0, 0)).toBeNull();
  });

  test("which side of the road a point or a pit lane lies on", () => {
    expect(sideOf(straight, 1, true, 0, -5)).toBe(1);
    expect(sideOf(straight, 1, true, 0, 5)).toBe(-1);
    const pitOutside: V3[] = [[-5, 1, 3], [0, 1, 3], [5, 1, 3]];
    expect(sideOfTrack(straight, pitOutside)).toBe(-1);
    expect(sideOfTrack(straight, pitOutside.map((p) => [p[0], p[1], -3] as V3))).toBe(1);
  });
});

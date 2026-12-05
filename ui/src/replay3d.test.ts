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
} from "./replay3d";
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

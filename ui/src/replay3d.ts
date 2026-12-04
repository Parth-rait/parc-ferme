// The geometry of the 3D replay (D78), with no WebGL in it: the outline rows become scene points, a car is
// put at the height of the nearest outline point, a trail is cut from a car's measured samples, and the
// camera is framed for the tilted view and for the plan view. Everything here is drawing. No number from
// this file is ever shown (invariant 1), and no sample after the cut is read (invariant 3): the samples come
// from `parsePositions`, which already refuses another race or cut.
//
// Scene axes: X is the map's x, Z is minus the map's y (so a straight-down camera shows the map the same way
// up as the Plotly map), Y is up and carries the height. Heights are exaggerated for display.

import { positionAt, type TrailCar } from "./trail";

export type Vec3 = [number, number, number];
export type ViewMode = "3d" | "plan";

/** The longest side of the outline's bounding box is drawn this wide, in scene units. */
export const SCENE_SPAN = 100;
/** Height is stretched by this factor for display, on top of the horizontal scale. It is never shown. */
export const Z_EXAGGERATION = 8;
/** A trail covers this much of the lap clock behind the car, in seconds of the API's own time axis. */
export const TRAIL_WINDOW_S = 8;

export interface OutlineModel {
  /** Number of usable outline rows. */
  count: number;
  /** True when the rows carry a finite `z_m` (the API's third column). Otherwise the track is drawn flat. */
  hasHeight: boolean;
  /** Scene units per metre, horizontally. */
  scale: number;
  centre: { x: number; y: number };
  /** The lowest z_m of the outline (0 when it has none): the scene's height zero. */
  zBase: number;
  /** The outline's horizontal reach from the centre, in scene units, and its half width (X) and half depth (Z). */
  radius: number;
  halfX: number;
  halfZ: number;
  /** The highest scene Y of the outline (0 when it has no height). */
  height: number;
  /** The outline in scene space, in sample order. */
  points: Vec3[];
  /** The raw metres, kept for the nearest-point search. */
  xs: Float64Array;
  ys: Float64Array;
  /** Scene Y of each outline point. */
  ySceneOf: Float64Array;
}

function finite(v: unknown): v is number {
  return typeof v === "number" && Number.isFinite(v);
}

/** Where the z column is: its index in `columns` when named, else 2 for a three-value row. `x_m` and `y_m` are
 * read the same way, falling back to the first two values for a store built before the columns were named. */
export function outlineColumns(columns: readonly string[] | undefined): { x: number; y: number; z: number } {
  const cols = columns ?? [];
  const at = (name: string, fallback: number) => {
    const i = cols.indexOf(name);
    return i >= 0 ? i : fallback;
  };
  const z = cols.indexOf("z_m");
  return { x: at("x_m", 0), y: at("y_m", 1), z: z >= 0 ? z : cols.length === 0 ? 2 : -1 };
}

/** Turn the outline rows into a model, or null when fewer than two rows have a finite x and y. The scene is
 * centred on the middle of the outline's bounding box and scaled so its longest side is `SCENE_SPAN`.
 * Height is used only when every kept row has a finite z. */
export function buildOutlineModel(rows: readonly number[][] | null | undefined, columns?: readonly string[]): OutlineModel | null {
  const col = outlineColumns(columns);
  const kept: { x: number; y: number; z: number | null }[] = [];
  for (const r of rows ?? []) {
    const x = r[col.x];
    const y = r[col.y];
    if (!finite(x) || !finite(y)) continue;
    const z = col.z >= 0 ? r[col.z] : undefined;
    kept.push({ x, y, z: finite(z) ? z : null });
  }
  if (kept.length < 2) return null;
  const hasHeight = kept.every((k) => k.z !== null);
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  let minZ = Infinity;
  for (const k of kept) {
    minX = Math.min(minX, k.x);
    maxX = Math.max(maxX, k.x);
    minY = Math.min(minY, k.y);
    maxY = Math.max(maxY, k.y);
    if (k.z !== null) minZ = Math.min(minZ, k.z);
  }
  const span = Math.max(maxX - minX, maxY - minY);
  const scale = span > 0 ? SCENE_SPAN / span : 1;
  const centre = { x: (minX + maxX) / 2, y: (minY + maxY) / 2 };
  const zBase = hasHeight ? minZ : 0;
  const n = kept.length;
  const xs = new Float64Array(n);
  const ys = new Float64Array(n);
  const ySceneOf = new Float64Array(n);
  const points: Vec3[] = [];
  let radius = 0;
  let halfX = 0;
  let halfZ = 0;
  let height = 0;
  kept.forEach((k, i) => {
    xs[i] = k.x;
    ys[i] = k.y;
    const up = hasHeight ? ((k.z as number) - zBase) * scale * Z_EXAGGERATION : 0;
    ySceneOf[i] = up;
    const p: Vec3 = [(k.x - centre.x) * scale, up, -(k.y - centre.y) * scale];
    points.push(p);
    radius = Math.max(radius, Math.hypot(p[0], p[2]));
    halfX = Math.max(halfX, Math.abs(p[0]));
    halfZ = Math.max(halfZ, Math.abs(p[2]));
    height = Math.max(height, up);
  });
  return { count: n, hasHeight, scale, centre, zBase, radius, halfX, halfZ, height, points, xs, ys, ySceneOf };
}

/** A map point (metres) in scene space at the given scene height. */
export function scenePoint(m: OutlineModel, x: number, y: number, up: number): Vec3 {
  return [(x - m.centre.x) * m.scale, up, -(y - m.centre.y) * m.scale];
}

/** The scene Y of the outline point nearest to a map position (0 when the outline has no height). */
export function nearestOutlineHeight(m: OutlineModel, x: number, y: number): number {
  if (!m.hasHeight) return 0;
  let best = Infinity;
  let at = 0;
  for (let i = 0; i < m.count; i++) {
    const d = (m.xs[i] - x) ** 2 + (m.ys[i] - y) ** 2;
    if (d < best) {
      best = d;
      at = i;
    }
  }
  return m.ySceneOf[at];
}

/** A car's scene position: its map position at the height of the nearest outline point. */
export function carScenePoint(m: OutlineModel, x: number, y: number): Vec3 {
  return scenePoint(m, x, y, nearestOutlineHeight(m, x, y));
}

/** One piece of a trail: points oldest first, each with `u` from 0 (the tail, fully faded) to 1 (the car). */
export interface TrailRun {
  pts: { x: number; y: number; u: number }[];
}

/** The part of a car's measured samples that is drawn as its trail: the samples in the `windowS` seconds up to
 * `tm` (the lap clock; null = at rest, the car is on its last sample), then the display point if the clock is
 * between two samples. A gap in the samples starts a new run, so a trail is never joined across one. */
export function trailRuns(car: TrailCar, tm: number | null, windowS: number = TRAIL_WINDOW_S): TrailRun[] {
  const n = car.t.length;
  if (n === 0) return [];
  const head = positionAt(car, tm === null ? Infinity : tm);
  if (!head) return [];
  const end = tm === null ? car.t[n - 1] : Math.min(tm, car.t[n - 1]);
  const start = end - windowS;
  const runs: TrailRun[] = [];
  let cur: TrailRun = { pts: [] };
  const u = (t: number) => (windowS > 0 ? Math.min(1, Math.max(0, (t - start) / windowS)) : 1);
  for (let i = 0; i < n; i++) {
    const t = car.t[i];
    if (t > end) break;
    if (t < start) continue;
    if (car.gaps.has(i) && cur.pts.length > 0) {
      runs.push(cur);
      cur = { pts: [] };
    }
    cur.pts.push({ x: car.x[i], y: car.y[i], u: u(t) });
  }
  // the display point: the car itself, when the clock is between samples (and not inside a gap)
  if (head.i0 !== head.i1 && !head.held) {
    if (cur.pts.length === 0 && runs.length === 0) {
      // no sample inside the window yet: start from the sample before the car
      cur.pts.push({ x: car.x[head.i0], y: car.y[head.i0], u: 0 });
    }
    cur.pts.push({ x: head.x, y: head.y, u: 1 });
  }
  if (cur.pts.length > 0) runs.push(cur);
  return runs.filter((r) => r.pts.length >= 2);
}

// ---- camera ----

export interface CameraPose {
  position: Vec3;
  target: Vec3;
  fov: number;
  near: number;
  far: number;
}

/** The tilted view looks along this elevation above the ground and from this azimuth (radians). */
export const TILT_ELEVATION = (34 * Math.PI) / 180;
export const TILT_AZIMUTH = (-28 * Math.PI) / 180;
export const FOV_3D = 36;
export const FOV_PLAN = 30;
/** The plan camera sits this far off the vertical axis, as a fraction of its height, so "up" is defined. */
const PLAN_OFFSET = 0.0005;

/** Where the camera stands for a view, framed on the whole outline for a canvas of this aspect (width over
 * height). With no outline yet it frames a default area. The plan view looks straight down with the top of the
 * screen towards the map's +y, as in the Plotly map. */
export function cameraPose(m: OutlineModel | null, view: ViewMode, aspect: number): CameraPose {
  const a = aspect > 0.2 && Number.isFinite(aspect) ? aspect : 1.5;
  const halfX = Math.max(m ? m.halfX : SCENE_SPAN * 0.5, 5);
  const halfZ = Math.max(m ? m.halfZ : SCENE_SPAN * 0.3, 5);
  const height = m ? m.height : 0;
  const fov = view === "plan" ? FOV_PLAN : FOV_3D;
  const half = (fov * Math.PI) / 360;
  const tanV = Math.tan(half);
  const tanH = tanV * a;
  const target: Vec3 = view === "plan" ? [0, 0, 0] : [0, height * 0.35, 0];
  let dist: number;
  if (view === "plan") {
    dist = Math.max(halfZ / tanV, halfX / tanH) * 1.14;
  } else {
    // seen at a slant the outline's depth is foreshortened by sin(elevation), and it is turned by the azimuth
    const reachX = halfX * Math.cos(TILT_AZIMUTH) + halfZ * Math.abs(Math.sin(TILT_AZIMUTH));
    const reachZ = halfZ * Math.sin(TILT_ELEVATION) + halfX * Math.abs(Math.sin(TILT_AZIMUTH)) * 0.5 + height * Math.cos(TILT_ELEVATION) * 0.6 + 4;
    dist = Math.max(reachZ / tanV, reachX / tanH) * 1.16;
  }
  const position: Vec3 =
    view === "plan"
      ? [target[0], target[1] + dist, target[2] + dist * PLAN_OFFSET]
      : [
          target[0] + dist * Math.cos(TILT_ELEVATION) * Math.sin(TILT_AZIMUTH),
          target[1] + dist * Math.sin(TILT_ELEVATION),
          target[2] + dist * Math.cos(TILT_ELEVATION) * Math.cos(TILT_AZIMUTH),
        ];
  return { position, target, fov, near: Math.max(0.5, dist / 100), far: dist * 6 + SCENE_SPAN * 3 };
}

/** Whether this page can make a WebGL context. False without a DOM (the tests) or when the browser refuses. */
export function webglAvailable(): boolean {
  try {
    if (typeof document === "undefined") return false;
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

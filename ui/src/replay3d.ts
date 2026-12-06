// The geometry of the 3D replay (D78), with no WebGL in it: the outline rows become scene points, a car is
// put at the height of the nearest outline point, a trail is cut from a car's measured samples, and the
// camera is framed for the tilted view and for the plan view. Everything here is drawing. No number from
// this file is ever shown (invariant 1), and no sample after the cut is read (invariant 3): the samples come
// from `parsePositions`, which already refuses another race or cut.
//
// Scene axes: X is the map's x, Z is minus the map's y (so a straight-down camera shows the map the same way
// up as the Plotly map), Y is up and carries the height. Heights are exaggerated for display.

import { positionAt, type TrailCar } from "./trail";
import type { RaceState, TrackPolyline } from "./types";

export type Vec3 = [number, number, number];
export type ViewMode = "3d" | "plan";

/** The longest side of the outline's bounding box is drawn this wide, in scene units. */
export const SCENE_SPAN = 100;
/** Height is stretched by this factor for display, on top of the horizontal scale. It is never shown. */
export const Z_EXAGGERATION = 2;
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
  /** The row of the API's `values` each kept point came from (rows without a finite x and y are dropped), so an
   * index the API gives for its own rows (the sector ends) can be found in `points`. */
  sourceRows: Int32Array;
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
  const kept: { x: number; y: number; z: number | null; row: number }[] = [];
  const all = rows ?? [];
  for (let row = 0; row < all.length; row++) {
    const r = all[row];
    const x = r[col.x];
    const y = r[col.y];
    if (!finite(x) || !finite(y)) continue;
    const z = col.z >= 0 ? r[col.z] : undefined;
    kept.push({ x, y, z: finite(z) ? z : null, row });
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
  const sourceRows = new Int32Array(n);
  const points: Vec3[] = [];
  let radius = 0;
  let halfX = 0;
  let halfZ = 0;
  let height = 0;
  kept.forEach((k, i) => {
    xs[i] = k.x;
    ys[i] = k.y;
    sourceRows[i] = k.row;
    const up = hasHeight ? ((k.z as number) - zBase) * scale * Z_EXAGGERATION : 0;
    ySceneOf[i] = up;
    const p: Vec3 = [(k.x - centre.x) * scale, up, -(k.y - centre.y) * scale];
    points.push(p);
    radius = Math.max(radius, Math.hypot(p[0], p[2]));
    halfX = Math.max(halfX, Math.abs(p[0]));
    halfZ = Math.max(halfZ, Math.abs(p[2]));
    height = Math.max(height, up);
  });
  return { count: n, hasHeight, scale, centre, zBase, radius, halfX, halfZ, height, points, xs, ys, ySceneOf, sourceRows };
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

/** How far above the track surface the finish marker sits, in scene units (the scene spans SCENE_SPAN). */
export const FINISH_LIFT = 0.5;

/** The scene point of the outline's last sample, lifted slightly above the track. The outline runs from the race
 * start to the end of the leader's lap 1, so its last sample is a measured crossing of the finish line. Null when
 * the model has fewer than two points. */
export function finishLinePoint(m: OutlineModel): Vec3 | null {
  if (m.count < 2) return null;
  const last = m.count - 1;
  return scenePoint(m, m.xs[last], m.ys[last], m.ySceneOf[last] + FINISH_LIFT);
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

// ---- sectors, pit lane, framing (pure; the scene only draws what these return) ----

/** The sector light colours: sector 1, 2, 3 (periwinkle, raspberry, satin; BUILD.md design rules). */
export const SECTOR_COLOURS = ["#93a6ff", "#e0405f", "#5fc795"] as const;
/** The one colour used when the API gives no sector marks. */
export const SECTORLESS_COLOUR = "#93a6ff";
/** The most control points the track curve is built from. */
export const MAX_CONTROL_POINTS = 1400;

/** Whether the outline of this state carries a height (so the caller can show its "drawn flat" note). */
export function trackHasHeight(state: Pick<RaceState, "track_outline" | "cut_lap">): boolean {
  if (state.cut_lap < 1) return false;
  const o = state.track_outline.outline;
  return buildOutlineModel(o.values, o.columns)?.hasHeight ?? false;
}

/** Which sector (0, 1 or 2) the outline row `row` is in, given the API's `ends`: sector 1 ends at `ends[0]`,
 * sector 2 at `ends[1]` (row indices of the outline's `values`). With no marks every row is sector 0. */
export function sectorColourIndex(row: number, ends: readonly [number, number] | null | undefined): 0 | 1 | 2 {
  if (!ends) return 0;
  if (row < ends[0]) return 0;
  if (row < ends[1]) return 1;
  return 2;
}

/** The sector ends are usable only as two finite, ascending row numbers. */
export function validSectorEnds(ends: readonly number[] | null | undefined): [number, number] | null {
  if (!ends || ends.length !== 2) return null;
  const [a, b] = ends;
  if (!finite(a) || !finite(b) || a < 0 || b < a) return null;
  return [a, b];
}

/** The control points the track curve passes through: the outline points, thinned to at most `max`, repeats
 * dropped, and a last point that repeats the first dropped (the track is a closed loop). `rows[c]` is the index
 * into `model.points` of control point `c`. */
export function controlPoints(m: OutlineModel, max: number = MAX_CONTROL_POINTS): { pts: Vec3[]; rows: number[] } {
  const step = Math.max(1, Math.ceil(m.points.length / max));
  const pts: Vec3[] = [];
  const rows: number[] = [];
  const same = (a: Vec3, b: Vec3) => (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2 < 1e-6;
  for (let i = 0; i < m.points.length; i += step) {
    if (pts.length === 0 || !same(pts[pts.length - 1], m.points[i])) {
      pts.push(m.points[i]);
      rows.push(i);
    }
  }
  if (pts.length > 2 && same(pts[0], pts[pts.length - 1])) {
    pts.pop();
    rows.pop();
  }
  return { pts, rows };
}

/** Where the sector ends fall along the control points, as positions in control-point units (0 to the number of
 * control points): the first control point at or after the API's row. Null when there are no usable marks. */
export function sectorBreaks(m: OutlineModel, rows: readonly number[], ends: readonly number[] | null | undefined): [number, number] | null {
  const e = validSectorEnds(ends);
  if (!e) return null;
  const at = (apiRow: number): number => {
    let kept = m.count;
    for (let i = 0; i < m.count; i++) {
      if (m.sourceRows[i] >= apiRow) {
        kept = i;
        break;
      }
    }
    for (let c = 0; c < rows.length; c++) if (rows[c] >= kept) return c;
    return rows.length;
  };
  return [at(e[0]), at(e[1])];
}

/** The pit lane polyline in scene space, or null when it has fewer than two usable rows. A row's height is its
 * own z when the outline has height and the row has one, else the height of the nearest outline point; flat
 * when the outline is flat. */
export function pitLaneScenePoints(m: OutlineModel, pit: Pick<TrackPolyline, "columns" | "values"> | null | undefined): Vec3[] | null {
  if (!pit) return null;
  const col = outlineColumns(pit.columns);
  const out: Vec3[] = [];
  for (const r of pit.values ?? []) {
    const x = r[col.x];
    const y = r[col.y];
    if (!finite(x) || !finite(y)) continue;
    let up = 0;
    if (m.hasHeight) {
      const z = col.z >= 0 ? r[col.z] : undefined;
      up = finite(z) ? (z - m.zBase) * m.scale * Z_EXAGGERATION : nearestOutlineHeight(m, x, y);
    }
    out.push(scenePoint(m, x, y, up));
  }
  return out.length >= 2 ? out : null;
}

export interface StageLayoutLike {
  mode: "full" | "mini";
  insetLeft: number;
  insetRight: number;
  insetTop: number;
  insetBottom: number;
}

/** How a view is framed: the share of the canvas width and height the circuit may fill (`mx`, `my`) and the
 * shift, in canvas fractions, that moves the circuit to the middle of the rectangle the insets leave free.
 * A mini stage uses the whole canvas. */
export function layoutFrame(layout: StageLayoutLike, w: number, h: number): { mx: number; my: number; shift: { x: number; y: number } } {
  if (layout.mode === "mini") return { mx: 0.9, my: 0.92, shift: { x: 0, y: 0 } };
  const W = Math.max(1, w);
  const H = Math.max(1, h);
  const fw = Math.max(40, W - layout.insetLeft - layout.insetRight);
  const fh = Math.max(40, H - layout.insetTop - layout.insetBottom);
  return { mx: (0.85 * fw) / W, my: (0.85 * fh) / H, shift: { x: (layout.insetLeft + fw / 2 - W / 2) / W, y: (layout.insetTop + fh / 2 - H / 2) / H } };
}

/** Camera elevations: the three-quarter view and the plan view (a hair off vertical keeps the controls defined). */
export const EL_3D = (42 * Math.PI) / 180;
export const EL_PLAN = (89.6 * Math.PI) / 180;
export const STAGE_FOV = 30;

/** The unit vector from the target to the camera for an azimuth and elevation (radians). */
export function viewDirection(az: number, el: number): Vec3 {
  return [Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)];
}

/** How far from `target` along `dir` a camera of this vertical `fov` (degrees) and `aspect` must stand so every
 * point fits inside the fraction `mx` of the width and `my` of the height. */
export function fitDistance(points: readonly Vec3[], target: Vec3, dir: Vec3, aspect: number, mx: number, my: number, fov: number = STAGE_FOV): number {
  const f: Vec3 = [-dir[0], -dir[1], -dir[2]];
  // right = f x up(0,1,0), normalised; upv = right x f
  let rx = -f[2];
  let ry = 0;
  let rz = f[0];
  const rl = Math.hypot(rx, ry, rz) || 1;
  rx /= rl;
  ry /= rl;
  rz /= rl;
  let ux = ry * f[2] - rz * f[1];
  let uy = rz * f[0] - rx * f[2];
  let uz = rx * f[1] - ry * f[0];
  const ul = Math.hypot(ux, uy, uz) || 1;
  ux /= ul;
  uy /= ul;
  uz /= ul;
  const tv = Math.tan((fov * Math.PI) / 360);
  const th = tv * aspect;
  let d = 0;
  for (const p of points) {
    const a = p[0] - target[0];
    const b = p[1] - target[1];
    const c = p[2] - target[2];
    const z = a * f[0] + b * f[1] + c * f[2];
    d = Math.max(d, Math.abs(a * rx + b * ry + c * rz) / (th * mx) - z, Math.abs(a * ux + b * uy + c * uz) / (tv * my) - z);
  }
  return d;
}

/** The order cars are labelled in: the pinned car, then the hovered one, then the tower order, then any other. */
export function labelOrder(tower: readonly string[], all: readonly string[], pinned: string | null, hover: string | null): string[] {
  const out: string[] = [];
  const add = (d: string | null) => {
    if (d && !out.includes(d)) out.push(d);
  };
  add(pinned);
  add(hover);
  tower.forEach(add);
  all.forEach(add);
  return out;
}

export interface LabelBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Two label boxes collide when they overlap, with `pad` pixels of air between them. */
export function labelsOverlap(a: LabelBox, b: LabelBox, pad: number): boolean {
  return a.x < b.x + b.w + pad && a.x + a.w + pad > b.x && a.y < b.y + b.h + pad && a.y + a.h + pad > b.y;
}

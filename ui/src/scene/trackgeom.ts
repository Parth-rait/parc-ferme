// Pure geometry for the 3D replay's scenery (D78): no three.js, no DOM. The road is a smooth closed spline
// through the outline points, kerbs mark its tight corners, the ground's height is interpolated from the
// outline's measured z, and the start/finish band is oriented across the road. Everything here is drawing: no
// number from this file is ever shown (invariant 1), and it reads only the outline the scene already has.
//
// Scene axes as in replay3d.ts: X is the map's x, Z is minus the map's y, Y is up. "Left" is left of travel.

import type { Vec3 } from "../replay3d";

export interface Resampled {
  /** Points along the closed curve, evenly spaced. */
  pts: Vec3[];
  /** For each point, its position in control-point units (segment index + fraction), so marks given on the
   * control points (the sector ends) can be placed on the resampled curve. */
  u: number[];
  /** The curve's length, in the units of the points. */
  length: number;
}

const dist3 = (a: Vec3, b: Vec3) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

/** One point of a centripetal Catmull-Rom segment from p1 (t = 0) to p2 (t = 1). */
function crPoint(p0: Vec3, p1: Vec3, p2: Vec3, p3: Vec3, t: number): Vec3 {
  const k = (a: Vec3, b: Vec3) => Math.max(Math.sqrt(dist3(a, b)), 1e-4);
  const t0 = 0;
  const t1 = t0 + k(p0, p1);
  const t2 = t1 + k(p1, p2);
  const t3 = t2 + k(p2, p3);
  const tt = t1 + (t2 - t1) * t;
  const out: Vec3 = [0, 0, 0];
  for (let c = 0; c < 3; c++) {
    const a1 = ((t1 - tt) / (t1 - t0)) * p0[c] + ((tt - t0) / (t1 - t0)) * p1[c];
    const a2 = ((t2 - tt) / (t2 - t1)) * p1[c] + ((tt - t1) / (t2 - t1)) * p2[c];
    const a3 = ((t3 - tt) / (t3 - t2)) * p2[c] + ((tt - t2) / (t3 - t2)) * p3[c];
    const b1 = ((t2 - tt) / (t2 - t0)) * a1 + ((tt - t0) / (t2 - t0)) * a2;
    const b2 = ((t3 - tt) / (t3 - t1)) * a2 + ((tt - t1) / (t3 - t1)) * a3;
    out[c] = ((t2 - tt) / (t2 - t1)) * b1 + ((tt - t1) / (t2 - t1)) * b2;
  }
  return out;
}

/** A closed centripetal Catmull-Rom spline through `ctrl`, resampled every `spacing` along its length (at most
 * `maxPoints` points). Fewer than three control points give them back unchanged. */
export function resampleClosed(ctrl: readonly Vec3[], spacing: number, maxPoints: number = 4000): Resampled {
  const n = ctrl.length;
  if (n < 3) return { pts: ctrl.map((p) => [...p] as Vec3), u: ctrl.map((_, i) => i), length: 0 };
  const SUB = 10;
  const dense: Vec3[] = [];
  const du: number[] = [];
  for (let i = 0; i < n; i++) {
    const p0 = ctrl[(i - 1 + n) % n];
    const p1 = ctrl[i];
    const p2 = ctrl[(i + 1) % n];
    const p3 = ctrl[(i + 2) % n];
    for (let s = 0; s < SUB; s++) {
      dense.push(s === 0 ? [...p1] as Vec3 : crPoint(p0, p1, p2, p3, s / SUB));
      du.push(i + s / SUB);
    }
  }
  dense.push([...ctrl[0]] as Vec3);
  du.push(n);
  const cum = [0];
  for (let i = 1; i < dense.length; i++) cum.push(cum[i - 1] + dist3(dense[i - 1], dense[i]));
  const length = cum[cum.length - 1];
  const count = Math.max(3, Math.min(maxPoints, Math.round(length / Math.max(spacing, 1e-9))));
  const pts: Vec3[] = [];
  const u: number[] = [];
  let j = 0;
  for (let k = 0; k < count; k++) {
    const target = (k / count) * length;
    while (j < cum.length - 2 && cum[j + 1] < target) j++;
    const seg = cum[j + 1] - cum[j];
    const f = seg > 0 ? (target - cum[j]) / seg : 0;
    const a = dense[j];
    const b = dense[j + 1];
    pts.push([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f]);
    u.push(du[j] + (du[j + 1] - du[j]) * f);
  }
  return { pts, u, length };
}

/** An open polyline resampled every `spacing` (straight pieces between its points); keeps both ends. */
export function resampleOpen(pts: readonly Vec3[], spacing: number): Vec3[] {
  if (pts.length < 2) return pts.map((p) => [...p] as Vec3);
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + dist3(pts[i - 1], pts[i]));
  const length = cum[cum.length - 1];
  const count = Math.max(1, Math.round(length / Math.max(spacing, 1e-9)));
  const out: Vec3[] = [];
  let j = 0;
  for (let k = 0; k <= count; k++) {
    const target = (k / count) * length;
    while (j < cum.length - 2 && cum[j + 1] < target) j++;
    const seg = cum[j + 1] - cum[j];
    const f = seg > 0 ? Math.min(1, (target - cum[j]) / seg) : 0;
    const a = pts[j];
    const b = pts[j + 1];
    out.push([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f]);
  }
  return out;
}

/** The unit left normal (x, z) of a path at point i (central difference; ends use one side when open). */
export function leftNormal(path: readonly Vec3[], i: number, closed: boolean): [number, number] {
  const M = path.length;
  const a = path[closed ? (i - 1 + M) % M : Math.max(i - 1, 0)];
  const b = path[closed ? (i + 1) % M : Math.min(i + 1, M - 1)];
  const tx = b[0] - a[0];
  const tz = b[2] - a[2];
  const l = Math.hypot(tx, tz) || 1;
  return [tz / l, -tx / l];
}

/** The signed curvature of a closed path in the ground plane at each point, in 1 / (path units): the turn
 * between the incoming and outgoing pieces over their mean length. Positive turns left. */
export function signedCurvature(pts: readonly Vec3[]): number[] {
  const n = pts.length;
  const out = new Array<number>(n).fill(0);
  if (n < 3) return out;
  for (let i = 0; i < n; i++) {
    const p = pts[(i - 1 + n) % n];
    const q = pts[i];
    const r = pts[(i + 1) % n];
    const ax = q[0] - p[0];
    const az = q[2] - p[2];
    const bx = r[0] - q[0];
    const bz = r[2] - q[2];
    const la = Math.hypot(ax, az);
    const lb = Math.hypot(bx, bz);
    if (la < 1e-9 || lb < 1e-9) continue;
    // left of travel is (tz, -tx), so a left turn has a negative x-z cross product
    const turn = Math.atan2(-(ax * bz - az * bx), ax * bx + az * bz);
    out[i] = turn / ((la + lb) / 2);
  }
  return out;
}

/** A closed moving average over `half` points either side. */
export function smoothClosed(v: readonly number[], half: number): number[] {
  const n = v.length;
  if (n === 0 || half <= 0) return [...v];
  const h = Math.min(half, Math.floor((n - 1) / 2));
  const out = new Array<number>(n);
  for (let i = 0; i < n; i++) {
    let s = 0;
    for (let k = -h; k <= h; k++) s += v[(i + k + n) % n];
    out[i] = s / (2 * h + 1);
  }
  return out;
}

export interface KerbRun {
  /** First point of the run (an index into the path; runs may wrap past the end). */
  start: number;
  /** Number of points in the run. */
  length: number;
  /** The inside of the corner: +1 left of travel, -1 right. */
  side: 1 | -1;
}

/** The tight corners of a closed path: runs of points whose |curvature| is at least `threshold`, turning the
 * same way, with gaps of up to `mergeGap` points closed, runs shorter than `minPts` dropped, and `pad` points
 * added at each end. A path that is everywhere tight (a small circle) has no kerbs. */
export function kerbRuns(curv: readonly number[], threshold: number, opts: { minPts?: number; mergeGap?: number; pad?: number } = {}): KerbRun[] {
  const n = curv.length;
  const minPts = opts.minPts ?? 3;
  const mergeGap = opts.mergeGap ?? 2;
  const pad = opts.pad ?? 1;
  if (n < 3) return [];
  const hot = curv.map((k) => Math.abs(k) >= threshold);
  const s0 = hot.findIndex((h) => !h);
  if (s0 < 0) return [];
  const runs: { a: number; b: number; side: 1 | -1 }[] = [];
  for (let j = 1; j <= n; j++) {
    const i = (s0 + j) % n;
    if (!hot[i]) continue;
    const side: 1 | -1 = curv[i] > 0 ? 1 : -1;
    const last = runs[runs.length - 1];
    if (last && last.side === side && j - last.b <= mergeGap + 1) last.b = j;
    else runs.push({ a: j, b: j, side });
  }
  return runs
    .filter((r) => r.b - r.a + 1 >= minPts)
    .map((r) => ({ start: (((s0 + r.a - pad) % n) + n) % n, length: Math.min(n, r.b - r.a + 1 + 2 * pad), side: r.side }));
}

export interface TerrainOptions {
  /** Inverse-distance power (2 or more; 3 is smooth without flat spots). */
  power?: number;
  /** The ground sits this far below the interpolated height everywhere, so the road never touches it. */
  clearance: number;
  /** Next to the path the ground stays within this much per unit of distance of the nearest point's height. */
  rise: number;
  /** Beyond about this distance from the nearest sample the ground has relaxed to `base`. */
  relax: number;
  /** The height the ground relaxes to far from the circuit. */
  base: number;
}

/** The ground's height at (x, z) from the sampled heights of the circuit: an inverse-distance blend, relaxed
 * towards `base` with distance from the nearest sample, and held within `rise` times the distance of the
 * nearest sample's height (so next to the road it follows the road, above or below); then lowered by
 * `clearance`. Also returns that distance (`d`), used to fade the ground out. */
export function terrainSample(x: number, z: number, samples: readonly Vec3[], o: TerrainOptions): { h: number; d: number } {
  const half = (o.power ?? 3) / 2;
  let sw = 0;
  let swy = 0;
  let best = Infinity;
  let yNear = o.base;
  for (const s of samples) {
    const dx = s[0] - x;
    const dz = s[2] - z;
    const d2 = dx * dx + dz * dz;
    if (d2 < best) {
      best = d2;
      yNear = s[1];
    }
    const e = d2 + 1e-6;
    const w = half === 1.5 ? 1 / (e * Math.sqrt(e)) : 1 / Math.pow(e, half);
    sw += w;
    swy += w * s[1];
  }
  if (samples.length === 0) return { h: o.base - o.clearance, d: Infinity };
  const d = Math.sqrt(best);
  const idw = swy / sw;
  const t = smoothstep(0, o.relax, d);
  const relaxed = idw + (o.base - idw) * t;
  const held = Math.min(Math.max(relaxed, yNear - o.rise * d), yNear + o.rise * d);
  return { h: held - o.clearance, d };
}

/** Adds `fn(cell index, squared distance)` for every vertex of a square grid (`cells` by `cells` around the
 * origin, `half` either way) within `r` of (x, z): how a point's influence is splatted onto the grid. */
export function splat(half: number, cells: number, x: number, z: number, r: number, fn: (k: number, d2: number) => void): void {
  const N = cells + 1;
  const step = (2 * half) / cells;
  const c0 = Math.max(0, Math.ceil((x - r + half) / step));
  const c1 = Math.min(cells, Math.floor((x + r + half) / step));
  const r0 = Math.max(0, Math.ceil((z - r + half) / step));
  const r1 = Math.min(cells, Math.floor((z + r + half) / step));
  const r2 = r * r;
  for (let row = r0; row <= r1; row++) {
    const dz = -half + row * step - z;
    for (let c = c0; c <= c1; c++) {
      const dx = -half + c * step - x;
      const d2 = dx * dx + dz * dz;
      if (d2 <= r2) fn(row * N + c, d2);
    }
  }
}

/** The ground on a square grid of `cells` by `cells` around the origin, `half` either way: row-major heights and
 * distances to the nearest sample, as `terrainSample` gives them, except that only samples within `relax` of a
 * vertex are blended (beyond it the ground has relaxed to `base` anyway, and with power 3 farther samples weigh
 * little). Each sample is splatted onto the vertices near it, so the cost grows with the samples, not with the
 * grid times the samples; distances beyond `relax` are completed with a chamfer distance transform. Flat when
 * `hasHeight` is false. */
export function terrainGrid(half: number, cells: number, samples: readonly Vec3[], o: TerrainOptions, hasHeight: boolean = true): { h: Float32Array; d: Float32Array } {
  const N = cells + 1;
  const step = (2 * half) / cells;
  const R = Math.max(o.relax, step * 2);
  const p = (o.power ?? 3) / 2;
  const sw = new Float64Array(N * N);
  const swy = new Float64Array(N * N);
  const best = new Float64Array(N * N).fill(Infinity);
  const yNear = new Float64Array(N * N);
  for (const s of samples) {
    splat(half, cells, s[0], s[2], R, (k, d2) => {
      if (d2 < best[k]) {
        best[k] = d2;
        yNear[k] = s[1];
      }
      const e = d2 + 1e-6;
      const w = p === 1.5 ? 1 / (e * Math.sqrt(e)) : 1 / Math.pow(e, p);
      sw[k] += w;
      swy[k] += w * s[1];
    });
  }
  const h = new Float32Array(N * N);
  const d = new Float32Array(N * N);
  for (let k = 0; k < N * N; k++) {
    if (best[k] === Infinity) {
      d[k] = Infinity;
      h[k] = (hasHeight ? o.base : 0) - o.clearance;
      continue;
    }
    const dist = Math.sqrt(best[k]);
    d[k] = dist;
    if (!hasHeight) {
      h[k] = -o.clearance;
      continue;
    }
    const idw = swy[k] / sw[k];
    const relaxed = idw + (o.base - idw) * smoothstep(0, o.relax, dist);
    h[k] = Math.min(Math.max(relaxed, yNear[k] - o.rise * dist), yNear[k] + o.rise * dist) - o.clearance;
  }
  // the far distances: a two-pass chamfer transform from the exact near ones
  const a = step;
  const b = step * Math.SQRT2;
  for (let r = 0; r < N; r++)
    for (let c = 0; c < N; c++) {
      const k = r * N + c;
      let v = d[k];
      if (c > 0) v = Math.min(v, d[k - 1] + a);
      if (r > 0) {
        v = Math.min(v, d[k - N] + a);
        if (c > 0) v = Math.min(v, d[k - N - 1] + b);
        if (c < N - 1) v = Math.min(v, d[k - N + 1] + b);
      }
      d[k] = v;
    }
  for (let r = N - 1; r >= 0; r--)
    for (let c = N - 1; c >= 0; c--) {
      const k = r * N + c;
      let v = d[k];
      if (c < N - 1) v = Math.min(v, d[k + 1] + a);
      if (r < N - 1) {
        v = Math.min(v, d[k + N] + a);
        if (c < N - 1) v = Math.min(v, d[k + N + 1] + b);
        if (c > 0) v = Math.min(v, d[k + N - 1] + b);
      }
      d[k] = v;
    }
  return { h, d };
}

export function smoothstep(a: number, b: number, x: number): number {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a || 1e-9)));
  return t * t * (3 - 2 * t);
}

/** The index of the path point nearest (x, z) in the ground plane. */
export function nearestIndex(path: readonly Vec3[], x: number, z: number): number {
  let best = Infinity;
  let at = 0;
  for (let i = 0; i < path.length; i++) {
    const d = (path[i][0] - x) ** 2 + (path[i][2] - z) ** 2;
    if (d < best) {
      best = d;
      at = i;
    }
  }
  return at;
}

export interface LineFrame {
  /** Index of the nearest path point. */
  index: number;
  /** The line's centre: the given point's x and z at the path's height there. */
  centre: Vec3;
  /** Unit direction of travel and unit left normal, in the ground plane (x, z). */
  tangent: [number, number];
  normal: [number, number];
}

/** Where a line across a closed path at (x, z) sits and how it is turned: centred on the point, at the height
 * of the nearest path point, perpendicular to the direction of travel there. Null for fewer than three points. */
export function lineAcross(path: readonly Vec3[], x: number, z: number): LineFrame | null {
  if (path.length < 3) return null;
  const i = nearestIndex(path, x, z);
  const [nx, nz] = leftNormal(path, i, true);
  return { index: i, centre: [x, path[i][1], z], tangent: [-nz, nx], normal: [nx, nz] };
}

/** Which side of a path (point i) the point (x, z) lies on: +1 left of travel, -1 right. */
export function sideOf(path: readonly Vec3[], i: number, closed: boolean, x: number, z: number): 1 | -1 {
  const [nx, nz] = leftNormal(path, i, closed);
  return nx * (x - path[i][0]) + nz * (z - path[i][2]) >= 0 ? 1 : -1;
}

/** The side of the closed `track` that most of `other` lies on (+1 left of travel, -1 right). */
export function sideOfTrack(track: readonly Vec3[], other: readonly Vec3[]): 1 | -1 {
  let s = 0;
  for (const p of other) s += sideOf(track, nearestIndex(track, p[0], p[2]), true, p[0], p[2]);
  return s >= 0 ? 1 : -1;
}

/** How far a closed path stays straight either side of point i: the number of points back and forward whose
 * |curvature| stays under `threshold`, each at most `maxPts`. */
export function straightAround(curv: readonly number[], i: number, threshold: number, maxPts: number): { back: number; fwd: number } {
  const n = curv.length;
  let back = 0;
  let fwd = 0;
  while (back < maxPts && back < n - 1 && Math.abs(curv[(((i - back - 1) % n) + n) % n]) < threshold) back++;
  while (fwd < maxPts && fwd < n - 1 && Math.abs(curv[(i + fwd + 1) % n]) < threshold) fwd++;
  return { back, fwd };
}

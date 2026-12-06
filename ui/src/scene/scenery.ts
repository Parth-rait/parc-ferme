// The scenery of the 3D replay (D78): the ground, the kerbs, the pit building and the grandstands. The ground's
// height comes from the outline's measured z (interpolated; see trackgeom.ts) and its light from the sector
// colours; the kerbs are placed by the outline's curvature. The pit building and the grandstands are generic
// illustration placed by the pit lane and the start/finish straight: they stand for no real building and carry
// no number (invariant 1). Each builder makes one or two merged geometries, so the scenery costs few draw calls.

import * as THREE from "three";
import type { Vec3 } from "../replay3d";
import { leftNormal, resampleOpen, splat, terrainGrid, type KerbRun, type TerrainOptions } from "./trackgeom";

export type RGB = [number, number, number];

/** Triangles with a colour per vertex, merged into one geometry. */
function triangles() {
  const pos: number[] = [];
  const col: number[] = [];
  const tri = (a: Vec3, b: Vec3, c: Vec3, k: RGB) => {
    pos.push(...a, ...b, ...c);
    col.push(...k, ...k, ...k);
  };
  return {
    quad(a: Vec3, b: Vec3, c: Vec3, d: Vec3, k: RGB) {
      tri(a, b, c, k);
      tri(a, c, d, k);
    },
    geometry(): THREE.BufferGeometry {
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
      return g;
    },
    get empty() {
      return pos.length === 0;
    },
  };
}

/** Line segments with a colour per vertex, merged into one geometry. */
function segments() {
  const pos: number[] = [];
  const col: number[] = [];
  return {
    seg(a: Vec3, b: Vec3, k: RGB, k2: RGB = k) {
      pos.push(...a, ...b);
      col.push(...k, ...k2);
    },
    geometry(): THREE.BufferGeometry {
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
      return g;
    },
    get empty() {
      return pos.length === 0;
    },
  };
}

const fillMat = () => new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide });
const lineMat = (opacity = 1) =>
  new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false });

// ---------- ground ----------

const TERRAIN_VERT = /* glsl */ `
attribute float aD; attribute vec3 aPool;
varying vec3 vN; varying float vD; varying float vH; varying vec3 vPool;
void main(){ vN = normal; vD = aD; vH = position.y; vPool = aPool;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;

const TERRAIN_FRAG = /* glsl */ `
uniform vec3 uBase; uniform vec3 uBg; uniform vec3 uLine; uniform vec3 uLight;
uniform float uStep; uniform float uNear; uniform float uFar;
varying vec3 vN; varying float vD; varying float vH; varying vec3 vPool;
void main(){
  vec3 n = normalize(vN);
  float level = 0.35 + 0.65 * uLight.y;
  float lam = 0.35 + 0.65 * max(dot(n, uLight), 0.0);
  vec3 c = uBase * (lam / level);
  float near = 1.0 - smoothstep(uNear, uFar, vD);
  if (uStep > 0.0) {
    float q = vH / uStep;
    float g = abs(fract(q - 0.5) - 0.5) / max(fwidth(q), 1e-4);
    c += uLine * (1.0 - min(g, 1.0)) * near;
  }
  c = mix(uBg, c, near * near) + vPool * near;
  gl_FragColor = vec4(c, 1.0);
}`;

export interface TerrainInput {
  /** Heights the ground is interpolated from (the road's centreline and the pit lane), in scene units. */
  samples: readonly Vec3[];
  /** Whether the outline has a measured height; a flat outline gives a flat ground. */
  hasHeight: boolean;
  /** Lit points of the road and their sector colour (linear RGB): the light pool on the ground. */
  pool: readonly { p: Vec3; c: RGB }[];
  /** The spacing of the pool points, so the pool's brightness does not depend on it. */
  poolSpacing: number;
  /** Width (sigma) of the pool, and its brightness at the road. */
  poolSigma: number;
  poolGain: number;
  /** Half the side of the square of ground, and its number of cells per side. */
  half: number;
  cells: number;
  terrain: TerrainOptions;
  /** Height between faint contour lines (0 = none), in scene units. */
  contourStep: number;
  base: THREE.Color;
  bg: THREE.Color;
  line: THREE.Color;
  /** The ground fades from `base` to `bg` between these distances from the circuit. */
  fadeNear: number;
  fadeFar: number;
}

/** The ground: a square grid around the circuit whose height follows the circuit's, lit by the sector pool and
 * fading to the background with distance from the circuit. One mesh, built once per outline. */
export function buildTerrain(t: TerrainInput): THREE.Mesh {
  const N = t.cells + 1;
  const pos = new Float32Array(N * N * 3);
  const aD = new Float32Array(N * N);
  const aPool = new Float32Array(N * N * 3);
  const s2 = t.poolSigma * t.poolSigma;
  const wide = t.poolSigma * 2.8;
  const w2 = wide * wide;
  const cut = wide * 2.6;
  const norm = (Math.sqrt(2 * Math.PI) * (t.poolSigma + 0.22 * wide)) / Math.max(t.poolSpacing, 1e-6);
  const f = t.poolGain / norm;
  const ground = terrainGrid(t.half, t.cells, t.samples, t.terrain, t.hasHeight);
  for (let r = 0; r < N; r++) {
    const z = -t.half + (2 * t.half * r) / t.cells;
    for (let c = 0; c < N; c++) {
      const k = r * N + c;
      pos[k * 3] = -t.half + (2 * t.half * c) / t.cells;
      pos[k * 3 + 1] = ground.h[k];
      pos[k * 3 + 2] = z;
      aD[k] = ground.d[k];
    }
  }
  // the light pool: each lit point splats a soft core and a wide halo of its sector colour
  for (const q of t.pool) {
    const [cr, cg, cb] = q.c;
    splat(t.half, t.cells, q.p[0], q.p[2], cut, (k, dd) => {
      const g = (Math.exp(-dd / (2 * s2)) + 0.22 * Math.exp(-dd / (2 * w2))) * f;
      aPool[k * 3] += cr * g;
      aPool[k * 3 + 1] += cg * g;
      aPool[k * 3 + 2] += cb * g;
    });
  }
  const idx: number[] = [];
  for (let r = 0; r < t.cells; r++)
    for (let c = 0; c < t.cells; c++) {
      const a = r * N + c;
      idx.push(a, a + N, a + 1, a + 1, a + N, a + N + 1);
    }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setAttribute("aD", new THREE.BufferAttribute(aD, 1));
  g.setAttribute("aPool", new THREE.BufferAttribute(aPool, 3));
  g.setIndex(idx);
  g.computeVertexNormals();
  const light = new THREE.Vector3(-0.55, 0.62, -0.55).normalize();
  const mat = new THREE.ShaderMaterial({
    vertexShader: TERRAIN_VERT,
    fragmentShader: TERRAIN_FRAG,
    uniforms: {
      uBase: { value: t.base.clone() },
      uBg: { value: t.bg.clone() },
      uLine: { value: t.line.clone() },
      uLight: { value: light },
      uStep: { value: t.contourStep },
      uNear: { value: t.fadeNear },
      uFar: { value: t.fadeFar },
    },
  });
  const mesh = new THREE.Mesh(g, mat);
  mesh.renderOrder = -10;
  mesh.name = "terrain";
  return mesh;
}

// ---------- kerbs ----------

/** Kerbs on the tight corners: short alternating light and dark pieces just outside the road edge, on the
 * inside of each corner and on the outside of its second half (the exit). One mesh. */
export function buildKerbs(P: readonly Vec3[], runs: readonly KerbRun[], o: { half: number; width: number; lift: number; every: number; light: RGB; dark: RGB }): THREE.Mesh | null {
  const M = P.length;
  const T = triangles();
  const piece = (i: number, side: 1 | -1, k: number) => {
    const j = (i + 1) % M;
    const [ax, az] = leftNormal(P, i, true);
    const [bx, bz] = leftNormal(P, j, true);
    const l0 = side * o.half;
    const l1 = side * (o.half + o.width);
    const a0: Vec3 = [P[i][0] + ax * l0, P[i][1] + o.lift, P[i][2] + az * l0];
    const a1: Vec3 = [P[i][0] + ax * l1, P[i][1] + o.lift, P[i][2] + az * l1];
    const b0: Vec3 = [P[j][0] + bx * l0, P[j][1] + o.lift, P[j][2] + bz * l0];
    const b1: Vec3 = [P[j][0] + bx * l1, P[j][1] + o.lift, P[j][2] + bz * l1];
    T.quad(a0, b0, b1, a1, Math.floor(k / o.every) % 2 === 0 ? o.light : o.dark);
  };
  for (const r of runs) {
    for (let k = 0; k < r.length - 1; k++) piece((r.start + k) % M, r.side, k);
    const exit = Math.floor(r.length / 2);
    for (let k = exit; k < r.length - 1; k++) piece((r.start + k) % M, (-r.side) as 1 | -1, k);
  }
  if (T.empty) return null;
  const m = new THREE.Mesh(T.geometry(), fillMat());
  m.renderOrder = 1;
  m.name = "kerbs";
  return m;
}

// ---------- pit building ----------

export interface PitBuildingInput {
  /** The pit lane, in scene units. */
  lane: readonly Vec3[];
  /** The side of the pit lane the building stands on (+1 left of the lane's direction, -1 right). */
  side: 1 | -1;
  /** Lateral distance from the lane's centre to the building's front, its depth and height. */
  front: number;
  depth: number;
  height: number;
  /** Width of one garage opening's bay. */
  bay: number;
  fillTop: RGB;
  fillFront: RGB;
  opening: RGB;
  edge: RGB;
  edgeDim: RGB;
}

/** A long low pit building along the middle of the pit lane, on the side away from the track: a dark block with
 * a thin lit roof edge and a row of faintly lit garage openings. A block and its lines: two draw calls. */
export function buildPitBuilding(o: PitBuildingInput): THREE.Group {
  const g = new THREE.Group();
  g.name = "pit-building";
  const step = Math.max(0.2, o.bay / 3);
  const lane = resampleOpen(o.lane, step);
  if (lane.length < 6) return g;
  const a = Math.floor(lane.length * 0.2);
  const b = Math.ceil(lane.length * 0.8);
  const T = triangles();
  const L = segments();
  const at = (i: number, lat: number, up: number): Vec3 => {
    const [nx, nz] = leftNormal(lane, i, false);
    const l = o.side * lat;
    return [lane[i][0] + nx * l, lane[i][1] + up, lane[i][2] + nz * l];
  };
  const fr = o.front;
  const bk = o.front + o.depth;
  const y0 = -0.35;
  const y1 = o.height;
  for (let i = a; i < b; i++) {
    const j = i + 1;
    T.quad(at(i, fr, y0), at(j, fr, y0), at(j, fr, y1), at(i, fr, y1), o.fillFront);
    T.quad(at(i, fr, y1), at(j, fr, y1), at(j, bk, y1), at(i, bk, y1), o.fillTop);
    T.quad(at(i, bk, y0), at(j, bk, y0), at(j, bk, y1), at(i, bk, y1), o.fillFront);
    L.seg(at(i, fr, y1), at(j, fr, y1), o.edge);
    L.seg(at(i, bk, y1), at(j, bk, y1), o.edgeDim);
  }
  for (const i of [a, b]) {
    T.quad(at(i, fr, y0), at(i, bk, y0), at(i, bk, y1), at(i, fr, y1), o.fillFront);
    L.seg(at(i, fr, 0), at(i, fr, y1), o.edgeDim);
    L.seg(at(i, fr, y1), at(i, bk, y1), o.edgeDim);
  }
  // garage openings: on the front face, a hair towards the lane
  const per = Math.max(2, Math.round(o.bay / step));
  const inset = fr - 0.012;
  for (let i = a + 1; i + per - 1 < b; i += per) {
    const s = i;
    const e = i + per - 1;
    T.quad(at(s, inset, 0.02), at(e, inset, 0.02), at(e, inset, o.height * 0.55), at(s, inset, o.height * 0.55), o.opening);
  }
  const body = new THREE.Mesh(T.geometry(), fillMat());
  body.renderOrder = 0;
  const edges = new THREE.LineSegments(L.geometry(), lineMat());
  edges.renderOrder = 2;
  g.add(body, edges);
  return g;
}

// ---------- grandstands ----------

export interface StandSpec {
  /** A point on the road's centreline at the middle of the stand, the direction of travel and the left normal. */
  centre: Vec3;
  tangent: [number, number];
  normal: [number, number];
  /** Which side of the road (+1 left, -1 right), the lateral distance of its front from the centreline, and its
   * length along the road. */
  side: 1 | -1;
  front: number;
  length: number;
  /** The lit-edge colour (linear RGB). */
  edge: RGB;
}

/** Grandstands: stepped dark blocks with thin lit step edges and a slim roof on posts. Merged into one block
 * geometry and one line geometry for all stands. */
export function buildGrandstands(stands: readonly StandSpec[], o: { steps: number; stepDepth: number; stepHeight: number; fillTop: RGB; fillFront: RGB }): THREE.Group {
  const g = new THREE.Group();
  g.name = "grandstands";
  const T = triangles();
  const L = segments();
  for (const s of stands) {
    const at = (along: number, lat: number, up: number): Vec3 => [
      s.centre[0] + s.tangent[0] * along + s.normal[0] * s.side * lat,
      s.centre[1] + up,
      s.centre[2] + s.tangent[1] * along + s.normal[1] * s.side * lat,
    ];
    const h = s.length / 2;
    const y0 = -0.35;
    const dim: RGB = [s.edge[0] * 0.45, s.edge[1] * 0.45, s.edge[2] * 0.45];
    for (let k = 0; k < o.steps; k++) {
      const l0 = s.front + k * o.stepDepth;
      const l1 = l0 + o.stepDepth;
      const top = (k + 1) * o.stepHeight;
      T.quad(at(-h, l0, top), at(h, l0, top), at(h, l1, top), at(-h, l1, top), o.fillTop);
      T.quad(at(-h, l0, y0), at(h, l0, y0), at(h, l0, top), at(-h, l0, top), o.fillFront);
      T.quad(at(-h, l0, y0), at(-h, l1, y0), at(-h, l1, top), at(-h, l0, top), o.fillFront);
      T.quad(at(h, l0, y0), at(h, l1, y0), at(h, l1, top), at(h, l0, top), o.fillFront);
      L.seg(at(-h, l0, top), at(h, l0, top), k === 0 ? s.edge : dim);
    }
    const back = s.front + o.steps * o.stepDepth;
    const topY = o.steps * o.stepHeight;
    T.quad(at(-h, back, y0), at(h, back, y0), at(h, back, topY), at(-h, back, topY), o.fillFront);
    // roof: a thin slab on posts at the back, its front edge lit
    const roofY = topY + o.stepHeight * 1.6;
    const r0 = s.front + o.stepDepth * 0.6;
    T.quad(at(-h, r0, roofY), at(h, r0, roofY), at(h, back, roofY), at(-h, back, roofY), o.fillTop);
    L.seg(at(-h, r0, roofY), at(h, r0, roofY), s.edge);
    const posts = Math.max(2, Math.round(s.length / (o.stepDepth * 6)));
    for (let p = 0; p <= posts; p++) {
      const al = -h + (s.length * p) / posts;
      L.seg(at(al, back, topY), at(al, back, roofY), dim);
      if (p < posts) L.seg(at(al, back, roofY), at(al + s.length / posts, back, topY), [dim[0] * 0.6, dim[1] * 0.6, dim[2] * 0.6]);
    }
  }
  if (T.empty) return g;
  const body = new THREE.Mesh(T.geometry(), fillMat());
  const edges = new THREE.LineSegments(L.geometry(), lineMat());
  edges.renderOrder = 2;
  g.add(body, edges);
  return g;
}


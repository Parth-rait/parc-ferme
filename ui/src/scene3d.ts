// The three.js scene of the Pit Wall Replay (D78, glass design). It draws what `src/replay3d.ts` computed and
// nothing else: a black world; a dark ground whose height is interpolated from the outline's measured z and that
// fades to black away from the circuit, lit by a soft pool in each sector's colour; a near-black road (a smooth
// spline through the outline) with thin sector-lit edge lines, kerbs on its tight corners and ribbed glowing
// barriers; a chequered start/finish band; the pit lane when the API has one; generic illustrative scenery (a
// pit building, grandstands on the start/finish straight); and every car as a pure glowing orb (additive
// sprite, white-hot centre fading through the driver colour to nothing; no opaque core).
// One renderer, one WebGL context, one canvas: RenderPass -> UnrealBloomPass (subtle) -> OutputPass with neutral
// tone mapping. It renders on demand (a new clock value, a drag, a resize), so a paused replay costs nothing.
// Ring markers and invisible pick spheres sit in a second scene drawn after the composer, so they never bloom.
// Loaded only with the track stage (React.lazy), so three stays out of the main chunk.
//
// Units: the outline is scaled so its longest side is SCENE_SPAN (100) units. Road, kerb and scenery sizes are
// set in metres and turned into scene units with the outline's scale (clamped so they stay readable); the
// barrier and marker sizes are fixed display sizes. None is ever shown as a number. Height is exaggerated by
// Z_EXAGGERATION (replay3d.ts) for display, for the road and the ground alike.

import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { createGantry, createStartLine, disposeStartLine } from "./startflag";
import { buildGrandstands, buildKerbs, buildPitBuilding, buildTerrain, type RGB, type StandSpec } from "./scene/scenery";
import {
  kerbRuns,
  leftNormal,
  lineAcross,
  nearestIndex,
  resampleClosed,
  resampleOpen,
  signedCurvature,
  sideOf,
  sideOfTrack,
  smoothClosed,
  straightAround,
  type LineFrame,
} from "./scene/trackgeom";
import {
  EL_3D,
  EL_PLAN,
  SECTORLESS_COLOUR,
  SECTOR_COLOURS,
  STAGE_FOV,
  Z_EXAGGERATION,
  carScenePoint,
  controlPoints,
  finishLinePoint,
  fitDistance,
  labelOrder,
  labelsOverlap,
  layoutFrame,
  nearestOutlineHeight,
  scenePoint,
  sectorBreaks,
  viewDirection,
  type LabelBox,
  type OutlineModel,
  type StageLayoutLike,
  type TrailRun,
  type Vec3,
  type ViewMode,
} from "./replay3d";

export interface SceneCar {
  driver: string;
  /** Map position in metres (the API's samples; between two samples it is the display point). */
  x: number;
  y: number;
  colour: string;
}

export interface ReplayScene {
  /** The track from an outline model, with the sector ends (row indices of the API's outline) or null. */
  setTrack(model: OutlineModel | null, sectorEnds: readonly number[] | null): void;
  /** The pit lane as scene points, or null for none. */
  setPit(points: Vec3[] | null): void;
  setCars(cars: SceneCar[], trails: ReadonlyMap<string, TrailRun[]>, pinned: string | null, tower: readonly string[]): void;
  setView(view: ViewMode): void;
  setLayout(layout: StageLayoutLike): void;
  /** Back to the home view: a true reset (damping off, update, home, update, damping on). */
  reset(): void;
  dispose(): void;
}

export interface SceneOptions {
  /** Called with the driver code when a car or its label is clicked. */
  onPick: (driver: string) => void;
  /** Called when the browser takes the WebGL context away. */
  onLost?: () => void;
}

// ---- display sizes: metres (turned into scene units by the outline's scale, then clamped) ----
const RESAMPLE_M = 4; // the road's centreline is resampled this often
const ROAD_HALF_M = 6.5;
const EDGE_M = 1.1;
const KERB_M = 1.6;
const KERB_RADIUS_M = 110; // corners tighter than this get kerbs
const STRAIGHT_RADIUS_M = 700; // the start/finish straight is where the road is straighter than this
const RUNOFF_OUT_M = 9;
const RUNOFF_IN_M = 5;
// ---- display sizes, in scene units ----
const FENCE_H = 0.7;
const FENCE_IN_H = 0.32;
const RIB_EVERY = 0.3;
const POOL_SIGMA = 2.3;
const MARKER_R = 0.42;
const MAX_TRAIL_POINTS = 360;
const LAB_W = 52;
const LAB_H = 18;
const PAD = 3;
const SLATE = "#6b7488";
const BEACON_H = 7; // a few percent of the 100-unit circuit span
const DIM_MS = 250;

const cssVar = (n: string, fb: string): string => (getComputedStyle(document.documentElement).getPropertyValue(n).trim() || fb);

/** NeutralToneMapping pulls the darkest channel of dark colours towards zero. Pre-compensate the dark fills
 * (ground, road, clear colour) so they come out of the OutputPass as the colour that was asked for. */
function lift(hex: string): THREE.Color {
  const c = new THREE.Color(hex);
  const tm = Math.min(c.r, c.g, c.b);
  const add = tm <= 0.04 ? Math.sqrt(tm / 6.25) - tm : 0.04;
  return c.setRGB(c.r + add, c.g + add, c.b + add, THREE.LinearSRGBColorSpace);
}

// ---------- shaders ----------
const VERT = /* glsl */ `
attribute float aS; attribute float aLat; attribute float aV; attribute vec2 aN;
varying float vS; varying float vLat; varying float vV; varying float vF;
void main(){
  vS = aS; vLat = aLat; vV = aV; vF = 1.0;
  #ifdef FACING
    vec3 toCam = normalize(cameraPosition - position);
    vF = smoothstep(0.12, 0.55, abs(dot(toCam, vec3(aN.x, 0.0, aN.y))));
  #endif
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;

const FRAG = /* glsl */ `
uniform vec3 uC1; uniform vec3 uC2; uniform vec3 uC3; uniform vec3 uDark;
uniform float uB1; uniform float uB2; uniform float uBl;
uniform float uGain; uniform float uAlpha; uniform float uPoolW;
varying float vS; varying float vLat; varying float vV; varying float vF;
vec3 sec(float s){
  float a = smoothstep(uB1 - uBl, uB1 + uBl, s);
  float b = smoothstep(uB2 - uBl, uB2 + uBl, s);
  return mix(mix(uC1, uC2, a), uC3, b);
}
void main(){
  #if MODE == 1
    gl_FragColor = vec4(sec(vS) * uGain, uAlpha);
  #elif MODE == 2
    float a = 1.0 - smoothstep(0.0, uPoolW, abs(vLat));
    a = a * a * a;
    gl_FragColor = vec4(sec(vS) * uGain, a * uAlpha);
  #elif MODE == 5
    // asphalt: near-black with a faint sheen of the sector's light towards the edges
    float e = clamp(abs(vLat) / uPoolW, 0.0, 1.0);
    gl_FragColor = vec4(uDark * (1.0 + 0.35 * (1.0 - e)) + sec(vS) * uGain * (0.25 + 0.75 * e * e * e), 1.0);
  #else
    gl_FragColor = vec4(sec(vS) * uGain, uAlpha * (1.0 - 0.78 * vV) * vF);
  #endif
}`;

// ---------- geometry helpers (P: points in scene space) ----------
/** Left normal (x, z) of the path at point i. */
function leftN(P: THREE.Vector3[], i: number, closed: boolean): [number, number] {
  const M = P.length;
  const a = P[closed ? (i - 1 + M) % M : Math.max(i - 1, 0)];
  const b = P[closed ? (i + 1) % M : Math.min(i + 1, M - 1)];
  let tx = b.x - a.x;
  let tz = b.z - a.z;
  const l = Math.hypot(tx, tz) || 1;
  tx /= l;
  tz /= l;
  return [tz, -tx];
}

/** A grid strip along the path: `rows` lateral offsets (+ = left of travel); aS = position along the lap. */
function strip(P: THREE.Vector3[], S: number[], closed: boolean, rows: number[], totalS: number, yFixed?: number): THREE.BufferGeometry {
  const M = P.length;
  const cols = closed ? M + 1 : M;
  const R = rows.length;
  const pos = new Float32Array(cols * R * 3);
  const aS = new Float32Array(cols * R);
  const aL = new Float32Array(cols * R);
  const aV = new Float32Array(cols * R);
  const aN = new Float32Array(cols * R * 2);
  for (let j = 0; j < cols; j++) {
    const i = j % M;
    const [nx, nz] = leftN(P, i, closed);
    for (let r = 0; r < R; r++) {
      const k = j * R + r;
      pos[k * 3] = P[i].x + nx * rows[r];
      pos[k * 3 + 1] = yFixed !== undefined ? yFixed : P[i].y;
      pos[k * 3 + 2] = P[i].z + nz * rows[r];
      aS[k] = j === M ? totalS : S[i];
      aL[k] = rows[r];
    }
  }
  const idx: number[] = [];
  for (let j = 0; j < cols - 1; j++)
    for (let r = 0; r < R - 1; r++) {
      const a = j * R + r;
      const b = a + 1;
      const c = (j + 1) * R + r;
      const d = c + 1;
      idx.push(a, c, b, b, c, d);
    }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setAttribute("aS", new THREE.BufferAttribute(aS, 1));
  g.setAttribute("aLat", new THREE.BufferAttribute(aL, 1));
  g.setAttribute("aV", new THREE.BufferAttribute(aV, 1));
  g.setAttribute("aN", new THREE.BufferAttribute(aN, 2));
  g.setIndex(idx);
  return g;
}

/** A vertical wall along one lateral offset: aV 0 at the top edge, 1 at the bottom. */
function wall(P: THREE.Vector3[], S: number[], closed: boolean, lat: number, yTop: (y: number) => number, yBot: (y: number) => number, totalS: number): THREE.BufferGeometry {
  const M = P.length;
  const cols = closed ? M + 1 : M;
  const pos = new Float32Array(cols * 2 * 3);
  const aS = new Float32Array(cols * 2);
  const aV = new Float32Array(cols * 2);
  const aL = new Float32Array(cols * 2);
  const aN = new Float32Array(cols * 4);
  for (let j = 0; j < cols; j++) {
    const i = j % M;
    const [nx, nz] = leftN(P, i, closed);
    const x = P[i].x + nx * lat;
    const z = P[i].z + nz * lat;
    pos.set([x, yTop(P[i].y), z, x, yBot(P[i].y), z], j * 6);
    aN.set([nx, nz, nx, nz], j * 4);
    aS[j * 2] = aS[j * 2 + 1] = j === M ? totalS : S[i];
    aV[j * 2] = 0;
    aV[j * 2 + 1] = 1;
    aL[j * 2] = aL[j * 2 + 1] = lat;
  }
  const idx: number[] = [];
  for (let j = 0; j < cols - 1; j++) {
    const a = j * 2;
    idx.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setAttribute("aS", new THREE.BufferAttribute(aS, 1));
  g.setAttribute("aV", new THREE.BufferAttribute(aV, 1));
  g.setAttribute("aLat", new THREE.BufferAttribute(aL, 1));
  g.setAttribute("aN", new THREE.BufferAttribute(aN, 2));
  g.setIndex(idx);
  return g;
}

function segGeo(posArr: number[], sArr: number[], vArr: number[], nArr?: number[]): THREE.BufferGeometry {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(posArr), 3));
  g.setAttribute("aS", new THREE.BufferAttribute(new Float32Array(sArr), 1));
  g.setAttribute("aV", new THREE.BufferAttribute(new Float32Array(vArr), 1));
  g.setAttribute("aLat", new THREE.BufferAttribute(new Float32Array(sArr.length), 1));
  g.setAttribute("aN", new THREE.BufferAttribute((nArr ? new Float32Array(nArr) : new Float32Array(sArr.length * 2)), 2));
  return g;
}

function disposeTree(root: THREE.Object3D, seenG = new Set<THREE.BufferGeometry>(), seenM = new Set<THREE.Material>()): void {
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    if (m.geometry && !seenG.has(m.geometry)) {
      seenG.add(m.geometry);
      m.geometry.dispose();
    }
    const mat = (m as { material?: THREE.Material | THREE.Material[] }).material;
    const list = Array.isArray(mat) ? mat : mat ? [mat] : [];
    for (const x of list)
      if (!seenM.has(x)) {
        seenM.add(x);
        x.dispose();
      }
  });
}

interface CarObj {
  driver: string;
  hex: string;
  colour: THREE.Color;
  /** Ring and pick sphere: drawn after the composer. */
  group: THREE.Group;
  ring: THREE.Mesh;
  pick: THREE.Mesh;
  /** The orb: in the bloomed scene. */
  glow: THREE.Sprite;
  /** The slate orb a car shows while another car is pinned (cross-fades with `glow`). */
  slate: THREE.Sprite;
  /** 0 = full glow, 1 = dimmed (another car is pinned); eases towards `dimTo`. */
  dim: number;
  dimTo: number;
  trail: THREE.Mesh;
  trailPos: THREE.BufferAttribute;
  trailCol: THREE.BufferAttribute;
  trailIdx: THREE.BufferAttribute;
  el: HTMLButtonElement;
  /** Where the car sits on the track surface. */
  surf: THREE.Vector3;
  vis: boolean;
}

/** Make the scene in `host`. Throws when WebGL is not available, so the caller can fall back to the 2D map. */
export function createReplayScene(host: HTMLElement, opts: SceneOptions): ReplayScene {
  const reduce = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  let reduced = reduce?.matches ?? false;

  const BG = lift(cssVar("--void", "#030507"));
  const rgb = (c: THREE.Color, k = 1): RGB => [c.r * k, c.g * k, c.b * k];

  // ----- renderer / composer (a single WebGL context) -----
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.autoClear = false;
  renderer.setClearColor(BG, 1);
  const canvas = renderer.domElement;
  canvas.className = "ts-canvas";
  canvas.setAttribute("data-testid", "map-3d-canvas");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "3D replay of the circuit and the cars. Drag to turn, ctrl and scroll to zoom; click a car to pin it.");
  host.prepend(canvas);
  const layer = document.createElement("div");
  layer.className = "ts-layer";
  host.appendChild(layer);

  const scene = new THREE.Scene(); // lit world (blooms), orbs included
  // The clear colour set on the renderer is encoded for the screen (sRGB) even when the composer clears its
  // linear render target with it, which turns the black world grey; a scene background is cleared in the right
  // colour space for whatever target is bound.
  scene.background = BG;
  const carsScene = new THREE.Scene(); // rings and pick spheres (never bloom)
  const camera = new THREE.PerspectiveCamera(STAGE_FOV, 1, 0.5, 3000);

  let hostW = Math.max(1, host.clientWidth);
  let hostH = Math.max(1, host.clientHeight);
  renderer.setSize(hostW, hostH, false);
  const rt = new THREE.WebGLRenderTarget(hostW, hostH, { type: THREE.HalfFloatType, samples: 4 });
  const composer = new EffectComposer(renderer, rt);
  composer.setPixelRatio(renderer.getPixelRatio());
  composer.addPass(new RenderPass(scene, camera));
  const bloom = new UnrealBloomPass(new THREE.Vector2(hostW, hostH), 0.5, 0.4, 0.18);
  composer.addPass(bloom);
  composer.addPass(new OutputPass());
  composer.setSize(hostW, hostH);

  // ----- shared sector uniforms and materials -----
  const shared = {
    uC1: { value: new THREE.Color(SECTORLESS_COLOUR) },
    uC2: { value: new THREE.Color(SECTORLESS_COLOUR) },
    uC3: { value: new THREE.Color(SECTORLESS_COLOUR) },
    uB1: { value: 1e9 },
    uB2: { value: 1e9 },
    uBl: { value: 1.5 },
    uDark: { value: lift("#04060a") },
  };
  const sectorMat = (mode: number, o: { gain?: number; alpha?: number; additive?: boolean; poolW?: number; facing?: boolean } = {}) =>
    new THREE.ShaderMaterial({
      vertexShader: VERT,
      fragmentShader: FRAG,
      defines: o.facing ? { MODE: mode, FACING: 1 } : { MODE: mode },
      uniforms: { ...shared, uGain: { value: o.gain ?? 1 }, uAlpha: { value: o.alpha ?? 1 }, uPoolW: { value: o.poolW ?? 1 } },
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide,
      blending: o.additive === false ? THREE.NormalBlending : THREE.AdditiveBlending,
    });

  // no ground plane and no grid: the world is the clear colour; the ground is part of the scenery (below)
  let trackGroup = new THREE.Group();
  let pitGroup = new THREE.Group();
  let sceneryGroup = new THREE.Group();
  scene.add(trackGroup, pitGroup, sceneryGroup);
  let sceneryDirty = false;
  /** Fine detail (fence ribs, kerbs, gantry) is hidden on the mini stage, where it would only be noise. */
  let detail: THREE.Object3D[] = [];
  const applyDetail = () => {
    for (const o of detail) o.visible = layout.mode !== "mini";
  };

  // ----- state -----
  let model: OutlineModel | null = null;
  let fitPts: Vec3[] = [];
  let pitPts: Vec3[] = [];
  let trackFit: Vec3[] = [];
  let view: ViewMode = "3d";
  let layout: StageLayoutLike = { mode: "full", insetLeft: 0, insetRight: 0, insetTop: 0, insetBottom: 0 };
  let pinned: string | null = null;
  let tower: readonly string[] = [];
  let hoverCode: string | null = null;
  let pinnedPrev: string | null = null;
  let lastDimT = 0;
  const beaconTop = new THREE.Vector3();
  let beaconOn = false;
  let userMoved = false;
  let disposed = false;
  let home: { pos: THREE.Vector3; target: THREE.Vector3; shift: { x: number; y: number }; dist: number; view: ViewMode } | null = null;
  let tween: { t0: number; dur: number; fromDir: THREE.Vector3; fromDist: number; fromTarget: THREE.Vector3; fromShift: { x: number; y: number } } | null = null;
  let curShift = { x: 0, y: 0 };
  const cars = new Map<string, CarObj>();
  const heightCache = new Map<string, number>();
  /** What the scenery needs from the last track build. */
  let road: {
    V: Vec3[];
    S: number[];
    curv: number[];
    spacing: number;
    half: number;
    outerSide: 1 | -1;
    runOut: number;
    runIn: number;
    breaks: [number, number] | null;
    cols: readonly string[];
    finish: LineFrame | null;
  } | null = null;
  let startLine: THREE.Mesh | null = null;

  // ----- controls -----
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = !reduced;
  controls.dampingFactor = 0.09;
  controls.enableZoom = false; // ctrl + wheel zooms (below); a plain wheel scrolls the page
  controls.screenSpacePanning = true;
  controls.mouseButtons = { LEFT: THREE.MOUSE.ROTATE, MIDDLE: null as unknown as THREE.MOUSE, RIGHT: THREE.MOUSE.PAN };
  controls.touches = { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.PAN };
  controls.maxPolarAngle = Math.PI / 2 - 0.08;
  controls.addEventListener("change", () => request());
  controls.addEventListener("start", () => {
    userMoved = true;
    tween = null;
  });
  const onReduce = () => {
    reduced = reduce?.matches ?? false;
    controls.enableDamping = !reduced;
  };
  reduce?.addEventListener?.("change", onReduce);

  // ----- the track -----
  const clampU = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
  /** The sector (0, 1, 2) of a position in control-point units. */
  const sectorAt = (s: number) => (!road?.breaks ? 0 : s < road.breaks[0] ? 0 : s < road.breaks[1] ? 1 : 2);

  function buildTrack(m: OutlineModel, sectorEnds: readonly number[] | null): THREE.Group {
    const g = new THREE.Group();
    road = null;
    const ctrl = controlPoints(m);
    if (ctrl.pts.length < 3) return g;
    const n = ctrl.pts.length;
    const breaks = sectorBreaks(m, ctrl.rows, sectorEnds);
    const cols = (breaks ? SECTOR_COLOURS : [SECTORLESS_COLOUR, SECTORLESS_COLOUR, SECTORLESS_COLOUR]) as readonly string[];
    shared.uC1.value.set(cols[0]);
    shared.uC2.value.set(cols[1]);
    shared.uC3.value.set(cols[2]);
    shared.uB1.value = breaks ? breaks[0] : 1e9;
    shared.uB2.value = breaks ? breaks[1] : 1e9;
    shared.uBl.value = Math.max(1.2, n * 0.003);

    // the centreline: a smooth closed spline through the outline, every RESAMPLE_M metres
    const sc = m.scale;
    const res = resampleClosed(ctrl.pts, RESAMPLE_M * sc, 4000);
    const V = res.pts;
    const M = V.length;
    const P = V.map((p) => new THREE.Vector3(...p));
    const S = res.u; // control-point units: where the API's sector ends are expressed
    const totalS = n;
    const spacing = res.length / M || 0.1;
    const every = (units: number) => Math.max(1, Math.round(units / spacing));
    let area = 0;
    for (let i = 0; i < M; i++) {
      const k = (i + 1) % M;
      area += P[i].x * P[k].z - P[k].x * P[i].z;
    }
    const outerSide: 1 | -1 = area < 0 ? -1 : 1; // lateral sign of the outside of the lap (+ = left of travel)
    const curv = smoothClosed(signedCurvature(V), 2);

    const half = clampU(ROAD_HALF_M * sc, 0.3, 0.8);
    const edgeW = clampU(EDGE_M * sc, 0.075, 0.12);
    const runOut = clampU(RUNOFF_OUT_M * sc, 0.22, 0.6);
    const runIn = clampU(RUNOFF_IN_M * sc, 0.14, 0.4);

    // asphalt: near-black, a faint sheen of sector light towards its edges
    const roadMesh = new THREE.Mesh(
      strip(P, S, true, [-half, 0, half], totalS),
      new THREE.ShaderMaterial({
        vertexShader: VERT,
        fragmentShader: FRAG,
        defines: { MODE: 5 },
        uniforms: { ...shared, uDark: { value: lift("#06080b") }, uGain: { value: 0.05 }, uAlpha: { value: 1 }, uPoolW: { value: half } },
        side: THREE.DoubleSide,
        polygonOffset: true,
        polygonOffsetFactor: -1,
        polygonOffsetUnits: -1,
      }),
    );
    roadMesh.renderOrder = -5;
    g.add(roadMesh);

    // thin lit edge lines
    const lineMat = sectorMat(1, { gain: 1.45, alpha: 1 });
    for (const sgn of [1, -1]) {
      const e = new THREE.Mesh(strip(P, S, true, sgn > 0 ? [half - edgeW, half] : [-half, -half + edgeW], totalS), lineMat);
      e.position.y = 0.035;
      e.renderOrder = 2;
      g.add(e);
    }

    // kerbs on the tight corners
    const runs = kerbRuns(curv, 1 / (KERB_RADIUS_M * sc), { minPts: 3, mergeGap: 2, pad: 1 });
    const kerbs = buildKerbs(V, runs, {
      half,
      width: clampU(KERB_M * sc, 0.07, 0.16),
      lift: 0.02,
      every: 1,
      light: rgb(new THREE.Color("#9aa2b4"), 0.34),
      dark: rgb(new THREE.Color("#3a1a20"), 0.35),
    });
    if (kerbs) g.add(kerbs);

    // barriers: a ribbed glowing fence on the outside of the lap, a lower one on the inside
    const fenceDetail: THREE.Object3D[] = [];
    for (const [lat, H, alpha] of [
      [outerSide * (half + runOut), FENCE_H, 1],
      [-outerSide * (half + runIn), FENCE_IN_H, 0.7],
    ] as const) {
      const fill = new THREE.Mesh(wall(P, S, true, lat, (y) => y + H, (y) => y, totalS), sectorMat(4, { gain: 1, alpha: 0.06 * alpha, facing: true }));
      fill.renderOrder = 1;
      g.add(fill);
      const pos: number[] = [];
      const sA: number[] = [];
      const vA: number[] = [];
      const nA: number[] = [];
      const rp: number[] = [];
      const rs: number[] = [];
      const rv: number[] = [];
      const rn: number[] = [];
      let prevTop: [number, number, number, number] | null = null;
      const st = every(RIB_EVERY);
      for (let i = 0; i <= M; i += st) {
        const k = i % M;
        const [nx, nz] = leftN(P, k, true);
        const x = P[k].x + nx * lat;
        const z = P[k].z + nz * lat;
        const s = i >= M ? totalS : S[k];
        pos.push(x, P[k].y, z, x, P[k].y + H, z);
        sA.push(s, s);
        vA.push(0, 1);
        nA.push(nx, nz, nx, nz);
        if (prevTop) {
          rp.push(prevTop[0], prevTop[1], prevTop[2], x, P[k].y + H, z);
          rs.push(prevTop[3], s);
          rv.push(0, 0);
          rn.push(nx, nz, nx, nz);
        }
        prevTop = [x, P[k].y + H, z, s];
      }
      const ribs = new THREE.LineSegments(segGeo(pos, sA, vA, nA), sectorMat(4, { gain: 1.1, alpha: 0.42 * alpha, facing: true }));
      ribs.renderOrder = 1;
      g.add(ribs);
      fenceDetail.push(ribs);
      const rail = new THREE.LineSegments(segGeo(rp, rs, rv, rn), sectorMat(4, { gain: 1.2, alpha: 0.6 * alpha }));
      rail.renderOrder = 1;
      g.add(rail);
    }

    // start/finish: a chequered band across the road where the leader's lap 1 crossed the line, and a gantry
    const fp = finishLinePoint(m);
    const finish = fp ? lineAcross(V, fp[0], fp[2]) : null;
    let gantry: THREE.LineSegments | null = null;
    if (finish) {
      const spec = { centre: finish.centre, tangent: finish.tangent, normal: finish.normal, halfWidth: half, lift: 0.05 };
      startLine = createStartLine(spec);
      g.add(startLine);
      gantry = createGantry({ ...spec, height: Math.max(0.9, half * 2.2), postOut: Math.max(runOut, runIn) * 0.6 });
      g.add(gantry);
    }

    road = { V, S, curv, spacing, half, outerSide, runOut, runIn, breaks, cols, finish };
    detail = [...fenceDetail, ...(kerbs ? [kerbs] : []), ...(gantry ? [gantry] : [])];
    applyDetail();
    trackFit = [];
    for (let i = 0; i < M; i += 6) trackFit.push([P[i].x, P[i].y, P[i].z]);
    return g;
  }

  function buildPit(points: Vec3[]): THREE.Group {
    const g = new THREE.Group();
    const PP = points.map((p) => new THREE.Vector3(...p));
    if (PP.length < 2) return g;
    const S = PP.map(() => 0);
    const ph = (road?.half ?? 0.4) * 0.72;
    const ew = Math.max(0.05, ph * 0.14);
    const lane = new THREE.Mesh(
      strip(PP, S, false, [-ph, ph], 0),
      new THREE.MeshBasicMaterial({ color: lift("#0d1015"), side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 }),
    );
    lane.renderOrder = -5;
    g.add(lane);
    const edge = new THREE.MeshBasicMaterial({ color: new THREE.Color("#c3cde6").multiplyScalar(0.55), side: THREE.DoubleSide });
    for (const sgn of [1, -1]) {
      const e = new THREE.Mesh(strip(PP, S, false, sgn > 0 ? [ph - ew, ph] : [-ph, -ph + ew], 0), edge);
      e.position.y = 0.03;
      e.renderOrder = 2;
      g.add(e);
    }
    return g;
  }

  /** The ground, the pit building and the grandstands: built once the track and the pit lane are both known (the
   * first frame after either changes), so the ground is computed once per outline. */
  function buildScenery(): THREE.Group {
    const g = new THREE.Group();
    const m = model;
    if (!m || !road) return g;
    const sc = m.scale;
    const { V, S, spacing, half } = road;
    const M = V.length;
    const thin = Math.max(1, Math.round(0.8 / spacing));
    const lane = pitPts.length >= 2 ? resampleOpen(pitPts, 0.8) : [];
    const samples: Vec3[] = [];
    for (let i = 0; i < M; i += thin) samples.push(V[i]);
    samples.push(...lane);

    // the ground: height from the outline's z, a sector light pool, faint contours, fading to black
    const secCol = road.cols.map((c) => rgb(new THREE.Color(c)));
    const poolStep = Math.max(1, Math.round(1 / spacing));
    const pool: { p: Vec3; c: RGB }[] = [];
    for (let i = 0; i < M; i += poolStep) pool.push({ p: V[i], c: secCol[sectorAt(S[i])] });
    let base = 0;
    for (const s of samples) base += s[1];
    base /= samples.length || 1;
    const tall = m.hasHeight && m.height > 0.3;
    const terrain = buildTerrain({
      samples,
      hasHeight: m.hasHeight,
      pool,
      poolSpacing: poolStep * spacing,
      poolSigma: POOL_SIGMA,
      poolGain: 0.2,
      half: Math.max(m.halfX, m.halfZ) + 75,
      cells: 200,
      terrain: { clearance: 0.12, rise: 0.3, relax: 28, base },
      contourStep: tall ? 5 * sc * Z_EXAGGERATION : 0,
      base: lift("#12161e"),
      bg: BG,
      line: new THREE.Color(0.012, 0.014, 0.02),
      fadeNear: 3,
      fadeFar: 60,
    });
    g.add(terrain);

    const dark = rgb(lift("#07090d"));
    const darkTop = rgb(lift("#0c0f15"));
    const pale = new THREE.Color("#c3cde6");

    // the pit building: on the side of the pit lane away from the track
    let pitSide: 1 | -1 | null = null;
    if (lane.length >= 6) {
      const mid = lane.slice(Math.floor(lane.length * 0.25), Math.ceil(lane.length * 0.75));
      pitSide = sideOfTrack(V, mid);
      let s = 0;
      for (let j = Math.floor(lane.length * 0.25); j < Math.ceil(lane.length * 0.75); j++) {
        const t = V[nearestIndex(V, lane[j][0], lane[j][2])];
        s += sideOf(lane, j, false, t[0], t[2]);
      }
      const ph = half * 0.72;
      g.add(
        buildPitBuilding({
          lane,
          side: s >= 0 ? -1 : 1,
          front: ph + clampU(4 * sc, 0.12, 0.3),
          depth: clampU(24 * sc, 0.9, 2.2),
          height: clampU(12 * sc, 0.45, 1.1),
          bay: clampU(16 * sc, 0.5, 1.4),
          fillTop: darkTop,
          fillFront: dark,
          opening: rgb(new THREE.Color("#8d97ad"), 0.16),
          edge: rgb(pale, 0.7),
          edgeDim: rgb(pale, 0.22),
        }),
      );
    }

    // grandstands: along the start/finish straight, on the side away from the pit lane
    const f = road.finish;
    if (f) {
      const { back, fwd } = straightAround(road.curv, f.index, 1 / (STRAIGHT_RADIUS_M * sc), Math.round(380 / RESAMPLE_M));
      const len = clampU(60 * sc, 2.2, 4.2);
      const gap = clampU(14 * sc, 0.4, 1.2);
      const avail = (back + fwd) * spacing;
      const count = Math.min(3, Math.floor((avail + gap) / (len + gap)));
      const side: 1 | -1 = pitSide !== null ? (-pitSide as 1 | -1) : road.outerSide;
      const front = half + (side === road.outerSide ? road.runOut : road.runIn) + clampU(5 * sc, 0.2, 0.5);
      const total = count * len + (count - 1) * gap;
      const c0 = clampU(0, -back * spacing + total / 2, fwd * spacing - total / 2);
      const stands: StandSpec[] = [];
      for (let k = 0; k < count; k++) {
        const along = c0 - total / 2 + len / 2 + k * (len + gap);
        const i = (((f.index + Math.round(along / spacing)) % M) + M) % M;
        const [nx, nz] = leftNormal(V, i, true);
        const col = new THREE.Color(road.cols[sectorAt(S[i])]);
        stands.push({ centre: V[i], tangent: [-nz, nx], normal: [nx, nz], side, front, length: len, edge: rgb(col, 0.75) });
      }
      if (stands.length)
        g.add(
          buildGrandstands(stands, {
            steps: 4,
            stepDepth: clampU(4 * sc, 0.2, 0.32),
            stepHeight: clampU(2.6 * sc, 0.12, 0.17),
            fillTop: darkTop,
            fillFront: dark,
          }),
        );
    }
    return g;
  }

  function rebuildScenery() {
    sceneryDirty = false;
    scene.remove(sceneryGroup);
    disposeTree(sceneryGroup);
    sceneryGroup = buildScenery();
    scene.add(sceneryGroup);
  }

  function dropStartLine() {
    if (!startLine) return;
    startLine.parent?.remove(startLine);
    disposeStartLine(startLine);
    startLine = null;
  }

  // ----- framing -----
  const dirOf = (az: number, el: number) => new THREE.Vector3(...viewDirection(az, el));
  function target0(): THREE.Vector3 {
    return new THREE.Vector3(0, model ? model.height * 0.25 : 0, 0);
  }
  function computeHome(v: ViewMode) {
    const aspect = hostW / hostH;
    const compact = layout.mode === "mini";
    const { mx, my, shift } = layoutFrame(layout, hostW, hostH);
    const el = v === "plan" ? EL_PLAN : EL_3D;
    const t = target0();
    const tv: Vec3 = [t.x, t.y, t.z];
    const dist = (az: number) => (fitPts.length ? Math.max(30, fitDistance(fitPts, tv, viewDirection(az, el), aspect, mx, my)) : 160);
    let bestAz = 0;
    let bestD = dist(0);
    if (compact) {
      for (const az of [Math.PI / 2, Math.PI, (3 * Math.PI) / 2]) {
        const d = dist(az);
        if (d < bestD * 0.96) {
          bestD = d;
          bestAz = az;
        }
      }
    }
    return { pos: t.clone().addScaledVector(dirOf(bestAz, el), bestD), target: t, shift, dist: bestD, view: v };
  }
  function applyShift(sh: { x: number; y: number }) {
    if (Math.abs(sh.x) < 1e-4 && Math.abs(sh.y) < 1e-4) {
      camera.clearViewOffset();
      return;
    }
    camera.setViewOffset(hostW, hostH, -sh.x * hostW, -sh.y * hostH, hostW, hostH);
  }
  function applyViewMode(v: ViewMode) {
    const plan = v === "plan";
    controls.enableRotate = !plan;
    controls.mouseButtons.LEFT = plan ? THREE.MOUSE.PAN : THREE.MOUSE.ROTATE;
    controls.touches.ONE = plan ? THREE.TOUCH.PAN : THREE.TOUCH.ROTATE;
    controls.minPolarAngle = 0;
  }
  function setLimits(h: NonNullable<typeof home>) {
    controls.minDistance = h.dist * 0.15;
    controls.maxDistance = h.dist * 2.4;
  }
  function snapHome() {
    if (!home) return;
    tween = null;
    controls.enableDamping = false;
    controls.update();
    camera.position.copy(home.pos);
    controls.target.copy(home.target);
    setLimits(home);
    curShift = { ...home.shift };
    applyShift(curShift);
    applyViewMode(home.view);
    camera.lookAt(controls.target);
    controls.update();
    controls.enableDamping = !reduced;
    request();
  }
  function startTween() {
    if (!home) return;
    if (reduced) {
      snapHome();
      return;
    }
    controls.enableDamping = false;
    controls.update();
    const off = camera.position.clone().sub(controls.target);
    tween = { t0: performance.now(), dur: 650, fromDir: off.clone().normalize(), fromDist: off.length(), fromTarget: controls.target.clone(), fromShift: { ...curShift } };
    applyViewMode(home.view);
    controls.maxDistance = Math.max(controls.maxDistance, home.dist * 2.4);
    request();
  }
  function stepTween(now: number) {
    if (!tween || !home) return;
    const k = Math.min(1, (now - tween.t0) / tween.dur);
    const e = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;
    const dir = tween.fromDir.clone().lerp(home.pos.clone().sub(home.target).normalize(), e).normalize();
    const dist = tween.fromDist + (home.dist - tween.fromDist) * e;
    controls.target.copy(tween.fromTarget).lerp(home.target, e);
    camera.position.copy(controls.target).addScaledVector(dir, dist);
    curShift = { x: tween.fromShift.x + (home.shift.x - tween.fromShift.x) * e, y: tween.fromShift.y + (home.shift.y - tween.fromShift.y) * e };
    applyShift(curShift);
    controls.update();
    if (k >= 1) {
      tween = null;
      controls.enableDamping = !reduced;
      setLimits(home);
    }
  }

  function refit() {
    fitPts = [...trackFit, ...pitPts];
    home = computeHome(view);
    if (!userMoved) snapHome();
    request();
  }

  // ----- sizing -----
  function resize() {
    if (disposed) return;
    hostW = Math.max(1, host.clientWidth);
    hostH = Math.max(1, host.clientHeight);
    renderer.setSize(hostW, hostH, false);
    composer.setSize(hostW, hostH);
    bloom.setSize(hostW, hostH);
    camera.aspect = hostW / hostH;
    camera.updateProjectionMatrix();
    home = computeHome(view);
    if (!userMoved) snapHome();
    else {
      applyShift(curShift);
      camera.updateProjectionMatrix();
    }
    request();
  }
  const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => (host.clientWidth !== hostW || host.clientHeight !== hostH ? resize() : undefined)) : null;
  ro?.observe(host);

  // ----- render loop: on demand, about 30 fps while moving -----
  let raf = 0;
  let needs = true;
  let lastT = 0;
  function request() {
    needs = true;
    if (!raf && !disposed) raf = requestAnimationFrame(frame);
  }
  function frame(t: number) {
    raf = 0;
    if (disposed) return;
    if (lastT && t - lastT < 29) {
      raf = requestAnimationFrame(frame);
      return;
    }
    lastT = t;
    if (tween) {
      stepTween(performance.now());
      needs = true;
      if (!raf) raf = requestAnimationFrame(frame);
    }
    controls.update();
    if (stepDim(performance.now())) {
      needs = true;
      if (!raf) raf = requestAnimationFrame(frame);
    }
    if (sceneryDirty) {
      rebuildScenery();
      needs = true;
    }
    if (needs) {
      needs = false;
      render();
    }
  }

  // ----- cars: orbs, rings, pick spheres, labels, trails -----
  const ringGeo = new THREE.RingGeometry(1.45, 1.6, 48);
  const pickGeo = new THREE.SphereGeometry(1, 8, 6);
  const ringMat = new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide, toneMapped: false, depthTest: false, transparent: true, opacity: 0.85 });
  const pickMat = new THREE.MeshBasicMaterial({ visible: false });
  const glowTex = new Map<string, THREE.CanvasTexture>();
  /** White-hot centre, then the driver colour, then nothing: the whole marker. */
  function glowTexture(hex: string): THREE.CanvasTexture {
    const hit = glowTex.get(hex);
    if (hit) return hit;
    const S = 128;
    const cv = document.createElement("canvas");
    cv.width = cv.height = S;
    const g = cv.getContext("2d");
    const t = new THREE.CanvasTexture(cv);
    t.colorSpace = THREE.SRGBColorSpace;
    if (g) {
      const c2 = new THREE.Color(hex).convertLinearToSRGB();
      const css = (a: number) => `rgba(${Math.round(c2.r * 255)},${Math.round(c2.g * 255)},${Math.round(c2.b * 255)},${a})`;
      const gr = g.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2);
      // tight: white-hot centre, driver colour by ~25% radius, a faint halo, nothing by ~55%
      gr.addColorStop(0, "rgba(255,255,255,1)");
      gr.addColorStop(0.1, "rgba(255,255,255,0.97)");
      gr.addColorStop(0.25, css(0.95));
      gr.addColorStop(0.36, css(0.34));
      gr.addColorStop(0.45, css(0.1));
      gr.addColorStop(0.55, css(0));
      gr.addColorStop(1, css(0));
      g.fillStyle = gr;
      g.fillRect(0, 0, S, S);
    }
    glowTex.set(hex, t);
    return t;
  }

  /** Ease every car's dim value towards its target; true while any is still moving. */
  function stepDim(now: number): boolean {
    const dt = lastDimT ? Math.min(100, now - lastDimT) : 16;
    lastDimT = now;
    let moving = false;
    for (const c of cars.values()) {
      if (c.dim === c.dimTo) continue;
      const step = reduced ? 1 : dt / DIM_MS;
      c.dim = c.dim < c.dimTo ? Math.min(c.dimTo, c.dim + step) : Math.max(c.dimTo, c.dim - step);
      if (c.dim !== c.dimTo) moving = true;
    }
    if (!moving) lastDimT = 0;
    return moving;
  }

  // The beacon: a thin vertical light line rising from the pinned car, drawn over everything.
  const beaconPos = new THREE.BufferAttribute(new Float32Array(12), 3);
  beaconPos.setUsage(THREE.DynamicDrawUsage);
  const beaconCol = new THREE.BufferAttribute(new Float32Array(12), 3);
  const beaconGeo = new THREE.BufferGeometry();
  beaconGeo.setAttribute("position", beaconPos);
  beaconGeo.setAttribute("color", beaconCol);
  beaconGeo.setIndex([0, 1, 2, 1, 3, 2]);
  const beacon = new THREE.Mesh(
    beaconGeo,
    new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, blending: THREE.AdditiveBlending, depthTest: false, depthWrite: false, side: THREE.DoubleSide, toneMapped: false }),
  );
  beacon.frustumCulled = false;
  beacon.renderOrder = 9;
  beacon.visible = false;
  scene.add(beacon);
  let beaconHex = "";
  function setBeaconColour(colour: THREE.Color, hex: string) {
    if (beaconHex === hex) return;
    beaconHex = hex;
    const b = colour.clone().lerp(new THREE.Color(1, 1, 1), 0.35).multiplyScalar(2.4);
    const a = beaconCol.array as Float32Array;
    a.set([b.r, b.g, b.b, b.r, b.g, b.b, 0, 0, 0, 0, 0, 0]);
    beaconCol.needsUpdate = true;
  }

  function setHover(code: string | null) {
    if (hoverCode === code) return;
    hoverCode = code;
    canvas.style.cursor = code ? "pointer" : "";
    request();
  }

  function makeCar(driver: string, hex: string): CarObj {
    const colour = new THREE.Color(hex);
    const group = new THREE.Group();
    const ring = new THREE.Mesh(ringGeo, ringMat);
    ring.visible = false;
    ring.renderOrder = 5;
    const pick = new THREE.Mesh(pickGeo, pickMat);
    pick.scale.setScalar(2.4);
    pick.userData.driver = driver;
    group.add(ring, pick);
    group.visible = false;
    carsScene.add(group);

    const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture(hex), blending: THREE.AdditiveBlending, depthTest: false, depthWrite: false, transparent: true }));
    glow.renderOrder = 6;
    glow.visible = false;
    carsScene.add(glow); // after the composer: sharp, never bloomed
    const slate = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture(SLATE), blending: THREE.AdditiveBlending, depthTest: false, depthWrite: false, transparent: true, opacity: 0 }));
    slate.renderOrder = 6;
    slate.visible = false;
    carsScene.add(slate);

    const trailGeo = new THREE.BufferGeometry();
    const trailPos = new THREE.BufferAttribute(new Float32Array(MAX_TRAIL_POINTS * 2 * 3), 3);
    const trailCol = new THREE.BufferAttribute(new Float32Array(MAX_TRAIL_POINTS * 2 * 3), 3);
    const trailIdx = new THREE.BufferAttribute(new Uint32Array((MAX_TRAIL_POINTS - 1) * 6), 1);
    trailPos.setUsage(THREE.DynamicDrawUsage);
    trailCol.setUsage(THREE.DynamicDrawUsage);
    trailIdx.setUsage(THREE.DynamicDrawUsage);
    trailGeo.setAttribute("position", trailPos);
    trailGeo.setAttribute("color", trailCol);
    trailGeo.setIndex(trailIdx);
    trailGeo.setDrawRange(0, 0);
    const trail = new THREE.Mesh(trailGeo, new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }));
    trail.frustumCulled = false;
    trail.renderOrder = 3;
    scene.add(trail);

    const el = document.createElement("button");
    el.type = "button";
    el.className = "ts-label";
    el.dataset.driver = driver;
    el.hidden = true;
    el.style.setProperty("--c", hex);
    el.style.width = `${LAB_W}px`;
    el.style.height = `${LAB_H}px`;
    el.setAttribute("aria-label", `Select ${driver}`);
    const bar = document.createElement("i");
    bar.style.background = hex;
    const text = document.createElement("span");
    text.textContent = driver;
    el.append(bar, text);
    el.addEventListener("click", (ev) => {
      ev.stopPropagation();
      opts.onPick(driver);
    });
    el.addEventListener("pointerenter", () => setHover(driver));
    el.addEventListener("pointerleave", () => setHover(null));
    layer.appendChild(el);
    return { driver, hex, colour, group, ring, pick, glow, slate, dim: 0, dimTo: 0, trail, trailPos, trailCol, trailIdx, el, surf: new THREE.Vector3(), vis: false };
  }

  function dropCar(c: CarObj) {
    carsScene.remove(c.group);
    carsScene.remove(c.glow);
    carsScene.remove(c.slate);
    scene.remove(c.trail);
    c.trail.geometry.dispose();
    (c.trail.material as THREE.Material).dispose();
    (c.glow.material as THREE.Material).dispose();
    (c.slate.material as THREE.Material).dispose();
    c.el.remove();
    cars.delete(c.driver);
  }

  function heightOf(x: number, y: number): number {
    if (!model || !model.hasHeight) return 0;
    const key = `${x},${y}`;
    const hit = heightCache.get(key);
    if (hit !== undefined) return hit;
    const h = nearestOutlineHeight(model, x, y);
    if (heightCache.size > 60000) heightCache.clear();
    heightCache.set(key, h);
    return h;
  }

  /** The trail as a flat ribbon lying along the samples, brighter towards the car. */
  function writeTrail(c: CarObj, runs: TrailRun[], isPinned: boolean) {
    const pos = c.trailPos.array as Float32Array;
    const col = c.trailCol.array as Float32Array;
    const idx = c.trailIdx.array as Uint32Array;
    const half = isPinned ? 0.5 : 0.32;
    const gain = isPinned ? 0.9 : 0.6;
    let v = 0;
    let ni = 0;
    for (const run of runs) {
      const p = run.pts;
      const base = v;
      const start = p.length > MAX_TRAIL_POINTS - v / 2 ? p.length - (MAX_TRAIL_POINTS - v / 2) : 0;
      for (let k = start; k < p.length; k++) {
        if (v / 2 >= MAX_TRAIL_POINTS) break;
        const here = model ? scenePoint(model, p[k].x, p[k].y, heightOf(p[k].x, p[k].y)) : ([0, 0, 0] as Vec3);
        const a = k > 0 ? p[k - 1] : p[k];
        const b = k < p.length - 1 ? p[k + 1] : p[k];
        const pa = model ? scenePoint(model, a.x, a.y, 0) : ([0, 0, 0] as Vec3);
        const pb = model ? scenePoint(model, b.x, b.y, 0) : ([0, 0, 0] as Vec3);
        let dx = pb[0] - pa[0];
        let dz = pb[2] - pa[2];
        const len = Math.hypot(dx, dz) || 1;
        dx /= len;
        dz /= len;
        const nx = -dz * half;
        const nz = dx * half;
        const f = Math.pow(p[k].u, 1.5) * gain;
        const o = v * 3;
        pos[o] = here[0] + nx;
        pos[o + 1] = here[1] + 0.12;
        pos[o + 2] = here[2] + nz;
        pos[o + 3] = here[0] - nx;
        pos[o + 4] = here[1] + 0.12;
        pos[o + 5] = here[2] - nz;
        for (let s = 0; s < 2; s++) {
          col[o + s * 3] = c.colour.r * f;
          col[o + s * 3 + 1] = c.colour.g * f;
          col[o + s * 3 + 2] = c.colour.b * f;
        }
        if (v > base) {
          const q = v;
          idx[ni++] = q - 2;
          idx[ni++] = q - 1;
          idx[ni++] = q;
          idx[ni++] = q - 1;
          idx[ni++] = q + 1;
          idx[ni++] = q;
        }
        v += 2;
      }
    }
    c.trailPos.needsUpdate = true;
    c.trailCol.needsUpdate = true;
    c.trailIdx.needsUpdate = true;
    c.trail.geometry.setDrawRange(0, ni);
  }

  const camFwd = new THREE.Vector3();
  const camLook = new THREE.Vector3();
  const beaconDir = new THREE.Vector3();
  const beaconSide = new THREE.Vector3();
  function placeMarkers() {
    beaconOn = false;
    const mini = layout.mode === "mini";
    for (const c of cars.values()) {
      if (!c.vis) continue;
      const isPinned = pinned === c.driver;
      const hover = hoverCode === c.driver;
      const d = camera.position.distanceTo(c.surf);
      const k = Math.pow(d / (home?.dist || 200), 0.85);
      const r = MARKER_R * k * (isPinned ? 1.7 : hover ? 1.2 : 1);
      c.group.scale.setScalar(r);
      c.group.position.set(c.surf.x, c.surf.y + r * 0.9, c.surf.z);
      c.glow.position.copy(c.group.position);
      c.slate.position.copy(c.group.position);
      // constant on-screen size: the texture's core is ~55% of the quad, so the quad is ~1.8x the dot
      const px = (isPinned ? 14 : hover ? 12 : 10) * 1.8;
      const size = (px * 2 * camFwd.copy(c.group.position).sub(camera.position).dot(camLook.set(0, 0, -1).applyQuaternion(camera.quaternion))) / (hostH * camera.projectionMatrix.elements[5]);
      c.glow.scale.setScalar(size);
      c.slate.scale.setScalar(size * (1 - 0.45 * c.dim));
      (c.glow.material as THREE.SpriteMaterial).opacity = 1 - c.dim;
      (c.slate.material as THREE.SpriteMaterial).opacity = 0.3 * c.dim;
      c.glow.visible = c.dim < 1;
      c.slate.visible = c.dim > 0;
      c.glow.renderOrder = isPinned ? 7 : 6;
      (c.trail.material as THREE.MeshBasicMaterial).opacity = 1 - 0.85 * c.dim;
      c.ring.visible = isPinned;
      if (isPinned) {
        c.ring.quaternion.copy(camera.quaternion);
        // beacon quad: from the car along "up" (world up, or the screen's up in plan view), facing the camera
        const h = BEACON_H * k * (mini ? 0.5 : 1);
        if (view === "plan") beaconDir.set(0, 1, 0).applyQuaternion(camera.quaternion);
        else beaconDir.set(0, 1, 0);
        camFwd.copy(c.group.position).sub(camera.position).normalize();
        beaconSide.crossVectors(beaconDir, camFwd).normalize().multiplyScalar(0.2 * k * (mini ? 0.8 : 1));
        const b = c.group.position;
        const a = beaconPos.array as Float32Array;
        a[0] = b.x - beaconSide.x; a[1] = b.y - beaconSide.y; a[2] = b.z - beaconSide.z;
        a[3] = b.x + beaconSide.x; a[4] = b.y + beaconSide.y; a[5] = b.z + beaconSide.z;
        beaconTop.copy(b).addScaledVector(beaconDir, h);
        a[6] = beaconTop.x - beaconSide.x * 0.5; a[7] = beaconTop.y - beaconSide.y * 0.5; a[8] = beaconTop.z - beaconSide.z * 0.5;
        a[9] = beaconTop.x + beaconSide.x * 0.5; a[10] = beaconTop.y + beaconSide.y * 0.5; a[11] = beaconTop.z + beaconSide.z * 0.5;
        beaconPos.needsUpdate = true;
        setBeaconColour(c.colour, c.hex);
        beaconOn = true;
      }
    }
    beacon.visible = beaconOn;
  }

  // ----- labels: pinned first, then hover, then tower order; one that would collide is not shown -----
  const tmpV = new THREE.Vector3();
  const sp = { x: 0, y: 0, on: false };
  function proj(v: THREE.Vector3, out: typeof sp) {
    tmpV.copy(v).project(camera);
    out.x = (tmpV.x * 0.5 + 0.5) * hostW;
    out.y = (-tmpV.y * 0.5 + 0.5) * hostH;
    out.on = tmpV.z < 1 && tmpV.z > -1 && out.x > -40 && out.x < hostW + 40 && out.y > -40 && out.y < hostH + 40;
    return out;
  }
  function labelRect(c: CarObj): LabelBox | null {
    if (pinned === c.driver && beaconOn) {
      // anchored at the top of the beacon, centred on it
      const t = proj(beaconTop, sp);
      if (!t.on) return null;
      return { x: Math.max(2, Math.min(hostW - LAB_W - 2, t.x - LAB_W / 2)), y: Math.max(2, Math.min(hostH - LAB_H - 2, t.y - LAB_H - 3)), w: LAB_W, h: LAB_H };
    }
    const p = proj(c.group.position, sp);
    if (!p.on) return null;
    const rad = 12 * (pinned === c.driver ? 1.5 : 1);
    let x = p.x + rad + 2;
    if (x + LAB_W > hostW - 4) x = p.x - rad - 2 - LAB_W;
    return { x, y: Math.max(2, Math.min(hostH - LAB_H - 2, p.y - LAB_H / 2)), w: LAB_W, h: LAB_H };
  }
  function updateLabels() {
    const compact = layout.mode === "mini";
    const rects: LabelBox[] = [];
    const ord = labelOrder(tower, [...cars.keys()], pinned, hoverCode);
    // the mini stage labels the pinned car and the race leader (first in the tower that is on the track)
    const first = tower.find((d) => cars.get(d)?.vis) ?? ord.find((d) => cars.get(d)?.vis) ?? null;
    const hide = (c: CarObj) => {
      if (!c.el.hidden) c.el.hidden = true;
    };
    for (const d of ord) {
      const c = cars.get(d);
      if (!c) continue;
      const force = d === pinned || d === hoverCode;
      const want = force || !compact || d === first;
      if (!c.vis || !want) {
        hide(c);
        continue;
      }
      const r = labelRect(c);
      if (!r || (!force && rects.some((q) => labelsOverlap(r, q, PAD)))) {
        hide(c);
        continue;
      }
      rects.push(r);
      c.el.style.transform = `translate(${Math.round(r.x)}px,${Math.round(r.y)}px)`;
      if (c.el.hidden) c.el.hidden = false;
      c.el.classList.toggle("is-pinned", pinned === d);
      c.el.classList.toggle("is-hover", hoverCode === d);
    }
  }

  function render() {
    placeMarkers();
    renderer.setRenderTarget(null);
    renderer.clear();
    composer.render();
    renderer.clearDepth();
    renderer.render(carsScene, camera);
    updateLabels();
  }

  // ----- picking: a click that did not drag; hover shows a label -----
  const ray = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  function pickAt(clientX: number, clientY: number): string | null {
    const b = canvas.getBoundingClientRect();
    ndc.set(((clientX - b.left) / b.width) * 2 - 1, -((clientY - b.top) / b.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const list: THREE.Object3D[] = [];
    for (const c of cars.values()) if (c.vis) list.push(c.pick);
    carsScene.updateMatrixWorld();
    const h = ray.intersectObjects(list, false);
    return h.length ? (h[0].object.userData.driver as string) : null;
  }
  let down: { x: number; y: number } | null = null;
  const onMove = (e: PointerEvent) => {
    if (e.buttons) return;
    setHover(pickAt(e.clientX, e.clientY));
  };
  const onLeave = () => setHover(null);
  const onDown = (e: PointerEvent) => {
    down = { x: e.clientX, y: e.clientY };
  };
  const onClick = (e: MouseEvent) => {
    if (down && Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5) return;
    const who = pickAt(e.clientX, e.clientY);
    if (who) opts.onPick(who);
  };
  const onLost = (e: Event) => {
    e.preventDefault();
    opts.onLost?.();
  };
  // ctrl + wheel zooms; a plain wheel scrolls the page
  const onWheel = (e: WheelEvent) => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    tween = null;
    userMoved = true;
    const off = camera.position.clone().sub(controls.target);
    const nd = THREE.MathUtils.clamp(off.length() * Math.exp(e.deltaY * 0.0022), controls.minDistance, controls.maxDistance);
    camera.position.copy(controls.target).addScaledVector(off.normalize(), nd);
    controls.update();
    request();
  };
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointerleave", onLeave);
  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("click", onClick);
  canvas.addEventListener("wheel", onWheel, { passive: false });
  canvas.addEventListener("webglcontextlost", onLost);

  home = computeHome(view);
  camera.aspect = hostW / hostH;
  camera.updateProjectionMatrix();
  snapHome();
  request();

  return {
    setTrack(m, sectorEnds) {
      model = m;
      heightCache.clear();
      scene.remove(trackGroup);
      disposeTree(trackGroup);
      trackFit = [];
      dropStartLine();
      detail = [];
      trackGroup = m ? buildTrack(m, sectorEnds) : new THREE.Group();
      scene.add(trackGroup);
      if (!m) road = null;
      if (pitPts.length >= 2) {
        // the pit lane's width follows the road's
        scene.remove(pitGroup);
        disposeTree(pitGroup);
        pitGroup = m ? buildPit(pitPts) : new THREE.Group();
        scene.add(pitGroup);
      }
      sceneryDirty = true;
      userMoved = false;
      refit();
    },
    setPit(points) {
      scene.remove(pitGroup);
      disposeTree(pitGroup);
      pitPts = points ?? [];
      pitGroup = points && model ? buildPit(points) : new THREE.Group();
      scene.add(pitGroup);
      sceneryDirty = true;
      refit();
    },
    setCars(list, trails, pin, order) {
      pinned = pin;
      tower = order;
      const seen = new Set<string>();
      for (const car of list) {
        seen.add(car.driver);
        let c = cars.get(car.driver);
        if (c && c.hex !== car.colour) {
          dropCar(c);
          c = undefined;
        }
        if (!c) {
          c = makeCar(car.driver, car.colour);
          cars.set(car.driver, c);
        }
        const isPinned = car.driver === pin;
        const p: Vec3 = model ? carScenePoint(model, car.x, car.y) : [0, 0, 0];
        c.vis = model !== null;
        c.group.visible = c.vis;
        c.glow.visible = c.vis;
        c.slate.visible = c.vis && c.dim > 0;
        c.dimTo = pin !== null && !isPinned ? 1 : 0;
        if (reduced || (pinnedPrev === null && pin === null)) c.dim = c.dimTo;
        c.surf.set(p[0], p[1], p[2]);
        c.el.classList.toggle("dim", pin !== null && !isPinned);
        writeTrail(c, trails.get(car.driver) ?? [], isPinned);
      }
      for (const c of [...cars.values()]) if (!seen.has(c.driver)) dropCar(c);
      pinnedPrev = pin;
      request();
    },
    setView(v) {
      if (v === view) return;
      view = v;
      home = computeHome(view);
      userMoved = false;
      startTween();
      request();
    },
    setLayout(l) {
      layout = l;
      host.classList.toggle("ts-mini", l.mode === "mini");
      applyDetail();
      userMoved = false;
      resize();
    },
    reset() {
      userMoved = false;
      tween = null;
      controls.enableDamping = false;
      controls.update();
      home = computeHome(view);
      camera.position.copy(home.pos);
      controls.target.copy(home.target);
      curShift = { ...home.shift };
      applyShift(curShift);
      applyViewMode(home.view);
      setLimits(home);
      controls.update();
      controls.enableDamping = !reduced;
      request();
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      if (raf) cancelAnimationFrame(raf);
      ro?.disconnect();
      reduce?.removeEventListener?.("change", onReduce);
      canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerleave", onLeave);
      canvas.removeEventListener("pointerdown", onDown);
      canvas.removeEventListener("click", onClick);
      canvas.removeEventListener("wheel", onWheel);
      canvas.removeEventListener("webglcontextlost", onLost);
      controls.dispose();
      for (const c of [...cars.values()]) dropCar(c);
      dropStartLine();
      const seenG = new Set<THREE.BufferGeometry>();
      const seenM = new Set<THREE.Material>();
      disposeTree(scene, seenG, seenM);
      disposeTree(carsScene, seenG, seenM);
      beaconGeo.dispose();
      (beacon.material as THREE.Material).dispose();
      ringGeo.dispose();
      pickGeo.dispose();
      ringMat.dispose();
      pickMat.dispose();
      for (const t of glowTex.values()) t.dispose();
      composer.passes.forEach((p) => p.dispose?.());
      composer.dispose();
      rt.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      canvas.remove();
      layer.remove();
      host.classList.remove("ts-mini");
    },
  };
}

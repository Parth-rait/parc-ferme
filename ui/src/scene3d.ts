// The three.js scene of the Pit Wall Replay (D78). It draws what `src/replay3d.ts` computed and nothing else:
// the measured outline as a glowing tube over a faint ground grid, each car as a generic glowing sphere in its
// neutral driver colour (no car model, no team colour), a short fading ribbon behind it cut from its measured
// samples, and a small label on a thin leader line. There is one renderer, one canvas, no animation loop of its
// own: it draws when told to (a new clock value, a drag, a resize), so a paused replay costs nothing.
// Loaded only by the Replay view (React.lazy), so three stays out of the main chunk.

import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import {
  cameraPose,
  carScenePoint,
  nearestOutlineHeight,
  scenePoint,
  type OutlineModel,
  type TrailRun,
  type Vec3,
  type ViewMode,
} from "./replay3d";

export const TEAL = 0x5fe3d4;
export const VIOLET = 0xa58bff;
const VOID = 0x030507;

export interface SceneCar {
  driver: string;
  /** Map position in metres (the API's samples; between two samples it is the display point). */
  x: number;
  y: number;
  colour: string;
}

export interface ReplayScene {
  setOutline(model: OutlineModel | null): void;
  setCars(cars: SceneCar[], trails: ReadonlyMap<string, TrailRun[]>, pinned: string | null): void;
  setView(view: ViewMode): void;
  dispose(): void;
}

export interface SceneOptions {
  /** Called with the driver code when a car or its label is clicked. */
  onPick: (driver: string) => void;
  /** Called when the browser takes the WebGL context away. */
  onLost?: () => void;
}

const MAX_TRAIL_POINTS = 360;
const GROUND_Y = -2.5;
const MAX_CURVE_POINTS = 700;

interface CarObj {
  group: THREE.Group;
  core: THREE.Mesh;
  halo: THREE.Mesh;
  trail: THREE.Mesh;
  trailPos: THREE.BufferAttribute;
  trailCol: THREE.BufferAttribute;
  trailIdx: THREE.BufferAttribute;
  label: HTMLDivElement;
  colour: THREE.Color;
  hex: string;
  /** Where the car is in the scene, kept for the label. */
  at: THREE.Vector3;
  visible: boolean;
}

function disposeTree(root: THREE.Object3D): void {
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    if (m.geometry) m.geometry.dispose();
    const mat = (m as { material?: THREE.Material | THREE.Material[] }).material;
    if (Array.isArray(mat)) mat.forEach((x) => x.dispose());
    else if (mat) mat.dispose();
  });
}

/** Make the scene in `host`. Throws when WebGL is not available, so the caller can fall back to the 2D map. */
export function createReplayScene(host: HTMLElement, opts: SceneOptions): ReplayScene {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
  const canvas = renderer.domElement;
  canvas.style.display = "block";
  canvas.style.width = "100%";
  canvas.style.height = "100%";
  canvas.setAttribute("data-testid", "map-3d-canvas");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "3D replay of the circuit outline and the cars. Drag to turn, scroll to zoom; click a car to pin it.");
  host.prepend(canvas);

  const labels = document.createElement("div");
  labels.className = "labels3d";
  host.appendChild(labels);

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(VOID, 0.0032);
  const camera = new THREE.PerspectiveCamera(36, 1.5, 0.5, 1000);

  // ---- the ground: a faint grid, fixed
  const grid = new THREE.GridHelper(320, 64, TEAL, TEAL);
  const gridMat = grid.material as THREE.LineBasicMaterial;
  gridMat.transparent = true;
  gridMat.opacity = 0.075;
  gridMat.depthWrite = false;
  grid.position.y = GROUND_Y - 0.3;
  scene.add(grid);

  let trackGroup = new THREE.Group();
  scene.add(trackGroup);
  const carsGroup = new THREE.Group();
  scene.add(carsGroup);

  const sphere = new THREE.SphereGeometry(1, 22, 16);
  const cars = new Map<string, CarObj>();
  const haloMeshes: THREE.Mesh[] = [];

  let model: OutlineModel | null = null;
  let view: ViewMode = "3d";
  let width = 1;
  let height = 1;
  let userMoved = false;
  let raf = 0;
  let disposed = false;
  const heightCache = new Map<string, number>();

  // ---- camera and controls
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = false; // no inertia: a drag stops when the pointer does
  controls.screenSpacePanning = true;
  controls.maxPolarAngle = Math.PI * 0.485;

  const requestRender = () => {
    if (raf || disposed) return;
    raf = window.requestAnimationFrame(() => {
      raf = 0;
      render();
    });
  };

  const applyPose = () => {
    const pose = cameraPose(model, view, width / height);
    camera.fov = pose.fov;
    camera.near = pose.near;
    camera.far = pose.far;
    camera.up.set(0, 1, 0);
    camera.position.set(...pose.position);
    controls.target.set(...pose.target);
    const dist = camera.position.distanceTo(controls.target);
    controls.minDistance = dist * 0.2;
    controls.maxDistance = dist * 2.4;
    controls.enableRotate = view === "3d";
    camera.updateProjectionMatrix();
    controls.update();
    userMoved = false;
  };

  controls.addEventListener("start", () => {
    userMoved = true;
  });
  controls.addEventListener("change", requestRender);

  // ---- picking: a click that did not drag
  const ray = new THREE.Raycaster();
  let down: { x: number; y: number } | null = null;
  const onDown = (e: PointerEvent) => {
    down = { x: e.clientX, y: e.clientY };
  };
  const onUp = (e: PointerEvent) => {
    if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5) {
      down = null;
      return;
    }
    down = null;
    const r = canvas.getBoundingClientRect();
    const ndc = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObjects(haloMeshes, false)[0];
    const who = hit?.object.userData.driver as string | undefined;
    if (who) opts.onPick(who);
  };
  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("pointerup", onUp);
  const onLost = (e: Event) => {
    e.preventDefault();
    opts.onLost?.();
  };
  canvas.addEventListener("webglcontextlost", onLost);

  // ---- resize
  const resize = () => {
    width = Math.max(1, host.clientWidth);
    height = Math.max(1, host.clientHeight);
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    if (!userMoved) applyPose();
    requestRender();
  };
  const ro = new ResizeObserver(resize);
  ro.observe(host);

  // ---- the track
  const additive = (color: number, opacity: number) =>
    new THREE.MeshBasicMaterial({ color, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false });

  function buildTrack(m: OutlineModel): THREE.Group {
    const g = new THREE.Group();
    // thin the points and drop repeats: a Catmull-Rom curve needs distinct control points
    const step = Math.max(1, Math.ceil(m.points.length / MAX_CURVE_POINTS));
    const pts: THREE.Vector3[] = [];
    for (let i = 0; i < m.points.length; i += step) {
      const p = new THREE.Vector3(...m.points[i]);
      if (pts.length === 0 || pts[pts.length - 1].distanceToSquared(p) > 1e-6) pts.push(p);
    }
    if (pts.length > 2 && pts[0].distanceToSquared(pts[pts.length - 1]) < 1e-6) pts.pop();
    if (pts.length < 3) return g;
    const curve = new THREE.CatmullRomCurve3(pts, true, "centripetal");
    const segs = Math.min(2400, pts.length * 3);
    const tube = (r: number, mat: THREE.Material, c: THREE.CatmullRomCurve3 = curve, radial = 8) =>
      new THREE.Mesh(new THREE.TubeGeometry(c, segs, r, radial, true), mat);
    g.add(tube(0.3, new THREE.MeshBasicMaterial({ color: TEAL })));
    g.add(tube(1.0, additive(TEAL, 0.17)));
    g.add(tube(2.3, additive(TEAL, 0.055)));
    // the violet underglow: the same line laid on the ground, wide and flat
    const ground = new THREE.CatmullRomCurve3(
      pts.map((p) => new THREE.Vector3(p.x, GROUND_Y, p.z)),
      true,
      "centripetal",
    );
    const under = tube(2.6, additive(VIOLET, 0.2), ground, 6);
    under.scale.y = 0.12;
    under.position.y = GROUND_Y * (1 - 0.12);
    g.add(under);
    const underWide = tube(6, additive(VIOLET, 0.06), ground, 6);
    underWide.scale.y = 0.06;
    underWide.position.y = GROUND_Y * (1 - 0.06);
    g.add(underWide);
    if (m.hasHeight && m.height > 1) {
      // hairlines from the track down to the ground: they read the elevation
      const every = Math.max(1, Math.round(pts.length / 70));
      const verts: number[] = [];
      for (let i = 0; i < pts.length; i += every) verts.push(pts[i].x, pts[i].y, pts[i].z, pts[i].x, GROUND_Y, pts[i].z);
      const geo = new THREE.BufferGeometry();
      geo.setAttribute("position", new THREE.Float32BufferAttribute(verts, 3));
      g.add(new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: VIOLET, transparent: true, opacity: 0.2, blending: THREE.AdditiveBlending, depthWrite: false })));
    }
    return g;
  }

  // ---- the cars
  function makeCar(driver: string, hex: string): CarObj {
    const colour = new THREE.Color(hex);
    const group = new THREE.Group();
    const core = new THREE.Mesh(sphere, new THREE.MeshBasicMaterial({ color: colour }));
    const halo = new THREE.Mesh(sphere, additive(colour.getHex(), 0.22));
    halo.userData.driver = driver;
    group.add(halo, core);
    carsGroup.add(group);
    haloMeshes.push(halo);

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
    const trail = new THREE.Mesh(
      trailGeo,
      new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }),
    );
    trail.frustumCulled = false;
    scene.add(trail);

    const label = document.createElement("div");
    label.className = "car-label";
    label.dataset.driver = driver;
    label.style.setProperty("--car", hex);
    const text = document.createElement("span");
    text.className = "car-label-text";
    text.textContent = driver;
    const line = document.createElement("span");
    line.className = "car-label-line";
    label.append(text, line);
    label.addEventListener("click", () => opts.onPick(driver));
    labels.appendChild(label);

    return { group, core, halo, trail, trailPos, trailCol, trailIdx, label, colour, hex, at: new THREE.Vector3(), visible: true };
  }

  function dropCar(driver: string, c: CarObj) {
    carsGroup.remove(c.group);
    scene.remove(c.trail);
    c.trail.geometry.dispose();
    (c.trail.material as THREE.Material).dispose();
    (c.core.material as THREE.Material).dispose();
    (c.halo.material as THREE.Material).dispose();
    const i = haloMeshes.indexOf(c.halo);
    if (i >= 0) haloMeshes.splice(i, 1);
    c.label.remove();
    cars.delete(driver);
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
  function writeTrail(c: CarObj, runs: TrailRun[], pinned: boolean) {
    const pos = c.trailPos.array as Float32Array;
    const col = c.trailCol.array as Float32Array;
    const idx = c.trailIdx.array as Uint32Array;
    const half = pinned ? 0.85 : 0.55;
    const gain = pinned ? 1.15 : 0.95;
    let v = 0;
    let ni = 0;
    for (const run of runs) {
      const p = run.pts;
      const base = v;
      const start = p.length > (MAX_TRAIL_POINTS - v / 2) ? p.length - (MAX_TRAIL_POINTS - v / 2) : 0;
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
        pos[o + 1] = here[1] + 0.45;
        pos[o + 2] = here[2] + nz;
        pos[o + 3] = here[0] - nx;
        pos[o + 4] = here[1] + 0.45;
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

  const tmp = new THREE.Vector3();
  const LABEL_W = 40;
  const LABEL_H = 16;
  const LIFT_STEP = 17;
  function placeLabels() {
    // project every car, then stack the labels that would sit on top of each other: the pinned car first, then
    // the ones lowest on the screen; each one that collides is lifted a step further on a longer leader line
    const shown: { c: CarObj; px: number; py: number }[] = [];
    for (const c of cars.values()) {
      tmp.copy(c.at).project(camera);
      const on = c.visible && tmp.z < 1 && Math.abs(tmp.x) < 1.15 && Math.abs(tmp.y) < 1.15;
      c.label.style.visibility = on ? "visible" : "hidden";
      if (on) shown.push({ c, px: (tmp.x * 0.5 + 0.5) * width, py: (-tmp.y * 0.5 + 0.5) * height });
    }
    shown.sort((a, b) => (a.c.label.classList.contains("pinned") ? -1 : 0) - (b.c.label.classList.contains("pinned") ? -1 : 0) || b.py - a.py);
    const placed: { x: number; y: number }[] = [];
    for (const s of shown) {
      let lift = 0;
      for (let level = 0; level < 6; level++) {
        lift = level * LIFT_STEP;
        const y = s.py - lift;
        if (!placed.some((p) => Math.abs(p.x - s.px) < LABEL_W && Math.abs(p.y - y) < LABEL_H)) break;
      }
      placed.push({ x: s.px, y: s.py - lift });
      s.c.label.style.setProperty("--lift", `${lift}px`);
      s.c.label.style.transform = `translate(${s.px.toFixed(1)}px, ${s.py.toFixed(1)}px)`;
    }
  }
  function render() {
    renderer.render(scene, camera);
    placeLabels();
  }

  applyPose();
  resize();

  return {
    setOutline(m) {
      model = m;
      heightCache.clear();
      scene.remove(trackGroup);
      disposeTree(trackGroup);
      trackGroup = m ? buildTrack(m) : new THREE.Group();
      scene.add(trackGroup);
      applyPose();
      requestRender();
    },
    setCars(list, trails, pinned) {
      const seen = new Set<string>();
      for (const car of list) {
        seen.add(car.driver);
        let c = cars.get(car.driver);
        if (c && c.hex !== car.colour) {
          dropCar(car.driver, c);
          c = undefined;
        }
        if (!c) {
          c = makeCar(car.driver, car.colour);
          cars.set(car.driver, c);
        }
        const isPinned = car.driver === pinned;
        const p: Vec3 = model ? carScenePoint(model, car.x, car.y) : [0, 0, 0];
        c.visible = model !== null;
        c.group.position.set(...p);
        c.at.set(p[0], p[1] + 0.6, p[2]);
        c.core.scale.setScalar(isPinned ? 1.5 : 0.95);
        c.halo.scale.setScalar(isPinned ? 3.6 : 2.4);
        (c.halo.material as THREE.MeshBasicMaterial).opacity = isPinned ? 0.38 : 0.2;
        c.label.classList.toggle("pinned", isPinned);
        c.label.classList.toggle("dim", pinned !== null && !isPinned);
        c.group.renderOrder = isPinned ? 2 : 1;
        writeTrail(c, trails.get(car.driver) ?? [], isPinned);
      }
      for (const [d, c] of [...cars]) if (!seen.has(d)) dropCar(d, c);
      requestRender();
    },
    setView(v) {
      if (v === view) return;
      view = v;
      applyPose();
      requestRender();
    },
    dispose() {
      disposed = true;
      if (raf) window.cancelAnimationFrame(raf);
      ro.disconnect();
      canvas.removeEventListener("pointerdown", onDown);
      canvas.removeEventListener("pointerup", onUp);
      canvas.removeEventListener("webglcontextlost", onLost);
      controls.dispose();
      for (const [d, c] of [...cars]) dropCar(d, c);
      disposeTree(scene);
      sphere.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      canvas.remove();
      labels.remove();
    },
  };
}

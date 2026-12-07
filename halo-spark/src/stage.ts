// One WebGL renderer behind the page. Each [data-stage] section is a tall scroll track with a sticky
// window; while a stage's window is on screen, its model is drawn in that window, posed by how far the
// track has been scrolled. Nothing renders unless the scroll position or the size changes.
// The models are real cars and parts by named modellers (CC BY, credited on the page). Every material
// is replaced with bare metal, rubber or dark glass, which also removes any badge or livery texture.
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";

export type Pose = { yaw: number; distance: number; height: number; lookY: number; lift: number; x?: number; tilt?: number };
export type StageSpec = {
  id: string;
  url: string;
  /** Longest horizontal size the model is scaled to, in scene units. */
  size: number;
  ground: "light" | "dark";
  /** The pose at scroll progress p (0 → 1 through the stage's track). */
  pose(p: number): Pose;
};

const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
export const mix = (a: Pose, b: Pose, t: number): Pose => ({
  yaw: lerp(a.yaw, b.yaw, t), distance: lerp(a.distance, b.distance, t),
  height: lerp(a.height, b.height, t), lookY: lerp(a.lookY, b.lookY, t), lift: lerp(a.lift, b.lift, t),
  x: lerp(a.x ?? 0, b.x ?? 0, t), tilt: lerp(a.tilt ?? 0, b.tilt ?? 0, t),
});
/** Piecewise pose: keys are [progress, pose] in order; between keys the pose eases. */
export const keyed = (keys: [number, Pose][]) => (p: number): Pose => {
  if (p <= keys[0][0]) return keys[0][1];
  for (let i = 1; i < keys.length; i++) {
    if (p <= keys[i][0]) return mix(keys[i - 1][1], keys[i][1], ease((p - keys[i - 1][0]) / (keys[i][0] - keys[i - 1][0])));
  }
  return keys[keys.length - 1][1];
};

// —— finishes ——
const METAL = {
  body: () => new THREE.MeshPhysicalMaterial({ color: 0xd6d8db, metalness: 1, roughness: 0.14, clearcoat: 0.4, clearcoatRoughness: 0.12 }),
  dark: () => new THREE.MeshPhysicalMaterial({ color: 0x2a2c2f, metalness: 1, roughness: 0.22 }),
  chrome: () => new THREE.MeshPhysicalMaterial({ color: 0xf2f2f2, metalness: 1, roughness: 0.05 }),
  graphite: () => new THREE.MeshPhysicalMaterial({ color: 0x1a1b1d, metalness: 0.4, roughness: 0.4, clearcoat: 0.5, clearcoatRoughness: 0.25 }),
  rubber: () => new THREE.MeshStandardMaterial({ color: 0x141414, metalness: 0, roughness: 0.85 }),
  glass: () => new THREE.MeshPhysicalMaterial({ color: 0x0c0d0f, metalness: 0, roughness: 0.04, transparent: true, opacity: 0.72, clearcoat: 1 }),
};
type Finish = keyof typeof METAL;

/** Decide a finish from the material and mesh names a modeller gave; anything unnamed becomes body metal. */
export function finishFor(name: string): Finish {
  const n = name.toLowerCase();
  // The shipped models carry their finish as the material name (baked in look-dev); that name wins.
  const baked = n.split(" ")[0];
  if (baked in METAL) return baked as Finish;
  if (/tyre|tire|rubber|pneu|gomma/.test(n)) return "rubber";
  if (/glass|window|windshield|windscreen|lens|visor/.test(n)) return "glass";
  if (/chrome|rim|wheel|hub|bolt|nut|exhaust|mirror|light|lamp|metal|steel|alu/.test(n)) return "chrome";
  if (/carbon|interior|seat|leather|dash|black|plastic|grill|grille|vent|mesh|button|knob|cable/.test(n)) return "graphite";
  if (/brake|caliper|disc|disk|engine|block|pipe/.test(n)) return "dark";
  return "body";
}

function refinish(root: THREE.Object3D) {
  const cache = new Map<Finish, THREE.Material>();
  const get = (f: Finish) => cache.get(f) ?? cache.set(f, METAL[f]()).get(f)!;
  root.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
    const next = mats.map((m) => get(finishFor(`${m.name} ${mesh.name}`)));
    mesh.material = Array.isArray(mesh.material) ? next : next[0];
  });
}

// —— the studio: long softboxes in a closed room, so metal shows clean light lines ——
function studio(renderer: THREE.WebGLRenderer, tone: "light" | "dark") {
  const room = new THREE.Scene();
  room.add(new THREE.Mesh(new THREE.BoxGeometry(40, 20, 40), new THREE.MeshBasicMaterial({ color: tone === "light" ? 0x86878a : 0x111111, side: THREE.BackSide })));
  const box = (w: number, h: number, k: number, pos: [number, number, number]) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(1, 1, 1).multiplyScalar(k), side: THREE.DoubleSide }));
    m.position.set(...pos);
    m.lookAt(0, 1, 0);
    room.add(m);
  };
  box(22, 7, 4.5, [0, 9.5, 0.01]);
  box(3, 9, 4, [-13, 3.5, -3]);
  box(3, 9, 4, [13, 3.5, 3]);
  box(12, 5, 3.2, [9, 4, 12]);
  box(14, 3, 2.4, [0, 2.5, -15]);
  box(18, 1.4, 1.4, [0, 0.4, 15]);
  const pm = new THREE.PMREMGenerator(renderer);
  const env = pm.fromScene(room, 0.03).texture;
  pm.dispose();
  return env;
}

type Live = { spec: StageSpec; host: HTMLElement; track: HTMLElement; scene: THREE.Scene; model: THREE.Object3D | null; failed: boolean };

export function createStages(specs: StageSpec[], o: { reduced: boolean; heldAt?: number }) {
  const canvas = document.createElement("canvas");
  canvas.className = "stage-canvas";
  canvas.setAttribute("aria-hidden", "true");
  let renderer: THREE.WebGLRenderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  } catch {
    document.documentElement.classList.add("no-webgl");
    return { update: () => {}, ready: Promise.resolve() };
  }
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  renderer.toneMapping = THREE.AgXToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.setScissorTest(true);
  document.body.prepend(canvas);

  const envs = { light: studio(renderer, "light"), dark: studio(renderer, "dark") };
  const camera = new THREE.PerspectiveCamera(24, 1, 0.1, 200);
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);

  const stages: Live[] = specs.flatMap((spec) => {
    const track = document.querySelector<HTMLElement>(`[data-stage="${spec.id}"]`);
    const host = track?.querySelector<HTMLElement>("[data-stage-window]");
    if (!track || !host) return [];
    const scene = new THREE.Scene();
    scene.environment = envs[spec.ground];
    const key = new THREE.DirectionalLight(0xffffff, spec.ground === "light" ? 1.5 : 1.1);
    key.position.set(2, 9, 3);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    Object.assign(key.shadow.camera, { left: -5, right: 5, top: 5, bottom: -5, near: 1, far: 20 });
    key.shadow.radius = 8;
    scene.add(key);
    // A shadow catcher only: the page's own ground colour shows through everywhere else.
    const floor = new THREE.Mesh(new THREE.CircleGeometry(30, 48), new THREE.ShadowMaterial({ opacity: spec.ground === "light" ? 0.32 : 0.6 }));
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    scene.add(floor);
    return [{ spec, host, track, scene, model: null, failed: false }];
  });

  // Dev only: ?standin loads the World's own car into every stage, to check motion before the models arrive.
  const standin = import.meta.env.DEV && new URLSearchParams(location.search).has("standin");
  const ready = Promise.all(stages.map((s) => loader.loadAsync(standin ? "/assets/f12026.glb" : s.spec.url).then((gltf) => {
    const model = gltf.scene;
    refinish(model);
    const box = new THREE.Box3().setFromObject(model);
    const size = box.getSize(new THREE.Vector3());
    model.scale.setScalar(s.spec.size / Math.max(size.x, size.z));
    box.setFromObject(model);
    const c = box.getCenter(new THREE.Vector3());
    const pivot = new THREE.Group();
    model.position.sub(new THREE.Vector3(c.x, box.min.y, c.z));
    pivot.add(model);
    s.scene.add(pivot);
    s.model = pivot;
    s.track.classList.add("stage-live");
  }).catch(() => { s.failed = true; s.track.classList.add("stage-failed"); })));
  void ready.then(() => update());

  let w = 0, h = 0;
  function size() {
    if (canvas.clientWidth === w && canvas.clientHeight === h) return;
    w = canvas.clientWidth; h = canvas.clientHeight;
    renderer.setSize(w, h, false);
  }

  function update() {
    size();
    renderer.setScissor(0, 0, w, h);
    renderer.setViewport(0, 0, w, h);
    renderer.clear();
    if (document.body.classList.contains("wb-opening")) return;
    for (const s of stages) {
      if (!s.model) continue;
      const r = s.host.getBoundingClientRect();
      if (r.bottom <= 0 || r.top >= h || r.width === 0) continue;
      const t = s.track.getBoundingClientRect();
      const span = t.height - r.height;
      const p = o.reduced ? (o.heldAt ?? 0.3) : Math.min(1, Math.max(0, span > 0 ? -t.top / span : 0));
      const pose = s.spec.pose(p);
      s.model.rotation.y = pose.yaw;
      s.model.position.set(r.width < 760 ? 0 : (pose.x ?? 0), pose.lift, 0);
      s.model.rotation.x = pose.tilt ?? 0;
      camera.aspect = r.width / r.height;
      camera.fov = r.width < 600 ? 34 : 24;
      const d = pose.distance * (r.width < 600 ? 1.15 : 1);
      camera.position.set(0, pose.height, d);
      camera.lookAt(0, pose.lookY, 0);
      camera.updateProjectionMatrix();
      renderer.toneMappingExposure = s.spec.ground === "light" ? 0.8 : 1.1;
      const y = h - r.bottom;
      renderer.setScissor(r.left, y, r.width, r.height);
      renderer.setViewport(r.left, y, r.width, r.height);
      renderer.render(s.scene, camera);
    }
  }

  return { update, ready };
}

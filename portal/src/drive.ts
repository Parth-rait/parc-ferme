// The drive stage. The car materialises from a sweeping plane on load, the camera settles behind it, and scroll drives
// it round the Yeddah circuit. Gates stand across the road at each destination; the HUD in main.ts draws the cards and
// asks gateScreen() where to point its leader lines. Three.js and GLTFLoader are the same stack as Parth's site.

import * as THREE from "three";
import { GLTFLoader, type GLTF } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { loopCurve } from "./track";
import type { Tint } from "./links";

// The dashboard's three accents (ui/src/styles.css: --raspberry, --periwinkle, --satin).
// Jobs: raspberry = live and time, periwinkle = navigation and selection, satin = the model.
const COLOURS = { raspberry: 0xe0405f, periwinkle: 0x93a6ff, satin: 0x5fc795 } as const;
const NEAR_WHITE = 0xe8ecf4;
const VOID = 0x030507;

const ROAD_WIDTH = 17.4;
const HALF_ROAD = ROAD_WIDTH / 2; // 8.7
const GATE_POST_HEIGHT = 6.5;
const GATE_REST = { bar: 0.3, stripe: 0.12 };
const GATE_ACTIVE = { bar: 1, stripe: 0.35 };

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const easeInOutCubic = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
const smoothstep = (x: number, a: number, b: number) => {
  const t = clamp01((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};
const wrap01 = (x: number) => ((x % 1) + 1) % 1;

export interface Drive {
  ready: Promise<void>;
  /** Render one frame. lap = the car's lap fraction (from the timeline in track.ts; already includes the stops).
   *  card/presence = the timeline frame's checkpoint (−1 for none) and how present its card is, 0..1. */
  setFrame(lap: number, seconds: number, card: number, presence: number, park?: number): void; // park 0..1: pulling into parc fermé; default 0
  resize(): void;
  /** Viewport CSS-pixel position of gate i's crossbar centre, for the HUD leader line. onScreen false if behind the camera or outside the view. */
  gateScreen(i: number): { x: number; y: number; onScreen: boolean };
}

/** A closed triangle strip along the curve, `width` wide, centred `offset` to the right of the centre line, `lift` above the road. */
function ribbon(curve: THREE.CatmullRomCurve3, offset: number, width: number, lift: number, samples = 1600): THREE.BufferGeometry {
  const positions = new Float32Array(samples * 2 * 3);
  const indices: number[] = [];
  const P = new THREE.Vector3();
  const T = new THREE.Vector3();
  const n = new THREE.Vector3();
  for (let i = 0; i < samples; i++) {
    const f = i / samples;
    curve.getPointAt(f, P);
    curve.getTangentAt(f, T);
    n.set(-T.z, 0, T.x).normalize();
    const a = offset - width / 2;
    const b = offset + width / 2;
    positions.set([P.x + n.x * a, P.y + lift, P.z + n.z * a, P.x + n.x * b, P.y + lift, P.z + n.z * b], i * 6);
    const j = (i + 1) % samples;
    const l0 = i * 2;
    const r0 = i * 2 + 1;
    const l1 = j * 2;
    const r1 = j * 2 + 1;
    indices.push(l0, r0, l1, r0, r1, l1);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  g.setIndex(indices);
  return g;
}

export function createDrive(opts: {
  canvas: HTMLCanvasElement;
  reduced: boolean;
  gates: { at: number; tint: Tint }[];
  /** Lap fraction where the car parks in parc fermé; the bay is drawn there. */
  parkLap?: number;
}): Drive {
  const { canvas, reduced, gates } = opts;

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
  renderer.setSize(window.innerWidth, window.innerHeight, false);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.localClippingEnabled = true; // the materialise sweep uses a clipping plane
  renderer.setClearColor(VOID, 1);

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(VOID, 0.0024);
  const camera = new THREE.PerspectiveCamera(45, window.innerWidth / window.innerHeight, 0.5, 8000);
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.35;
  pmrem.dispose();

  // Lighting: a satin key from above, a periwinkle rim behind the car, a raspberry glow under it.
  const key = new THREE.DirectionalLight(COLOURS.satin, 1.6);
  const hemi = new THREE.HemisphereLight(0x8090b0, 0x050608, 0.35);
  const rim = new THREE.PointLight(COLOURS.periwinkle, 140, 0, 2);
  const glow = new THREE.PointLight(COLOURS.raspberry, 8, 0, 2);
  scene.add(key, key.target, hemi, rim, glow);

  const curve = loopCurve();
  const L = curve.getLength();

  // Post: render, bloom, then tone-map and encode (the chain on Parth's site). A multisampled target keeps the hairlines clean.
  const dpr = renderer.getPixelRatio();
  const composerTarget = new THREE.WebGLRenderTarget(
    Math.max(1, Math.floor(window.innerWidth * dpr)),
    Math.max(1, Math.floor(window.innerHeight * dpr)),
    { type: THREE.HalfFloatType, samples: 4 },
  );
  const composer = new EffectComposer(renderer, composerTarget);
  composer.addPass(new RenderPass(scene, camera));
  const bloom = new UnrealBloomPass(new THREE.Vector2(window.innerWidth, window.innerHeight), 0.3, 0.5, 0.82);
  composer.addPass(bloom);
  composer.addPass(new OutputPass());

  // Dust: soft round twinkling points (Parth's shader), in the dashboard accents and near-white, in a box that follows the car.
  const dustMat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: { uTime: { value: 0 }, uPx: { value: dpr } },
    vertexShader: /* glsl */ `
      attribute float aSize; attribute float aSeed; attribute vec3 aColor;
      uniform float uTime; uniform float uPx;
      varying vec3 vColor; varying float vAlpha;
      void main(){
        vec3 p = position;
        p.x += sin(uTime*0.15 + aSeed*6.2831)*0.25;
        p.y += sin(uTime*0.1 + aSeed*12.0)*0.35;
        vec4 mv = modelViewMatrix * vec4(p,1.0);
        gl_Position = projectionMatrix * mv;
        gl_PointSize = aSize * uPx * (60.0 / -mv.z);
        vColor = aColor;
        vAlpha = 0.45 + 0.55*sin(uTime*(0.8+aSeed) + aSeed*40.0)*0.5 + 0.25;
      }`,
    fragmentShader: /* glsl */ `
      varying vec3 vColor; varying float vAlpha;
      void main(){
        float d = length(gl_PointCoord - 0.5);
        float a = smoothstep(0.5, 0.0, d);
        gl_FragColor = vec4(vColor, a*a*vAlpha);
      }`,
  });
  const dust = (() => {
    const n = reduced ? 400 : 800;
    const pos = new Float32Array(n * 3);
    const size = new Float32Array(n);
    const seed = new Float32Array(n);
    const col = new Float32Array(n * 3);
    let s = 1234567;
    const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
    const palette = [
      new THREE.Color(NEAR_WHITE),
      new THREE.Color(COLOURS.periwinkle),
      new THREE.Color(COLOURS.satin),
      new THREE.Color(COLOURS.raspberry),
    ];
    for (let i = 0; i < n; i++) {
      pos.set([(r() - 0.5) * 120, (r() - 0.5) * 30, (r() - 0.5) * 120], i * 3);
      size[i] = 0.4 + r() * 1.1;
      seed[i] = r();
      const pick = r();
      const c = pick < 0.4 ? palette[0] : pick < 0.65 ? palette[1] : pick < 0.88 ? palette[2] : palette[3];
      col.set([c.r, c.g, c.b], i * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("aSize", new THREE.BufferAttribute(size, 1));
    g.setAttribute("aSeed", new THREE.BufferAttribute(seed, 1));
    g.setAttribute("aColor", new THREE.BufferAttribute(col, 3));
    const pts = new THREE.Points(g, dustMat);
    pts.frustumCulled = false;
    return pts;
  })();
  scene.add(dust);

  // Backdrop: a fullscreen quad drawn first, behind everything (no depth), a slow corner atmosphere on the void:
  // raspberry high right, periwinkle low left, a faint satin top left. The fogged road is drawn over it.
  const backdropMat = new THREE.ShaderMaterial({
    depthTest: false,
    depthWrite: false,
    fog: false,
    uniforms: {
      uTime: { value: 0 },
      uAspect: { value: window.innerWidth / window.innerHeight },
      uVoid: { value: new THREE.Color(VOID) },
      uRas: { value: new THREE.Color(COLOURS.raspberry) },
      uPeri: { value: new THREE.Color(COLOURS.periwinkle) },
      uSat: { value: new THREE.Color(COLOURS.satin) },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main(){ vUv = uv; gl_Position = vec4(position.xy, 1.0, 1.0); }`,
    fragmentShader: /* glsl */ `
      varying vec2 vUv; uniform float uTime; uniform float uAspect;
      uniform vec3 uVoid; uniform vec3 uRas; uniform vec3 uPeri; uniform vec3 uSat;
      float hash(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      float noise(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.0-2.0*f);
        return mix(mix(hash(i), hash(i+vec2(1,0)), f.x), mix(hash(i+vec2(0,1)), hash(i+vec2(1,1)), f.x), f.y); }
      float fbm(vec2 p){ float s = 0.0, a = 0.5; for(int i = 0; i < 4; i++){ s += a*noise(p); p *= 2.03; a *= 0.5; } return s; }
      void main(){
        vec2 q = vec2((vUv.x - 0.5) * uAspect, vUv.y - 0.5);
        float n = fbm(q * 1.7 + vec2(uTime * 0.012, -uTime * 0.008));
        float ras = smoothstep(0.85, 0.0, length(vUv - vec2(1.0, 0.95)));
        float peri = smoothstep(1.0, 0.0, length(vUv - vec2(0.0, 0.05)));
        float sat = smoothstep(0.7, 0.0, length(vUv - vec2(0.0, 1.0)));
        vec3 glow = uRas * 0.05 * ras + uPeri * 0.045 * peri + uSat * 0.022 * sat;
        glow *= 0.55 + 0.9 * n;
        glow *= 1.0 - 0.6 * smoothstep(0.35, 0.98, length(q * vec2(0.85, 1.1)));
        gl_FragColor = vec4(uVoid + glow, 1.0);
      }`,
  });
  const backdrop = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), backdropMat);
  backdrop.frustumCulled = false;
  backdrop.renderOrder = -1;
  scene.add(backdrop);

  // No pointer-driven effects: the owner asked for nothing that reacts to the mouse.

  // A faint grid below the world, just under the lowest road.
  const grid = new THREE.GridHelper(4000, 200, 0x16202c, 0x0c1219);
  grid.position.y = 0.9;
  for (const m of Array.isArray(grid.material) ? grid.material : [grid.material]) {
    m.transparent = true;
    m.opacity = 0.5;
  }
  scene.add(grid);

  // Edge lines and racing line, flat ribbons just above the road surface.
  const flat = (color: number, opacity: number, additive = false) =>
    new THREE.MeshBasicMaterial({
      color,
      transparent: true,
      opacity,
      depthWrite: false,
      side: THREE.DoubleSide,
      blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
      polygonOffset: true,
      polygonOffsetFactor: -1,
      polygonOffsetUnits: -1,
    });
  // Edges are neutral hairlines; the racing line is the model, so satin.
  const edgeMat = flat(0xcfd6e6, 0.35);
  scene.add(new THREE.Mesh(ribbon(curve, -8.2, 0.22, 0.04), edgeMat));
  scene.add(new THREE.Mesh(ribbon(curve, 8.2, 0.22, 0.04), edgeMat));
  scene.add(new THREE.Mesh(ribbon(curve, 0, 2.4, 0.03), flat(COLOURS.satin, 0.06, true)));
  scene.add(new THREE.Mesh(ribbon(curve, 0, 0.35, 0.05), flat(COLOURS.satin, 0.4, true)));

  // Gates: two posts, a crossbar and a stripe across the road, in the destination's tint.
  const tintHex: Record<Tint, number> = COLOURS;
  const gateCentres: THREE.Vector3[] = [];
  const gateGroup = new THREE.Group();
  scene.add(gateGroup);
  // Per gate: the materials and the light that setFrame raises while that gate's card is shown.
  const gateParts: { solid: THREE.MeshBasicMaterial; stripe: THREE.MeshBasicMaterial; light: THREE.PointLight; tint: THREE.Color }[] = [];
  const postGeo = new THREE.BoxGeometry(0.35, GATE_POST_HEIGHT, 0.35);
  const barGeo = new THREE.BoxGeometry(2 * (HALF_ROAD + 0.8), 0.35, 0.35);
  const stripeGeo = new THREE.PlaneGeometry(ROAD_WIDTH, 1.0);
  gates.forEach((g) => {
    const col = tintHex[g.tint];
    const solid = new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: GATE_REST.bar });
    const stripeMat = new THREE.MeshBasicMaterial({
      color: col,
      transparent: true,
      opacity: GATE_REST.stripe,
      depthWrite: false,
      side: THREE.DoubleSide,
      polygonOffset: true,
      polygonOffsetFactor: -1,
      polygonOffsetUnits: -1,
    });
    // The car stops at `at`; the gate stands 24 units further on, so the stopped car looks through it rather than
    // the camera sitting under the crossbar.
    const f = wrap01(g.at + 24 / curve.getLength());
    const P = curve.getPointAt(f);
    const T = curve.getTangentAt(f);
    const group = new THREE.Group();
    group.position.copy(P);
    // local +X runs across the road along n = (-T.z, 0, T.x)
    group.rotation.y = Math.atan2(-T.x, -T.z);
    const postL = new THREE.Mesh(postGeo, solid);
    postL.position.set(-(HALF_ROAD + 0.8), GATE_POST_HEIGHT / 2, 0);
    const postR = new THREE.Mesh(postGeo, solid);
    postR.position.set(HALF_ROAD + 0.8, GATE_POST_HEIGHT / 2, 0);
    const bar = new THREE.Mesh(barGeo, solid);
    bar.position.set(0, GATE_POST_HEIGHT, 0);
    const stripe = new THREE.Mesh(stripeGeo, stripeMat);
    stripe.rotation.x = -Math.PI / 2;
    stripe.position.set(0, 0.05, 0);
    group.add(postL, postR, bar, stripe);
    gateGroup.add(group);
    group.updateMatrixWorld(true);
    const centre = group.localToWorld(new THREE.Vector3(0, GATE_POST_HEIGHT, 0));
    gateCentres.push(centre);
    const light = new THREE.PointLight(col, 0, 0, 2);
    light.position.copy(centre);
    scene.add(light);
    gateParts.push({ solid, stripe: stripeMat, light, tint: new THREE.Color(col) });
  });

  // The car sits in a rig; the rig moves along the curve and the model is turned so its nose points along the rig's +X.
  const carRig = new THREE.Group();
  scene.add(carRig);

  // The materialise sweep: a satin ring and disc travel up with the clipping plane.
  const sweep = new THREE.Plane(new THREE.Vector3(0, -1, 0), 0); // keeps points at or below the plane's height
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(2.9, 3.15, 96),
    new THREE.MeshBasicMaterial({ color: COLOURS.satin, transparent: true, opacity: 0.9, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false }),
  );
  ring.rotation.x = -Math.PI / 2;
  const disc = new THREE.Mesh(
    new THREE.CircleGeometry(2.9, 96),
    new THREE.MeshBasicMaterial({ color: COLOURS.satin, transparent: true, opacity: 0.12, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false }),
  );
  disc.rotation.x = -Math.PI / 2;
  scene.add(ring, disc);

  const loader = new GLTFLoader();
  const load = (url: string) => new Promise<GLTF>((res, rej) => loader.load(url, res, undefined, rej));

  const roadMat = new THREE.MeshStandardMaterial({ color: 0x0a0c11, roughness: 0.95, metalness: 0 });

  // Car materials, one instance per group, all clipped by the sweep.
  const carbon = new THREE.MeshStandardMaterial({ color: 0x0d0f14, metalness: 0.35, roughness: 0.45 });
  const carMats: Record<string, THREE.Material> = {
    paint: new THREE.MeshPhysicalMaterial({ color: 0x1a1f28, metalness: 0.55, roughness: 0.32, clearcoat: 1, clearcoatRoughness: 0.12 }),
    accent: new THREE.MeshPhysicalMaterial({ color: COLOURS.raspberry, metalness: 0.3, roughness: 0.35, clearcoat: 0.8 }),
    carbon,
    tyre: new THREE.MeshStandardMaterial({ color: 0x141518, roughness: 0.92, metalness: 0 }),
    rim: new THREE.MeshStandardMaterial({ color: COLOURS.periwinkle, metalness: 0.85, roughness: 0.25 }),
    brakes: new THREE.MeshStandardMaterial({ color: 0x22262e, emissive: COLOURS.raspberry, emissiveIntensity: 0.08 }),
    lcd: new THREE.MeshStandardMaterial({ color: COLOURS.satin, emissive: COLOURS.satin, emissiveIntensity: 0.8 }),
  };
  for (const m of Object.values(carMats)) m.clippingPlanes = [sweep];
  const CARBON_NAMES = new Set([
    "Carbon_Fiber_Procedural",
    "carbpn_fiber_texture_by_l33boy",
    "0136_Charcoal",
    "0133_Gray",
    "material",
    "material_1",
    "material_2",
    "Tavola_disegno_1",
    "0042_Sienna",
    "Color_F06",
  ]);
  const carMaterialFor = (baseName: string): THREE.Material | null => {
    if (baseName === "SCREW") return null;
    if (baseName === "Metallic_car_paint_01") return carMats.paint;
    if (baseName === "Material") return carMats.accent;
    if (CARBON_NAMES.has(baseName)) return carMats.carbon;
    if (baseName === "SOFT_TYRE") return carMats.tyre;
    if (baseName === "FRONT_RIM") return carMats.rim;
    if (baseName === "BRAKES") return carMats.brakes;
    if (baseName === "LCD") return carMats.lcd;
    return carMats.carbon;
  };

  const ready = Promise.all([load("/models/track/scene.gltf"), load("/models/car/scene.gltf")]).then(([track, car]) => {
    // Track: keep only the road ribbon (Object_4); the rest is scenery we do not want.
    const meshes: THREE.Mesh[] = [];
    track.scene.traverse((o) => {
      if ((o as THREE.Mesh).isMesh) meshes.push(o as THREE.Mesh);
    });
    if (meshes.some((m) => m.name === "Object_4")) {
      for (const m of meshes) {
        if (m.name === "Object_4") m.material = roadMat;
        else m.removeFromParent();
      }
    }
    scene.add(track.scene);

    // Car: the glTF root already stands it upright; its nose points to -X, so turn it half a turn to point along +X.
    car.scene.rotation.y = Math.PI;
    carRig.add(car.scene);
    car.scene.traverse((o) => {
      const m = o as THREE.Mesh;
      if (!m.isMesh) return;
      const mats = Array.isArray(m.material) ? m.material : [m.material];
      const next = mats.map((mat) => carMaterialFor(mat.name.replace(/\.\d+$/, "")));
      if (next.every((x) => x === null)) {
        m.visible = false;
        return;
      }
      const fixed = next.map((x) => x ?? carMats.carbon);
      m.material = Array.isArray(m.material) ? fixed : fixed[0];
    });
  });

  const camPos = new THREE.Vector3();
  const camStart = new THREE.Vector3();
  const lookAt = new THREE.Vector3();
  const P = new THREE.Vector3();
  const T = new THREE.Vector3();
  const tmp = new THREE.Vector3();
  let backDist = 13;
  let upDist = 4.2;
  const side = new THREE.Vector3();
  let lastSeconds = -1;

  // Parc fermé: the bay and its words, built the first time park > 0 and placed from the car's own parked position.
  let bay: THREE.Group | null = null;
  const bayMats: THREE.MeshBasicMaterial[] = [];
  const parkWords = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
  function buildBay() {
    const g = new THREE.Group();
    const lineMat = flat(COLOURS.satin, 0);
    bayMats.push(lineMat);
    const edge = (w: number, d: number, x: number, z: number) => {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d), lineMat);
      m.rotation.x = -Math.PI / 2;
      m.position.set(x, 0, z);
      g.add(m);
    };
    edge(6.4, 0.12, 0, -1.6);
    edge(6.4, 0.12, 0, 1.6);
    edge(0.12, 3.2, -3.2, 0);
    edge(0.12, 3.2, 3.2, 0);
    const cv = document.createElement("canvas");
    cv.width = 1024;
    cv.height = 192;
    const ctx = cv.getContext("2d");
    if (ctx) {
      ctx.font = "300 64px 'Chakra Petch', sans-serif";
      ctx.fillStyle = "#e9e9e9";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText("PARC FERMÉ", cv.width / 2, cv.height / 2);
    }
    const tex = new THREE.CanvasTexture(cv);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 4;
    parkWords.map = tex;
    parkWords.needsUpdate = true;
    // local +X is the direction of travel, +Z is screen-right in the overhead view: the words read across the road
    const words = new THREE.Mesh(new THREE.PlaneGeometry(6, 1.2), parkWords);
    words.rotation.set(-Math.PI / 2, 0, -Math.PI / 2);
    words.position.set(6.2, 0.01, 0);
    g.add(words);
    scene.add(g);
    return g;
  }
  const overPos = new THREE.Vector3();
  const overLook = new THREE.Vector3();

  function setFrame(lap: number, seconds: number, card: number, presence: number, parkIn = 0) {
    const park = clamp01(parkIn);
    const pe = easeInOutCubic(park);
    const introT = reduced ? 1 : clamp01(seconds / 2.6);
    const e = reduced ? 1 : easeInOutCubic(introT);
    const f = wrap01(lap);
    const pres = clamp01(presence);
    const dt = lastSeconds < 0 ? 1 / 60 : Math.min(0.1, Math.max(0, seconds - lastSeconds));
    lastSeconds = seconds;

    curve.getPointAt(f, P);
    curve.getTangentAt(f, T);
    // horizontal normal to the right of the direction of travel (screen-right for a camera looking along the track)
    side.set(-T.z, 0, T.x).normalize();
    carRig.position.set(P.x + side.x * 5 * pe, P.y + 0.02, P.z + side.z * 5 * pe);
    carRig.rotation.y = Math.atan2(-T.z, T.x) - Math.sin(Math.PI * pe) * 0.18;
    const carY = carRig.position.y;

    // materialise: the clipping plane rises through the car, the ring and disc ride it, then both go
    const intro = !reduced && introT < 1;
    if (intro) {
      const s = smoothstep(introT, 0.15, 0.85);
      sweep.constant = carY - 0.15 + 1.3 * s;
      ring.visible = disc.visible = true;
      ring.position.set(P.x, sweep.constant, P.z);
      disc.position.set(P.x, sweep.constant, P.z);
      (ring.material as THREE.MeshBasicMaterial).opacity = 0.9 * (1 - s);
      (disc.material as THREE.MeshBasicMaterial).opacity = 0.12 * (1 - s);
    } else {
      sweep.constant = 1e6;
      ring.visible = disc.visible = false;
    }

    // camera: points on the curve behind and ahead keep it on the road through corners
    curve.getPointAt(wrap01(f - backDist / L), camPos);
    camPos.y += upDist;
    curve.getPointAt(wrap01(f - 70 / L), camStart);
    camStart.y += 38;
    camera.position.lerpVectors(camStart, camPos, e);
    curve.getPointAt(wrap01(f + 20 / L), lookAt);
    lookAt.y += 1.0;
    // while a card is shown on the right half of the page, look right of the track so the car sits left of centre
    lookAt.addScaledVector(side, 2.2 * (pe > 0.5 ? 0 : pres));
    if (park > 0) {
      // overhead: above the car, a little behind so the nose reads up the screen, then a slow time-based orbit
      overPos.set(0, 30, 0).addScaledVector(T, -6);
      if (!reduced) overPos.applyAxisAngle(THREE.Object3D.DEFAULT_UP, seconds * 0.04 * pe);
      overPos.add(carRig.position);
      overLook.copy(carRig.position);
      camera.position.lerp(overPos, pe);
      lookAt.lerp(overLook, pe);
    }
    camera.lookAt(lookAt);

    // dust surrounds the view and twinkles; the backdrop drifts. Both are still under reduced motion.
    dust.position.set(P.x, carY + 6, P.z);
    if (!reduced) {
      dustMat.uniforms.uTime.value = seconds;
      backdropMat.uniforms.uTime.value = seconds;
    }

    // gates: faint at rest; the one whose card is showing rises with its presence and lights up (bloom makes it glow)
    for (let i = 0; i < gateParts.length; i++) {
      const g = gateParts[i];
      const a = (i === card ? pres : 0) * (1 - pe);
      g.solid.opacity = GATE_REST.bar + (GATE_ACTIVE.bar - GATE_REST.bar) * a;
      g.stripe.opacity = GATE_REST.stripe + (GATE_ACTIVE.stripe - GATE_REST.stripe) * a;
      // push the colour above 1 so it crosses the bloom threshold
      g.solid.color.copy(g.tint).multiplyScalar(1 + 1.6 * a);
      g.stripe.color.copy(g.tint).multiplyScalar(1 + 0.8 * a);
      g.light.intensity = 18 * a;
    }

    // the bay and its words appear as the car settles. With opts.parkLap they stay put where the car will park
    // (so the car drives into them); without it they follow the car, as before.
    if (park > 0 && !bay) bay = buildBay();
    if (bay) {
      bay.visible = park > 0;
      if (opts.parkLap !== undefined) {
        const fp = wrap01(opts.parkLap);
        const BP = curve.getPointAt(fp);
        const BT = curve.getTangentAt(fp);
        const bs = new THREE.Vector3(-BT.z, 0, BT.x).normalize();
        bay.position.set(BP.x + bs.x * 5, BP.y + 0.07, BP.z + bs.z * 5);
        bay.rotation.y = Math.atan2(-BT.z, BT.x);
      } else {
        bay.position.set(carRig.position.x, P.y + 0.07, carRig.position.z);
        bay.rotation.y = Math.atan2(-T.z, T.x);
      }
      for (const m of bayMats) m.opacity = 0.85 * pe;
      parkWords.opacity = 0.7 * pe;
    }

    // lights ride with the car
    key.position.set(P.x + 60, carY + 120, P.z + 40);
    key.target.position.set(P.x, carY, P.z);
    key.target.updateMatrixWorld();
    rim.position.set(P.x - T.x * 6, carY + 3.5, P.z - T.z * 6);
    glow.position.set(P.x, carY + 0.25, P.z);

    composer.render();
  }

  function gateScreen(i: number) {
    const c = gateCentres[i];
    if (!c) return { x: 0, y: 0, onScreen: false };
    camera.updateMatrixWorld();
    const v = c.clone().project(camera);
    const dir = camera.getWorldDirection(new THREE.Vector3());
    const inFront = tmp.copy(c).sub(camera.position).dot(dir) > 0;
    const onScreen = inFront && v.z > -1 && v.z < 1 && Math.abs(v.x) <= 1.05 && Math.abs(v.y) <= 1.05;
    return {
      x: ((v.x + 1) / 2) * window.innerWidth,
      y: ((1 - v.y) / 2) * window.innerHeight,
      onScreen,
    };
  }

  function resize() {
    const aspect = window.innerWidth / window.innerHeight;
    const portrait = aspect < 1;
    camera.aspect = aspect;
    camera.fov = portrait ? 60 : 45;
    backDist = portrait ? 16 : 13;
    upDist = portrait ? 5.5 : 4.2;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight, false);
    composer.setSize(window.innerWidth, window.innerHeight);
    bloom.setSize(window.innerWidth, window.innerHeight);
    backdropMat.uniforms.uAspect.value = aspect;
  }
  resize();

  return { ready, setFrame, resize, gateScreen };
}

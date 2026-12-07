// The night lap: Shanghai in the dark, lit by floodlight pools, sponsor boards, gantries, a dim city on the horizon
// and the car's own light. This file builds the scene and places the car and camera for a frame; the page (main.ts)
// decides the frame from the scroll. Nothing here is data: it is staging.

import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { GANTRIES, HALF, LENGTH, STOPS, halfWidthAt, headingAt, pointAt } from "./lap";

const WARM = new THREE.Color(1.0, 0.9, 0.76);
const RED = new THREE.Color(1.0, 0.09, 0.06);
const UP = new THREE.Vector3(0, 1, 0);

// Hoardings that are lit screens at night (mesh names from the build script: hoarding_<texture>_<n>). The rest are
// printed boards that only show where a floodlight falls on them. The blue A-frame boards (texture 84) stand all round
// the circuit at ground level; lit, they glowed flat against the dark and did not match, so they are printed.
const LIT_BOARDS = ["hoarding_4_", "hoarding_7_5", "hoarding_91_"];

export type HoldId = "pitwall" | "world" | "halo";

export interface Frame {
  /** Lap distance of the car, metres from the start line. */
  d: number;
  /** Car speed and acceleration in metres per second (of page time), for the wheels, trail and body motion. */
  speed: number;
  accel: number;
  /** 0..1 through the opening reveal round the parked car; 1 once it has launched. */
  reveal: number;
  /** Start lights: how many of the five are on (0..5), or -1 once they are out. */
  lights: number;
  /** Weight (0..1) of a stop's held view, which stop, and how far through its hold. */
  hold: number;
  holdId: HoldId | null;
  holdT: number;
  /** 0..1 through the last stop, where the car stands under one light. */
  finale: number;
  /** 0..1: the camera's overhead view of the circuit (the opening and the course map). */
  aerial: number;
  /** Seconds, for the things that move on their own (twinkles, marshal lights). */
  time: number;
}

export interface ScreenPoint {
  x: number;
  y: number;
  visible: boolean;
}

export interface Night {
  ready: Promise<void>;
  update(f: Frame, dt: number): void;
  render(): void;
  resize(): void;
  /** Where on screen a stop's trackside screen is (its centre). */
  screenAt(id: HoldId): ScreenPoint;
  /** Where on screen the road is at a lap distance (for the pins on the overhead view). */
  roadAt(d: number): ScreenPoint;
  /** Move the camera into a stop's screen (0..1), for the crossing into its page. */
  dive(amount: number, id: HoldId | null): void;
}

export function createNight(canvas: HTMLCanvasElement, opts: { lowPower: boolean; screens: Record<HoldId, string>; tints: Record<HoldId, string> }): Night {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: !opts.lowPower, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, opts.lowPower ? 1 : 1.75));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.95;
  renderer.shadowMap.enabled = !opts.lowPower;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x010102);
  const FOG = 0.0036;
  const fog = new THREE.FogExp2(0x030306, FOG);
  scene.fog = fog;
  const camera = new THREE.PerspectiveCamera(46, 1, 0.3, 6000);

  // a faint room reflection for the car's paint only; set per material, because scene.environment would light the
  // whole circuit whatever each material's envMapIntensity says
  const pmrem = new THREE.PMREMGenerator(renderer);
  const carEnv = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

  // night fill: a little sky light and a low moon, so buildings and walls read as shapes and not as holes
  const hemi = new THREE.HemisphereLight(0x7d8cab, 0x08080a, 0.55);
  const moon = new THREE.DirectionalLight(0x9fb1d6, 0.35);
  moon.position.set(-0.6, 1, 0.35);
  scene.add(hemi, moon);

  // ———————————— sky and stars, which follow the camera ————————————
  const skyGroup = new THREE.Group();
  scene.add(skyGroup);
  {
    const sky = new THREE.Mesh(
      new THREE.SphereGeometry(5000, 32, 16),
      new THREE.ShaderMaterial({
        side: THREE.BackSide,
        depthWrite: false,
        fog: false,
        vertexShader: "varying vec3 vDir; void main(){ vDir = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }",
        // the glow of a city low on the horizon: warm, with a little of the skyline's pink and cyan in it
        fragmentShader: `varying vec3 vDir; void main(){
          float h = vDir.y; float az = atan(vDir.z, vDir.x);
          vec3 tint = mix(vec3(0.050,0.030,0.040), vec3(0.020,0.036,0.050), 0.5 + 0.5*sin(az*2.0 + 0.7));
          vec3 glow = tint * exp(-max(h,0.0)*13.0) * smoothstep(-0.02, 0.02, h);
          vec3 top = vec3(0.003,0.004,0.008) * smoothstep(-0.05, 0.1, h);
          gl_FragColor = vec4(top + glow, 1.0); }`,
      }),
    );
    skyGroup.add(sky);
    const n = 1100;
    const pos = new Float32Array(n * 3);
    const rnd = mulberry(7);
    for (let i = 0; i < n; i++) {
      const th = rnd() * Math.PI * 2;
      const y = 0.1 + rnd() * 0.9;
      const r = Math.sqrt(1 - y * y);
      pos.set([Math.cos(th) * r * 4600, y * 4600, Math.sin(th) * r * 4600], i * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    skyGroup.add(new THREE.Points(g, new THREE.PointsMaterial({ color: 0x9aa3b5, size: 2.0, sizeAttenuation: false, fog: false, transparent: true, opacity: 0.5 })));
  }
  // the ground: black, so nothing below the horizon shows the sky
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(12000, 12000).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0x020203 }));
  ground.position.y = -3.6;
  scene.add(ground);

  // ———————————— the city: a dim ring of towers well outside the circuit ————————————
  const cityUniforms = { uTime: { value: 0 }, uLed: { value: 1 }, uWin: { value: 1 }, uFar: { value: 1 } };
  {
    const rnd = mulberry(31);
    const count = opts.lowPower ? 150 : 260;
    const geo = new THREE.BoxGeometry(1, 1, 1).translate(0, 0.5, 0);
    const seeds = new Float32Array(count);
    const accent = new Float32Array(count);
    const mesh = new THREE.InstancedMesh(
      geo,
      new THREE.ShaderMaterial({
        fog: false,
        uniforms: cityUniforms,
        vertexShader: `attribute float aSeed; attribute float aAccent;
          varying vec3 vW; varying vec3 vL; varying vec3 vN; varying float vSeed; varying float vAcc; varying float vTop; varying float vDist;
          void main(){
            vec4 w = modelMatrix * instanceMatrix * vec4(position, 1.0);
            vW = w.xyz; vL = position; vN = normal; vSeed = aSeed; vAcc = aAccent;
            vTop = (modelMatrix * instanceMatrix * vec4(0.0, 1.0, 0.0, 1.0)).y;
            vDist = length(w.xz - cameraPosition.xz);
            gl_Position = projectionMatrix * viewMatrix * w; }`,
        fragmentShader: `uniform float uTime; uniform float uLed; uniform float uWin; uniform float uFar;
          varying vec3 vW; varying vec3 vL; varying vec3 vN; varying float vSeed; varying float vAcc; varying float vTop; varying float vDist;
          float hash(vec2 p){ return fract(sin(dot(p, vec2(41.3, 289.1))) * 43758.5453); }
          void main(){
            vec3 col = vec3(0.004, 0.0045, 0.006);
            bool side = abs(vN.y) < 0.5;
            if (side) {
              float u = abs(vN.x) > 0.5 ? vW.z : vW.x;
              vec2 id = floor(vec2(u / 3.6, vW.y / 3.4));
              vec2 f = fract(vec2(u / 3.6, vW.y / 3.4));
              float win = step(0.2, f.x) * step(f.x, 0.8) * step(0.25, f.y) * step(f.y, 0.78);
              float on = step(0.9, hash(id + vSeed * 17.0));
              vec3 wc = mix(vec3(1.0, 0.78, 0.55), vec3(0.75, 0.85, 1.0), hash(id.yx + vSeed));
              col += win * on * wc * 0.06 * uWin;
              // LED: a band round the crown and lines up the corners, on some towers only
              if (vAcc > 0.5) {
                vec3 led = vAcc < 1.5 ? vec3(0.15, 0.85, 1.0) : vec3(1.0, 0.25, 0.65);
                float along = abs(vN.x) > 0.5 ? vL.z : vL.x;
                float edge = step(0.47, abs(along));
                float crown = step(vTop - 4.0, vW.y) * step(vW.y, vTop - 1.5);
                float pulse = 0.85 + 0.15 * sin(uTime * 0.6 + vSeed * 6.0);
                col += led * (edge * 0.45 + crown) * 0.3 * pulse * uLed;
              }
            }
            // distance haze: far towers sink into the horizon glow
            float k = exp(-max(vDist - 900.0, 0.0) * 0.00045) * uFar;
            col = mix(vec3(0.012, 0.010, 0.016), col, k);
            gl_FragColor = vec4(col, 1.0);
            #include <colorspace_fragment>
          }`,
      }),
      count,
    );
    const m = new THREE.Matrix4();
    const cx = 13;
    const cz = 0;
    let placed = 0;
    for (let i = 0; i < count; i++) {
      const th = rnd() * Math.PI * 2;
      // denser and taller towards the north-east, where the city is
      const bias = 0.5 + 0.5 * Math.cos(th - 5.4);
      const r = 1450 + rnd() * 1400 - bias * 200;
      const h = 30 + Math.pow(rnd(), 2.2) * (140 + bias * 190);
      const w = 22 + rnd() * 34;
      const dd = 22 + rnd() * 34;
      m.compose(
        new THREE.Vector3(cx + Math.cos(th) * r, -3.5, cz + Math.sin(th) * r),
        new THREE.Quaternion().setFromAxisAngle(UP, rnd() * Math.PI),
        new THREE.Vector3(w, h, dd),
      );
      mesh.setMatrixAt(placed, m);
      seeds[placed] = rnd();
      const a = rnd();
      accent[placed] = h > 110 && a < 0.45 ? (a < 0.22 ? 1 : 2) : a < 0.06 ? 1 : 0;
      placed++;
    }
    geo.setAttribute("aSeed", new THREE.InstancedBufferAttribute(seeds, 1));
    geo.setAttribute("aAccent", new THREE.InstancedBufferAttribute(accent, 1));
    mesh.frustumCulled = false;
    scene.add(mesh);
  }

  // ———————————— floodlights: a row of poles round the lap ————————————
  const POLE_GAP = opts.lowPower ? 70 : 52;
  const poles: { head: THREE.Vector3; pool: THREE.Vector2; ground: THREE.Vector3; s: number }[] = [];
  {
    const count = Math.floor(LENGTH / POLE_GAP);
    const poleGeo = new THREE.BoxGeometry(0.35, 16, 0.35).translate(0, 8, 0);
    const headGeo = new THREE.BoxGeometry(2.6, 0.5, 1.1);
    const poleMesh = new THREE.InstancedMesh(poleGeo, new THREE.MeshStandardMaterial({ color: 0x0b0c0e, roughness: 0.6, envMapIntensity: 0 }), count);
    const headMesh = new THREE.InstancedMesh(headGeo, new THREE.MeshBasicMaterial({ color: WARM.clone().multiplyScalar(5) }), count);
    const m = new THREE.Matrix4();
    const q = new THREE.Quaternion();
    for (let i = 0; i < count; i++) {
      const s = i * POLE_GAP + 10;
      const p = pointAt(s);
      const [hx, hz] = headingAt(s);
      const side = i % 2 === 0 ? 1 : -1;
      const off = halfWidthAt(s) + 7;
      const base = new THREE.Vector3(p[0] - hz * side * off, p[1], p[2] + hx * side * off);
      m.makeTranslation(base.x, base.y, base.z);
      poleMesh.setMatrixAt(i, m);
      const head = base.clone().add(new THREE.Vector3(0, 16, 0));
      q.setFromRotationMatrix(new THREE.Matrix4().lookAt(head, new THREE.Vector3(p[0], p[1], p[2]), UP));
      m.compose(head, q, new THREE.Vector3(1, 1, 1));
      headMesh.setMatrixAt(i, m);
      // the pool falls a little inside the road edge on the pole's side
      const pool = new THREE.Vector2(p[0] - hz * side * off * 0.35, p[2] + hx * side * off * 0.35);
      poles.push({ head, pool, ground: new THREE.Vector3(pool.x, p[1], pool.y), s });
    }
    scene.add(poleMesh, headMesh);
  }

  // haze in each beam over the driven half: a faint cone from the lamp to its pool
  const hazeUniforms = { uAmount: { value: 1 } };
  if (!opts.lowPower) {
    const near = poles.filter((p) => p.s < HALF + 120);
    const geo = new THREE.ConeGeometry(6.5, 1, 24, 1, true).translate(0, -0.5, 0);
    const mesh = new THREE.InstancedMesh(
      geo,
      new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        side: THREE.DoubleSide,
        fog: false,
        uniforms: hazeUniforms,
        vertexShader: `varying float vT; varying vec3 vN; varying vec3 vV;
          void main(){ vT = -position.y; vec4 w = modelMatrix * instanceMatrix * vec4(position,1.0);
          vN = normalize(mat3(modelMatrix * instanceMatrix) * normal); vV = normalize(cameraPosition - w.xyz);
          gl_Position = projectionMatrix * viewMatrix * w; }`,
        fragmentShader: `uniform float uAmount; varying float vT; varying vec3 vN; varying vec3 vV;
          void main(){ float rim = pow(abs(dot(normalize(vN), vV)), 2.0);
          float a = (1.0 - vT) * (0.35 + 0.65 * vT) * rim * 0.028 * uAmount;
          gl_FragColor = vec4(vec3(1.0, 0.92, 0.8) * a, a); }`,
      }),
      near.length,
    );
    const m = new THREE.Matrix4();
    const q = new THREE.Quaternion();
    const down = new THREE.Vector3(0, -1, 0);
    near.forEach((p, i) => {
      const dir = p.ground.clone().sub(p.head);
      const len = dir.length();
      q.setFromUnitVectors(down, dir.normalize());
      m.compose(p.head.clone().add(new THREE.Vector3(0, -0.3, 0)), q, new THREE.Vector3(1, len, 1));
      mesh.setMatrixAt(i, m);
    });
    mesh.frustumCulled = false;
    scene.add(mesh);
  }

  /** Brightness of the floodlight pools at a world point (x, z), with a soft fall-off. */
  const cell = 60;
  const grid = new Map<string, number[]>();
  poles.forEach((pl, i) => {
    const k = `${Math.floor(pl.pool.x / cell)},${Math.floor(pl.pool.y / cell)}`;
    (grid.get(k) ?? grid.set(k, []).get(k)!).push(i);
  });
  function poolAt(x: number, y: number, z: number) {
    const cx = Math.floor(x / cell);
    const cz = Math.floor(z / cell);
    let b = 0;
    for (let a = -1; a <= 1; a++)
      for (let c = -1; c <= 1; c++) {
        const list = grid.get(`${cx + a},${cz + c}`);
        if (!list) continue;
        for (const i of list) {
          const pl = poles[i];
          const dx = x - pl.pool.x;
          const dz = z - pl.pool.y;
          const r2 = dx * dx + dz * dz;
          b += Math.exp(-r2 / (2 * 12 * 12)) * (1 - Math.min(Math.max(y - 2, 0) / 30, 0.8));
        }
      }
    return b;
  }

  /** A standard material that also glows by the floodlight pools baked into a "pool" vertex attribute. */
  function withPools(mat: THREE.MeshStandardMaterial, gain: number) {
    mat.onBeforeCompile = (sh) => {
      sh.uniforms.uPool = { value: gain };
      sh.vertexShader = sh.vertexShader
        .replace("#include <common>", "#include <common>\nattribute float pool;\nvarying float vPool;")
        .replace("#include <begin_vertex>", "#include <begin_vertex>\nvPool = pool;");
      sh.fragmentShader = sh.fragmentShader
        .replace("#include <common>", "#include <common>\nuniform float uPool;\nvarying float vPool;")
        .replace(
          "#include <emissivemap_fragment>",
          "#include <emissivemap_fragment>\ntotalEmissiveRadiance += diffuseColor.rgb * vec3(1.0,0.9,0.76) * vPool * uPool;",
        );
    };
    return mat;
  }
  const pooled = (color: THREE.ColorRepresentation, gain: number, rough = 0.7, metal = 0) =>
    withPools(new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal, envMapIntensity: 0 }), gain);

  function bakePools(mesh: THREE.Mesh) {
    const g = mesh.geometry as THREE.BufferGeometry;
    const pos = g.getAttribute("position");
    const v = new THREE.Vector3();
    const out = new Float32Array(pos.count);
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).applyMatrix4(mesh.matrixWorld);
      out[i] = poolAt(v.x, v.y, v.z);
    }
    g.setAttribute("pool", new THREE.BufferAttribute(out, 1));
  }

  // ———————————— the white edges of the road ————————————
  {
    const step = 2;
    const n = Math.ceil(LENGTH / step) + 1;
    const geo = new THREE.BufferGeometry();
    const pos: number[] = [];
    const idx: number[] = [];
    const w = 0.22;
    for (const side of [-1, 1]) {
      const base = pos.length / 3;
      for (let i = 0; i < n; i++) {
        const s = i * step;
        const p = pointAt(s);
        const [hx, hz] = headingAt(s);
        const o = halfWidthAt(s) - 0.5;
        for (const e of [o - w, o + w]) pos.push(p[0] - hz * side * e, p[1] + 0.07, p[2] + hx * side * e);
        if (i < n - 1) {
          const a = base + i * 2;
          idx.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
        }
      }
    }
    geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    geo.setIndex(idx);
    scene.add(new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: new THREE.Color(0.5, 0.5, 0.48), polygonOffset: true, polygonOffsetFactor: -2 })));
  }

  // ———————————— marshal posts: a steady amber light every so often beside the driven half ————————————
  const ambientUniforms = { uTime: { value: 0 } };
  {
    const pts: number[] = [];
    const phase: number[] = [];
    for (let s = 90, i = 0; s < HALF + 200; s += 170, i++) {
      const p = pointAt(s);
      const [hx, hz] = headingAt(s);
      const side = i % 2 ? 1 : -1;
      const off = halfWidthAt(s) + 4.5;
      pts.push(p[0] - hz * side * off, p[1] + 2.2, p[2] + hx * side * off);
      phase.push(i * 1.7);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    g.setAttribute("phase", new THREE.Float32BufferAttribute(phase, 1));
    scene.add(
      new THREE.Points(
        g,
        new THREE.ShaderMaterial({
          transparent: true,
          depthWrite: false,
          blending: THREE.AdditiveBlending,
          uniforms: ambientUniforms,
          vertexShader: `attribute float phase; uniform float uTime; varying float vA;
            void main(){ vec4 mv = modelViewMatrix * vec4(position,1.0); vA = 0.75 + 0.25 * sin(uTime * 1.4 + phase);
            gl_PointSize = clamp(900.0 / -mv.z, 2.0, 14.0); gl_Position = projectionMatrix * mv; }`,
          fragmentShader: `varying float vA; void main(){ vec2 c = gl_PointCoord - 0.5; float a = smoothstep(0.5, 0.1, length(c)) * vA;
            gl_FragColor = vec4(vec3(1.0, 0.5, 0.08) * 2.2 * a, a); }`,
        }),
      ),
    );
  }

  // ———————————— gantries with the page's words ————————————
  function textTexture(text: string, w = 2048, h = 160) {
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    const g = c.getContext("2d")!;
    g.fillStyle = "#000";
    g.fillRect(0, 0, w, h);
    g.fillStyle = "#fff";
    g.font = `800 ${Math.round(h * 0.5)}px "Inter Tight", sans-serif`;
    g.textBaseline = "middle";
    // letter spacing by hand, for browsers without ctx.letterSpacing
    const spacing = h * 0.05;
    const widths = [...text].map((ch) => g.measureText(ch).width + spacing);
    let x = w / 2 - widths.reduce((a, b) => a + b, 0) / 2;
    g.textAlign = "left";
    [...text].forEach((ch, i) => {
      g.fillText(ch, x, h / 2 + 2);
      x += widths[i];
    });
    const t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = 8;
    return t;
  }

  const steel = new THREE.MeshStandardMaterial({ color: 0x0d0e10, roughness: 0.5, metalness: 0.6, envMapIntensity: 0 });
  function gantry(s: number, text: string | null, height = 7.5) {
    const g = new THREE.Group();
    const p = pointAt(s);
    const [hx, hz] = headingAt(s);
    const half = halfWidthAt(s) + 2.2;
    const post = new THREE.BoxGeometry(0.5, height, 0.5).translate(0, height / 2, 0);
    for (const side of [-1, 1]) {
      const m = new THREE.Mesh(post, steel);
      m.position.set(side * half, 0, 0); // the group is turned to the road, so local x runs across it
      g.add(m);
    }
    const beam = new THREE.Mesh(new THREE.BoxGeometry(half * 2 + 0.5, 1.6, 0.6), steel);
    beam.position.y = height;
    g.add(beam);
    if (text) {
      const face = new THREE.Mesh(
        new THREE.PlaneGeometry(half * 2 - 0.4, (half * 2 - 0.4) * (160 / 2048) * 1.6),
        new THREE.MeshBasicMaterial({ map: textTexture(text), color: WARM.clone().multiplyScalar(1.5) }),
      );
      // turn the face towards the oncoming car
      face.position.set(0, height, -0.32);
      face.rotation.y = Math.PI;
      g.add(face);
      const rule = new THREE.Mesh(new THREE.BoxGeometry(half * 2, 0.05, 0.05), new THREE.MeshBasicMaterial({ color: WARM.clone().multiplyScalar(3) }));
      rule.position.set(0, height - 0.85, -0.33);
      g.add(rule);
    }
    g.position.set(p[0], p[1], p[2]);
    g.rotation.y = Math.atan2(hx, hz);
    scene.add(g);
    return g;
  }

  // the start gantry and its five lights, 14 m ahead of the car on the grid
  const startLamps: THREE.Mesh[] = [];
  {
    const g = gantry(16, null, 6.5);
    const lampGeo = new THREE.CircleGeometry(0.32, 24);
    for (let i = 0; i < 5; i++) {
      const lamp = new THREE.Mesh(lampGeo, new THREE.MeshBasicMaterial({ color: 0x140303 }));
      lamp.position.set((i - 2) * 1.0, 6.5, -0.32);
      lamp.rotation.y = Math.PI;
      g.add(lamp);
      startLamps.push(lamp);
    }
  }
  document.fonts.load('800 80px "Inter Tight"').finally(() => {
    for (const gd of GANTRIES) gantry(gd.s, gd.text);
  });

  // ———————————— frame of the road: smoothed heading and curvature ————————————
  function roadFrame(d: number) {
    const p = pointAt(d);
    // average the heading a little ahead and behind, so the camera does not jerk at each kink of the centre line
    let fx = 0;
    let fz = 0;
    for (const k of [-6, 0, 6, 12, 18]) {
      const [a, b] = headingAt(d + k);
      fx += a;
      fz += b;
    }
    const l = Math.hypot(fx, fz) || 1;
    fx /= l;
    fz /= l;
    const [ax, az] = headingAt(d - 8);
    const [bx, bz] = headingAt(d + 8);
    const curv = (ax * bz - az * bx) / 16; // > 0: turning to the right
    return {
      p: new THREE.Vector3(p[0], p[1], p[2]),
      fwd: new THREE.Vector3(fx, 0, fz),
      right: new THREE.Vector3(-fz, 0, fx),
      curv,
      s: d,
    };
  }

  // ———————————— trackside screens at the stops ————————————
  const screens = new Map<HoldId, { centre: THREE.Vector3; normal: THREE.Vector3; light: THREE.PointLight }>();
  {
    const loader = new THREE.TextureLoader();
    for (const id of ["pitwall", "world", "halo"] as HoldId[]) {
      const stop = STOPS.find((s) => s.id === id)!;
      const at = stop.d + 30;
      const fr = roadFrame(at);
      // on the outside of the bend, or the right on a straight
      const out = Math.abs(fr.curv) > 0.002 ? -Math.sign(fr.curv) : 1;
      const off = halfWidthAt(at) + 13;
      const base = fr.p.clone().addScaledVector(fr.right, out * off);
      const W = 15;
      const H = W / 1.6;
      const lift = 4.2;
      const g = new THREE.Group();
      g.position.copy(base);
      // face the road a little behind the stop, where the car stands and the camera looks from
      const facing = roadFrame(stop.d - 14).p;
      g.lookAt(new THREE.Vector3(facing.x, base.y, facing.z));
      const tex = loader.load(opts.screens[id]);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = 8;
      const face = new THREE.Mesh(new THREE.PlaneGeometry(W, H), new THREE.MeshBasicMaterial({ map: tex, color: new THREE.Color(0.8, 0.8, 0.8) }));
      face.position.set(0, lift + H / 2, 0.36);
      g.add(face);
      const back = new THREE.Mesh(new THREE.BoxGeometry(W + 0.8, H + 0.8, 0.6), steel);
      back.position.set(0, lift + H / 2, 0);
      g.add(back);
      const tint = new THREE.Color(opts.tints[id]);
      const strip = new THREE.Mesh(new THREE.BoxGeometry(W + 0.8, 0.12, 0.1), new THREE.MeshBasicMaterial({ color: tint.clone().multiplyScalar(4) }));
      strip.position.set(0, lift - 0.25, 0.4);
      g.add(strip);
      for (const sx of [-W * 0.32, W * 0.32]) {
        const leg = new THREE.Mesh(new THREE.BoxGeometry(0.6, lift, 0.6).translate(0, lift / 2, 0), steel);
        leg.position.set(sx, 0, 0);
        g.add(leg);
      }
      scene.add(g);
      g.updateMatrixWorld(true);
      const centre = face.getWorldPosition(new THREE.Vector3());
      const normal = new THREE.Vector3(0, 0, 1).applyQuaternion(g.quaternion);
      // the screen's own light on the road and the car, in its page's colour
      const light = new THREE.PointLight(tint.clone().lerp(new THREE.Color(1, 1, 1), 0.35), 900, 55, 2);
      light.position.copy(centre).addScaledVector(normal, 4).add(new THREE.Vector3(0, -2, 0));
      scene.add(light);
      screens.set(id, { centre, normal, light });
    }
  }

  // ———————————— the car and its light ————————————
  const car = new THREE.Group();
  scene.add(car);
  const carLight = new THREE.SpotLight(WARM, 0, 70, 0.62, 0.85, 1.6);
  carLight.position.set(0, 1.0, 2.3);
  carLight.target.position.set(0, 0, 26);
  car.add(carLight, carLight.target);
  const overhead = new THREE.SpotLight(0xdfe6ff, 110, 40, 0.5, 0.9, 1.4);
  overhead.position.set(0, 16, -6);
  overhead.target.position.set(0, 0, 1);
  overhead.castShadow = !opts.lowPower;
  overhead.shadow.mapSize.set(1024, 1024);
  overhead.shadow.camera.near = 4;
  overhead.shadow.camera.far = 40;
  overhead.shadow.bias = -0.0004;
  car.add(overhead, overhead.target);
  // rain light, and its glow
  const rainMat = new THREE.MeshBasicMaterial({ color: 0x220404 });
  const rain = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.1, 0.04), rainMat);
  rain.position.set(0, 0.62, -2.12);
  car.add(rain);
  const rainGlow = new THREE.PointLight(RED, 0, 9, 2);
  rainGlow.position.set(0, 0.7, -2.4);
  car.add(rainGlow);
  // the parc fermé light for the last stop: one tall cone
  const finaleLight = new THREE.SpotLight(0xffffff, 0, 60, 0.32, 0.6, 1.2);
  finaleLight.position.set(0, 30, 0);
  finaleLight.target.position.set(0, 0, 0);
  car.add(finaleLight, finaleLight.target);
  const cone = new THREE.Mesh(
    new THREE.ConeGeometry(9.6, 30, 48, 1, true).translate(0, -15, 0),
    new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      side: THREE.DoubleSide,
      uniforms: { uAmount: { value: 0 } },
      vertexShader: "varying float vY; void main(){ vY = position.y; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }",
      fragmentShader: "uniform float uAmount; varying float vY; void main(){ float a = smoothstep(-30.0, 0.0, vY) * 0.1 * uAmount; gl_FragColor = vec4(vec3(1.0,0.97,0.92) * a, a); }",
    }),
  );
  cone.position.set(0, 30, 0);
  car.add(cone);

  // the body sits in a group that leans and pitches; wheels spin, and the front pair steer
  const body = new THREE.Group();
  car.add(body);
  const wheels: { spin: THREE.Object3D; q0: THREE.Quaternion; steer: THREE.Group; front: boolean }[] = [];

  // light trail: a ribbon along the lap behind the car, at rain-light height
  const TRAIL_N = 90;
  const trailGeo = new THREE.BufferGeometry();
  const trailPos = new Float32Array(TRAIL_N * 2 * 3);
  const trailA = new Float32Array(TRAIL_N * 2);
  for (let i = 0; i < TRAIL_N; i++) trailA.set([1 - i / (TRAIL_N - 1), 1 - i / (TRAIL_N - 1)], i * 2);
  trailGeo.setAttribute("position", new THREE.BufferAttribute(trailPos, 3));
  trailGeo.setAttribute("alpha", new THREE.BufferAttribute(trailA, 1));
  const ti: number[] = [];
  for (let i = 0; i < TRAIL_N - 1; i++) ti.push(i * 2, i * 2 + 2, i * 2 + 1, i * 2 + 1, i * 2 + 2, i * 2 + 3);
  trailGeo.setIndex(ti);
  const trailMat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    side: THREE.DoubleSide,
    uniforms: { uAmount: { value: 0 } },
    vertexShader: "attribute float alpha; varying float vA; void main(){ vA = alpha; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }",
    fragmentShader: "uniform float uAmount; varying float vA; void main(){ float a = vA * vA * uAmount; gl_FragColor = vec4(vec3(1.0,0.12,0.08) * a * 2.2, a); }",
  });
  const trail = new THREE.Mesh(trailGeo, trailMat);
  trail.frustumCulled = false;
  scene.add(trail);

  // ———————————— loading ————————————
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  const ready = Promise.all([loader.loadAsync("/models/night/track.glb"), loader.loadAsync("/models/night/car.glb")]).then(([trk, cr]) => {
    const root = trk.scene;
    root.updateMatrixWorld(true);
    const standVerts: number[] = [];
    root.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (!mesh.isMesh) return;
      const name = mesh.name;
      bakePools(mesh);
      if (name.startsWith("hoarding")) {
        // every board catches the floodlights the same way; the lit ones also glow, all at one level
        const src = mesh.material as THREE.MeshStandardMaterial;
        const lit = LIT_BOARDS.some((k) => name.startsWith(k));
        const mat = new THREE.MeshStandardMaterial({ map: src.map, color: lit ? 0xffffff : 0x9a9a9a, roughness: 0.6, envMapIntensity: 0 });
        if (lit) {
          mat.emissiveMap = src.map;
          mat.emissive = new THREE.Color(1, 1, 1);
          mat.emissiveIntensity = 0.3;
        }
        mesh.material = withPools(mat, 0.8);
        return;
      }
      const spec: Record<string, [number, number, number, number]> = {
        // colour, pool gain, roughness, metalness
        road: [0x18191c, 3.0, 0.55, 0],
        kerbs: [0x5a1010, 0.9, 0.6, 0],
        barriers: [0x34363b, 0.55, 0.45, 0.3],
        stands: [0x24262a, 0.55, 0.85, 0],
        buildings: [0x26282c, 0.55, 0.85, 0],
      };
      const [c, gain, r, mt] = spec[name] ?? [0x161616, 1, 0.8, 0];
      mesh.material = pooled(c, gain, r, mt);
      mesh.receiveShadow = name === "road" || name === "kerbs";
      if (name === "stands") {
        const pos = (mesh.geometry as THREE.BufferGeometry).getAttribute("position");
        const v = new THREE.Vector3();
        const rnd = mulberry(5);
        const want = opts.lowPower ? 700 : 1800;
        for (let i = 0; i < want; i++) {
          v.fromBufferAttribute(pos, Math.floor(rnd() * pos.count)).applyMatrix4(mesh.matrixWorld);
          standVerts.push(v.x, v.y + 0.4, v.z);
        }
      }
    });
    scene.add(root);

    // the crowd: tiny lights in the stands, a few flashing now and then
    if (standVerts.length) {
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(standVerts, 3));
      const ph = new Float32Array(standVerts.length / 3).map((_, i) => (i * 12.9898) % 6.283);
      g.setAttribute("phase", new THREE.BufferAttribute(ph, 1));
      scene.add(
        new THREE.Points(
          g,
          new THREE.ShaderMaterial({
            transparent: true,
            depthWrite: false,
            blending: THREE.AdditiveBlending,
            uniforms: ambientUniforms,
            vertexShader: `attribute float phase; uniform float uTime; varying float vA;
              void main(){ vec4 mv = modelViewMatrix * vec4(position,1.0);
              float flash = pow(max(sin(uTime * (0.7 + fract(phase * 3.1)) + phase * 9.0), 0.0), 60.0);
              vA = (0.16 + 0.1 * fract(phase * 7.3) + flash * 1.6) * smoothstep(420.0, 120.0, -mv.z);
              gl_PointSize = clamp(260.0 / -mv.z, 1.2, 4.0); gl_Position = projectionMatrix * mv; }`,
            fragmentShader: `varying float vA; void main(){ vec2 c = gl_PointCoord - 0.5; float a = smoothstep(0.5, 0.0, length(c)) * vA;
              gl_FragColor = vec4(vec3(1.0, 0.95, 0.88) * a, a); }`,
          }),
        ),
      );
    }

    const model = cr.scene;
    const found: { mesh: THREE.Mesh; centre: THREE.Vector3 }[] = [];
    model.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (!mesh.isMesh) return;
      mesh.castShadow = true;
      const mat = mesh.material as THREE.MeshStandardMaterial;
      mat.envMap = carEnv;
      mat.envMapIntensity = 0.35;
      if (mat.name.startsWith("THREAD") || mat.name.startsWith("MICHTYRE")) {
        mesh.geometry.computeBoundingBox();
        const c = new THREE.Vector3();
        mesh.geometry.boundingBox!.getCenter(c);
        found.push({ mesh, centre: c });
      }
    });
    body.add(model);
    car.updateMatrixWorld(true);
    // each tyre: a steer group at its axle, in the body's frame, and the tyre spinning inside it
    for (const w of found) {
      const parent = w.mesh.parent!;
      const worldC = w.centre.clone().applyMatrix4(w.mesh.matrixWorld);
      const spin = new THREE.Group();
      parent.add(spin);
      spin.position.copy(parent.worldToLocal(worldC.clone()));
      spin.updateMatrixWorld(true);
      spin.attach(w.mesh);
      const steer = new THREE.Group();
      body.add(steer);
      steer.position.copy(body.worldToLocal(worldC.clone()));
      steer.updateMatrixWorld(true);
      steer.attach(spin);
      wheels.push({ spin, q0: spin.quaternion.clone(), steer, front: steer.position.z > 0 });
    }
  });

  // ———————————— camera: shots along the road ————————————
  type Pose = { pos: THREE.Vector3; look: THREE.Vector3 };
  type Road = ReturnType<typeof roadFrame>;
  const pose = (pos: THREE.Vector3, look: THREE.Vector3): Pose => ({ pos, look });
  const at = (r: Road, fwd: number, right: number, up: number) => r.p.clone().addScaledVector(r.fwd, fwd).addScaledVector(r.right, right).addScaledVector(UP, up);
  /** A fixed point beside the road at lap distance s (side +1 = right of travel). */
  const trackside = (s: number, side: number, off: number, up: number) => {
    const r = roadFrame(s);
    return r.p.clone().addScaledVector(r.right, side * (halfWidthAt(s) + off)).addScaledVector(UP, up);
  };
  const narrow = () => camera.aspect < 1;

  const chase = (r: Road, back = 12, up = 4.2, ahead = 16): Pose => pose(at(r, -back * (narrow() ? 1.2 : 1), 0, up), at(r, ahead, 0, 1.2));
  // the camera swings to the outside of each bend, so the car is seen turning in
  const swing = (r: Road): Pose => {
    const side = THREE.MathUtils.clamp(-r.curv * 260, -1, 1);
    return pose(at(r, -11, side * 4.5, 3.4), at(r, 14, side * -1.2, 1.1));
  };
  const lookAtCar = (r: Road, lift = 0.7) => r.p.clone().addScaledVector(UP, lift);

  // fixed points chosen from the circuit plan (scripts/build_night_assets.py prints it)
  const SNAIL = new THREE.Vector3(-448, 0, 362);
  // a crane on the inside of the bend: it rides above the centre of the road's next and last 50 m, so it sits in the loop
  // and turns as the car circles it
  const cranePt = new THREE.Vector3();
  const snailCrane = (r: Road) => {
    cranePt.set(0, 0, 0);
    for (let k = -50; k <= 50; k += 10) {
      const q = pointAt(r.s + k);
      cranePt.x += q[0];
      cranePt.z += q[2];
    }
    cranePt.multiplyScalar(1 / 11);
    const away = cranePt.clone().sub(r.p).setY(0);
    if (away.length() < 14) away.addScaledVector(r.fwd, -(14 - away.length()));
    away.multiplyScalar(1.25).clampLength(0, 24);
    return r.p.clone().add(away).setY(r.p.y + 15);
  };
  const mainStraightCam = trackside(300, -1, 6, 1.4);
  const hairpinCam = (() => {
    const r = roadFrame(1505);
    return r.p.clone().addScaledVector(r.right, Math.sign(r.curv) * -1 * 22).addScaledVector(r.fwd, 18).addScaledVector(UP, 3.5);
  })();

  // hold views: the car in front, its stop's screen behind it, the camera turning slowly through the hold
  function holdPose(id: HoldId, t: number, out: Pose) {
    const stop = STOPS.find((s) => s.id === id)!;
    const r = roadFrame(stop.d);
    const sc = screens.get(id)!;
    const toScreen = sc.centre.clone().sub(r.p).setY(0).normalize();
    const phi = THREE.MathUtils.degToRad(-28 + 46 * smooth(t)) * (id === "halo" ? 1.6 : 1);
    const dir = toScreen.clone().negate().applyAxisAngle(UP, phi);
    const dist = narrow() ? 17 : 9.5;
    out.pos.copy(r.p).addScaledVector(dir, dist).addScaledVector(UP, id === "halo" ? 2.2 + t * 1.6 : 2.3);
    out.look.copy(r.p).lerp(sc.centre, narrow() ? 0.42 : 0.38).addScaledVector(UP, narrow() ? 1.4 : 0);
    return out;
  }
  const holdEnd = new Map<HoldId, Pose>();
  const anchorOf = (id: HoldId) => {
    if (!holdEnd.has(id)) holdEnd.set(id, holdPose(id, 1, pose(new THREE.Vector3(), new THREE.Vector3())));
    return holdEnd.get(id)!.pos;
  };

  // The shots, by lap distance. Neighbouring shots cross-fade over BLEND metres either side of the boundary.
  const BLEND = 45;
  const SHOTS: { to: number; pose: (r: Road) => Pose }[] = [
    { to: 150, pose: (r) => chase(r, 8.5, 2.0, 15) }, // away from the grid, low
    { to: 360, pose: (r) => pose(mainStraightCam.clone(), lookAtCar(r)) }, // beside the main straight: the car crosses the screen
    { to: 700, pose: (r) => pose(snailCrane(r), lookAtCar(r, 0.2)) }, // a crane inside the snail at Turns 1 and 2, turning with the car
    { to: 950, pose: (r) => chase(r, 10, 3.2, 14) }, // in behind, into the first stop
    { to: 1080, pose: (r) => pose(anchorOf("pitwall").clone(), lookAtCar(r)) }, // the camera stays; the car pulls away
    { to: 1430, pose: (r) => swing(r) },
    { to: 1585, pose: (r) => pose(hairpinCam.clone(), lookAtCar(r)) }, // on the outside of the hairpin: it comes at us, turns, goes
    { to: 1800, pose: (r) => chase(r, 9, 2.2, 15) },
    { to: 1930, pose: (r) => pose(anchorOf("world").clone(), lookAtCar(r)) },
    { to: 2110, pose: (r) => pose(at(r, 1.2, Math.sign(-r.curv || 1) * 7, 1.0), at(r, 0.4, 0, 0.55)) }, // low beside it through Turns 7 and 8
    { to: 2400, pose: (r) => pose(at(r, -24, Math.sin(r.p.x * 0.01) * 7, 13), at(r, 12, 0, 0)) }, // high behind, like a helicopter
    { to: Infinity, pose: (r) => chase(r, 11, 3.8, 16) },
  ];
  function shotPose(d: number, r: Road, out: Pose) {
    let i = SHOTS.findIndex((s) => d < s.to);
    if (i < 0) i = SHOTS.length - 1;
    const cur = SHOTS[i].pose(r);
    out.pos.copy(cur.pos);
    out.look.copy(cur.look);
    const from = i > 0 ? SHOTS[i - 1].to : -Infinity;
    if (i > 0 && d < from + BLEND) {
      const prev = SHOTS[i - 1].pose(r);
      const w = smooth((d - (from - BLEND)) / (2 * BLEND));
      out.pos.copy(prev.pos).lerp(cur.pos, w);
      out.look.copy(prev.look).lerp(cur.look, w);
    } else if (i < SHOTS.length - 1 && d > SHOTS[i].to - BLEND) {
      const next = SHOTS[i + 1].pose(r);
      const w = smooth((d - (SHOTS[i].to - BLEND)) / (2 * BLEND));
      out.pos.lerp(next.pos, w);
      out.look.lerp(next.look, w);
    }
    return out;
  }

  // the reveal on the grid: held angles round the parked car, as in Halo Spark, ending low behind it facing the lights
  const REVEAL_KEYS = [
    { t: 0, th: 38, r: 6.4, h: 0.95, look: 0 },
    { t: 0.36, th: 92, r: 7.3, h: 1.25, look: 0 },
    { t: 0.68, th: 148, r: 7.6, h: 3.4, look: 0 },
    { t: 1, th: 170, r: 7.6, h: 1.5, look: 1 },
  ];
  const REVEAL_SIDE = -1; // the open side of the grid slot (the pit wall is on the other)
  function revealPose(t: number, r: Road, out: Pose) {
    let k = 0;
    while (k < REVEAL_KEYS.length - 2 && t > REVEAL_KEYS[k + 1].t) k++;
    const a = REVEAL_KEYS[k];
    const b = REVEAL_KEYS[k + 1];
    const u = smooth((t - a.t) / (b.t - a.t));
    const th = THREE.MathUtils.degToRad(THREE.MathUtils.lerp(a.th, b.th, u));
    const rad = THREE.MathUtils.lerp(a.r, b.r, u) * (narrow() ? 1.35 : 1);
    const h = THREE.MathUtils.lerp(a.h, b.h, u);
    out.pos.copy(r.p).addScaledVector(r.fwd, Math.cos(th) * rad).addScaledVector(r.right, REVEAL_SIDE * Math.sin(th) * rad).addScaledVector(UP, h);
    const lk = THREE.MathUtils.lerp(a.look, b.look, u);
    out.look.copy(r.p).addScaledVector(UP, 0.55).lerp(at(r, 16, 0, 5.2), lk);
    // while the title is up, frame the car to the right of it
    if (!narrow()) {
      const side = out.look.clone().sub(out.pos).cross(UP).normalize();
      out.look.addScaledVector(side, -3.4 * (1 - smooth(t / 0.4)));
    }
    return out;
  }

  // the overhead view of the driven half, framed to the screen
  const AERIAL_C = new THREE.Vector3(-232, 0, 142);
  function aerialPose(out: Pose) {
    const spanX = 780;
    const spanZ = 680;
    const vfov = THREE.MathUtils.degToRad(40);
    const hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
    const h = Math.max(spanZ / 2 / Math.tan(vfov / 2), spanX / 2 / Math.tan(hfov / 2)) * 1.05;
    out.pos.copy(AERIAL_C).add(new THREE.Vector3(0, h, h * 0.22));
    out.look.copy(AERIAL_C);
    return out;
  }

  // ———————————— per frame ————————————
  const camPos = new THREE.Vector3();
  const camLook = new THREE.Vector3();
  let camInit = false;
  let lastFrameD = 0;
  let wheelAngle = 0;
  let diveAmount = 0;
  let diveId: HoldId | null = null;
  let roll = 0;
  let pitch = 0;
  let steerAngle = 0;
  let fovShown = 46;
  const target = pose(new THREE.Vector3(), new THREE.Vector3());
  const tmpA = pose(new THREE.Vector3(), new THREE.Vector3());
  const tmpB = pose(new THREE.Vector3(), new THREE.Vector3());
  const qSpin = new THREE.Quaternion();
  const X = new THREE.Vector3(1, 0, 0);
  let lastAspectNarrow = narrow();

  function update(f: Frame, dt: number) {
    const r = roadFrame(f.d);
    const [hx, hz] = headingAt(f.d);
    car.position.set(r.p.x, r.p.y + 0.02, r.p.z);
    car.rotation.y = Math.atan2(hx, hz);
    ambientUniforms.uTime.value = f.time;
    cityUniforms.uTime.value = f.time;

    // body: lean out of bends, nose down under braking, front wheels steered into the bend
    const k = 1 - Math.exp(-dt * 6);
    const v = Math.abs(f.speed);
    roll += (THREE.MathUtils.clamp(-v * v * r.curv * 0.0009, -0.05, 0.05) - roll) * k;
    pitch += (THREE.MathUtils.clamp(-f.accel * 0.0006, -0.035, 0.035) - pitch) * k;
    steerAngle += (THREE.MathUtils.clamp(-Math.atan(r.curv * 3.0) * 1.4, -0.32, 0.32) - steerAngle) * k;
    body.rotation.set(pitch, 0, roll);
    wheelAngle += (f.speed * dt) / 0.33;
    qSpin.setFromAxisAngle(X, wheelAngle);
    for (const w of wheels) {
      w.spin.quaternion.copy(w.q0).multiply(qSpin);
      w.steer.rotation.y = w.front ? steerAngle : 0;
    }

    // trail
    const amount = Math.min(v / 60, 1);
    trailMat.uniforms.uAmount.value = amount;
    const len = 6 + amount * 70;
    for (let i = 0; i < TRAIL_N; i++) {
      const s = f.d - 2.3 - (i / (TRAIL_N - 1)) * len;
      const q = pointAt(s);
      const [ax, az] = headingAt(s);
      const w = 0.09;
      trailPos.set([q[0] - az * w, q[1] + 0.62, q[2] + ax * w, q[0] + az * w, q[1] + 0.62, q[2] - ax * w], i * 6);
    }
    trailGeo.attributes.position.needsUpdate = true;

    // the car switches its own lights on through the reveal; the start lights come on, then go out
    const lit = (a: number, b: number) => smooth((f.reveal - a) / (b - a));
    carLight.intensity = 160 * lit(0.12, 0.3);
    const rainOn = lit(0.32, 0.4);
    rainMat.color.copy(RED).multiplyScalar(0.15 + 7.85 * rainOn);
    rainGlow.intensity = 6 * rainOn;
    startLamps.forEach((l, i) => {
      const on = f.lights >= 0 && i < f.lights;
      (l.material as THREE.MeshBasicMaterial).color.copy(on ? RED.clone().multiplyScalar(9) : new THREE.Color(0x140303));
    });

    // the last stop's light
    const fin = smooth(Math.min(f.finale * 2.5, 1));
    finaleLight.intensity = 260 * fin;
    (cone.material as THREE.ShaderMaterial).uniforms.uAmount.value = fin;
    carLight.intensity *= 1 - fin * 0.85;
    overhead.intensity = 110 * (1 - fin);

    // ——— camera ———
    if (narrow() !== lastAspectNarrow) {
      holdEnd.clear();
      lastAspectNarrow = narrow();
    }
    shotPose(f.d, r, target);
    if (f.d < 60 && f.reveal >= 1) {
      // from the reveal's last angle into the first shot as the car pulls away
      revealPose(1, roadFrame(0), tmpA);
      const w = smooth(f.d / 60);
      target.pos.lerp(tmpA.pos, 1 - w);
      target.look.lerp(tmpA.look, 1 - w);
    }
    if (f.reveal < 1) revealPose(f.reveal, r, target);
    if (f.hold > 0 && f.holdId) {
      holdPose(f.holdId, f.holdT, tmpB);
      target.pos.lerp(tmpB.pos, f.hold);
      target.look.lerp(tmpB.look, f.hold);
    }
    if (diveAmount > 0 && diveId) {
      const sc = screens.get(diveId)!;
      const a = smooth(diveAmount);
      target.pos.lerp(sc.centre.clone().addScaledVector(sc.normal, 1.2), a);
      target.look.lerp(sc.centre, Math.min(1, a * 1.6));
    }
    // the overhead view, eased so the camera falls slowly at first and settles softly on the car
    const air = f.aerial;
    if (air > 0) {
      aerialPose(tmpA);
      const e = air * air * (3 - 2 * air);
      target.pos.lerp(tmpA.pos, e);
      target.look.lerp(tmpA.look, Math.min(1, e * 1.15));
    }
    fog.density = THREE.MathUtils.lerp(FOG, 0.00018, Math.sqrt(air));
    hazeUniforms.uAmount.value = 1 - air;

    // cut only when the lap itself jumped (the course map, a reload); a fast scroll is followed, harder the further behind
    const jump = !camInit || Math.abs(f.d - lastFrameD) > 150;
    lastFrameD = f.d;
    if (jump || air > 0.001 || diveAmount > 0) {
      // the overhead flight and the dive are already eased: follow them exactly
      camPos.copy(target.pos);
      camLook.copy(target.look);
      camInit = true;
    } else {
      const behind = camPos.distanceTo(target.pos);
      const kc = 1 - Math.exp(-dt * (4.5 + behind * 0.12));
      camPos.lerp(target.pos, kc);
      camLook.lerp(target.look, kc);
    }
    camera.position.copy(camPos);
    camera.lookAt(camLook);
    skyGroup.position.copy(camPos);

    // a little wider at speed; narrower from the air
    const base = narrow() ? 76 : 46;
    const want = THREE.MathUtils.lerp(base + Math.min(v / 70, 1) * 7, narrow() ? 62 : 40, air);
    fovShown += (want - fovShown) * (air > 0.001 ? 1 : 1 - Math.exp(-dt * 3));
    if (Math.abs(camera.fov - fovShown) > 0.01) {
      camera.fov = fovShown;
      camera.updateProjectionMatrix();
    }
  }

  // ———————————— post ————————————
  let composer: EffectComposer | null = null;
  let bloom: UnrealBloomPass | null = null;
  if (!opts.lowPower) {
    const rt = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType, samples: 4 });
    composer = new EffectComposer(renderer, rt);
    composer.addPass(new RenderPass(scene, camera));
    bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), 0.55, 0.22, 1.7);
    composer.addPass(bloom);
    composer.addPass(new OutputPass());
  }

  function resize() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    // Portrait: text and cards fill the lower half, so render the lower part of a taller frame;
    // the look point (the car) then sits a quarter of the way down the screen.
    if (w / h < 1) camera.setViewOffset(w, h * 1.5, 0, h * 0.5, w, h);
    else camera.clearViewOffset();
    camera.updateProjectionMatrix();
    composer?.setSize(w, h);
    bloom?.setSize(w, h);
  }

  function render() {
    if (composer) composer.render();
    else renderer.render(scene, camera);
  }

  const proj = new THREE.Vector3();
  function toScreen(p: THREE.Vector3): ScreenPoint {
    proj.copy(p).project(camera);
    return { x: (proj.x * 0.5 + 0.5) * window.innerWidth, y: (-proj.y * 0.5 + 0.5) * window.innerHeight, visible: proj.z < 1 && proj.z > -1 };
  }

  resize();
  if (import.meta.env.DEV) (window as unknown as Record<string, unknown>).__night = { scene, camera, renderer, composer, bloom, hemi, moon, cityUniforms, fog };
  return {
    ready,
    update,
    render,
    resize,
    screenAt: (id) => toScreen(screens.get(id)!.centre),
    roadAt: (d) => {
      const p = pointAt(d);
      return toScreen(new THREE.Vector3(p[0], p[1], p[2]));
    },
    dive(a, id) {
      diveAmount = a;
      diveId = id;
    },
  };
}

function smooth(t: number) {
  const x = Math.min(Math.max(t, 0), 1);
  return x * x * (3 - 2 * x);
}

function mulberry(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

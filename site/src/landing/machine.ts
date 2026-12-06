// The machine section: the World's 2026 prototype GLB on a dark stage with streamlines flowing past it.
// The flow is a potential flow past an ellipsoid wrapped round the car's bounding box: motion design, labelled
// ILLUSTRATIVE on the page, never an aerodynamic result. Scroll orbits the camera; dragging turns the car.

import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

export interface Machine {
  setProgress(p: number): void;
  setActive(active: boolean): void;
}

const LINES = 140;
const TRAIL = 28;

export function createMachine(canvas: HTMLCanvasElement, opts: { reduced: boolean; onState: (s: string) => void }): Machine {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;

  const scene = new THREE.Scene();
  const bg = new THREE.Color(0x0a0b1e);
  scene.background = bg;
  scene.fog = new THREE.Fog(bg, 14, 34);
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 100);

  const key = new THREE.DirectionalLight(0xffffff, 2.2);
  key.position.set(-5, 8, 6);
  scene.add(key, new THREE.HemisphereLight(0x8fa6ff, 0x1a0b10, 0.6));
  const rim = new THREE.DirectionalLight(0xff3344, 2.4);
  rim.position.set(6, 2, -7);
  scene.add(rim);

  // floor: a dark disc with a soft light pool and a fine grid
  const floor = new THREE.Mesh(
    new THREE.CircleGeometry(16, 64),
    new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      uniforms: { uTime: { value: 0 } },
      vertexShader: "varying vec2 vUv; void main(){ vUv = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }",
      fragmentShader: `varying vec2 vUv; uniform float uTime;
        void main(){
          float r = length(vUv);
          float pool = smoothstep(9.0, 0.0, r);
          vec2 g = abs(fract(vUv * 1.0) - 0.5);
          float line = smoothstep(0.48, 0.5, max(g.x, g.y)) * 0.18 * smoothstep(12.0, 2.0, r);
          vec3 col = vec3(0.07, 0.08, 0.17) * pool + vec3(0.9, 0.1, 0.17) * line;
          gl_FragColor = vec4(col, pool * 0.95 + line);
        }`,
    }),
  );
  floor.rotation.x = -Math.PI / 2;
  scene.add(floor);

  const rig = new THREE.Group();
  scene.add(rig);

  // the flow body: an ellipsoid with semi-axes a (length), b (height), c (width), centred at (0, b*0.55, 0)
  const body = { a: 2.9, b: 0.75, c: 1.25, y: 0.5 };
  const U = 1;

  function velocity(p: THREE.Vector3, out: THREE.Vector3) {
    // potential flow past a sphere in the ellipsoid's scaled space, flowing towards -x
    const qx = p.x / body.a, qy = (p.y - body.y) / body.b, qz = p.z / body.c;
    const r2 = qx * qx + qy * qy + qz * qz;
    const r = Math.sqrt(r2);
    if (r < 1.0) return out.set(-U, 0.6, 0); // inside: push it out over the top
    const R3 = 1, r3 = r2 * r, r5 = r3 * r2;
    const k = 1 + R3 / (2 * r3);
    const vx = -U * k + (3 * U * R3 * qx * qx) / (2 * r5);
    const vy = (3 * U * R3 * qx * qy) / (2 * r5);
    const vz = (3 * U * R3 * qx * qz) / (2 * r5);
    out.set(vx, vy * (body.b / body.a) * 2.2, vz * (body.c / body.a) * 2.2);
    if (p.y < 0.05) out.y = Math.max(out.y, 0); // the ground
    return out;
  }

  // streamlines: each is a particle with a trail; the trail is a fading line strip drawn as segments
  const seeds: THREE.Vector3[] = [];
  const heads: THREE.Vector3[] = [];
  const speeds: number[] = [];
  const trails = new Float32Array(LINES * TRAIL * 3);
  const rand = mulberry32(26);
  function reseed(i: number, scatter: boolean) {
    const y = 0.08 + Math.pow(rand(), 1.4) * 2.4;
    const z = (rand() * 2 - 1) * 2.4;
    const x = scatter ? -7 + rand() * 14 : 7 + rand() * 1.5;
    seeds[i] = new THREE.Vector3(x, y, z);
    heads[i] = seeds[i].clone();
    for (let t = 0; t < TRAIL; t++) trails.set([x, y, z], (i * TRAIL + t) * 3);
  }
  for (let i = 0; i < LINES; i++) { reseed(i, true); speeds[i] = 0.75 + rand() * 0.5; }

  const segPos = new Float32Array(LINES * (TRAIL - 1) * 2 * 3);
  const segCol = new Float32Array(LINES * (TRAIL - 1) * 2 * 3);
  const segGeo = new THREE.BufferGeometry();
  segGeo.setAttribute("position", new THREE.BufferAttribute(segPos, 3).setUsage(THREE.DynamicDrawUsage));
  segGeo.setAttribute("color", new THREE.BufferAttribute(segCol, 3).setUsage(THREE.DynamicDrawUsage));
  const lines = new THREE.LineSegments(
    segGeo,
    new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.9, blending: THREE.AdditiveBlending, depthWrite: false }),
  );
  lines.frustumCulled = false;
  rig.add(lines);

  const v = new THREE.Vector3();
  const slow = new THREE.Color(0x3b5bff), mid = new THREE.Color(0xf2f2ff), fast = new THREE.Color(0xff2440);
  const c = new THREE.Color();
  function stepFlow(dt: number) {
    for (let i = 0; i < LINES; i++) {
      const h = heads[i];
      velocity(h, v);
      h.addScaledVector(v, dt * 3.2 * speeds[i]);
      if (h.x < -7.5 || Math.abs(h.z) > 6 || h.y > 5) { reseed(i, false); continue; }
      // shift the trail
      const base = i * TRAIL * 3;
      trails.copyWithin(base + 3, base, base + (TRAIL - 1) * 3);
      trails[base] = h.x; trails[base + 1] = h.y; trails[base + 2] = h.z;
    }
    let o = 0;
    for (let i = 0; i < LINES; i++) {
      const base = i * TRAIL * 3;
      for (let t = 0; t < TRAIL - 1; t++) {
        const a = base + t * 3, b = a + 3;
        segPos[o] = trails[a]; segPos[o + 1] = trails[a + 1]; segPos[o + 2] = trails[a + 2];
        segPos[o + 3] = trails[b]; segPos[o + 4] = trails[b + 1]; segPos[o + 5] = trails[b + 2];
        // colour by local speed, fade along the trail
        const dx = trails[a] - trails[b], dy = trails[a + 1] - trails[b + 1], dz = trails[a + 2] - trails[b + 2];
        const sp = Math.min(1, Math.sqrt(dx * dx + dy * dy + dz * dz) / (0.06 * speeds[i]));
        if (sp < 0.5) c.copy(slow).lerp(mid, sp * 2); else c.copy(mid).lerp(fast, (sp - 0.5) * 2);
        const fade = (1 - t / (TRAIL - 1)) * 0.85;
        const near = Math.max(0, 1 - Math.abs(trails[a]) / 7.5);
        const k = fade * (0.25 + 0.75 * near);
        segCol[o] = c.r * k; segCol[o + 1] = c.g * k; segCol[o + 2] = c.b * k;
        segCol[o + 3] = c.r * k * 0.8; segCol[o + 4] = c.g * k * 0.8; segCol[o + 5] = c.b * k * 0.8;
        o += 6;
      }
    }
    segGeo.attributes.position.needsUpdate = true;
    segGeo.attributes.color.needsUpdate = true;
  }

  // the car
  opts.onState("Loading the car");
  new GLTFLoader().load(
    "/media/landing/f12026.glb",
    (gltf) => {
      const car = gltf.scene;
      const box = new THREE.Box3().setFromObject(car);
      const size = box.getSize(new THREE.Vector3());
      if (size.z > size.x) car.rotation.y = Math.PI / 2; // lay its length along x, the flow axis
      const box2 = new THREE.Box3().setFromObject(car);
      const s2 = box2.getSize(new THREE.Vector3());
      const ctr = box2.getCenter(new THREE.Vector3());
      const scale = 5.6 / Math.max(s2.x, s2.z);
      car.scale.setScalar(scale);
      car.position.set(-ctr.x * scale, -box2.min.y * scale, -ctr.z * scale);
      car.traverse((o) => {
        if (o instanceof THREE.Mesh) {
          o.castShadow = false;
          const m = o.material as THREE.MeshStandardMaterial;
          if (m && "envMapIntensity" in m) m.envMapIntensity = 1.2;
        }
      });
      rig.add(car);
      body.a = (s2.x * scale) / 2 + 0.15;
      body.c = (s2.z * scale) / 2 + 0.1;
      body.b = (s2.y * scale) / 2 + 0.1;
      body.y = body.b * 0.85;
      opts.onState("2026 prototype · drag to turn");
    },
    undefined,
    () => opts.onState("The car file did not load; the streamlines still run"),
  );

  // interaction
  let progress = 0, shown = 0;
  let drag = 0, dragV = 0, dragging = false, lastX = 0;
  canvas.addEventListener("pointerdown", (e) => { dragging = true; lastX = e.clientX; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener("pointermove", (e) => { if (!dragging) return; const dx = e.clientX - lastX; lastX = e.clientX; dragV = dx * 0.006; drag += dragV; });
  const up = () => { dragging = false; };
  canvas.addEventListener("pointerup", up);
  canvas.addEventListener("pointercancel", up);

  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  let active = false, raf = 0, last = performance.now(), time = 0;
  function frame(now: number) {
    raf = requestAnimationFrame(frame);
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    time += dt;
    shown += (progress - shown) * (opts.reduced ? 1 : Math.min(1, dt * 4));
    if (!dragging) { drag += dragV; dragV *= 0.94; }
    stepFlow(opts.reduced ? dt * 0.4 : dt);

    // camera path: front three-quarter → side → high rear three-quarter
    const p = shown;
    const ang = THREE.MathUtils.lerp(-0.55, 2.35, p) + drag;
    const rad = THREE.MathUtils.lerp(10.5, 8.2, Math.sin(p * Math.PI));
    const height = THREE.MathUtils.lerp(1.6, 3.6, p * p);
    const narrow = camera.aspect < 0.9 ? 1.6 : 1;
    camera.position.set(Math.cos(ang) * rad * narrow, height + (opts.reduced ? 0 : Math.sin(time * 0.4) * 0.06), Math.sin(ang) * rad * narrow);
    camera.lookAt(0, 0.55, 0);
    (floor.material as THREE.ShaderMaterial).uniforms.uTime.value = time;
    renderer.render(scene, camera);
  }

  return {
    setProgress(p) { progress = p; },
    setActive(a) {
      if (a === active) return;
      active = a;
      if (a) { last = performance.now(); raf = requestAnimationFrame(frame); } else cancelAnimationFrame(raf);
    },
  };
}

function mulberry32(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

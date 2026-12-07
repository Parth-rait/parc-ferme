// The page's one WebGL stage. It opens in a dusk sky with the procedural cloud sea and the World's
// 2026 prototype car (CC BY 4.0, Qvist Designs). Scrolling drops the camera through the cloud deck into
// a bright studio: a grey cyclorama, a turntable with the car on it, soft shadows, and a held camera
// angle for each chapter, like a set of product photographs. Nothing here is data; it is staging.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { createClouds } from "./clouds";

/** descent: hero → studio (0..1). chapter: 0 history … 4 evidence, fractional between. explode: 0..1. */
export type Story = { descent: number; chapter: number; explode: number };
export type Stage = {
  setStory(story: Story): void;
  setSwell(value: number): void;
  setPaused(paused: boolean): void;
  setLowPower(low: boolean): void;
  dispose(): void;
};
type Options = { reduced: boolean; onProgress(fraction: number): void; onReady(kind: "glb" | "fallback"): void };

const smooth = (a: number, b: number, v: number) => {
  const x = THREE.MathUtils.clamp((v - a) / (b - a), 0, 1);
  return x * x * (3 - 2 * x);
};
const ease = (v: number) => smooth(0, 1, v);

const skyVertex = /* glsl */ `varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.9999, 1.0); }`;
const skyFragment = /* glsl */ `
  uniform vec3 uTop; uniform vec3 uHorizon; uniform vec3 uSun; uniform float uTime;
  varying vec2 vUv;
  float hash(vec2 p){ return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
  void main(){
    float h = smoothstep(0.0, 1.0, vUv.y);
    vec3 col = mix(uHorizon, uTop, pow(h, 0.8));
    float sun = exp(-length((vUv - vec2(0.22, 0.78)) * vec2(1.6, 1.0)) * 3.2);
    col += uSun * sun * 0.55;
    col += (hash(vUv * 900.0 + uTime) - 0.5) * 0.018; // film grain against banding
    gl_FragColor = vec4(col, 1.0);
  }`;

// The sky before and after the cloud deck.
const SKY = {
  top: [0x6d8fb8, 0x8fa3bf].map((c) => new THREE.Color(c)),
  horizon: [0xeac7ab, 0xe9ddd2].map((c) => new THREE.Color(c)),
  sun: [0xfff0dc, 0xfff6ec].map((c) => new THREE.Color(c)),
};
const STUDIO = new THREE.Color(0xdcdcd8);

// A held camera angle per chapter: position, target, turntable yaw, horizontal frame shift.
type Pose = { pos: THREE.Vector3; target: THREE.Vector3; yaw: number; shift: number };
const pose = (p: [number, number, number], t: [number, number, number], yaw: number, shift: number): Pose =>
  ({ pos: new THREE.Vector3(...p), target: new THREE.Vector3(...t), yaw, shift });
const HERO = pose([7.6, 2.3, 10.4], [0.6, 1.25, 0], Math.PI * 0.72, -2.5);
const CHAPTERS: Pose[] = [
  pose([8.0, 1.5, 8.8], [0, 0.55, 0], Math.PI * 0.8, -5.5), // history: front three-quarter, low
  pose([0.0, 1.15, 12.4], [0, 0.5, 0], Math.PI * 0.5, -5.5), // machine: the side profile
  pose([-7.4, 3.0, 8.4], [0, 0.45, 0], Math.PI * 1.22, -5.5), // energy: rear three-quarter, high
  pose([0.4, 10.4, 7.0], [0, 0.15, 0], Math.PI * 0.9, -5.5), // lab: from above, parts apart
  pose([11.6, 1.2, 8.6], [0, 0.6, 0], Math.PI * 0.58, -6.8), // evidence: low and wide
];

export function createStage(canvas: HTMLCanvasElement, options: Options): Stage {
  const { reduced } = options;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.75));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 400);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const environment = pmrem.fromScene(new RoomEnvironment(), 0.04);
  scene.environment = environment.texture;
  pmrem.dispose();

  // —— sky (hero) ——
  const skyUniforms = { uTop: { value: SKY.top[0].clone() }, uHorizon: { value: SKY.horizon[0].clone() }, uSun: { value: SKY.sun[0].clone() }, uTime: { value: 0 } };
  const sky = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({ vertexShader: skyVertex, fragmentShader: skyFragment, uniforms: skyUniforms, depthWrite: false, depthTest: false }));
  sky.frustumCulled = false;
  sky.renderOrder = -10;
  scene.add(sky);

  // —— studio: a fogged dome and floor in one colour, so the floor melts into the wall (a cyclorama) ——
  const fog = new THREE.Fog(STUDIO, 26, 70);
  scene.fog = fog;
  const studio = new THREE.Group();
  const domeMaterial = new THREE.MeshBasicMaterial({ color: STUDIO, side: THREE.BackSide, transparent: true, opacity: 0, depthWrite: false });
  const dome = new THREE.Mesh(new THREE.SphereGeometry(150, 48, 24), domeMaterial);
  dome.renderOrder = -9;
  scene.add(dome);
  const floor = new THREE.Mesh(new THREE.CircleGeometry(160, 96), new THREE.MeshStandardMaterial({ color: 0xdededa, roughness: 0.72, metalness: 0, envMapIntensity: 0.35 }));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  studio.add(floor);
  const turntable = new THREE.Group();
  const plate = new THREE.Mesh(new THREE.CylinderGeometry(3.5, 3.56, 0.06, 160), new THREE.MeshStandardMaterial({ color: 0xbdbdb8, roughness: 0.38, metalness: 0.08 }));
  plate.position.y = 0.03;
  plate.receiveShadow = true;
  turntable.add(plate);
  const edge = new THREE.Mesh(new THREE.TorusGeometry(3.53, 0.012, 8, 220), new THREE.MeshBasicMaterial({ color: 0x6f6f6b }));
  edge.rotation.x = Math.PI / 2;
  edge.position.y = 0.061;
  turntable.add(edge);
  const tick = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.012, 0.05), new THREE.MeshBasicMaterial({ color: 0xc4501a }));
  tick.position.set(3.32, 0.064, 0);
  turntable.add(tick);
  scene.add(studio);
  // The turntable (and the car on it) stays where the car is; only the floor rises from below.
  scene.add(turntable);

  // A soft contact shadow under the car, drawn once into a canvas.
  const blobCanvas = document.createElement("canvas");
  blobCanvas.width = blobCanvas.height = 128;
  const g = blobCanvas.getContext("2d")!;
  const grad = g.createRadialGradient(64, 64, 4, 64, 64, 64);
  grad.addColorStop(0, "rgba(0,0,0,0.62)");
  grad.addColorStop(0.55, "rgba(0,0,0,0.22)");
  grad.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 128, 128);
  const blobMaterial = new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(blobCanvas), transparent: true, depthWrite: false, opacity: 0 });
  const blob = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), blobMaterial);
  blob.rotation.x = -Math.PI / 2;
  blob.position.y = 0.064;
  turntable.add(blob);

  // —— light: a sun for the sky, softboxes for the studio ——
  const hemi = new THREE.HemisphereLight(0xb9c8de, 0xe3b79a, 1.5);
  const sun = new THREE.DirectionalLight(0xffdcbc, 3.1);
  sun.position.set(-3.5, 9, 8.7);
  const rim = new THREE.DirectionalLight(0xa9c0ea, 2.0);
  rim.position.set(6, 3, -8);
  const key = new THREE.DirectionalLight(0xffffff, 0);
  key.position.set(2.5, 11, 5.5);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  Object.assign(key.shadow.camera, { left: -5, right: 5, top: 5, bottom: -5, near: 1, far: 30 });
  key.shadow.radius = 6;
  key.shadow.bias = -0.0004;
  const fill = new THREE.DirectionalLight(0xf2f2f0, 0);
  fill.position.set(-8, 4, -2);
  scene.add(hemi, sun, rim, key, fill);

  const clouds = createClouds(reduced ? 26 : 44);
  scene.add(clouds.group);

  // —— the car, on the turntable ——
  const carRig = new THREE.Group();
  turntable.add(carRig);
  const wireMaterial = new THREE.MeshBasicMaterial({ color: 0x1d1d1f, wireframe: true, transparent: true, opacity: 0, depthWrite: false });
  let car: THREE.Object3D | null = null;
  let parts: { object: THREE.Object3D; position: THREE.Vector3; offset: THREE.Vector3 }[] = [];

  function prepare(root: THREE.Object3D) {
    const meshes: THREE.Mesh[] = [];
    root.traverse((o) => { if (o instanceof THREE.Mesh) meshes.push(o); });
    for (const mesh of meshes) {
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.add(new THREE.Mesh(mesh.geometry, wireMaterial));
    }
  }

  function placeCar(object: THREE.Object3D) {
    const box = new THREE.Box3().setFromObject(object);
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const scale = 5.1 / Math.max(size.x, size.y, size.z);
    object.scale.setScalar(scale);
    object.position.set(-center.x * scale, -box.min.y * scale, -center.z * scale);
    carRig.add(object);
    object.updateMatrixWorld(true);
    // The contact shadow follows the car's footprint, whichever way the model is built.
    blob.scale.set(size.x * scale * 1.15, size.z * scale * 1.25, 1);
    car = object;
  }

  new GLTFLoader().load(
    "/assets/f12026.glb",
    (gltf) => {
      placeCar(gltf.scene);
      // Parts named in the World's prototype; each pulls away from the body along its own direction.
      const names = ["BODY", "WHEEL_LF", "WHEEL_RF", "WHEEL_LR", "WHEEL_RR", "SUSP_LF", "SUSP_RF", "SUSP_LR", "SUSP_RR", "WING_REAR_1", "WING_REAR_2", "FRONTWINGMOVING_FL_1", "FRONTWINGMOVING_FR_1"];
      parts = names.flatMap((name, index) => {
        const object = gltf.scene.getObjectByName(name);
        if (!object) return [];
        const local = gltf.scene.worldToLocal(new THREE.Box3().setFromObject(object).getCenter(new THREE.Vector3()));
        const direction = local.clone();
        if (direction.length() < 0.18) direction.set(index % 2 ? 1 : -1, index === 0 ? 0.75 : 0.1, index % 2 ? 1 : -1);
        direction.normalize();
        const strength = name === "BODY" ? 0.7 : name.startsWith("WHEEL") ? 1.35 : name.includes("WING") ? 1.7 : 1.1;
        return [{ object, position: object.position.clone(), offset: direction.multiplyScalar(strength) }];
      });
      prepare(gltf.scene);
      options.onReady("glb");
    },
    (event) => { if (event.total) options.onProgress(event.loaded / event.total); },
    () => {
      placeCar(fallbackCar());
      prepare(car!);
      options.onReady("fallback");
    },
  );

  const narrow = () => innerWidth < 760;
  let story: Story = { descent: 0, chapter: 0, explode: 0 };
  let shown: Story = { ...story };
  let swell = 0;
  let paused = false;
  let lowPower = false;
  let pointerX = 0, pointerY = 0, aimX = 0, aimY = 0;
  let raf = 0, last = 0, frameCount = 0, lastLift = 0;
  const position = new THREE.Vector3();
  const target = new THREE.Vector3();
  const tmpPos = new THREE.Vector3();
  const tmpTarget = new THREE.Vector3();
  const sunColor = new THREE.Color();

  const onPointer = (e: PointerEvent) => { aimX = e.clientX / innerWidth - 0.5; aimY = e.clientY / innerHeight - 0.5; };
  addEventListener("pointermove", onPointer, { passive: true });

  function resize() {
    const w = innerWidth, h = innerHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.fov = w < 760 ? 46 : 32;
    camera.updateProjectionMatrix();
  }
  addEventListener("resize", resize);
  resize();

  /** The chapter pose: each angle is held for most of its chapter, then eases into the next. */
  function chapterPose(c: number) {
    const i = THREE.MathUtils.clamp(Math.floor(c), 0, CHAPTERS.length - 1);
    const j = Math.min(i + 1, CHAPTERS.length - 1);
    const f = smooth(0.62, 1, c - i);
    tmpPos.copy(CHAPTERS[i].pos).lerp(CHAPTERS[j].pos, f);
    tmpTarget.copy(CHAPTERS[i].target).lerp(CHAPTERS[j].target, f);
    return { yaw: THREE.MathUtils.lerp(CHAPTERS[i].yaw, CHAPTERS[j].yaw, f), shift: THREE.MathUtils.lerp(CHAPTERS[i].shift, CHAPTERS[j].shift, f) };
  }

  function frame(now: number) {
    raf = requestAnimationFrame(frame);
    const dt = last ? Math.min((now - last) / 1000, 0.05) : 0.016;
    last = now;
    if (lowPower && frameCount++ % 3 !== 0) return; // overlay open: a slow redraw is enough behind it
    const time = now / 1000;
    const k = reduced ? 1 : 1 - Math.exp(-dt * 4.2);
    shown = {
      descent: shown.descent + (story.descent - shown.descent) * k,
      chapter: shown.chapter + (story.chapter - shown.chapter) * k,
      explode: shown.explode + (story.explode - shown.explode) * k,
    };
    const s = shown;
    const d = ease(s.descent);
    const st = smooth(0.5, 0.95, s.descent); // how much of the studio is showing

    // Sky: dusk above the deck, a pale overcast below it; the studio dome covers it as we land.
    skyUniforms.uTop.value.copy(SKY.top[0]).lerp(SKY.top[1], d);
    skyUniforms.uHorizon.value.copy(SKY.horizon[0]).lerp(SKY.horizon[1], d);
    skyUniforms.uSun.value.copy(SKY.sun[0]).lerp(SKY.sun[1], d);
    skyUniforms.uTime.value = reduced || paused ? 0 : time % 10;
    domeMaterial.opacity = st;
    dome.visible = st > 0.001;
    fog.near = THREE.MathUtils.lerp(200, 26, st);
    fog.far = THREE.MathUtils.lerp(400, 70, st);

    // Clouds: the deck rises past the lens on the way down and thins into the studio's haze.
    // Opening the workbench brings them back around the car.
    const rise = d * (1 - swell);
    clouds.group.position.y = rise * 13;
    clouds.group.position.z = swell * 3;
    clouds.group.scale.setScalar(1 + swell * 0.35);
    clouds.uniforms.uHaze.value.copy(skyUniforms.uHorizon.value);
    clouds.uniforms.uDusk.value = 0;
    clouds.uniforms.uStudio.value = Math.max(st, swell * 0.6);
    clouds.uniforms.uOpacity.value = Math.max(swell * 0.8, 1 - smooth(0.62, 0.92, s.descent));
    clouds.group.visible = clouds.uniforms.uOpacity.value > 0.01;

    // The studio rises from below the deck to meet the car.
    studio.position.y = THREE.MathUtils.lerp(-16, 0, d);
    studio.visible = s.descent > 0.02;
    blobMaterial.opacity = st;

    // Light: the sun and sky light the car above the clouds, softboxes in the studio.
    sunColor.copy(skyUniforms.uSun.value);
    sun.color.copy(sunColor).lerp(new THREE.Color(0xffdcbc), 0.6);
    sun.intensity = 3.1 * (1 - st);
    rim.intensity = 2.0 * (1 - st) + 1.1 * st;
    hemi.color.copy(skyUniforms.uTop.value).lerp(new THREE.Color(0xffffff), 0.35 + st * 0.65);
    hemi.groundColor.set(0xe3b79a).lerp(new THREE.Color(0xc9c9c5), st);
    hemi.intensity = 1.5 - st * 0.55;
    key.intensity = 2.6 * st;
    fill.intensity = 0.9 * st;
    scene.environmentIntensity = 0.85 + st * 0.35;
    wireMaterial.opacity = s.explode * 0.2;

    // Pose: the hero angle, then each chapter's held angle.
    const held = chapterPose(s.chapter);
    position.copy(HERO.pos).lerp(tmpPos, d);
    target.copy(HERO.target).lerp(tmpTarget, d);
    const yaw = THREE.MathUtils.lerp(HERO.yaw, held.yaw, d);
    const shift = narrow() ? 0 : THREE.MathUtils.lerp(HERO.shift, held.shift, d);

    if (car) {
      const still = reduced || paused;
      const drift = still ? 0 : (time * 0.05 + Math.sin(time * 0.35) * 0.04) * (1 - d);
      turntable.rotation.y = yaw + drift;
      // Above the clouds the car floats on a slow swell; in the studio it sits on the plate.
      carRig.position.y = 0.062 + (still ? 0 : Math.sin(time * 0.9) * 0.07) * (1 - d);
      carRig.rotation.z = (still ? 0 : Math.sin(time * 0.6) * 0.012) * (1 - d);
      const apart = ease(s.explode);
      for (const part of parts) part.object.position.copy(part.position).addScaledVector(part.offset, apart);
    }
    // The plate only shows once we are below the clouds.
    plate.visible = edge.visible = tick.visible = st > 0.02;

    // Camera: the pose, a little parallax, pulled back on narrow screens.
    pointerX += (aimX - pointerX) * Math.min(1, dt * 2.5);
    pointerY += (aimY - pointerY) * Math.min(1, dt * 2.5);
    const pull = (narrow() ? 1.45 : innerWidth < 1100 ? 1.15 : 1) * (1 - swell * 0.12);
    position.sub(target).multiplyScalar(pull).add(target);
    if (!reduced) { position.x += pointerX * 0.45; position.y -= pointerY * 0.25; }
    camera.position.copy(position);
    camera.lookAt(target);
    if (camera.filmOffset !== shift) { camera.filmOffset = shift; camera.updateProjectionMatrix(); }
    // Narrow screens stack the copy below the car: lift the frame so the car sits in the free top third.
    const lift = narrow() ? Math.round(d * 270) : 0;
    if (lift !== lastLift) {
      lastLift = lift;
      if (lift > 0) camera.setViewOffset(1000, 1000, 0, lift, 1000, 1000); else camera.clearViewOffset();
    }

    clouds.update(camera, time, !reduced && !paused);
    renderer.render(scene, camera);
  }
  raf = requestAnimationFrame(frame);

  return {
    setStory(next) { story = next; },
    setSwell(value) { swell = value; },
    setPaused(value) { paused = value; },
    setLowPower(value) { lowPower = value; },
    dispose() {
      cancelAnimationFrame(raf);
      removeEventListener("resize", resize);
      removeEventListener("pointermove", onPointer);
      clouds.dispose();
      environment.dispose();
      renderer.dispose();
    },
  };
}

// Built from primitives when the GLB cannot load.
function fallbackCar() {
  const group = new THREE.Group();
  const paint = new THREE.MeshPhysicalMaterial({ color: 0xb75b34, metalness: 0.55, roughness: 0.28, clearcoat: 1 });
  const body = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.42, 1.3), paint);
  body.position.y = 0.48;
  group.add(body);
  const nose = new THREE.Mesh(new THREE.ConeGeometry(0.37, 2.4, 4), paint);
  nose.rotation.z = -Math.PI / 2;
  nose.position.set(2.65, 0.42, 0);
  group.add(nose);
  for (const x of [-1.12, 1.05]) for (const z of [-0.82, 0.82]) {
    const tyre = new THREE.Mesh(new THREE.CylinderGeometry(0.37, 0.37, 0.23, 32), new THREE.MeshStandardMaterial({ color: 0x111110, roughness: 0.75 }));
    tyre.rotation.x = Math.PI / 2;
    tyre.position.set(x, 0.38, z);
    group.add(tyre);
  }
  return group;
}

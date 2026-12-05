// The scroll-driven WebGL stage: a chrome tyre-ring emblem on a figure-eight racing line, a fall through drifting
// dust, then an iridescent spine with the archive's glass cards orbiting it. Cards are DOM elements placed in the
// same 3D space by CSS3DRenderer, so their text stays crisp and they stay keyboard-accessible.

import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { CSS3DRenderer, CSS3DObject } from "three/addons/renderers/CSS3DRenderer.js";

export const ARCHIVE = { y0: -16, step: 3.0, x: 2.3, z: 2.4, tilt: 0.3 };

// progress landmarks (0..1 of the scroll track)
export const P = {
  diveStart: 0.05,
  heroIn: 0.2,
  heroOut: 0.33,
  archiveIn: 0.4,
  archiveOut: 0.9,
};

type Key = { p: number; pos: [number, number, number]; look: [number, number, number] };

const ease = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
export const span = (p: number, a: number, b: number) => clamp01((p - a) / (b - a));

export interface Stage {
  setProgress(p: number, dt: number, time: number): void;
  addCards(elements: HTMLElement[]): void;
  archiveProgressFor(index: number): number;
  resize(): void;
  setDimmed(fn: (i: number) => boolean): void;
  ready: Promise<void>;
  webgl: boolean;
}

export function createStage(canvas: HTMLCanvasElement, cssHost: HTMLElement, reduced: boolean): Stage {
  let renderer: THREE.WebGLRenderer | null = null;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  } catch {
    renderer = null;
  }
  const webgl = !!renderer;
  const dpr = Math.min(window.devicePixelRatio || 1, 1.75);
  renderer?.setPixelRatio(dpr);
  if (renderer) {
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 0.62;
    renderer.setClearColor(0x030507, 1);
  }

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x030507, 0.045);
  const camera = new THREE.PerspectiveCamera(45, innerWidth / innerHeight, 0.1, 200);
  camera.position.set(0, -0.6, 9);

  const css = new CSS3DRenderer({ element: cssHost as HTMLDivElement });
  const cssScene = new THREE.Scene();

  // —— lighting: a room environment gives the chrome something to reflect ——
  let envReady = Promise.resolve();
  if (renderer) {
    const pmrem = new THREE.PMREMGenerator(renderer);
    scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    pmrem.dispose();
  }
  const key = new THREE.PointLight(0x7fffe9, 9, 30);
  key.position.set(4, 3, 5);
  const rim = new THREE.PointLight(0xa58bff, 8, 30);
  rim.position.set(-5, -4, 2);
  scene.add(key, rim, new THREE.AmbientLight(0x223344, 0.4));

  const chrome = new THREE.MeshPhysicalMaterial({
    color: 0x7d8890,
    metalness: 1,
    roughness: 0.24,
    iridescence: 1,
    iridescenceIOR: 1.6,
    iridescenceThicknessRange: [200, 900],
    clearcoat: 1,
    clearcoatRoughness: 0.1,
    envMapIntensity: 0.55,
  });

  // —— emblem: a tyre-ring around a PF monogram ——
  const emblem = new THREE.Group();
  const ring = new THREE.Mesh(new THREE.TorusGeometry(1.25, 0.17, 48, 160), chrome);
  emblem.add(ring);
  // tread glow: a thin emissive band inside the ring, the reference's cyan edge light
  const tread = new THREE.Mesh(
    new THREE.TorusGeometry(1.4, 0.022, 8, 160, Math.PI * 0.62),
    new THREE.MeshBasicMaterial({ color: 0x2fc6e8, transparent: true, opacity: 0.85 }),
  );
  tread.rotation.z = -Math.PI * 0.85;
  emblem.add(tread);

  const shape = new THREE.Shape();
  shape.moveTo(-0.5, -0.62);
  shape.lineTo(-0.5, 0.62);
  shape.lineTo(0.18, 0.62);
  shape.quadraticCurveTo(0.52, 0.62, 0.52, 0.28);
  shape.lineTo(0.52, 0.18);
  shape.quadraticCurveTo(0.52, -0.16, 0.18, -0.16);
  shape.lineTo(-0.22, -0.16);
  shape.lineTo(-0.22, -0.62);
  shape.closePath();
  const hole = new THREE.Path();
  hole.moveTo(-0.22, 0.36);
  hole.lineTo(0.14, 0.36);
  hole.quadraticCurveTo(0.26, 0.36, 0.26, 0.24);
  hole.lineTo(0.26, 0.2);
  hole.quadraticCurveTo(0.26, 0.08, 0.14, 0.08);
  hole.lineTo(-0.22, 0.08);
  hole.closePath();
  shape.holes.push(hole);
  const glyphGeo = new THREE.ExtrudeGeometry(shape, { depth: 0.16, bevelEnabled: true, bevelSize: 0.035, bevelThickness: 0.04, bevelSegments: 4, curveSegments: 24 });
  glyphGeo.center();
  const glyph = new THREE.Mesh(glyphGeo, chrome);
  glyph.scale.setScalar(0.9);
  emblem.add(glyph);
  scene.add(emblem);

  // —— the racing line: a figure-eight under the emblem ——
  class Eight extends THREE.Curve<THREE.Vector3> {
    constructor() {
      super();
    }
    getPoint(t: number, target = new THREE.Vector3()) {
      const u = t * Math.PI * 2;
      return target.set(Math.sin(u) * Math.cos(u) * 2.9, -3.6 + Math.cos(u) * 2.45, Math.sin(u) * 0.42);
    }
  }
  const line = new THREE.Mesh(new THREE.TubeGeometry(new Eight(), 420, 0.028, 10, true), chrome);
  scene.add(line);

  // —— dust: soft round points with twinkle ——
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
  function cloud(n: number, fn: (i: number, r: () => number) => [number, number, number, number, THREE.Color]) {
    const pos = new Float32Array(n * 3);
    const size = new Float32Array(n);
    const seed = new Float32Array(n);
    const col = new Float32Array(n * 3);
    let s = 1234567;
    const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
    for (let i = 0; i < n; i++) {
      const [x, y, z, sz, c] = fn(i, r);
      pos.set([x, y, z], i * 3);
      size[i] = sz;
      seed[i] = r();
      col.set([c.r, c.g, c.b], i * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("aSize", new THREE.BufferAttribute(size, 1));
    g.setAttribute("aSeed", new THREE.BufferAttribute(seed, 1));
    g.setAttribute("aColor", new THREE.BufferAttribute(col, 3));
    const pts = new THREE.Points(g, dustMat);
    pts.frustumCulled = false;
    scene.add(pts);
    return pts;
  }
  const gold = new THREE.Color(0xd9c46d);
  const teal = new THREE.Color(0x5fe3d4);
  const spineColors = [0xa58bff, 0x5fe3d4, 0xff7e9d, 0x7fe0a3, 0xf1b54b].map((c) => new THREE.Color(c));
  // golden dust through the intro and dive
  cloud(reduced ? 400 : 900, (_, r) => {
    const y = 2 - Math.pow(r(), 0.7) * 26;
    const spread = 2 + r() * 9;
    const a = r() * Math.PI * 2;
    return [Math.cos(a) * spread, y, Math.sin(a) * spread - 1, 0.4 + r() * 1.1, r() < 0.85 ? gold : teal];
  });
  // a few large out-of-focus bokeh discs
  cloud(40, (_, r) => [(r() - 0.5) * 22, 4 - r() * 70, (r() - 0.5) * 10 - 2, 5 + r() * 8, r() < 0.5 ? teal : gold]);

  // —— the archive spine: braided iridescent strands and a coloured swirl ——
  const archiveLen = 15 * ARCHIVE.step;
  const spine = new THREE.Group();
  for (let k = 0; k < 3; k++) {
    class Braid extends THREE.Curve<THREE.Vector3> {
      constructor() {
        super();
      }
      getPoint(t: number, target = new THREE.Vector3()) {
        const y = ARCHIVE.y0 + 1.5 - t * (archiveLen + 10);
        const a = t * 38 + (k * Math.PI * 2) / 3;
        const r = 0.38 + 0.16 * Math.sin(t * 90 + k);
        return target.set(Math.cos(a) * r, y, Math.sin(a) * r);
      }
    }
    spine.add(new THREE.Mesh(new THREE.TubeGeometry(new Braid(), 1400, 0.16 + k * 0.03, 10, false), chrome));
  }
  scene.add(spine);
  const swirl = cloud(reduced ? 900 : 2600, (i, r) => {
    const t = r();
    const y = ARCHIVE.y0 + 1 - t * (archiveLen + 10);
    const a = r() * Math.PI * 2;
    const rad = 0.7 + Math.pow(r(), 2) * 3.2;
    return [Math.cos(a) * rad, y + (r() - 0.5) * 0.8, Math.sin(a) * rad, 0.8 + r() * 2.2, spineColors[i % spineColors.length]];
  });

  // —— cards ——
  const cardGroup = new THREE.Group();
  cssScene.add(cardGroup);
  const cards: CSS3DObject[] = [];
  let dimmed: (i: number) => boolean = () => false;

  function layoutCards() {
    const narrow = innerWidth / innerHeight < 0.8;
    cards.forEach((obj, i) => {
      if (narrow) {
        // phones: one centred column in front of the spine
        obj.position.set(0, ARCHIVE.y0 - i * ARCHIVE.step, 3.2);
        obj.rotation.set(0.03, 0, 0);
        obj.scale.setScalar(0.0046);
        return;
      }
      // alternate left and right of the spine, each turned a little toward it, as the reference stacks its work
      const side = i % 2 ? 1 : -1;
      obj.position.set(side * ARCHIVE.x, ARCHIVE.y0 - i * ARCHIVE.step, ARCHIVE.z);
      obj.rotation.set(0.04, -side * ARCHIVE.tilt, side * 0.025);
      obj.scale.setScalar(0.0058);
    });
  }

  function addCards(elements: HTMLElement[]) {
    elements.forEach((el) => {
      const obj = new CSS3DObject(el);
      cardGroup.add(obj);
      cards.push(obj);
    });
    layoutCards();
  }

  const count = () => Math.max(1, cards.length);
  const archiveBottom = () => ARCHIVE.y0 - (count() - 1) * ARCHIVE.step;

  // the camera's y in the archive, as a function of progress, and its inverse
  function archiveY(p: number) {
    return ARCHIVE.y0 + (archiveBottom() - ARCHIVE.y0) * span(p, P.archiveIn, P.archiveOut);
  }
  function archiveProgressFor(i: number) {
    return P.archiveIn + (P.archiveOut - P.archiveIn) * (i / Math.max(1, count() - 1));
  }

  // —— camera keyframes ——
  function keys(): Key[] {
    const yb = archiveBottom();
    return [
      { p: 0, pos: [0, -0.5, 8.6], look: [0, -1.1, 0] },
      { p: P.diveStart, pos: [0, -0.9, 7.2], look: [0, -1.6, 0] },
      { p: 0.12, pos: [0.4, -4.2, 4.6], look: [0, -5.4, -0.5] },
      { p: P.heroIn, pos: [0, -9.6, 7.4], look: [0, -10.2, 0] },
      { p: P.heroOut, pos: [0, -10.8, 7.4], look: [0, -11.4, 0] },
      { p: P.archiveIn, pos: [0, ARCHIVE.y0 + 0.4, 9.8], look: [0, ARCHIVE.y0 - 0.2, 0] },
      { p: P.archiveOut, pos: [0, yb + 0.4, 9.8], look: [0, yb - 0.2, 0] },
      { p: 1, pos: [0, yb - 9, 15], look: [0, yb - 11, 0] },
    ];
  }

  const tmpPos = new THREE.Vector3();
  const tmpLook = new THREE.Vector3();
  function cameraAt(p: number) {
    const ks = keys();
    let i = 0;
    while (i < ks.length - 2 && p > ks[i + 1].p) i++;
    const a = ks[i];
    const b = ks[i + 1];
    const raw = clamp01((p - a.p) / (b.p - a.p));
    // the archive leg is linear so that each card's front position maps to a fixed scroll point
    const f = a.p === P.archiveIn ? raw : ease(raw);
    tmpPos.set(...a.pos).lerp(new THREE.Vector3(...b.pos), f);
    tmpLook.set(...a.look).lerp(new THREE.Vector3(...b.look), f);
    if (a.p === P.archiveIn) {
      tmpPos.y = archiveY(p) + 0.4;
      tmpLook.y = archiveY(p) - 0.2;
    }
  }

  // —— post ——
  let composer: EffectComposer | null = null;
  let bloom: UnrealBloomPass | null = null;
  if (renderer) {
    composer = new EffectComposer(renderer);
    composer.addPass(new RenderPass(scene, camera));
    bloom = new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), 0.3, 0.5, 0.82);
    composer.addPass(bloom);
    composer.addPass(new OutputPass());
  }

  function resize() {
    const w = innerWidth;
    const h = innerHeight;
    camera.aspect = w / h;
    // keep the archive cards in frame on narrow screens by widening the lens
    camera.fov = w / h < 1 ? 62 : 45;
    camera.updateProjectionMatrix();
    renderer?.setSize(w, h, false);
    composer?.setSize(w, h);
    bloom?.setSize(w, h);
    css.setSize(w, h);
    layoutCards();
  }
  resize();

  const cardPos = new THREE.Vector3();
  const toCam = new THREE.Vector3();
  const mouse = new THREE.Vector2();
  const mouseS = new THREE.Vector2();
  addEventListener("pointermove", (e) => {
    mouse.set((e.clientX / innerWidth) * 2 - 1, (e.clientY / innerHeight) * 2 - 1);
  });

  function setProgress(p: number, dt: number, time: number) {
    mouseS.lerp(mouse, 1 - Math.exp(-dt * 3));
    cameraAt(p);
    camera.position.copy(tmpPos);
    if (!reduced) {
      camera.position.x += mouseS.x * 0.35;
      camera.position.y -= mouseS.y * 0.2;
    }
    camera.lookAt(tmpLook);

    // emblem: spins to edge-on through the dive, then hangs beside the hero copy
    const dive = span(p, P.diveStart, P.heroIn);
    const toHero = ease(span(p, 0.1, P.heroIn));
    emblem.position.set(0.3 * toHero, -10.5 * toHero, 1.6 * toHero);
    const idle = reduced ? 0 : Math.sin(time * 0.6) * 0.08;
    emblem.rotation.set(idle * 0.5, idle + ease(dive) * (Math.PI * 0.5 - 0.12), 0);
    const heroScale = 1 + 0.25 * toHero;
    emblem.scale.setScalar(heroScale);
    const emblemFade = 1 - span(p, P.heroOut, P.archiveIn);
    emblem.visible = emblemFade > 0.01;
    line.visible = p < P.heroIn + 0.05;

    spine.rotation.y = reduced ? 0 : time * 0.08;
    swirl.rotation.y = reduced ? 0 : -time * 0.05;

    // cards: a slow sway of the whole stack gives parallax against the spine
    const yc = archiveY(p);
    cardGroup.rotation.y = reduced ? 0 : Math.sin((ARCHIVE.y0 - yc) * 0.35) * 0.05;
    const archiveVis = span(p, P.heroOut + 0.02, P.archiveIn) * (1 - span(p, P.archiveOut, P.archiveOut + 0.05));
    cards.forEach((c, i) => {
      const el = c.element as HTMLElement;
      const dy = Math.abs(c.position.y - yc);
      const near = 1 - clamp01((dy - ARCHIVE.step * 1.1) / (ARCHIVE.step * 0.9));
      // cull cards turned away from the camera (backface-visibility does not survive CSS3D's matrices)
      const ry = c.rotation.y + cardGroup.rotation.y;
      c.getWorldPosition(cardPos);
      toCam.copy(camera.position).sub(cardPos).normalize();
      const facing = Math.sin(ry) * toCam.x + Math.cos(ry) * toCam.z;
      const o = archiveVis * near * clamp01((facing - 0.08) / 0.3) * (dimmed(i) ? 0.22 : 1);
      el.style.opacity = o.toFixed(3);
      el.style.visibility = o < 0.02 ? "hidden" : "visible";
      el.tabIndex = o > 0.5 ? 0 : -1;
    });

    (dustMat.uniforms.uTime as { value: number }).value = time;
    if (bloom) bloom.strength = 0.28 + 0.14 * span(p, P.archiveIn - 0.04, P.archiveIn);

    if (composer) composer.render();
    css.render(cssScene, camera);
  }

  return {
    setProgress,
    addCards,
    archiveProgressFor,
    resize,
    setDimmed: (fn) => (dimmed = fn),
    ready: envReady,
    webgl,
  };
}

// The scroll-driven WebGL stage: a chrome tyre-ring emblem on a figure-eight racing line, a fall through drifting
// dust, then the world tree: a twisting trunk with the archive's glass cards on its branches. Cards are DOM elements placed in the
// same 3D space by CSS3DRenderer, so their text stays crisp and they stay keyboard-accessible.

import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { CSS3DRenderer, CSS3DObject } from "three/addons/renderers/CSS3DRenderer.js";

// The archive hangs on a tree: each card at the end of its own branch, the branches spiralling down the trunk like a
// helix. Scrolling (or dragging) turns the tree: the current card sits just left of centre and the next one comes
// round from the right, a clear gap between them.
export const ARCHIVE = { y0: -16, step: 1.6, turn: 0.8, radius: 6.5, front: -0.36 };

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
  spinEmblem(dx: number): void;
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
  const rose = new THREE.PointLight(0xff7e9d, 5, 22);
  scene.add(key, rim, rose, new THREE.AmbientLight(0x223344, 0.4));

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
  const blossomMat = dustMat.clone();
  blossomMat.fragmentShader = /* glsl */ `
    varying vec3 vColor; varying float vAlpha;
    void main(){
      vec2 p = (gl_PointCoord - 0.5) * 2.0;
      float a = atan(p.y, p.x);
      float r = length(p);
      float petals = 0.34 + 0.12 * cos(a * 5.0);
      float flower = 1.0 - smoothstep(petals - 0.12, petals + 0.08, r);
      float core = exp(-dot(p, p) * 18.0);
      float glow = exp(-dot(p, p) * 2.2) * 0.26;
      vec3 color = mix(vColor, vec3(1.0, 0.88, 0.93), core * 0.85);
      gl_FragColor = vec4(color, (flower + glow) * vAlpha);
    }`;
  blossomMat.needsUpdate = true;

  function cloud(n: number, fn: (i: number, r: () => number) => [number, number, number, number, THREE.Color], parent: THREE.Object3D = scene, material: THREE.Material = dustMat) {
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
    const pts = new THREE.Points(g, material);
    pts.frustumCulled = false;
    parent.add(pts);
    return pts;
  }
  const gold = new THREE.Color(0xd9c46d);
  const teal = new THREE.Color(0x5fe3d4);
  // golden dust through the intro and dive
  cloud(reduced ? 400 : 900, (_, r) => {
    const y = 2 - Math.pow(r(), 0.7) * 26;
    const spread = 2 + r() * 9;
    const a = r() * Math.PI * 2;
    return [Math.cos(a) * spread, y, Math.sin(a) * spread - 1, 0.4 + r() * 1.1, r() < 0.85 ? gold : teal];
  });
  // a few large out-of-focus bokeh discs
  cloud(40, (_, r) => [(r() - 0.5) * 22, 4 - r() * 70, (r() - 0.5) * 10 - 2, 5 + r() * 8, r() < 0.5 ? teal : gold]);

  // —— the backdrop: a slow nebula in the tree's colours, violet low and teal high, with a soft column of light
  // behind the trunk once the archive opens ——
  const backdropMat = new THREE.ShaderMaterial({
    depthTest: false,
    depthWrite: false,
    uniforms: { uTime: { value: 0 }, uArch: { value: 0 }, uAspect: { value: 1 } },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main(){ vUv = uv; gl_Position = vec4(position.xy, 1.0, 1.0); }`,
    fragmentShader: /* glsl */ `
      varying vec2 vUv; uniform float uTime; uniform float uArch; uniform float uAspect;
      float hash(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      float noise(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.0-2.0*f);
        return mix(mix(hash(i), hash(i+vec2(1,0)), f.x), mix(hash(i+vec2(0,1)), hash(i+vec2(1,1)), f.x), f.y); }
      float fbm(vec2 p){ float s = 0.0, a = 0.5; for(int i = 0; i < 4; i++){ s += a*noise(p); p *= 2.03; a *= 0.5; } return s; }
      void main(){
        vec2 q = vec2((vUv.x - 0.5) * uAspect, vUv.y - 0.5);
        float n = fbm(q * 1.7 + vec2(uTime * 0.012, -uTime * 0.008));
        vec3 col = vec3(0.004, 0.007, 0.010);
        float vio = smoothstep(1.15, 0.0, length(vUv - vec2(-0.05, -0.08)));
        float tea = smoothstep(1.0, 0.0, length(vUv - vec2(1.06, 1.08)));
        float ros = smoothstep(0.7, 0.0, length(vUv - vec2(0.95, -0.1)));
        col += vec3(0.040, 0.020, 0.085) * vio * (0.35 + 0.65 * uArch) * (0.55 + 0.9 * n);
        col += vec3(0.010, 0.042, 0.046) * tea * (0.7 + 0.3 * uArch) * (0.55 + 0.9 * n);
        col += vec3(0.034, 0.010, 0.022) * ros * uArch * (0.4 + 0.9 * n);
        float column = exp(-pow(q.x * 2.4, 2.0)) * uArch;
        col += vec3(0.016, 0.013, 0.032) * column * (0.5 + 0.9 * fbm(vec2(q.x * 3.0, q.y * 1.4 - uTime * 0.03)));
        col *= 1.0 - 0.6 * smoothstep(0.35, 0.98, length(q * vec2(0.85, 1.1)));
        gl_FragColor = vec4(col, 1.0);
      }`,
  });
  const backdrop = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), backdropMat);
  backdrop.frustumCulled = false;
  backdrop.renderOrder = -1;
  scene.add(backdrop);

  // —— the world tree. Our own parts: a trunk of stacked chrome wheel hubs twisting down the page, winglet ribs,
  // iridescent leaves and blossom clouds in spiral bands, a branch out to every card, roots under the last one.
  // It turns with the cards, so every branch stays behind its card. ——
  const tree = new THREE.Group();
  const aura = new THREE.Group(); // leaves and blossoms round the trunk drift slowly on their own
  scene.add(tree);
  const palette = [0xa58bff, 0x5fe3d4, 0xff7e9d, 0xf1b54b, 0x8fb7ff, 0x7fe0a3].map((c) => new THREE.Color(c));
  const blossomPalette = [0xff86b5, 0xffb4cc, 0xffdbe7, 0xf4a8ff].map((c) => new THREE.Color(c));
  const leafMat = chrome.clone();
  leafMat.color.set(0xb8c0c8);
  leafMat.roughness = 0.16;
  leafMat.envMapIntensity = 0.9;
  leafMat.side = THREE.DoubleSide;
  const hubGeo = new THREE.LatheGeometry(
    [[0.16, -0.14], [0.4, -0.13], [0.5, -0.08], [0.45, -0.02], [0.45, 0.02], [0.5, 0.08], [0.4, 0.13], [0.16, 0.14]].map(([x, y]) => new THREE.Vector2(x, y)),
    40,
  );
  const finShape = new THREE.Shape();
  finShape.moveTo(0.3, 0.05);
  finShape.quadraticCurveTo(0.95, 0.18, 1.3, -0.24);
  finShape.quadraticCurveTo(0.85, -0.03, 0.3, -0.06);
  finShape.closePath();
  const finGeo = new THREE.ExtrudeGeometry(finShape, { depth: 0.024, bevelEnabled: true, bevelSize: 0.012, bevelThickness: 0.01, bevelSegments: 2, curveSegments: 16 });
  finGeo.translate(0, 0, -0.012);
  const leafGeo = new THREE.OctahedronGeometry(0.1, 0);
  leafGeo.scale(0.9, 0.22, 2.4);

  const cards: CSS3DObject[] = [];
  type LeafParticle = { y: number; radius: number; angle: number; phase: number; size: number; band: number };
  let leafMesh: THREE.InstancedMesh | null = null;
  let leafParticles: LeafParticle[] = [];
  const count = () => Math.max(1, cards.length);
  let grownFor = "";
  let rootY = ARCHIVE.y0 - 8;
  function grow(R: number) {
    const n = count();
    const sig = `${n}:${R}`;
    if (sig === grownFor) return;
    grownFor = sig;
    tree.traverse((o) => {
      const g = (o as THREE.Mesh).geometry;
      if (g && g !== hubGeo && g !== finGeo && g !== leafGeo) g.dispose();
    });
    tree.clear();
    aura.clear();
    tree.add(aura);

    let seedS = 987654;
    const rnd = () => ((seedS = (seedS * 16807) % 2147483647) / 2147483647);
    const gauss = () => (rnd() + rnd() + rnd() - 1.5) / 1.5;
    const m4 = new THREE.Matrix4();
    const q = new THREE.Quaternion();
    const e = new THREE.Euler();
    const v = new THREE.Vector3();
    const sc = new THREE.Vector3();

    const top = ARCHIVE.y0 + 1.6;
    const len = (n - 1) * ARCHIVE.step + 7.6;
    rootY = top - len;
    const trunkAt = (y: number) => v.set(Math.sin(y * 0.23) * 0.12, y, Math.cos(y * 0.17) * 0.12);

    // trunk: hubs, each turned a little further than the last, two ribs apiece
    const SEG = 0.34;
    const nSeg = Math.ceil(len / SEG);
    const hubs = new THREE.InstancedMesh(hubGeo, chrome, nSeg);
    const fins = new THREE.InstancedMesh(finGeo, chrome, nSeg * 2);
    let nf = 0;
    for (let k = 0; k < nSeg; k++) {
      const y = top - k * SEG;
      const taper = Math.min(1, 0.35 + (k * SEG) / 3);
      const flare = 1 + Math.max(0, 1 - (len - k * SEG) / 5) * 0.9;
      const w = 1.3 * (0.92 + 0.12 * Math.sin(k * 0.9)) * taper * flare;
      trunkAt(y);
      e.set(gauss() * 0.06, k * 0.38, gauss() * 0.06);
      hubs.setMatrixAt(k, m4.compose(v, q.setFromEuler(e), sc.set(w, 1, w)));
      for (const side of [0, Math.PI]) {
        if (rnd() < 0.2) continue;
        e.set(0, k * 0.38 + side + gauss() * 0.3, -0.1 + gauss() * 0.25);
        const f = (0.7 + rnd() * 0.6) * taper;
        fins.setMatrixAt(nf++, m4.compose(v, q.setFromEuler(e), sc.set(f * w, f, 1)));
      }
    }
    fins.count = nf;
    tree.add(hubs, fins);

    // leaves: iridescent shards in three spiral bands winding down the trunk
    const nLeaf = Math.round(len * (reduced ? 7 : 18));
    const leaves = new THREE.InstancedMesh(leafGeo, leafMat, nLeaf);
    leafMesh = leaves;
    leafParticles = [];
    for (let i = 0; i < nLeaf; i++) {
      const y = top - 0.4 - rnd() * (len - 3);
      const band = Math.floor(rnd() * 3);
      const a = y * 0.55 + band * 2.094 + gauss() * 0.5;
      const r = 0.7 + Math.abs(gauss()) * 0.8;
      const size = 0.35 + rnd() * 0.6;
      const phase = rnd() * Math.PI * 2;
      leafParticles.push({ y, radius: r, angle: a, phase, size, band });
      e.set(rnd() * 6.28, rnd() * 6.28, rnd() * 6.28);
      leaves.setMatrixAt(i, m4.compose(v.set(Math.cos(a) * r, y + gauss() * 0.3, Math.sin(a) * r), q.setFromEuler(e), sc.setScalar(size)));
      leaves.setColorAt(i, palette[(band * 2 + (rnd() < 0.3 ? 1 : 0)) % palette.length]);
    }
    aura.add(leaves);

    // blossoms: clusters of light on the same bands, and a fine mist further out
    const clusters = Array.from({ length: Math.round(len * (reduced ? 1.2 : 3)) }, () => {
      const y = top - 0.3 - rnd() * (len - 2.5);
      const a = y * 0.55 + Math.floor(rnd() * 3) * 2.094 + 0.6 + gauss() * 0.4;
      const r = 0.9 + rnd() * 1.9;
      return { x: Math.cos(a) * r, y, z: Math.sin(a) * r, s: 0.22 + rnd() * 0.45, c: blossomPalette[Math.floor(rnd() * blossomPalette.length)] };
    });
    cloud(clusters.length * (reduced ? 28 : 40), (i, r) => {
      const k = clusters[i % clusters.length];
      const g = () => r() + r() + r() - 1.5;
      return [k.x + g() * k.s * 2, k.y + g() * k.s * 1.6, k.z + g() * k.s * 2, 0.25 + r() * r() * 1.1, k.c];
    }, aura, blossomMat);
    cloud(Math.round(len * (reduced ? 16 : 45)), (i, r) => {
      const a = r() * Math.PI * 2;
      const rr = 1.3 + Math.pow(r(), 1.4) * 8;
      return [Math.cos(a) * rr, top + 2 - r() * (len + 4), Math.sin(a) * rr, 0.25 + r() * 0.75, palette[i % palette.length]];
    }, aura);

    // a branch from the trunk out to every card, with two twigs and a blossom cloud at its end
    const bloom: [number, number, number, number, THREE.Color][] = [];
    const up = new THREE.Vector3(0, 1, 0);
    for (let i = 0; i < n; i++) {
      const a = i * ARCHIVE.turn;
      const yc = ARCHIVE.y0 - i * ARCHIVE.step;
      const at = (rr: number, da: number, y: number) => new THREE.Vector3(Math.sin(a + da) * rr, y, Math.cos(a + da) * rr);
      const curve = new THREE.CatmullRomCurve3([at(0.3, -0.55, yc + 1.0), at(R * 0.3, -0.3, yc + 1.1), at(R * 0.62, -0.1, yc + 0.55), at(R - 0.7, 0, yc + 0.05)]);
      tree.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 56, 0.036, 6), chrome));
      for (const sd of [-1, 1]) {
        const t0 = 0.55 + sd * 0.12;
        const p0 = curve.getPoint(t0);
        const tan = curve.getTangent(t0);
        const side = tan.clone().cross(up).normalize();
        const twig = new THREE.QuadraticBezierCurve3(
          p0,
          p0.clone().addScaledVector(side, sd * 0.6).addScaledVector(up, 0.45),
          p0.clone().addScaledVector(side, sd * 1.0).addScaledVector(up, 0.15).addScaledVector(tan, 0.5),
        );
        tree.add(new THREE.Mesh(new THREE.TubeGeometry(twig, 20, 0.018, 5), chrome));
      }
      const main = blossomPalette[i % blossomPalette.length];
      const second = blossomPalette[(i + 2) % blossomPalette.length];
      for (let j = 0; j < (reduced ? 40 : 110); j++) {
        const t = 0.3 + Math.pow(rnd(), 0.6) * 0.7;
        const p0 = curve.getPoint(t);
        bloom.push([p0.x + gauss() * 0.55, p0.y + gauss() * 0.4, p0.z + gauss() * 0.55, 0.25 + rnd() * rnd() * 1.2, rnd() < 0.72 ? main : second]);
      }
    }
    cloud(bloom.length, (i) => bloom[i], tree, blossomMat);

    // roots: spreading out from under the last card
    for (let j = 0; j < 7; j++) {
      const a = j * 0.9 + rnd() * 0.4;
      const ra = (rr: number, y: number) => new THREE.Vector3(Math.cos(a) * rr, y, Math.sin(a) * rr);
      const curve = new THREE.CatmullRomCurve3([ra(0.1, rootY + 2.4), ra(0.9, rootY + 0.8), ra(2.6, rootY - 0.4), ra(5, rootY - 1), ra(8 + rnd() * 2, rootY - 1.3)]);
      tree.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 90, 0.075 - j * 0.005, 8), chrome));
    }
  }

  // —— cards ——
  const cardGroup = new THREE.Group();
  cssScene.add(cardGroup);
  let dimmed: (i: number) => boolean = () => false;

  let narrow = false;
  const ringCfg = () => (narrow ? { radius: 4.2, front: 0, scale: 0.004, camZ: 11.8 } : { radius: ARCHIVE.radius, front: ARCHIVE.front, scale: 0.0052, camZ: 14.2 });

  function layoutCards() {
    narrow = innerWidth / innerHeight < 0.8;
    const r = ringCfg();
    cards.forEach((obj, i) => {
      // each card faces straight out from the spine
      const a = i * ARCHIVE.turn;
      obj.position.set(Math.sin(a) * r.radius, ARCHIVE.y0 - i * ARCHIVE.step, Math.cos(a) * r.radius);
      obj.rotation.set(0, a, 0);
      obj.scale.setScalar(r.scale);
    });
    if (cards.length) grow(r.radius);
  }

  function addCards(elements: HTMLElement[]) {
    elements.forEach((el) => {
      const obj = new CSS3DObject(el);
      cardGroup.add(obj);
      cards.push(obj);
    });
    layoutCards();
  }

  const archiveBottom = () => ARCHIVE.y0 - (count() - 1) * ARCHIVE.step;

  // which card is at the front, as a continuous index, and the camera's y there
  function archiveIndex(p: number) {
    return (count() - 1) * span(p, P.archiveIn, P.archiveOut);
  }
  function archiveY(p: number) {
    return ARCHIVE.y0 - archiveIndex(p) * ARCHIVE.step;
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
      { p: P.archiveIn, pos: [0, ARCHIVE.y0 + 0.3, ringCfg().camZ], look: [0, ARCHIVE.y0 - 0.1, 0] },
      { p: P.archiveOut, pos: [0, yb + 0.3, ringCfg().camZ], look: [0, yb - 0.1, 0] },
      { p: 1, pos: [-7.5, rootY + 6, 19], look: [-7.5, rootY + 4.6, 0] }, // the tree stands right of the closing words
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
      tmpPos.y = archiveY(p) + 0.3;
      tmpLook.y = archiveY(p) - 0.1;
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
    backdropMat.uniforms.uAspect.value = w / h;
    layoutCards();
  }
  resize();

  let spin = 0;
  let spinVel = 0;
  const cardPos = new THREE.Vector3();
  const toCam = new THREE.Vector3();
  const leafPos = new THREE.Vector3();
  const leafEuler = new THREE.Euler();
  const leafQuat = new THREE.Quaternion();
  const leafScale = new THREE.Vector3();
  const leafMatrix = new THREE.Matrix4();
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

    // emblem: spins to edge-on through the dive, then hangs beside the hero copy; a drag spins it by hand
    spinVel *= Math.exp(-dt * 1.6);
    spin += spinVel * dt;
    const dive = span(p, P.diveStart, P.heroIn);
    const toHero = ease(span(p, 0.1, P.heroIn));
    emblem.position.set(0.3 * toHero, -10.5 * toHero, 1.6 * toHero);
    const idle = reduced ? 0 : Math.sin(time * 0.6) * 0.08;
    emblem.rotation.set(idle * 0.5, idle + spin + ease(dive) * (Math.PI * 0.5 - 0.12), 0);
    const heroScale = 1 + 0.25 * toHero;
    emblem.scale.setScalar(heroScale);
    const emblemFade = 1 - span(p, P.heroOut, P.archiveIn - 0.03);
    emblem.visible = emblemFade > 0.01;
    line.visible = p < P.heroIn + 0.05;

    // the lights travel with the view so the trunk is lit the same all the way down
    key.position.set(tmpLook.x + 4, tmpLook.y + 3, 6);
    rim.position.set(tmpLook.x - 5, tmpLook.y - 3, 3);
    rose.position.set(tmpLook.x + 3, tmpLook.y - 4, -3);

    // cards: turn the ring so that the card at the current index comes round to the front
    const s = archiveIndex(p);
    cardGroup.rotation.y = ringCfg().front - s * ARCHIVE.turn;
    tree.rotation.y = cardGroup.rotation.y;
    aura.rotation.y = reduced ? 0 : time * 0.025;
    if (leafMesh && !reduced) {
      for (let i = 0; i < leafParticles.length; i++) {
        const leaf = leafParticles[i];
        const flow = time * 0.42 + leaf.phase + leaf.y * 0.16;
        const orbit = Math.sin(flow) * 0.24;
        const angle = leaf.angle + time * 0.08 + orbit * 0.22;
        leafPos.set(
          Math.cos(angle) * (leaf.radius + orbit),
          leaf.y + Math.sin(flow * 0.72) * 0.18,
          Math.sin(angle) * (leaf.radius + orbit),
        );
        leafEuler.set(Math.sin(flow) * 0.24, angle + leaf.band * 2.094, Math.cos(flow * 0.8) * 0.3);
        leafQuat.setFromEuler(leafEuler);
        leafScale.setScalar(leaf.size);
        leafMesh.setMatrixAt(i, leafMatrix.compose(leafPos, leafQuat, leafScale));
      }
      leafMesh.instanceMatrix.needsUpdate = true;
    }
    const archiveVis = span(p, P.heroOut + 0.02, P.archiveIn) * (1 - span(p, P.archiveOut, P.archiveOut + 0.05));
    cards.forEach((c, i) => {
      const el = c.element as HTMLElement;
      // only the near arc of the ring is shown; cards round the back are culled
      // (backface-visibility does not survive CSS3D's matrices)
      const ry = c.rotation.y + cardGroup.rotation.y;
      c.getWorldPosition(cardPos);
      toCam.copy(camera.position).sub(cardPos).normalize();
      const facing = Math.sin(ry) * toCam.x + Math.cos(ry) * toCam.z;
      const near = 1 - clamp01((Math.abs(i - s) - 2.2) / 0.8);
      const o = archiveVis * near * clamp01((facing - 0.05) / 0.3) * (dimmed(i) ? 0.22 : 1);
      el.style.opacity = o.toFixed(3);
      el.style.visibility = o < 0.02 ? "hidden" : "visible";
      el.tabIndex = o > 0.5 ? 0 : -1;
    });

    (dustMat.uniforms.uTime as { value: number }).value = time;
    (blossomMat.uniforms.uTime as { value: number }).value = time;
    backdropMat.uniforms.uTime.value = time;
    backdropMat.uniforms.uArch.value = span(p, P.heroOut, P.archiveIn);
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
    spinEmblem: (dx: number) => (spinVel += dx * 0.012),
    ready: envReady,
    webgl,
  };
}

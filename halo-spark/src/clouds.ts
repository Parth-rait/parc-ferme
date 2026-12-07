// Procedural painted clouds: camera-facing billboards shaded with domain-warped fbm noise and
// a little lightness banding for a brushed look. No textures or images; all our own.
import * as THREE from "three";

const vertex = /* glsl */ `
  varying vec2 vUv;
  varying float vDepth;
  void main() {
    vUv = uv;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vDepth = -mv.z;
    gl_Position = projectionMatrix * mv;
  }`;

const fragment = /* glsl */ `
  uniform float uTime;
  uniform float uSeed;
  uniform float uOpacity;
  uniform float uDusk;
  uniform float uStudio;
  uniform vec3 uHaze;
  varying vec2 vUv;
  varying float vDepth;

  float hash(vec2 p) { p = fract(p * vec2(123.34, 456.21)); p += dot(p, p + 45.32); return fract(p.x * p.y); }
  float noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    float a = hash(i), b = hash(i + vec2(1.0, 0.0)), c = hash(i + vec2(0.0, 1.0)), d = hash(i + vec2(1.0, 1.0));
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
  }
  float fbm(vec2 p) {
    float v = 0.0, amp = 0.5;
    for (int i = 0; i < 5; i++) { v += amp * noise(p); p = p * 2.03 + 11.7; amp *= 0.5; }
    return v;
  }

  void main() {
    vec2 p = vUv * 2.0 - 1.0;
    vec2 q = vUv * vec2(3.2, 2.2) + uSeed * 9.17 + vec2(uTime * 0.012, 0.0);
    float warp = fbm(q * 1.6 + fbm(q * 0.8));
    // A cumulus silhouette: round top, flatter base, broken edge.
    float body = 1.0 - length(p * vec2(0.92, 1.42) + vec2(0.0, 0.22));
    body += (warp - 0.5) * 0.95 + max(p.y, 0.0) * -0.15;
    float alpha = smoothstep(0.02, 0.32, body);
    // Feather the quad's border so no billboard ever shows a straight edge.
    vec2 edge = smoothstep(vec2(0.0), vec2(0.16), vUv) * smoothstep(vec2(1.0), vec2(0.84), vUv);
    alpha *= edge.x * edge.y;
    // Sun from the upper left; shade underneath. Banded slightly for a painted feel.
    float light = clamp(0.55 + p.y * 0.55 - p.x * 0.18 + (warp - 0.5) * 0.9, 0.0, 1.0);
    light = mix(light, floor(light * 5.0) / 5.0, 0.35);
    vec3 lit = mix(vec3(0.90, 0.77, 0.68), vec3(0.95, 0.62, 0.44), uDusk);
    vec3 mid = mix(vec3(0.76, 0.57, 0.53), vec3(0.62, 0.38, 0.36), uDusk);
    vec3 shade = mix(vec3(0.47, 0.49, 0.62), vec3(0.20, 0.19, 0.29), uDusk);
    vec3 col = light > 0.5 ? mix(mid, lit, (light - 0.5) * 2.0) : mix(shade, mid, light * 2.0);
    col = mix(col, uHaze, smoothstep(18.0, 70.0, vDepth) * 0.65);
    // Below the deck the clouds bleach into the studio's pale haze.
    col = mix(col, vec3(0.93, 0.93, 0.91), uStudio * 0.85);
    // Fade billboards that are about to pass through the lens.
    float near = smoothstep(1.2, 6.0, vDepth);
    gl_FragColor = vec4(col, alpha * uOpacity * near);
    if (gl_FragColor.a < 0.004) discard;
  }`;

function rng(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export type CloudField = {
  group: THREE.Group;
  uniforms: { uTime: { value: number }; uOpacity: { value: number }; uDusk: { value: number }; uStudio: { value: number }; uHaze: { value: THREE.Color } };
  update(camera: THREE.Camera, time: number, drift: boolean): void;
  dispose(): void;
};

export function createClouds(count: number): CloudField {
  const shared = {
    uTime: { value: 0 },
    uOpacity: { value: 1 },
    uDusk: { value: 0 },
    uStudio: { value: 0 },
    uHaze: { value: new THREE.Color(0xe7c6ad) },
  };
  const group = new THREE.Group();
  const geometry = new THREE.PlaneGeometry(1, 1);
  const random = rng(20261206);
  const clouds: { mesh: THREE.Mesh; speed: number; baseX: number }[] = [];
  for (let i = 0; i < count; i++) {
    // Three bands: a sea below the car, towers behind it, and a few large ones framing the lens.
    const band = i % 5 === 0 ? "tower" : i % 7 === 0 ? "frame" : "sea";
    const width = band === "tower" ? 14 + random() * 12 : band === "frame" ? 9 + random() * 6 : 7 + random() * 9;
    const height = width * (band === "tower" ? 0.75 : 0.5);
    const x = (random() - 0.5) * (band === "frame" ? 22 : 60);
    const y = band === "tower" ? 1 + random() * 5 : band === "frame" ? -2.2 + random() * 1.2 : -4.4 + random() * 3.2;
    const z = band === "tower" ? -22 - random() * 30 : band === "frame" ? 2 + random() * 5 : -30 + random() * 32;
    const material = new THREE.ShaderMaterial({
      vertexShader: vertex,
      fragmentShader: fragment,
      uniforms: { ...shared, uSeed: { value: random() * 100 } },
      transparent: true,
      depthWrite: false,
    });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.scale.set(width, height, 1);
    mesh.position.set(x, y, z);
    mesh.frustumCulled = false;
    group.add(mesh);
    clouds.push({ mesh, speed: 0.12 + random() * 0.25, baseX: x });
  }
  return {
    group,
    uniforms: shared,
    update(camera, time, drift) {
      shared.uTime.value = time;
      for (const cloud of clouds) {
        cloud.mesh.quaternion.copy(camera.quaternion);
        if (drift) cloud.mesh.position.x = cloud.baseX + Math.sin(time * 0.02 * cloud.speed + cloud.baseX) * 2.5 + time * 0.0;
      }
    },
    dispose() {
      geometry.dispose();
      clouds.forEach((c) => (c.mesh.material as THREE.Material).dispose());
    },
  };
}

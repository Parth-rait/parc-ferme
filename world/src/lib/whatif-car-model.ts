// New in Parc Fermé (design): the What-If Lab Blender car on track. Each livery that has studio renders
// (src/data/livery-renders.ts) has a race GLB of the car painted in it (public/menu-art/liveries/models/race, 1024 px
// paint, made by scripts/export_livery_glb.py outside the app). This file turns one into a template that
// attachLc26Model can rig like the LC26 body: a root "LC26" with BODY, the four WHEEL_xx (spinning parts), SUSP_xx
// (upright and caliper) and DISC_xx nodes, its wheel centres and camera anchors in the root's extras. Looks only: the
// rig is driven by the same telemetry, and nothing here reads or changes the physics.
// The steering wheel (Blender empty F1_steer, made by scripts/add_steering_wheel.py) becomes STEER_BASE, which the rig
// turns about its +Z with the steering; its screen (INT_DISPLAY) gets the live dash and its shift lights (LED_RPM_0)
// glow with the revs, as on the LC26 body.
import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import type { GLTF } from "three/examples/jsm/loaders/GLTFLoader.js";
import { createGltfLoader } from "@/lib/render/gltf-loader";
import { moveToDriverHeadLayer } from "@/lib/render/layers";
import { RENDERED_LIVERIES, hasLiveryRender, liveryRaceModel } from "@/data/livery-renders";
import type { TireCompound } from "@/types/f1";

/** Blender corner suffix -> rig side (Blender: +X forward, +Y left) */
const CORNERS = [
  ["fl", "LF"],
  ["fr", "RF"],
  ["rl", "LR"],
  ["rr", "RR"],
] as const;

/** Painted surfaces: a clearcoat over the Blender colour, as the studio renders have */
const PAINT = /^MAT_(Livery|Paint_|Red|Blue|White|Number|Name)/;
/** The compound band on each tyre (the flash stays white) */
export const WHATIF_BAND_MATERIAL = "MAT_TyreRed";
/** The band's colour per compound, as the Pirelli markings */
export const COMPOUND_BAND: Record<TireCompound, string> = {
  // ui-allow: hex-in-style the compound band colours on the 3D tyre (data, not UI)
  soft: "#e10600",
  // ui-allow: hex-in-style the compound band colours on the 3D tyre (data, not UI)
  medium: "#ffd12e",
  // ui-allow: hex-in-style the compound band colours on the 3D tyre (data, not UI)
  hard: "#f2f2f2",
  // ui-allow: hex-in-style the compound band colours on the 3D tyre (data, not UI)
  intermediate: "#2fbf4a",
  // ui-allow: hex-in-style the compound band colours on the 3D tyre (data, not UI)
  wet: "#1f6fe0",
};

const pending = new Map<string, Promise<THREE.Group | null>>();
const ready = new Map<string, THREE.Group | null>();

/** The template for a livery if it has loaded, else null (the LC26 body stands in) */
export function whatifTemplateNow(liveryId: string | null | undefined): THREE.Group | null {
  return liveryId ? ready.get(liveryId) ?? null : null;
}

/** Load (once) the race model of a livery; null when it has none or it cannot be fetched */
export function loadWhatifTemplate(liveryId: string): Promise<THREE.Group | null> {
  let p = pending.get(liveryId);
  if (!p) {
    const url = hasLiveryRender(liveryId) ? liveryRaceModel(liveryId) : null;
    p = !url || typeof window === "undefined"
      ? Promise.resolve(null)
      : createGltfLoader()
          .loadAsync(url)
          .then((gltf) => toLc26Template(gltf))
          .catch((err) => {
            console.warn(`What-If car for ${liveryId} not loaded, using the LC26 body`, err);
            return null;
          });
    p = p.then((t) => {
      ready.set(liveryId, t);
      return t;
    });
    pending.set(liveryId, p);
  }
  return p;
}

/** Every livery's race model, so a car's model can be swapped in the moment its livery is set (before the race) */
export function preloadWhatifTemplates(): Promise<void> {
  return Promise.allSettled(RENDERED_LIVERIES.map((id) => loadWhatifTemplate(id))).then(() => undefined);
}

// ---------------------------------------------------------------------------------------------------------------

function originalName(gltf: GLTF, obj: THREE.Object3D): string {
  const a = gltf.parser.associations.get(obj) as { nodes?: number } | undefined;
  const nodes = (gltf.parser.json as { nodes?: { name?: string }[] }).nodes;
  return a?.nodes !== undefined && nodes?.[a.nodes]?.name ? nodes[a.nodes].name! : obj.name;
}

/** Reverse each triangle's winding (after a mirroring transform is baked in) */
function flipWinding(g: THREE.BufferGeometry): void {
  const index = g.getIndex();
  if (index) {
    const a = index.array;
    for (let i = 0; i + 2 < a.length; i += 3) {
      const t = a[i + 1];
      a[i + 1] = a[i + 2];
      a[i + 2] = t;
    }
    index.needsUpdate = true;
    return;
  }
  for (const attr of Object.values(g.attributes) as THREE.BufferAttribute[]) {
    const n = attr.itemSize;
    const a = attr.array;
    for (let v = 0; v + 2 < attr.count; v += 3) {
      for (let k = 0; k < n; k++) {
        const i1 = (v + 1) * n + k;
        const i2 = (v + 2) * n + k;
        const t = a[i1];
        a[i1] = a[i2];
        a[i2] = t;
      }
    }
    attr.needsUpdate = true;
  }
}

const finishes = new WeakMap<THREE.Material, THREE.Material>();

/**
 * Lacquered 2x2 twill carbon, drawn in the shader from the car-frame position (the parts have no UVs): ~9 mm tows,
 * projected along the surface's main axis, each tow lighter across its crown and with its own roughness. It fades to
 * the plain average where a tow gets smaller than a couple of pixels, so it never shimmers at a distance.
 */
function carbonWeave(p: THREE.MeshPhysicalMaterial): void {
  p.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", `#include <common>
varying vec3 vPfPos;
varying vec3 vPfNrm;`)
      .replace("#include <begin_vertex>", `#include <begin_vertex>
vPfPos = position;
vPfNrm = normal;`);
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
varying vec3 vPfPos;
varying vec3 vPfNrm;
float pfTow(vec2 q) {
  vec2 cell = floor(q);
  vec2 f = fract(q);
  // 2x2 twill: which tow is on top steps along by one each row
  bool warp = mod(cell.x + cell.y, 4.0) < 2.0;
  float crown = warp ? sin(f.x * PI) : sin(f.y * PI);
  return (warp ? 1.0 : 0.62) * (0.35 + 0.65 * crown);
}`
      )
      .replace(
        "#include <color_fragment>",
        `#include <color_fragment>
vec3 pfN = abs(normalize(vPfNrm));
vec2 pfQ = (pfN.x > pfN.y && pfN.x > pfN.z ? vPfPos.zy : pfN.y > pfN.z ? vPfPos.xz : vPfPos.xy) * 110.0;
float pfFade = 1.0 - smoothstep(0.25, 0.6, length(fwidth(pfQ)));
float pfWeave = mix(0.56, pfTow(pfQ), pfFade);
diffuseColor.rgb *= 0.55 + 0.9 * pfWeave;`
      )
      .replace(
        "#include <roughnessmap_fragment>",
        `#include <roughnessmap_fragment>
roughnessFactor = clamp(roughnessFactor + 0.22 * (0.6 - pfWeave), 0.05, 1.0);`
      );
  };
  p.customProgramCacheKey = () => "pf-carbon-weave";
}

function finish(m: THREE.Material): THREE.Material {
  const done = finishes.get(m);
  if (done) return done;
  let out = m;
  const std = m as THREE.MeshStandardMaterial;
  const toPhysical = () => {
    const p = new THREE.MeshPhysicalMaterial();
    THREE.MeshStandardMaterial.prototype.copy.call(p, std);
    p.defines = { STANDARD: "", PHYSICAL: "" };
    p.name = m.name;
    return p;
  };
  if (std.isMeshStandardMaterial && PAINT.test(m.name)) {
    const p = toPhysical();
    p.metalness = 0;
    // A full, crisp lacquer: the sky and the scenery run along the bodywork
    p.clearcoat = 1;
    p.clearcoatRoughness = 0.05;
    out = p;
  } else if (std.isMeshStandardMaterial && /^MAT_Carbon/i.test(m.name)) {
    // Bare carbon under a thinner, softer lacquer than the paint, with the weave showing through
    const p = toPhysical();
    p.color.setRGB(0.03, 0.03, 0.034);
    p.metalness = 0.15;
    p.roughness = 0.38;
    p.clearcoat = 0.6;
    p.clearcoatRoughness = 0.12;
    carbonWeave(p);
    out = p;
  }
  const map = (out as THREE.MeshStandardMaterial).map;
  if (map) map.anisotropy = 16;
  finishes.set(m, out);
  return out;
}

/** Bake the meshes into `target`'s frame, one merged mesh per material */
function mergeInto(target: THREE.Object3D, meshes: THREE.Mesh[], name: string): void {
  if (!meshes.length) return;
  target.updateWorldMatrix(true, false);
  const toTarget = target.matrixWorld.clone().invert();
  const byMat = new Map<THREE.Material, THREE.BufferGeometry[]>();
  for (const mesh of meshes) {
    const mat = mesh.material as THREE.Material;
    const g = mesh.geometry.clone();
    const keepUv = !!(mat as THREE.MeshStandardMaterial).map;
    // The steering wheel's buttons share one material and carry their colours per vertex
    const keepColor = !!(mat as THREE.MeshStandardMaterial).vertexColors;
    for (const key of Object.keys(g.attributes)) {
      if (key !== "position" && key !== "normal" && !(keepUv && key === "uv") && !(keepColor && key === "color")) {
        g.deleteAttribute(key);
        continue;
      }
      // Quantized (meshopt) attributes back to plain floats, so every part merges with every other
      const a = g.getAttribute(key) as THREE.BufferAttribute;
      if (!(a.array instanceof Float32Array) || a.normalized || (a as unknown as THREE.InterleavedBufferAttribute).isInterleavedBufferAttribute) {
        const n = a.itemSize;
        const f = new Float32Array(a.count * n);
        for (let v = 0; v < a.count; v++) for (let k = 0; k < n; k++) f[v * n + k] = a.getComponent(v, k);
        g.setAttribute(key, new THREE.BufferAttribute(f, n));
      }
    }
    g.morphAttributes = {};
    const m = new THREE.Matrix4().multiplyMatrices(toTarget, mesh.matrixWorld);
    g.applyMatrix4(m);
    if (m.determinant() < 0) flipWinding(g);
    if (!g.getAttribute("normal")) g.computeVertexNormals();
    byMat.set(mat, [...(byMat.get(mat) ?? []), g]);
  }
  let i = 0;
  for (const [mat, geoms] of byMat) {
    const indexed = geoms.every((g) => g.getIndex());
    const list = indexed ? geoms : geoms.map((g) => (g.getIndex() ? g.toNonIndexed() : g));
    const merged = mergeGeometries(list, false);
    for (const g of geoms) g.dispose();
    if (!merged) continue;
    const out = new THREE.Mesh(merged, finish(mat));
    out.name = `${name}_${i++}`;
    out.castShadow = true;
    out.receiveShadow = true;
    target.add(out);
  }
}

function toLc26Template(gltf: GLTF): THREE.Group {
  const src = gltf.scene;
  // Blender +X forward, +Y left becomes the rig's +Z forward, +X left
  src.rotation.y = -Math.PI / 2;
  src.updateMatrixWorld(true);

  const byName = new Map<string, THREE.Object3D>();
  src.traverse((o) => byName.set(originalName(gltf, o), o));
  const meshesUnder = (o: THREE.Object3D | undefined): THREE.Mesh[] => {
    const out: THREE.Mesh[] = [];
    o?.traverse((c) => {
      if ((c as THREE.Mesh).isMesh) out.push(c as THREE.Mesh);
    });
    return out;
  };

  const lc = new THREE.Group();
  lc.name = "LC26";
  const body = new THREE.Group();
  body.name = "BODY";
  lc.add(body);
  const used = new Set<THREE.Mesh>();
  const take = (ms: THREE.Mesh[]) => ms.filter((m) => !used.has(m) && (used.add(m), true));

  const wheelCentres: Record<string, [number, number, number]> = {};
  let tyreRadius = 0;
  for (const [c, side] of CORNERS) {
    const spinNode = byName.get(`F1_spin.${c}`);
    const hubNode = byName.get(`F1_hub.${c}`);
    if (!spinNode) continue;
    const centre = spinNode.getWorldPosition(new THREE.Vector3());
    const wheel = new THREE.Group();
    wheel.name = `WHEEL_${side}`;
    wheel.position.copy(centre);
    lc.add(wheel);
    const susp = new THREE.Group();
    susp.name = `SUSP_${side}`;
    susp.position.copy(centre);
    lc.add(susp);
    const spinning = take(meshesUnder(spinNode));
    const isDisc = (m: THREE.Mesh) => [m, m.parent].some((o) => !!o && /^F1_disc/.test(originalName(gltf, o)));
    const discs = spinning.filter(isDisc);
    // The disc: one mesh named DISC_xx (the rig clones its material to make it glow under braking)
    const discGroup = new THREE.Group();
    discGroup.position.copy(centre);
    lc.add(discGroup);
    mergeInto(discGroup, discs, `DISC_${side}`);
    const disc = discGroup.children[0];
    if (disc) {
      disc.name = `DISC_${side}`;
      lc.attach(disc);
    }
    discGroup.removeFromParent();
    mergeInto(wheel, spinning.filter((m) => !discs.includes(m)), `WHEEL_${side}`);
    mergeInto(susp, take(meshesUnder(hubNode)), `SUSP_${side}`);
    wheelCentres[`WHEEL_${side}`] = [centre.x, centre.y, centre.z];
    // The tyre's reach below the hub, to seat the car on the road
    for (const m of wheel.children as THREE.Mesh[]) {
      if ((m.material as THREE.Material).name !== "MAT_Rubber") continue;
      m.geometry.computeBoundingBox();
      tyreRadius = Math.max(tyreRadius, -(m.geometry.boundingBox?.min.y ?? 0));
    }
  }

  // The steering wheel: STEER_BASE at the column's hub, its +Z along the column (away from the driver), so the rig's
  // rotation.z turns it about the column; the shift lights in LED_RPM_0 under it
  const steerNode = byName.get("F1_steer");
  if (steerNode) {
    const steerBase = new THREE.Group();
    steerBase.name = "STEER_BASE";
    steerNode.updateWorldMatrix(true, false);
    const scale = new THREE.Vector3();
    steerNode.matrixWorld.decompose(steerBase.position, steerBase.quaternion, scale);
    // The glTF exporter turned the node's own axes to Y-up (Blender's local v, up the wheel's face, is the node's -Z;
    // the column, w, its +Y): a quarter turn about X gives back X across, Y up the face and Z along the column
    steerBase.quaternion.multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), -Math.PI / 2));
    body.add(steerBase);
    steerBase.updateMatrixWorld(true);
    const ledNode = byName.get("F1_steer.leds");
    if (ledNode) {
      const leds = new THREE.Group();
      leds.name = "LED_RPM_0";
      steerBase.add(leds);
      leds.updateMatrixWorld(true);
      mergeInto(leds, take(meshesUnder(ledNode)), "LED_RPM_0");
    }
    mergeInto(steerBase, take(meshesUnder(steerNode)), "STEER_BASE");
  }

  // The driver's helmet on the layer the cockpit camera leaves out
  const helmetNode = byName.get("F1_helmet");
  const helmet = new THREE.Group();
  helmet.name = "PF_HELMET";
  body.add(helmet);
  mergeInto(helmet, take(meshesUnder(helmetNode)), "PF_HELMET");
  moveToDriverHeadLayer(helmet);

  mergeInto(body, take(meshesUnder(src)), "BODY");

  // attachLc26Model seats the car with its own tyre radius (0.349 m without a WHEEL_LF_TYRE): the front centre it is
  // given is lowered by the difference, so these tyres touch the road
  const lf = wheelCentres.WHEEL_LF ?? [0.78, 0.355, 1.7];
  const seatedLf: [number, number, number] = [lf[0], lf[1] - (tyreRadius - 0.349), lf[2]];
  const box = new THREE.Box3().setFromObject(helmet);
  const eye = box.isEmpty() ? new THREE.Vector3(0, 0.75, lf[2] - 1.62) : box.getCenter(new THREE.Vector3());
  const fz = lf[2];
  lc.userData = {
    pfWhatif: true,
    // The helmet's centre, for the driver figure that holds the wheel (the Display setting "Driver body")
    pfDriverHelmet: [eye.x, eye.y, eye.z],
    wheelCentres: { ...wheelCentres, WHEEL_LF: seatedLf },
    // The LC26 anchors, moved to this car's eye point and front axle
    cameras: {
      // Above the helmet's centre (the driver sits low in this tub): the road shows over the cockpit rim, and pitched
      // down enough that the steering wheel's lights and screen show above the HUD
      cockpit: { pos: [0, eye.y + 0.11, eye.z + 0.08], pitchDeg: -11, fov: 55 },
      tcam: { pos: [0.09, eye.y + 0.33, eye.z - 0.3], pitchDeg: -12.3, fov: 55 },
      dash: { pos: [0, eye.y + 0.17, eye.z + 0.3], pitchDeg: -0.02, fov: 55 },
      bumper: { pos: [0, 0.711, fz + 0.88], pitchDeg: -0.165, fov: 55 },
      nearChase: { pos: [0, 1.8, fz - 6.6], pitchDeg: -5, fov: 55 },
      farChase: { pos: [0, 2.5, fz - 7.93], pitchDeg: -5, fov: 55 },
    },
  };
  // Free what the merge copied from
  src.traverse((o) => {
    const m = o as THREE.Mesh;
    if (m.isMesh) m.geometry.dispose();
  });
  lc.updateMatrixWorld(true);
  return lc;
}

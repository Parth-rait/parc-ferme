/**
 * Browser half of `npm run team-heroes` (a Parc Fermé addition, copied from render.ts): the same 2026 prototype, lit and framed
 * the same way, but painted a plain team colour (no logos, no livery design) and drawn at 1600 x 900 for the home hero.
 *
 *   /__thumbs/?primary=%23rrggbb
 *
 * Original header of render.ts follows.
 * Browser half of `npm run car-thumbs` (scripts/render-car-thumbs.ts bundles and serves it). Builds one car exactly as
 * the drive session does (drive-session.ts `createCarRig`: a ported car's GLB, the GT3 rig, or the 2026 prototype),
 * lights it in a neutral studio, frames a front three-quarter view and leaves the picture in `window.__thumb`.
 *
 *   /__thumbs/?car=<CarId>
 */
import { teamDecals } from "../../src/data/team-looks";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { carById, type CarId } from "@/lib/cars/car-registry";
import { vehicleModelSpec } from "@/lib/cars/vehicle-models";
import { createF1Car2026, type SimCarRig } from "@/lib/car-builder-2026";
import { createGt3CarRig, gt3RigCameraAnchors } from "@/lib/gt3-car-model";
import { createPortedCarRig } from "@/lib/ported-car-model";
import { staticFloorOf } from "@/lib/render/body-floor";
import type { LiveryConfig } from "@/types/f1";

declare global {
  interface Window {
    __thumb?: string;
    __thumbError?: string;
  }
}

const WIDTH = 1600;
const HEIGHT = 900;
/** How long a model may take to load before the car is given up on */
const LOAD_TIMEOUT_MS = 90_000;

/** A plain body colour: the team's colour on the body, a darker shade of it elsewhere, no number, no marks */
function plainLivery(hex: string, secondary?: string | null, accent?: string | null): LiveryConfig {
  const c = new THREE.Color(hex);
  const dark = c.clone().multiplyScalar(0.28);
  // Parc Fermé: a team look's own secondary and accent when given (src/data/team-looks.ts)
  const team = new URLSearchParams(location.search).get("team");
  return {
    id: "team",
    name: "Team",
    team: "Team",
    primary: hex,
    secondary: secondary ?? `#${dark.getHexString()}`,
    accent: accent ?? hex,
    number: "",
    // Parc Fermé: the team livery's pictures (stripes, numbers, name), as the car wears them in the World
    ...(team ? { decals: teamDecals(team) } : {}),
  } as unknown as LiveryConfig;
}

function buildRig(id: CarId, hex: string, secondary?: string | null, accent?: string | null): SimCarRig {
  const def = carById(id);
  const model = vehicleModelSpec(def.physics);
  const livery = plainLivery(hex, secondary, accent);
  const rig = def.modelUrl
    ? createPortedCarRig({
        url: def.modelUrl,
        chassis: model.rigConfig.chassis,
        steerLockDeg: 15,
        floor: staticFloorOf(model.rigConfig),
        cameraAnchors: model.gt3Cockpit ? gt3RigCameraAnchors : undefined,
        pirelliSidewall: def.classId === "f1" && def.year >= 2018,
      })
    : model.gt3Cockpit
      ? createGt3CarRig()
      : createF1Car2026(livery, "soft");
  rig.setLivery(livery);
  rig.setTireCompound("soft");
  return rig;
}

/** The car's model has replaced its placeholder: the 2026 body, or a loaded GLB (which brings its camera anchors) */
const loaded = (rig: SimCarRig) => Boolean(rig.getLc26Body() || rig.getCameraAnchors());

async function main(): Promise<void> {
  const params = new URLSearchParams(location.search);
  const id = (params.get("car") ?? "lc26") as CarId;
  const hex = params.get("primary");
  if (!hex || !/^#[0-9a-f]{6}$/i.test(hex)) throw new Error("no ?primary=%23rrggbb");

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(2);
  renderer.setSize(WIDTH, HEIGHT);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.setClearColor(0x000000, 0);
  document.body.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  const key = new THREE.DirectionalLight(0xffffff, 2.2);
  key.position.set(-4, 7, 5);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0xcfe8ff, 1.1);
  rim.position.set(5, 3, -6);
  scene.add(rim);

  const rig = buildRig(id, hex, params.get("secondary"), params.get("accent"));
  scene.add(rig.root);

  const started = performance.now();
  while (!loaded(rig)) {
    if (performance.now() - started > LOAD_TIMEOUT_MS) throw new Error(`${id}: model did not load`);
    await new Promise((r) => setTimeout(r, 200));
  }
  // Parc Fermé: a team livery's pictures load after the model; fetch them first, then render longer so they are in
  const team = params.get("team");
  if (team) {
    // A livery that does not load stops the render, rather than writing a car without its livery
    await new Promise<void>((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve();
      img.onerror = () => reject(new Error(`${team}: livery pictures ${teamDecals(team).atlas} did not load`));
      img.src = teamDecals(team).atlas;
    });
  }
  // Textures decode after the model lands: give them a moment, rendering so uploads happen
  for (let i = 0; i < (team ? 180 : 90); i++) {
    renderer.render(scene, new THREE.PerspectiveCamera());
    await new Promise((r) => requestAnimationFrame(r));
  }

  // Frame the car from its front three-quarter: the nose points toward +Z on every rig (the sharp trim crops the margin)
  rig.root.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(rig.root);
  const size = box.getSize(new THREE.Vector3());
  const centre = box.getCenter(new THREE.Vector3());
  const radius = Math.max(size.x, size.z) * 0.5;
  const camera = new THREE.PerspectiveCamera(28, WIDTH / HEIGHT, 0.05, 200);
  const view = new THREE.Vector3(-0.66, 0.32, 0.68).normalize();
  const fit = radius / Math.tan(THREE.MathUtils.degToRad(camera.fov * 0.5)) * 0.8;
  camera.position.copy(centre).addScaledVector(view, fit);
  camera.lookAt(centre.x, centre.y - size.y * 0.08, centre.z);
  renderer.render(scene, camera);
  window.__thumb = renderer.domElement.toDataURL("image/png");
}

main().catch((err: unknown) => {
  window.__thumbError = err instanceof Error ? err.message : String(err);
});

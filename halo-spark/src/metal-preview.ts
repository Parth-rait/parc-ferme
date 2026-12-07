// A look-development page, not part of the landing: the World's 2026 prototype (CC BY 4.0, Qvist Designs)
// re-finished in bare metal and lit in a softbox studio, so the finish can be judged before the page is rebuilt.
// ?finish=polished|brushed|gunmetal  ?studio=dark|light  ?view=front|side|rear|top
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

const q = new URLSearchParams(location.search);
const finish = q.get("finish") ?? "polished";
const studio = q.get("studio") ?? "dark";
const view = q.get("view") ?? "front";
if (studio === "light") document.body.classList.add("light");

const bar = document.getElementById("bar")!;
if (q.get("save")) bar.hidden = true;
const link = (key: string, value: string, current: string) => {
  const a = document.createElement("a");
  const next = new URLSearchParams(q); next.set(key, value);
  a.href = `?${next}`; a.textContent = value;
  if (value === current) a.setAttribute("aria-current", "true");
  bar.append(a);
};
["polished", "brushed", "gunmetal"].forEach((v) => link("finish", v, finish));
["dark", "light"].forEach((v) => link("studio", v, studio));
["front", "side", "rear", "top"].forEach((v) => link("view", v, view));

const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(q.get("save") ? 2 : Math.min(devicePixelRatio, 2));
renderer.setSize(innerWidth, innerHeight);
renderer.toneMapping = THREE.AgXToneMapping;
renderer.toneMappingExposure = studio === "light" ? 0.72 : 1.15;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
document.body.prepend(renderer.domElement);

const ground = studio === "light" ? 0xd4d6d5 : 0x0b0b0b;
const scene = new THREE.Scene();
scene.background = new THREE.Color(ground);
scene.fog = new THREE.Fog(ground, 9, 21);

// The reflections are the finish: a dark room with long softboxes, so metal shows clean light lines.
function softboxStudio() {
  const room = new THREE.Scene();
  room.add(new THREE.Mesh(new THREE.BoxGeometry(40, 20, 40), new THREE.MeshBasicMaterial({ color: studio === "light" ? 0x8a8a88 : 0x141414, side: THREE.BackSide })));
  const box = (w: number, h: number, intensity: number, pos: [number, number, number], look: [number, number, number]) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(1, 1, 1).multiplyScalar(intensity), side: THREE.DoubleSide }));
    m.position.set(...pos); m.lookAt(...look); room.add(m);
  };
  box(22, 7, 4.5, [0, 9.5, 0], [0, 0, 0]);            // big overhead softbox: the spine highlight
  box(3, 9, 4, [-13, 3.5, -3], [0, 1, 0]);             // left strip
  box(3, 9, 4, [13, 3.5, 3], [0, 1, 0]);               // right strip
  box(12, 5, 3.2, [9, 4, 12], [0, 1, 0]);              // front-right key panel for the three-quarter face
  box(14, 3, 2.4, [0, 2.5, -15], [0, 1, 0]);           // rim from behind
  box(18, 1.4, 1.4, [0, 0.4, 15], [0, 1, 0]);          // low front kicker for the floor line
  const pm = new THREE.PMREMGenerator(renderer);
  const env = pm.fromScene(room, 0.03).texture;
  pm.dispose();
  return env;
}
scene.environment = softboxStudio();

const key = new THREE.DirectionalLight(0xffffff, studio === "light" ? 1.6 : 1.1);
key.position.set(2, 9, 3);
key.castShadow = true;
key.shadow.mapSize.set(2048, 2048);
Object.assign(key.shadow.camera, { left: -5, right: 5, top: 5, bottom: -5, near: 1, far: 20 });
key.shadow.radius = 6;
scene.add(key);

const floor = new THREE.Mesh(
  new THREE.CircleGeometry(60, 64),
  new THREE.MeshStandardMaterial({ color: studio === "light" ? 0xd2d2cf : 0x101010, roughness: studio === "light" ? 0.9 : 0.42, metalness: 0 }),
);
floor.rotation.x = -Math.PI / 2;
floor.receiveShadow = true;
scene.add(floor);

const FINISH = {
  polished: { color: 0xd9dbde, roughness: 0.1, anisotropy: 0 },
  brushed: { color: 0xb4b8bd, roughness: 0.34, anisotropy: 0 },
  gunmetal: { color: 0x34363a, roughness: 0.2, anisotropy: 0 },
}[finish] ?? { color: 0xd9dbde, roughness: 0.1, anisotropy: 0 };

const body = new THREE.MeshPhysicalMaterial({ color: FINISH.color, metalness: 1, roughness: FINISH.roughness });
const titanium = new THREE.MeshPhysicalMaterial({ color: 0x8e9196, metalness: 1, roughness: 0.26 });
const graphite = new THREE.MeshPhysicalMaterial({ color: 0x1b1c1e, metalness: 0.35, roughness: 0.38, clearcoat: 0.6, clearcoatRoughness: 0.2 });
const rubber = new THREE.MeshStandardMaterial({ color: 0x151515, roughness: 0.82, metalness: 0 });
const chrome = new THREE.MeshPhysicalMaterial({ color: 0xf0f0f0, metalness: 1, roughness: 0.04 });

function refinish(name: string, original: THREE.Material): THREE.Material {
  if (/PAINT_PRIMARY|PAINT_SECONDARY/.test(name)) return body;
  if (/PAINT_ACCENT|exhaust/i.test(name)) return titanium;
  if (/carbon|cockpit|sw_2026/i.test(name)) return graphite;
  if (/TYRE/.test(name)) return rubber;
  if (/RIM|mirror/i.test(name)) return chrome;
  return original;
}

const camera = new THREE.PerspectiveCamera(26, innerWidth / innerHeight, 0.1, 200);
new GLTFLoader().load("/assets/f12026.glb", (gltf) => {
  const car = gltf.scene;
  car.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    mesh.castShadow = mesh.receiveShadow = true;
    const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
    const next = mats.map((m) => refinish(m.name, m));
    mesh.material = Array.isArray(mesh.material) ? next : next[0];
  });
  const box = new THREE.Box3().setFromObject(car);
  const size = box.getSize(new THREE.Vector3());
  const scale = 5.4 / Math.max(size.x, size.z);
  car.scale.setScalar(scale);
  box.setFromObject(car);
  const centre = box.getCenter(new THREE.Vector3());
  car.position.sub(new THREE.Vector3(centre.x, box.min.y, centre.z));
  scene.add(car);

  const views: Record<string, [number, number, number]> = {
    front: [5.0, 1.25, 6.4],
    side: [10.2, 0.8, 0.01],
    rear: [-5.6, 1.8, -5.9],
    top: [0.01, 11, 2.6],
  };
  camera.position.set(...(views[view] ?? views.front));
  camera.lookAt(0, 0.45, 0);
  renderer.render(scene, camera);
  document.body.dataset.ready = "1";
  // Look-dev only: ?save=<name> posts the frame to the dev server (look-dev/renders/<name>.png).
  const save = q.get("save");
  if (save) renderer.domElement.toBlob((blob) => blob && fetch(`/__look-dev/save?name=${save}`, { method: "POST", body: blob }).then(() => (document.body.dataset.saved = save)), "image/png");
});

addEventListener("resize", () => {
  camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight); renderer.render(scene, camera);
});

import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";

export type LabScene = {
  setSpeedProfile(values: number[]): void;
  dispose(): void;
  webgl: boolean;
};

const noScene: LabScene = { webgl: false, setSpeedProfile() {}, dispose() {} };

function labelTexture(text: string) {
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 128;
  const context = canvas.getContext("2d");
  if (!context) return null;
  context.clearRect(0, 0, canvas.width, canvas.height);
  context.fillStyle = "rgba(20, 17, 14, .72)";
  context.fillRect(2, 22, 508, 82);
  context.strokeStyle = "rgba(222, 171, 123, .7)";
  context.lineWidth = 2;
  context.strokeRect(2, 22, 508, 82);
  context.fillStyle = "#f2e9d8";
  context.font = "500 31px monospace";
  context.textBaseline = "middle";
  context.fillText(text, 22, 64);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function release(object: THREE.Object3D) {
  object.traverse((child) => {
    if (!(child instanceof THREE.Mesh || child instanceof THREE.Line || child instanceof THREE.Points || child instanceof THREE.Sprite)) return;
    child.geometry?.dispose();
    const materials = Array.isArray(child.material) ? child.material : [child.material];
    materials.forEach((material) => {
      if ("map" in material && material.map) material.map.dispose();
      material.dispose();
    });
  });
}

export function createLabScene(canvas: HTMLCanvasElement, fallback: HTMLElement, reducedMotion: boolean): LabScene {
  let renderer: THREE.WebGLRenderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "low-power" });
  } catch {
    canvas.hidden = true;
    fallback.hidden = false;
    return noScene;
  }

  const dpr = Math.min(window.devicePixelRatio || 1, 1.4);
  renderer.setPixelRatio(dpr);
  renderer.setClearColor(0x0b0a08, 0);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x17130e, 0.025);
  const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 90);
  camera.position.set(0, 0.2, 12.8);
  camera.lookAt(0, 0, 0);

  const pmrem = new THREE.PMREMGenerator(renderer);
  const environment = pmrem.fromScene(new RoomEnvironment(), 0.04);
  scene.environment = environment.texture;
  pmrem.dispose();

  scene.add(new THREE.AmbientLight(0x88745e, 1.0));
  const key = new THREE.PointLight(0xf4c08b, 42, 24);
  key.position.set(-5, 4, 6);
  const rim = new THREE.PointLight(0xc9d6e0, 30, 22);
  rim.position.set(5, -1, -5);
  const spark = new THREE.PointLight(0xed8046, 24, 16);
  spark.position.set(0, 4, 1);
  scene.add(key, rim, spark);

  const world = new THREE.Group();
  scene.add(world);
  const track = new THREE.CatmullRomCurve3([
    new THREE.Vector3(-5.3, -0.6, -0.5), new THREE.Vector3(-4.2, 1.0, 1.1),
    new THREE.Vector3(-2.1, 2.2, -0.7), new THREE.Vector3(0.0, 1.05, 0.65),
    new THREE.Vector3(2.1, 2.0, -0.9), new THREE.Vector3(4.5, 0.75, 0.8),
    new THREE.Vector3(5.0, -0.75, -0.6), new THREE.Vector3(3.0, -2.05, 0.7),
    new THREE.Vector3(0.5, -1.15, -1.0), new THREE.Vector3(-2.1, -2.05, 0.65),
    new THREE.Vector3(-4.7, -1.4, -0.75),
  ], true, "catmullrom", 0.28);

  const railMaterial = new THREE.MeshPhysicalMaterial({
    color: 0x75644f, metalness: 0.84, roughness: 0.27, clearcoat: 0.8, clearcoatRoughness: 0.16,
    emissive: 0x4a2414, emissiveIntensity: 0.48,
  });
  const rail = new THREE.Mesh(new THREE.TubeGeometry(track, 260, 0.045, 10, true), railMaterial);
  world.add(rail);

  const luminousLine = new THREE.Line(
    new THREE.BufferGeometry().setFromPoints(track.getPoints(260)),
    new THREE.LineBasicMaterial({ color: 0xe8ad78, transparent: true, opacity: 0.62 }),
  );
  luminousLine.position.z += 0.08;
  world.add(luminousLine);

  const floor = new THREE.GridHelper(34, 34, 0x745b41, 0x453b30);
  floor.position.y = -3.0;
  (floor.material as THREE.Material).transparent = true;
  (floor.material as THREE.Material).opacity = 0.29;
  world.add(floor);

  const nodeTimes = [0.07, 0.39, 0.73];
  const nodeLabels = ["WORLD / CAPABILITY", "LAB / ENVELOPE", "QSS / SOLVER"];
  const nodes: THREE.Group[] = [];
  const nodePositions = nodeTimes.map((t) => track.getPointAt(t));
  nodePositions.forEach((position, index) => {
    const node = new THREE.Group();
    node.position.copy(position);
    const core = new THREE.Mesh(
      new THREE.SphereGeometry(0.17, 32, 20),
      new THREE.MeshPhysicalMaterial({
        color: 0xf5dfc1, metalness: 0.35, roughness: 0.2, clearcoat: 1,
        emissive: index === 1 ? 0x8b4b24 : 0x593a25, emissiveIntensity: 0.55,
      }),
    );
    node.add(core);
    const ring = new THREE.Mesh(
      new THREE.TorusGeometry(0.31, 0.013, 10, 64),
      new THREE.MeshBasicMaterial({ color: index === 1 ? 0xffc58c : 0xd4b18c, transparent: true, opacity: 0.74 }),
    );
    ring.rotation.x = Math.PI * 0.5;
    node.add(ring);
    const labelMap = labelTexture(nodeLabels[index]);
    if (labelMap) {
      const label = new THREE.Sprite(new THREE.SpriteMaterial({ map: labelMap, transparent: true, depthWrite: false }));
      label.scale.set(1.75, 0.44, 1);
      label.position.set(0.55, 0.52, 0.03);
      node.add(label);
    }
    world.add(node);
    nodes.push(node);
  });

  const links = new THREE.Group();
  for (let index = 0; index < nodePositions.length; index++) {
    const start = nodePositions[index];
    const end = nodePositions[(index + 1) % nodePositions.length];
    const mid = start.clone().lerp(end, 0.5);
    mid.y += index === 0 ? 0.7 : -0.65;
    mid.z += 1.4;
    const curve = new THREE.QuadraticBezierCurve3(start, mid, end);
    const line = new THREE.Mesh(
      new THREE.TubeGeometry(curve, 52, 0.012, 6, false),
      new THREE.MeshBasicMaterial({ color: 0xdf9b63, transparent: true, opacity: 0.62 }),
    );
    links.add(line);
  }
  world.add(links);

  const particleCount = 46;
  const particlePositions = new Float32Array(particleCount * 3);
  const particleGeometry = new THREE.BufferGeometry();
  particleGeometry.setAttribute("position", new THREE.BufferAttribute(particlePositions, 3));
  const particles = new THREE.Points(particleGeometry, new THREE.PointsMaterial({
    color: 0xffbd80, size: 0.055, transparent: true, opacity: 0.82, sizeAttenuation: true,
  }));
  world.add(particles);

  const dustCount = 280;
  const dustPositions = new Float32Array(dustCount * 3);
  for (let i = 0; i < dustCount; i++) {
    dustPositions[i * 3] = (Math.random() - 0.5) * 26;
    dustPositions[i * 3 + 1] = (Math.random() - 0.5) * 15;
    dustPositions[i * 3 + 2] = (Math.random() - 0.5) * 13 - 3;
  }
  const dustGeometry = new THREE.BufferGeometry();
  dustGeometry.setAttribute("position", new THREE.BufferAttribute(dustPositions, 3));
  const dust = new THREE.Points(dustGeometry, new THREE.PointsMaterial({ color: 0xd6b38e, size: 0.018, transparent: true, opacity: 0.42 }));
  world.add(dust);

  const profile = new THREE.Group();
  profile.visible = false;
  world.add(profile);
  const profileAxis = new THREE.Line(
    new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(-3.7, -2.7, 1.3), new THREE.Vector3(3.7, -2.7, 1.3)]),
    new THREE.LineBasicMaterial({ color: 0xcbb79b, transparent: true, opacity: 0.42 }),
  );
  profile.add(profileAxis);

  const reduce = reducedMotion;
  let width = 0;
  let height = 0;
  let targetPointerX = 0;
  let targetPointerY = 0;
  let pointerX = 0;
  let pointerY = 0;
  let scrollProgress = 0;
  let raf = 0;
  let previousTime = 0;
  let visible = !document.hidden;

  const resize = () => {
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 1 || rect.height < 1) return;
    width = rect.width;
    height = rect.height;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.position.z = width < 680 ? 15.5 : 12.8;
    camera.updateProjectionMatrix();
    render(0);
  };
  const sizeObserver = new ResizeObserver(resize);
  sizeObserver.observe(canvas);

  const onPointer = (event: PointerEvent) => {
    if (reduce) return;
    targetPointerX = (event.clientX / Math.max(window.innerWidth, 1) - 0.5) * 2;
    targetPointerY = (event.clientY / Math.max(window.innerHeight, 1) - 0.5) * 2;
  };
  const onScroll = () => {
    const max = Math.max(document.documentElement.scrollHeight - window.innerHeight, 1);
    scrollProgress = THREE.MathUtils.clamp(window.scrollY / max, 0, 1);
  };
  const onVisibility = () => {
    visible = !document.hidden;
    if (visible && !reduce && !raf) raf = requestAnimationFrame(frame);
  };
  window.addEventListener("pointermove", onPointer, { passive: true });
  window.addEventListener("scroll", onScroll, { passive: true });
  document.addEventListener("visibilitychange", onVisibility);
  onScroll();

  function render(time: number) {
    if (!width || !height) return;
    if (!reduce) {
      pointerX += (targetPointerX - pointerX) * 0.035;
      pointerY += (targetPointerY - pointerY) * 0.035;
      world.rotation.y = pointerX * 0.14 + time * 0.000035;
      world.rotation.x = -0.08 + pointerY * 0.07 + scrollProgress * 0.09;
      world.position.y = -scrollProgress * 0.24;
      camera.position.x = pointerX * 0.34 + Math.sin(scrollProgress * Math.PI) * 0.12;
      camera.position.y = 0.15 - scrollProgress * 0.42 - pointerY * 0.19;
      camera.lookAt(0, -scrollProgress * 0.18, 0);
      nodes.forEach((node, index) => {
        node.scale.setScalar(1 + Math.sin(time * 0.0014 + index * 2.1) * 0.035);
      });
      const positions = particleGeometry.getAttribute("position") as THREE.BufferAttribute;
      for (let i = 0; i < particleCount; i++) {
        const point = track.getPointAt((time * 0.000035 + i / particleCount) % 1);
        positions.setXYZ(i, point.x, point.y, point.z + 0.15);
      }
      positions.needsUpdate = true;
      dust.rotation.y = time * 0.000012;
    }
    renderer.render(scene, camera);
  }
  function frame(time: number) {
    raf = 0;
    if (!visible) return;
    const delta = previousTime ? Math.min((time - previousTime) / 1000, 0.05) : 0;
    previousTime = time;
    render(time + delta * 0.001);
    if (!reduce) raf = requestAnimationFrame(frame);
  }

  resize();
  if (!reduce) raf = requestAnimationFrame(frame);
  else render(0);

  return {
    webgl: true,
    setSpeedProfile(values) {
      release(profile);
      profile.clear();
      profile.add(profileAxis);
      if (values.length < 2 || !values.every((value) => Number.isFinite(value))) {
        profile.visible = false;
        return;
      }
      const min = Math.min(...values);
      const range = Math.max(Math.max(...values) - min, 1e-8);
      const stride = Math.max(1, Math.ceil(values.length / 360));
      const points: THREE.Vector3[] = [];
      for (let index = 0; index < values.length; index += stride) {
        points.push(new THREE.Vector3(
          -3.7 + 7.4 * index / (values.length - 1),
          -2.7 + 1.15 * (values[index] - min) / range,
          1.3,
        ));
      }
      if (points.at(-1)?.x !== 3.7) {
        const value = values[values.length - 1];
        points.push(new THREE.Vector3(3.7, -2.7 + 1.15 * (value - min) / range, 1.3));
      }
      const line = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(points),
        new THREE.LineBasicMaterial({ color: 0xffc28b, transparent: true, opacity: 0.96 }),
      );
      profile.add(line);
      profile.visible = true;
      render(performance.now());
    },
    dispose() {
      cancelAnimationFrame(raf);
      sizeObserver.disconnect();
      window.removeEventListener("pointermove", onPointer);
      window.removeEventListener("scroll", onScroll);
      document.removeEventListener("visibilitychange", onVisibility);
      release(scene);
      environment.texture.dispose();
      renderer.dispose();
    },
  };
}

// New in Parc Fermé (design): the Garage's live showroom. The Blender studio car (f1_whatif.blend) in the livery picked,
// one GLB per livery (src/data/livery-renders.ts), in an F1 team garage (./garage-set.ts) with an orbit camera and preset views; if a livery
// has no model or it fails to load, the race car itself (the same GLB and rig code the World drives,
// lib/lc26-car-model.ts). Look only: it never touches the simulation or the car raced. Renders on demand (only while
// the camera moves or the car turns) to spare a laptop's GPU.
"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { attachLc26Model, loadLc26Template, type Lc26ModelInstance } from "@/lib/lc26-car-model";
import { liveryModel } from "@/data/livery-renders";
import type { LiveryConfig } from "@/types/f1";
import { cx } from "@/components/ui/styles";
import { buildGarageSet } from "./garage-set";

export type GarageView = "three-quarter" | "front" | "side" | "rear" | "top";

/** Camera positions (m) around the car's centre; +Z is the nose */
const VIEWS: Record<GarageView, [number, number, number]> = {
  "three-quarter": [4.7, 1.7, 5.4],
  front: [0, 1.1, 7.2],
  side: [7.4, 1.0, 0.2],
  rear: [0.2, 1.4, -7.2],
  top: [0.01, 8.5, 0.6],
};
const TARGET = new THREE.Vector3(0, 0.45, 0.4);

/** A point on the car to label (body coordinates of the LC26 model: +X left, +Y up, +Z forward) */
export interface GarageHotspot {
  id: string;
  pos: readonly [number, number, number];
  /** The same point on the Blender studio car, in the same axes */
  whatifPos?: readonly [number, number, number];
}
/** Where each hotspot falls on the view (px from the viewer's top left), and whether it is in front of the camera */
export type HotspotScreen = Record<string, { x: number; y: number; shown: boolean }>;

export const GarageViewer: React.FC<{
  livery: LiveryConfig;
  hotspots?: readonly GarageHotspot[];
  onProject?: (points: HotspotScreen) => void;
  view: GarageView;
  /** Team colour for the floor light */
  glow: string;
  className?: string;
  onFallback?: () => void;
}> = ({ livery, view, glow, className, onFallback, hotspots, onProject }) => {
  const host = useRef<HTMLDivElement>(null);
  const spots = useRef(hotspots);
  spots.current = hotspots;
  const project = useRef(onProject);
  project.current = onProject;
  const api = useRef<{ setLivery: (l: LiveryConfig) => void; setView: (v: GarageView) => void; setGlow: (c: string) => void } | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      setState("failed");
      onFallback?.();
      return;
    }
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    // Full Retina sharpness, capped at 2x: one car on one canvas is cheap enough on an 8 GB laptop
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.05;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    el.appendChild(renderer.domElement);
    renderer.domElement.style.display = "block";
    renderer.domElement.setAttribute("aria-hidden", "true");

    const scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(renderer);
    // A studio for reflections: the room, plus long light strips overhead and a red light wall behind (the F1 25
    // showroom), so paint and carbon carry crisp highlights along every panel edge
    const studio = new RoomEnvironment();
    const strip = (w: number, d: number, x: number, z: number, color: number, intensity: number) => {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(intensity), side: THREE.DoubleSide }));
      m.rotation.x = Math.PI / 2;
      m.position.set(x, 9.5, z);
      studio.add(m);
      return m;
    };
    strip(1.2, 16, -3, 0, 0xffffff, 14);
    strip(1.2, 16, 0, 0, 0xffffff, 16);
    strip(1.2, 16, 3, 0, 0xffffff, 14);
    // The garage's back wall and its open front, as the room the paint reflects
    const wall = new THREE.Mesh(new THREE.PlaneGeometry(22, 5), new THREE.MeshBasicMaterial({ color: new THREE.Color(0x9aa0aa).multiplyScalar(0.5) }));
    wall.position.set(0, 3, -10);
    studio.add(wall);
    const env = pmrem.fromScene(studio, 0.02).texture;
    studio.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (mesh.isMesh) {
        mesh.geometry.dispose();
        (mesh.material as THREE.Material).dispose();
      }
    });
    scene.environment = env;
    scene.environmentIntensity = 0.75;

    const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 100);
    camera.position.set(...VIEWS[view]);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.copy(TARGET);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.enablePan = false;
    controls.minDistance = 4.2;
    // Inside the garage: never through its walls
    controls.maxDistance = 8.2;
    controls.maxPolarAngle = Math.PI * 0.49;
    controls.autoRotate = !reduced;
    controls.autoRotateSpeed = 0.6;
    controls.update();

    // Studio: a soft key from above front, a cool fill, a rim from behind, a dark glossy floor with a team-colour pool
    const key = new THREE.SpotLight(0xffffff, 95, 30, Math.PI / 6, 0.7, 1.6);
    key.position.set(3, 8, 5);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.bias = -0.0004;
    scene.add(key, key.target);
    const fill = new THREE.DirectionalLight(0xbfd4ff, 0.6);
    fill.position.set(-6, 3, 2);
    const rim = new THREE.DirectionalLight(0xffffff, 1.4);
    rim.position.set(-2, 4, -7);
    scene.add(fill, rim, new THREE.HemisphereLight(0x8a8f99, 0x0a0a0b, 0.35));
    const pool = new THREE.PointLight(new THREE.Color(glow), 2.5, 6, 2);
    pool.position.set(0, 0.25, 0);
    scene.add(pool);
    // The room: an F1 team garage in the team's colour, the pit lane through its open front
    const set = buildGarageSet(glow, livery.team);
    scene.add(set.group);
    scene.background = new THREE.Color(0x07080b);
    scene.fog = new THREE.Fog(0x07080b, 14, 34);
    let glowNow = glow;
    // A soft contact shadow under the car, so it sits on the floor (cheap: one textured plane)
    const shadeCanvas = document.createElement("canvas");
    shadeCanvas.width = shadeCanvas.height = 128;
    const sctx = shadeCanvas.getContext("2d");
    if (sctx) {
      const g = sctx.createRadialGradient(64, 64, 4, 64, 64, 64);
      g.addColorStop(0, "rgba(0,0,0,0.85)");
      g.addColorStop(1, "rgba(0,0,0,0)");
      sctx.fillStyle = g;
      sctx.fillRect(0, 0, 128, 128);
    }
    const shadeTex = new THREE.CanvasTexture(shadeCanvas);
    const contact = new THREE.Mesh(new THREE.PlaneGeometry(2.6, 6.2), new THREE.MeshBasicMaterial({ map: shadeTex, transparent: true, depthWrite: false }));
    contact.rotation.x = -Math.PI / 2;
    contact.position.set(0, 0.004, 0.3);
    scene.add(contact);

    const root = new THREE.Group();
    const chassis = new THREE.Group();
    root.add(chassis);
    scene.add(root);
    let model: Lc26ModelInstance | null = null;
    let current = livery;
    // The Blender car: a frame in the race car's axes (+X left, +Y up, +Z nose), the model turned into it
    const whatif = new THREE.Group();
    whatif.name = "PF_WHATIF";
    root.add(whatif);
    let whatifShown = false;
    let whatifId: string | null = null;
    let loadSeq = 0;
    const gltfLoader = new GLTFLoader();
    let disposed = false;
    let dirty = true;
    // The livery's pictures load after the colours change: keep drawing for a while after a change so they appear
    let drawUntil = 0;
    const keepDrawing = (ms: number) => (drawUntil = Math.max(drawUntil, performance.now() + ms));
    let raf = 0;

    const resize = () => {
      const w = el.clientWidth || 1;
      const h = el.clientHeight || 1;
      renderer.setSize(w, h, false);
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";
      camera.aspect = w / h;
      // The car sits right of centre, clear of the panels on the left (the F1 24 garage framing)
      camera.setViewOffset(w, h, -w * 0.12, 0, w, h);
      camera.updateProjectionMatrix();
      dirty = true;
    };
    const ro = new ResizeObserver(resize);
    ro.observe(el);
    resize();

    let flyTo: THREE.Vector3 | null = null;
    let lastProject = 0;
    controls.addEventListener("change", () => (dirty = true));
    controls.addEventListener("start", () => {
      controls.autoRotate = false;
      flyTo = null;
    });
    const loop = () => {
      raf = requestAnimationFrame(loop);
      if (document.hidden) return;
      if (flyTo) {
        camera.position.lerp(flyTo, 0.12);
        if (camera.position.distanceTo(flyTo) < 0.02) flyTo = null;
        dirty = true;
      }
      const moved = controls.update();
      if (moved || dirty || performance.now() < drawUntil) {
        renderer.render(scene, camera);
        dirty = false;
        // The hotspots follow the car: project them after each drawn frame, at most every 50 ms
        const now = performance.now();
        const body = whatifShown ? whatif : root.getObjectByName("LC26_BODY");
        if (body && spots.current?.length && project.current && now - lastProject > 50) {
          lastProject = now;
          const w = el.clientWidth || 1;
          const h = el.clientHeight || 1;
          const out: HotspotScreen = {};
          for (const sp of spots.current) {
            const p = whatifShown && sp.whatifPos ? sp.whatifPos : sp.pos;
            const v = body.localToWorld(new THREE.Vector3(p[0], p[1], p[2])).project(camera);
            out[sp.id] = { x: ((v.x + 1) / 2) * w, y: ((1 - v.y) / 2) * h, shown: v.z < 1 && Math.abs(v.x) < 1.05 && Math.abs(v.y) < 1.05 };
          }
          project.current(out);
        }
      }
    };
    loop();

    /** Each material its own finish: glossy clearcoat paint, gloss carbon, matte rubber, machined metal */
    const finish = (obj: THREE.Object3D) =>
      obj.traverse((o) => {
        const mesh = o as THREE.Mesh;
        if (!mesh.isMesh) return;
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        for (const mat of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) {
          const m = mat as THREE.MeshPhysicalMaterial;
          const n = `${m.name} ${mesh.name}`.toUpperCase();
          if (!("roughness" in m)) continue;
          if (n.includes("TYRE") || n.includes("RUBBER")) {
            m.roughness = 0.88;
            m.metalness = 0;
            if ("clearcoat" in m) m.clearcoat = 0;
          } else if (n.includes("RIM")) {
            m.metalness = 0.85;
            m.roughness = 0.32;
          } else if (n.includes("CARBON")) {
            if ("clearcoat" in m) {
              m.clearcoat = 0.7;
              m.clearcoatRoughness = 0.12;
            }
          } else if (n.includes("PAINT") && "clearcoat" in m) {
            m.clearcoat = 0.85;
            m.clearcoatRoughness = 0.06;
          }
          m.needsUpdate = true;
        }
      });

    /** The Blender car's paint, as a clearcoat finish (glTF brings it in as plain standard materials) */
    const PAINT = /^MAT_(LIVERY|PAINT_|RED|BLUE|WHITE|NUMBER|NAME)/i;
    const lacquer = (obj: THREE.Object3D) =>
      obj.traverse((o) => {
        const mesh = o as THREE.Mesh;
        if (!mesh.isMesh) return;
        const swap = (mat: THREE.Material) => {
          const m = mat as THREE.MeshStandardMaterial;
          if (!PAINT.test(m.name) || !m.isMeshStandardMaterial) return mat;
          const p = new THREE.MeshPhysicalMaterial();
          THREE.MeshStandardMaterial.prototype.copy.call(p, m);
          // The standard copy leaves the standard defines: put the physical one back, or the clearcoat never compiles
          p.defines = { STANDARD: "", PHYSICAL: "" };
          // Solid paint under a lacquer. This studio is lit for the race car: the Blender car's paint, a full-strength
          // colour with no light baked in, would sit high in the tone curve and bleach (papaya to peach), so it is set a
          // little deeper and takes less of the room's reflection
          p.metalness = 0;
          p.roughness = 0.38;
          p.color.multiplyScalar(0.62);
          p.envMapIntensity = 0.55;
          p.clearcoat = 0.7;
          p.clearcoatRoughness = 0.06;
          m.dispose();
          return p;
        };
        mesh.material = Array.isArray(mesh.material) ? mesh.material.map(swap) : swap(mesh.material);
      });

    const disposeTree = (obj: THREE.Object3D) =>
      obj.traverse((o) => {
        const mesh = o as THREE.Mesh;
        if (!mesh.isMesh) return;
        mesh.geometry.dispose();
        for (const mat of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) {
          for (const v of Object.values(mat)) if (v instanceof THREE.Texture) v.dispose();
          mat.dispose();
        }
      });

    /** The race car, when there is no Blender model to show (loaded once, on first need) */
    let lc26Asked = false;
    const showLc26 = () => {
      whatifShown = false;
      whatif.visible = false;
      chassis.visible = true;
      if (model) {
        model.setLivery(current);
        dirty = true;
        keepDrawing(4000);
        setState("ready");
        return;
      }
      if (lc26Asked) return;
      lc26Asked = true;
      void loadLc26Template(undefined, "car", { whatif: false }).then((template) => {
        if (disposed) return;
        if (!template) {
          setState("failed");
          onFallback?.();
          return;
        }
        model = attachLc26Model(template, root, chassis, { whatif: false });
        finish(root);
        model.setLivery(current);
        chassis.visible = !whatifShown;
        dirty = true;
        keepDrawing(4000);
        setState("ready");
      });
    };

    /** The Blender car in this livery; the race car if it has none or it will not load */
    const showLivery = (l: LiveryConfig) => {
      const url = liveryModel(l.id);
      if (!url) {
        showLc26();
        return;
      }
      if (whatifId === l.id && whatifShown) return;
      const seq = ++loadSeq;
      if (!whatifShown) setState("loading");
      gltfLoader.load(
        url,
        (gltf) => {
          if (disposed || seq !== loadSeq) {
            disposeTree(gltf.scene);
            return;
          }
          for (const old of [...whatif.children]) {
            whatif.remove(old);
            disposeTree(old);
          }
          // Blender's +X is the nose (glTF keeps it): turn it to +Z, as the race car and the hotspots have it
          gltf.scene.rotation.y = -Math.PI / 2;
          lacquer(gltf.scene);
          finish(gltf.scene);
          whatif.add(gltf.scene);
          whatif.visible = true;
          chassis.visible = false;
          whatifShown = true;
          whatifId = l.id;
          dirty = true;
          keepDrawing(1500);
          setState("ready");
        },
        undefined,
        () => {
          if (!disposed && seq === loadSeq) showLc26();
        },
      );
    };
    showLivery(current);

    api.current = {
      setLivery: (l) => {
        current = l;
        set.setTeam(glowNow, l.team);
        model?.setLivery(l);
        showLivery(l);
        dirty = true;
        keepDrawing(4000);
      },
      setView: (v) => {
        controls.autoRotate = false;
        flyTo = new THREE.Vector3(...VIEWS[v]);
      },
      setGlow: (c) => {
        pool.color.set(c);
        glowNow = c;
        set.setTeam(c, current.team);
        dirty = true;
      },
    };

    return () => {
      disposed = true;
      api.current = null;
      cancelAnimationFrame(raf);
      ro.disconnect();
      controls.dispose();
      model?.dispose();
      loadSeq++;
      disposeTree(whatif);
      set.dispose();
      shadeTex.dispose();
      contact.geometry.dispose();
      (contact.material as THREE.Material).dispose();
      env.dispose();
      pmrem.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
    // Mount once; livery, view and glow are pushed through the api below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => api.current?.setLivery(livery), [livery]);
  useEffect(() => api.current?.setView(view), [view]);
  useEffect(() => api.current?.setGlow(glow), [glow]);

  return (
    <div ref={host} className={cx(className ?? "relative", "cursor-grab active:cursor-grabbing")}>
      {state === "loading" ? (
        <span role="status" className="absolute inset-0 grid place-items-center text-[13px] font-bold tracking-wide text-lc-slate uppercase">
          Loading the car
        </span>
      ) : null}
    </div>
  );
};

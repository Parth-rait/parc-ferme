// New in Parc Fermé (design): the Garage's live showroom. The race car itself (the same GLB and rig code the World drives,
// lib/lc26-car-model.ts) on a studio floor, in a team livery, with an orbit camera and preset views. Look only: it never
// touches the simulation. Renders on demand (only while the camera moves or the car turns) to spare a laptop's GPU.
"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { attachLc26Model, loadLc26Template, type Lc26ModelInstance } from "@/lib/lc26-car-model";
import type { LiveryConfig } from "@/types/f1";
import { cx } from "@/components/ui/styles";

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
    const wall = new THREE.Mesh(new THREE.PlaneGeometry(22, 5), new THREE.MeshBasicMaterial({ color: new THREE.Color(0xe3001b).multiplyScalar(3) }));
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
    controls.maxDistance = 13;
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
    // A dark glossy floor that fades out at its edge into the page behind
    const fade = document.createElement("canvas");
    fade.width = fade.height = 256;
    const fctx = fade.getContext("2d");
    if (fctx) {
      const g = fctx.createRadialGradient(128, 128, 10, 128, 128, 128);
      // ui-allow: hex-in-style greyscale stops of the floor's fade mask (alpha), not a UI colour
      g.addColorStop(0, "#ffffff");
      // ui-allow: hex-in-style fade mask
      g.addColorStop(0.55, "#9a9a9a");
      // ui-allow: hex-in-style fade mask
      g.addColorStop(1, "#000000");
      fctx.fillStyle = g;
      fctx.fillRect(0, 0, 256, 256);
    }
    const fadeTex = new THREE.CanvasTexture(fade);
    const floor = new THREE.Mesh(
      new THREE.CircleGeometry(9, 64),
      new THREE.MeshPhysicalMaterial({
        color: 0x060607,
        roughness: 0.5,
        metalness: 0,
        clearcoat: 0.25,
        clearcoatRoughness: 0.35,
        envMapIntensity: 0.04,
        transparent: true,
        alphaMap: fadeTex,
      })
    );
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    scene.add(floor);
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
        const body = root.getObjectByName("LC26_BODY");
        if (body && spots.current?.length && project.current && now - lastProject > 50) {
          lastProject = now;
          const w = el.clientWidth || 1;
          const h = el.clientHeight || 1;
          const out: HotspotScreen = {};
          for (const sp of spots.current) {
            const v = body.localToWorld(new THREE.Vector3(sp.pos[0], sp.pos[1], sp.pos[2])).project(camera);
            out[sp.id] = { x: ((v.x + 1) / 2) * w, y: ((1 - v.y) / 2) * h, shown: v.z < 1 && Math.abs(v.x) < 1.05 && Math.abs(v.y) < 1.05 };
          }
          project.current(out);
        }
      }
    };
    loop();

    void loadLc26Template().then((template) => {
      if (disposed) return;
      if (!template) {
        setState("failed");
        onFallback?.();
        return;
      }
      model = attachLc26Model(template, root, chassis);
      root.traverse((o) => {
        if ((o as THREE.Mesh).isMesh) {
          o.castShadow = true;
          o.receiveShadow = true;
        }
      });
      // Each material its own finish: glossy clearcoat paint, gloss carbon, matte rubber, machined metal
      root.traverse((o) => {
        const mesh = o as THREE.Mesh;
        if (!mesh.isMesh) return;
        for (const mat of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) {
          const m = mat as THREE.MeshPhysicalMaterial;
          const n = `${m.name} ${mesh.name}`.toUpperCase();
          if (!("roughness" in m)) continue;
          if (n.includes("TYRE")) {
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
      model.setLivery(current);
      dirty = true;
      keepDrawing(4000);
      setState("ready");
    });

    api.current = {
      setLivery: (l) => {
        current = l;
        model?.setLivery(l);
        dirty = true;
        keepDrawing(4000);
      },
      setView: (v) => {
        controls.autoRotate = false;
        flyTo = new THREE.Vector3(...VIEWS[v]);
      },
      setGlow: (c) => {
        pool.color.set(c);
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
      floor.geometry.dispose();
      (floor.material as THREE.Material).dispose();
      fadeTex.dispose();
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

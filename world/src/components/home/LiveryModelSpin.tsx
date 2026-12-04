// New in Parc Fermé (design): the Blender car in a livery as a live 3D model on a turntable, for Team select. It turns
// continuously and slowly (one turn in about 18 s; not under reduced motion), a drag turns it with a little carry, and
// it waits a moment before turning by itself again. Until the model is in (or without WebGL) the rendered turntable
// frames stand in. Pictures only: no game state is read or written.
"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { liveryModel } from "@/data/livery-renders";
import { LiveryTurntable } from "./LiveryTurntable";

/** Radians a second when it turns by itself (a full turn in about 18 s) */
const SPIN_RAD_S = 0.35;
/** Radians per pixel of drag */
const DRAG_RAD_PX = 0.009;
/** How long a let-go car coasts and waits before turning by itself again (ms) */
const REST_MS = 2200;
/** The first view: the front three-quarter, as the rendered turntable's frame 0 */
const START_RAD = 0.95;
const PAINT = /^MAT_(LIVERY|PAINT_|RED|BLUE|WHITE|NUMBER|NAME)/i;

export const LiveryModelSpin: React.FC<{
  liveryId: string;
  label: string;
  className?: string;
}> = ({ liveryId, label, className = "" }) => {
  const host = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");

  useEffect(() => {
    const el = host.current;
    const url = liveryModel(liveryId);
    if (!el || !url) {
      setState("failed");
      return;
    }
    setState("loading");
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      setState("failed");
      return;
    }
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.05;
    renderer.setClearColor(0x000000, 0);
    const canvas = renderer.domElement;
    canvas.style.display = "block";
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    canvas.setAttribute("aria-hidden", "true");
    el.appendChild(canvas);

    const scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(renderer);
    const room = new RoomEnvironment();
    const env = pmrem.fromScene(room, 0.02).texture;
    room.traverse((o) => {
      const m = o as THREE.Mesh;
      if (m.isMesh) {
        m.geometry.dispose();
        (m.material as THREE.Material).dispose();
      }
    });
    scene.environment = env;
    scene.environmentIntensity = 0.8;
    const key = new THREE.DirectionalLight(0xffffff, 2.2);
    key.position.set(3, 6, 5);
    const rim = new THREE.DirectionalLight(0xdfe8ff, 1.2);
    rim.position.set(-4, 3, -6);
    scene.add(key, rim, new THREE.HemisphereLight(0x9aa0aa, 0x0b0b0d, 0.4));

    const camera = new THREE.PerspectiveCamera(24, 1, 0.1, 60);
    const pivot = new THREE.Group();
    pivot.rotation.y = START_RAD;
    scene.add(pivot);
    let radius = 2.9;

    const fit = () => {
      const w = el.clientWidth || 1;
      const h = el.clientHeight || 1;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      // Far enough that the whole car fits as it turns, a little above it (as the studio turntable's camera)
      const half = THREE.MathUtils.degToRad(camera.fov / 2);
      const hHalf = Math.atan(Math.tan(half) * camera.aspect);
      const d = (radius / Math.sin(Math.min(half * 1.15, hHalf))) * 0.7;
      camera.position.set(0, d * 0.27, d);
      camera.lookAt(0, 0.12, 0);
      camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    fit();

    let disposed = false;
    let model: THREE.Object3D | null = null;
    new GLTFLoader().load(
      url,
      (gltf) => {
        if (disposed) return;
        const car = gltf.scene;
        // Blender's +X is the nose: turned to +Z, then centred on the turntable
        car.rotation.y = -Math.PI / 2;
        car.updateMatrixWorld(true);
        const box = new THREE.Box3().setFromObject(car);
        const c = box.getCenter(new THREE.Vector3());
        car.position.set(-c.x, -box.min.y - (box.max.y - box.min.y) / 2, -c.z);
        radius = box.getSize(new THREE.Vector3()).length() / 2;
        car.traverse((o) => {
          const mesh = o as THREE.Mesh;
          if (!mesh.isMesh) return;
          const swap = (mat: THREE.Material) => {
            const m = mat as THREE.MeshStandardMaterial;
            if (!PAINT.test(m.name) || !m.isMeshStandardMaterial) return mat;
            // Clearcoat paint, set a little deeper so a full-strength colour does not bleach (as the Garage)
            const p = new THREE.MeshPhysicalMaterial();
            THREE.MeshStandardMaterial.prototype.copy.call(p, m);
            p.defines = { STANDARD: "", PHYSICAL: "" };
            p.metalness = 0;
            p.roughness = 0.36;
            p.color.multiplyScalar(0.66);
            p.envMapIntensity = 0.6;
            p.clearcoat = 0.75;
            p.clearcoatRoughness = 0.06;
            m.dispose();
            return p;
          };
          mesh.material = Array.isArray(mesh.material) ? mesh.material.map(swap) : swap(mesh.material);
        });
        pivot.add(car);
        model = car;
        fit();
        setState("ready");
      },
      undefined,
      () => {
        if (!disposed) setState("failed");
      }
    );

    // Turning: by itself, by drag, and the drag's carry
    let velocity = 0;
    let restUntil = 0;
    let drag: { x: number; t: number } | null = null;
    const onDown = (e: PointerEvent) => {
      canvas.setPointerCapture(e.pointerId);
      drag = { x: e.clientX, t: performance.now() };
      velocity = 0;
    };
    const onMove = (e: PointerEvent) => {
      if (!drag) return;
      const now = performance.now();
      const d = (e.clientX - drag.x) * DRAG_RAD_PX;
      pivot.rotation.y += d;
      velocity = d / Math.max(1, now - drag.t) * 1000;
      drag = { x: e.clientX, t: now };
    };
    const onUp = () => {
      drag = null;
      restUntil = performance.now() + REST_MS;
    };
    canvas.addEventListener("pointerdown", onDown);
    canvas.addEventListener("pointermove", onMove);
    canvas.addEventListener("pointerup", onUp);
    canvas.addEventListener("pointercancel", onUp);

    let visible = true;
    const io = new IntersectionObserver(([entry]) => (visible = entry?.isIntersecting ?? true));
    io.observe(el);
    let last = performance.now();
    let raf = 0;
    const loop = (now: number) => {
      raf = requestAnimationFrame(loop);
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (!visible || document.hidden || !model) return;
      if (!drag) {
        if (Math.abs(velocity) > 0.01) {
          pivot.rotation.y += velocity * dt;
          velocity *= Math.exp(-dt * 3.5);
        } else if (!reduced && now > restUntil) {
          pivot.rotation.y += SPIN_RAD_S * dt;
        }
      }
      renderer.render(scene, camera);
    };
    raf = requestAnimationFrame(loop);

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      canvas.removeEventListener("pointerdown", onDown);
      canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerup", onUp);
      canvas.removeEventListener("pointercancel", onUp);
      pivot.traverse((o) => {
        const mesh = o as THREE.Mesh;
        if (!mesh.isMesh) return;
        mesh.geometry.dispose();
        for (const mat of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) {
          for (const v of Object.values(mat)) if (v instanceof THREE.Texture) v.dispose();
          mat.dispose();
        }
      });
      env.dispose();
      pmrem.dispose();
      renderer.dispose();
      canvas.remove();
    };
  }, [liveryId]);

  if (state === "failed") return <LiveryTurntable liveryId={liveryId} label={label} className={className} />;
  return (
    <div role="img" aria-label={label} className={`relative cursor-grab touch-none select-none active:cursor-grabbing ${className}`}>
      <span aria-hidden className="fh-turn-shadow" />
      {state === "loading" ? (
        <LiveryTurntable liveryId={liveryId} label={label} spin={false} className="pointer-events-none absolute inset-0" />
      ) : null}
      <div ref={host} className={`absolute inset-0 transition-opacity duration-500 ${state === "ready" ? "opacity-100" : "opacity-0"}`} />
    </div>
  );
};

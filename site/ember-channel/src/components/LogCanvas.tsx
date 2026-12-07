import { useEffect, useRef } from "react";
import type { MutableRefObject } from "react";
import type { LogImages } from "../lib/loadImages";
import styles from "./LogCanvas.module.css";

const RADIUS_DESIGN = 240;
const FADE_SECONDS = 1.1;
const STAMP_TRAVEL = .12;
const MOVING_STRENGTH = .5;
const RESTING_STRENGTH = .25;

export type IntroState = { zoom: number; pixel: number };
type Stamp = { x: number; y: number; strength: number; born: number };
type Props = { images: LogImages | null; intro: MutableRefObject<IntroState> };

export function LogCanvas({ images, intro }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const clipRef = useRef<HTMLDivElement>(null);
  const imageRef = useRef<HTMLDivElement>(null);
  const probeRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const hero = canvas?.parentElement;
    if (!canvas || !hero || !images) return;
    const ctx = canvas.getContext("2d", { alpha: true });
    if (!ctx) return;
    const scene = document.createElement("canvas");
    const layer = document.createElement("canvas");
    const mask = document.createElement("canvas");
    const pixelCanvas = document.createElement("canvas");
    const sceneCtx = scene.getContext("2d");
    const layerCtx = layer.getContext("2d");
    const maskCtx = mask.getContext("2d");
    const pixelCtx = pixelCanvas.getContext("2d");
    if (!sceneCtx || !layerCtx || !maskCtx || !pixelCtx) return;

    const finePointer = matchMedia("(hover: hover) and (pointer: fine)").matches;
    const clips = clipRef.current;
    const imageBox = imageRef.current;
    const probe = probeRef.current;
    if (!clips || !imageBox || !probe) return;

    let width = 0, height = 0, dpr = 1, unit = 1, brush: HTMLCanvasElement | null = null;
    let raf = 0, travel = 0, lastX = 0, lastY = 0, lastMoveAt = 0, lastRestAt = 0;
    let inside = false, hasPath = false;
    let stamps: Stamp[] = [];
    const pointer = { x: 0, y: 0 };
    const size = new ResizeObserver(() => {
      const rect = hero.getBoundingClientRect();
      width = rect.width; height = rect.height;
      if (!width || !height) return;
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      unit = (probe.getBoundingClientRect().width || 100) / 100;
      canvas.width = scene.width = layer.width = Math.max(1, Math.round(width * dpr));
      canvas.height = scene.height = layer.height = Math.max(1, Math.round(height * dpr));
      mask.width = Math.max(1, Math.round(width * .5)); mask.height = Math.max(1, Math.round(height * .5));
      const radius = Math.max(1, Math.round(RADIUS_DESIGN * unit * .5));
      brush = document.createElement("canvas"); brush.width = brush.height = radius * 2;
      const brushCtx = brush.getContext("2d");
      if (brushCtx) {
        const gradient = brushCtx.createRadialGradient(radius, radius, 0, radius, radius, radius);
        gradient.addColorStop(0, "rgba(0,0,0,1)"); gradient.addColorStop(.45, "rgba(0,0,0,.85)"); gradient.addColorStop(1, "rgba(0,0,0,0)");
        brushCtx.fillStyle = gradient; brushCtx.fillRect(0, 0, radius * 2, radius * 2);
      }
    });
    size.observe(hero);

    const stamp = (x: number, y: number, strength: number, now: number) => stamps.push({ x, y, strength, born: now });
    const onPointer = (event: PointerEvent) => {
      if (!finePointer || event.pointerType === "touch") return;
      const rect = hero.getBoundingClientRect();
      const x = event.clientX - rect.left, y = event.clientY - rect.top;
      const inBounds = x >= 0 && y >= 0 && x <= rect.width && y <= rect.height;
      if (!inBounds) { inside = false; hasPath = false; travel = 0; return; }
      pointer.x = x; pointer.y = y; inside = true;
      const now = performance.now() / 1000; lastMoveAt = now;
      if (!hasPath) { lastX = x; lastY = y; hasPath = true; stamp(x, y, MOVING_STRENGTH, now); return; }
      const dx = x - lastX, dy = y - lastY, dist = Math.hypot(dx, dy);
      const step = Math.max(1, RADIUS_DESIGN * unit * STAMP_TRAVEL);
      for (let d = step - travel; d <= dist; d += step) stamp(lastX + (dx * d) / (dist || 1), lastY + (dy * d) / (dist || 1), MOVING_STRENGTH, now);
      travel = (travel + dist) % step; lastX = x; lastY = y;
    };
    const onMouseOut = (event: MouseEvent) => {
      if (event.relatedTarget === null) { inside = false; hasPath = false; travel = 0; }
    };
    if (finePointer) {
      window.addEventListener("pointermove", onPointer, { passive: true });
      window.addEventListener("mouseout", onMouseOut);
    }

    const frame = (timestamp: number) => {
      raf = requestAnimationFrame(frame);
      if (!width || !height || !canvas.width || !canvas.height || !images.bare || !images.reveal) return;
      const now = timestamp / 1000;
      const clip = clips.getBoundingClientRect();
      const image = imageBox.getBoundingClientRect();
      const zoom = intro.current.zoom;
      const cx = image.left - hero.getBoundingClientRect().left + image.width / 2;
      const cy = image.top - hero.getBoundingClientRect().top + image.height / 2;
      const x0 = cx + (image.left - hero.getBoundingClientRect().left - cx) * zoom;
      const y0 = cy + (image.top - hero.getBoundingClientRect().top - cy) * zoom;
      const w = image.width * zoom, h = image.height * zoom;
      const clipX = clip.left - hero.getBoundingClientRect().left, clipY = clip.top - hero.getBoundingClientRect().top;

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);
      sceneCtx.setTransform(dpr, 0, 0, dpr, 0, 0); sceneCtx.clearRect(0, 0, width, height);
      sceneCtx.save(); sceneCtx.beginPath(); sceneCtx.rect(clipX, clipY, clip.width, clip.height); sceneCtx.clip();
      sceneCtx.drawImage(images.bare, x0, y0, w, h);

      if (finePointer) {
        const idleFor = now - lastMoveAt;
        if (inside && hasPath && idleFor > .05 && now - lastRestAt >= .05) { stamp(pointer.x, pointer.y, RESTING_STRENGTH, now); lastRestAt = now; }
        maskCtx.setTransform(1, 0, 0, 1, 0, 0); maskCtx.clearRect(0, 0, mask.width, mask.height);
        const radius = Math.max(1, Math.round(RADIUS_DESIGN * unit * .5));
        stamps = stamps.filter((item) => {
          const alpha = item.strength * Math.exp(-(now - item.born) / FADE_SECONDS);
          if (alpha < .004) return false;
          if (brush) { maskCtx.globalAlpha = alpha; maskCtx.drawImage(brush, item.x * .5 - radius, item.y * .5 - radius); }
          return true;
        });
        maskCtx.globalAlpha = 1;
        layerCtx.setTransform(dpr, 0, 0, dpr, 0, 0); layerCtx.clearRect(0, 0, width, height);
        layerCtx.drawImage(images.reveal, x0, y0, w, h);
        layerCtx.globalCompositeOperation = "destination-in";
        layerCtx.drawImage(mask, 0, 0, width, height);
        layerCtx.globalCompositeOperation = "source-over";
        sceneCtx.drawImage(layer, 0, 0, width, height);
      } else {
        sceneCtx.drawImage(images.reveal, x0, y0, w, h);
      }
      sceneCtx.restore();

      const block = Math.pow(2, Math.max(0, intro.current.pixel));
      const blockDevice = Math.max(1, block * dpr);
      if (blockDevice > 1.01) {
        pixelCanvas.width = Math.max(1, Math.ceil(canvas.width / blockDevice));
        pixelCanvas.height = Math.max(1, Math.ceil(canvas.height / blockDevice));
        pixelCtx.clearRect(0, 0, pixelCanvas.width, pixelCanvas.height);
        pixelCtx.imageSmoothingEnabled = true;
        pixelCtx.drawImage(scene, 0, 0, pixelCanvas.width, pixelCanvas.height);
        ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.imageSmoothingEnabled = false;
        ctx.drawImage(pixelCanvas, 0, 0, canvas.width, canvas.height);
      } else {
        ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.drawImage(scene, 0, 0);
      }
      ctx.imageSmoothingEnabled = true;
    };
    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf); size.disconnect();
      window.removeEventListener("pointermove", onPointer); window.removeEventListener("mouseout", onMouseOut);
      scene.width = scene.height = layer.width = layer.height = mask.width = mask.height = pixelCanvas.width = pixelCanvas.height = 0;
    };
  }, [images, intro]);

  return (
    <>
      <canvas className={styles.canvas} ref={canvasRef} aria-hidden="true" />
      <div className={styles.measure} aria-hidden="true">
        <div className={styles.clipBox} ref={clipRef} />
        <div className={styles.imageBox} ref={imageRef} />
        <div className={styles.probe} ref={probeRef} />
      </div>
    </>
  );
}
